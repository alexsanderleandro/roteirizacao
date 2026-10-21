"""Router do app do motorista (Etapa 3, contrato aprovado).

O motorista entra pelo QR do manifesto e recebe um token que so enxerga aquela
rota. Toda acao que muda estado exige ``Idempotency-Key`` (gerada no aparelho):
a resposta fica guardada e um reenvio da fila offline recebe a mesma resposta,
sem gravar de novo.
"""

from __future__ import annotations

import datetime
import uuid
from collections import defaultdict
from collections.abc import Sequence
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.rate_limit import limite_auth, limiter
from app.domain import motorista as regras
from app.domain.entregas import FINAIS, transicao_permitida
from app.domain.enums import PERFIL_MOTORISTA, StatusEntrega, StatusRota, TipoComprovante
from app.infrastructure.armazenamento import Bucket
from app.infrastructure.db import repo_motorista as repo
from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import Comprovante, Entrega, Rota, SessaoMotorista
from app.infrastructure.security import criar_access_token, criar_refresh_token
from app.infrastructure.tempo_real import hub
from app.presentation.deps import SessaoAtual
from app.presentation.schemas_motorista import (
    AcessoMotoristaRequest,
    AparelhoConectado,
    Chegada,
    ChegadaRequest,
    ComprovanteRecebido,
    ComprovanteRef,
    ConcluirParadaRequest,
    Deposito,
    EntregaDaParada,
    EnvioComprovante,
    EnvioComprovanteRequest,
    OcorrenciaRegistrada,
    OcorrenciaRequest,
    Parada,
    RotaMotorista,
    RotaStatus,
    TelemetriaAceita,
    TelemetriaRequest,
    TokenMotorista,
)

log = get_logger(__name__)

router = APIRouter(prefix="/motorista", tags=["motorista"])

SessionDep = Annotated[Session, Depends(get_session)]
ChaveIdempotencia = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=64)]

_ROTA_ENCERRADA = (StatusRota.CONCLUIDA, StatusRota.CANCELADA)
_VALIDADE_URL_ENVIO_S = 600


# --------------------------------------------------------------------------- #
# Apoio
# --------------------------------------------------------------------------- #


def _erro(codigo: int, detalhe: Any) -> HTTPException:
    return HTTPException(status_code=codigo, detail=detalhe)


def _repetida(session: Session, sessao: SessaoMotorista, chave: str) -> JSONResponse | None:
    """Reenvio de uma acao ja gravada: devolve a mesma resposta, sem gravar de novo."""
    guardada = repo.resposta_guardada(session, sessao.id, chave)
    if guardada is None:
        return None
    return JSONResponse(status_code=guardada.status_code, content=guardada.resposta)


def _gravar(session: Session, sessao: SessaoMotorista, chave: str, corpo: BaseModel) -> None:
    """Guarda a resposta junto com a mudanca e confirma tudo numa transacao."""
    repo.guardar_resposta(session, sessao.id, chave, 200, corpo.model_dump(mode="json"))
    session.commit()


def _exigir_rota_aberta(rota: Rota) -> None:
    if rota.status in _ROTA_ENCERRADA:
        raise _erro(status.HTTP_409_CONFLICT, "Esta rota ja foi encerrada.")


def _publicar(rota: Rota, tipo: str, **dados: Any) -> None:
    hub.publicar(rota.tenant.licenciado_id, {"tipo": tipo, "rota_id": str(rota.id), **dados})


def _publicar_entregas(rota: Rota, entregas: Sequence[Entrega]) -> None:
    for entrega in entregas:
        _publicar(
            rota,
            "entrega_status",
            entrega_id=str(entrega.id),
            sequencia=entrega.sequencia,
            status=str(entrega.status),
            fora_do_raio=entrega.fora_do_raio,
        )


def _parada(sequencia: int, entregas: Sequence[Entrega]) -> Parada:
    """As notas de um mesmo endereco viram uma parada, como o card do desktop."""
    ref = entregas[0]
    endereco = ", ".join(parte for parte in (ref.endereco, ref.numero_end) if parte) or None
    return Parada(
        sequencia=sequencia,
        cliente=ref.cliente_nome,
        endereco=endereco,
        bairro=ref.bairro,
        cidade=ref.cidade,
        uf=ref.uf,
        cep=ref.cep,
        latitude=ref.latitude,
        longitude=ref.longitude,
        precisao=str(ref.geo_accuracy) if ref.geo_accuracy else None,
        raio_m=ref.raio_m,
        peso_kg=round(sum(e.peso_kg or 0.0 for e in entregas), 2),
        entregas=[
            EntregaDaParada(id=e.id, nota=e.numero_nota, status=e.status)
            for e in sorted(entregas, key=lambda e: e.numero_nota or "")
        ],
    )


def _paradas(entregas: Sequence[Entrega]) -> list[Parada]:
    grupos: dict[int, list[Entrega]] = defaultdict(list)
    for entrega in entregas:
        grupos[entrega.sequencia].append(entrega)
    return [_parada(seq, grupos[seq]) for seq in sorted(grupos)]


def _registrar_comprovantes(
    session: Session,
    sessao: SessaoMotorista,
    sequencia: int,
    comprovantes: Sequence[ComprovanteRef],
    ocorrencia_id: uuid.UUID | None = None,
) -> None:
    try:
        repo.registrar_comprovantes(
            session,
            rota_id=sessao.rota_id,
            sequencia=sequencia,
            itens=[(c.id, c.tipo) for c in comprovantes],
            sessao_id=sessao.id,
            ocorrencia_id=ocorrencia_id,
        )
    except repo.ComprovanteEmUso as exc:
        raise _erro(
            status.HTTP_409_CONFLICT, f"O comprovante {exc} ja pertence a outra parada."
        ) from exc


def _bucket() -> Bucket:
    settings = get_settings()
    if not settings.armazenamento_configurado:
        raise _erro(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Armazenamento de comprovantes nao configurado nesta API.",
        )
    return Bucket(
        endpoint=settings.armazenamento_endpoint,
        regiao=settings.armazenamento_regiao,
        nome=settings.armazenamento_bucket,
        chave_id=settings.armazenamento_chave_id,
        chave_secreta=settings.armazenamento_chave_secreta,
    )


def _comprovante_da_rota(
    session: Session, sessao: SessaoMotorista, comprovante_id: uuid.UUID
) -> Comprovante:
    comprovante = repo.obter_comprovante(session, comprovante_id)
    if comprovante is None or comprovante.rota_id != sessao.rota_id:
        raise _erro(
            status.HTTP_404_NOT_FOUND,
            "Comprovante nao registrado nesta rota. Envie a conclusao ou a ocorrencia antes.",
        )
    return comprovante


# --------------------------------------------------------------------------- #
# Acesso e rota
# --------------------------------------------------------------------------- #


@router.post("/acesso", response_model=TokenMotorista)
@limiter.limit(limite_auth)
def acessar(request: Request, dados: AcessoMotoristaRequest, session: SessionDep) -> TokenMotorista:
    """Troca o codigo do QR (ou digitado) por um token que so enxerga aquela rota."""
    codigo = regras.normalizar_codigo(dados.codigo)
    acesso = repo.obter_acesso_por_hash(session, regras.hash_codigo(codigo)) if codigo else None
    if acesso is None or acesso.revogado_em is not None or acesso.expira_em <= repo.agora():
        raise _erro(
            status.HTTP_401_UNAUTHORIZED,
            "Codigo invalido, vencido ou trocado por um novo. Confira o manifesto.",
        )
    rota = acesso.rota
    if rota.status in _ROTA_ENCERRADA:
        raise _erro(status.HTTP_409_CONFLICT, "Esta rota ja foi encerrada.")

    sessao = repo.abrir_sessao(
        session,
        acesso,
        repo.DadosAparelho(
            aparelho_id=dados.aparelho.id,
            plataforma=dados.aparelho.plataforma,
            modelo=dados.aparelho.modelo,
            versao_app=dados.aparelho.versao_app,
            motorista_nome=dados.motorista.nome,
            motorista_telefone=dados.motorista.telefone,
        ),
    )
    session.commit()

    escopo = {"rota_id": str(rota.id), "sessao_id": str(sessao.id)}
    log.info("motorista.acesso", plataforma=str(sessao.plataforma), **escopo)
    _publicar(
        rota,
        "aparelho_conectado",
        aparelho=AparelhoConectado.model_validate(sessao, from_attributes=True).model_dump(
            mode="json"
        ),
    )
    sujeito = f"sessao:{sessao.id}"
    return TokenMotorista(
        access_token=criar_access_token(sujeito, perfil=PERFIL_MOTORISTA, **escopo),
        refresh_token=criar_refresh_token(sujeito, perfil=PERFIL_MOTORISTA, **escopo),
        rota_id=rota.id,
    )


@router.get("/rota", response_model=RotaMotorista)
def minha_rota(sessao: SessaoAtual, session: SessionDep) -> RotaMotorista:
    """A rota com as paradas na ordem definida no desktop."""
    rota = repo.obter_rota_completa(session, sessao.rota_id)
    assert rota is not None  # FK: a sessao sempre aponta para uma rota existente
    return RotaMotorista(
        id=rota.id,
        codigo=rota.codigo,
        placa=rota.placa_veiculo,
        data=rota.data_abertura,
        status=rota.status,
        deposito=Deposito(nome=rota.tenant.nome_empresa),
        paradas=_paradas(rota.entregas),
    )


@router.post("/rota/iniciar", response_model=RotaStatus)
def iniciar(sessao: SessaoAtual, session: SessionDep, chave: ChaveIdempotencia) -> Any:
    if (repetida := _repetida(session, sessao, chave)) is not None:
        return repetida
    rota = sessao.rota
    _exigir_rota_aberta(rota)
    rota.status = StatusRota.EM_ANDAMENTO
    corpo = RotaStatus(id=rota.id, status=rota.status)
    _gravar(session, sessao, chave, corpo)
    _publicar(rota, "rota_status", status=str(rota.status))
    return corpo


@router.post("/rota/finalizar", response_model=RotaStatus)
def finalizar(sessao: SessaoAtual, session: SessionDep, chave: ChaveIdempotencia) -> Any:
    """Decisao D3: so finaliza com desfecho (entregue ou ocorrencia) em toda parada."""
    if (repetida := _repetida(session, sessao, chave)) is not None:
        return repetida
    rota = repo.obter_rota_completa(session, sessao.rota_id)
    assert rota is not None
    if rota.status == StatusRota.CANCELADA:
        raise _erro(status.HTTP_409_CONFLICT, "Esta rota foi cancelada pelo escritorio.")
    if rota.status != StatusRota.CONCLUIDA:
        pendentes = sorted({e.sequencia for e in rota.entregas if e.status not in FINAIS})
        if pendentes:
            raise _erro(
                status.HTTP_409_CONFLICT,
                {
                    "mensagem": "Ainda ha paradas sem entrega nem ocorrencia registrada.",
                    "paradas_pendentes": pendentes,
                },
            )
        rota.status = StatusRota.CONCLUIDA
        # Ninguem mais entra com este codigo; quem esta dentro nao renova o token.
        sessao.acesso.expira_em = min(sessao.acesso.expira_em, repo.agora())
    corpo = RotaStatus(id=rota.id, status=rota.status)
    _gravar(session, sessao, chave, corpo)
    _publicar(rota, "rota_status", status=str(rota.status))
    return corpo


# --------------------------------------------------------------------------- #
# Parada e entrega
# --------------------------------------------------------------------------- #


def _entregas_da_parada(session: Session, sessao: SessaoMotorista, sequencia: int) -> list[Entrega]:
    entregas = repo.entregas_da_parada(session, sessao.rota_id, sequencia)
    if not entregas:
        raise _erro(status.HTTP_404_NOT_FOUND, f"Parada {sequencia} nao existe nesta rota.")
    return entregas


@router.post("/paradas/{sequencia}/chegada", response_model=Chegada)
def chegada(
    sequencia: int,
    dados: ChegadaRequest,
    sessao: SessaoAtual,
    session: SessionDep,
    chave: ChaveIdempotencia,
) -> Any:
    """Notas pendentes da parada passam a EM_ANDAMENTO; diz se o aparelho esta no raio."""
    if (repetida := _repetida(session, sessao, chave)) is not None:
        return repetida
    rota = sessao.rota
    _exigir_rota_aberta(rota)
    entregas = _entregas_da_parada(session, sessao, sequencia)
    ref = entregas[0]

    distancia = (
        regras.distancia_m(dados.latitude, dados.longitude, ref.latitude, ref.longitude)
        if ref.latitude is not None and ref.longitude is not None
        else None
    )
    dentro = None if distancia is None or ref.raio_m is None else distancia <= ref.raio_m

    alteradas = [e for e in entregas if e.status == StatusEntrega.PENDENTE]
    for entrega in alteradas:
        repo.mudar_status(
            session,
            entrega,
            StatusEntrega.EM_ANDAMENTO,
            sessao_id=sessao.id,
            latitude=dados.latitude,
            longitude=dados.longitude,
            ocorrido_em=dados.capturado_em,
        )
    corpo = Chegada(
        distancia_m=round(distancia, 1) if distancia is not None else None,
        dentro_do_raio=dentro,
        raio_m=ref.raio_m,
    )
    _gravar(session, sessao, chave, corpo)
    _publicar_entregas(rota, alteradas)
    return corpo


@router.post("/paradas/{sequencia}/concluir", response_model=Parada)
def concluir(
    sequencia: int,
    dados: ConcluirParadaRequest,
    sessao: SessaoAtual,
    session: SessionDep,
    chave: ChaveIdempotencia,
) -> Any:
    """Conclui as notas da parada com foto, assinatura e recebedor.

    Longe do ponto nao bloqueia (decisao D2): a nota fica marcada ``fora_do_raio``.
    """
    if (repetida := _repetida(session, sessao, chave)) is not None:
        return repetida
    tipos = {c.tipo for c in dados.comprovantes}
    if not {TipoComprovante.FOTO, TipoComprovante.ASSINATURA} <= tipos:
        raise _erro(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "A conclusao exige uma foto e uma assinatura."
        )
    rota = sessao.rota
    _exigir_rota_aberta(rota)
    entregas = _entregas_da_parada(session, sessao, sequencia)

    if dados.entrega_ids is None:
        alvo = [e for e in entregas if e.status not in FINAIS]
    else:
        por_id = {e.id: e for e in entregas}
        if any(i not in por_id for i in dados.entrega_ids):
            raise _erro(status.HTTP_404_NOT_FOUND, "Ha nota que nao pertence a esta parada.")
        alvo = [por_id[i] for i in dados.entrega_ids]
    if not alvo:
        raise _erro(status.HTTP_409_CONFLICT, "Todas as notas desta parada ja foram encerradas.")
    travadas = [e for e in alvo if not transicao_permitida(e.status, StatusEntrega.CONCLUIDA)]
    if travadas:
        notas = ", ".join(e.numero_nota or str(e.id) for e in travadas)
        raise _erro(status.HTTP_409_CONFLICT, f"Notas ja encerradas: {notas}.")

    _registrar_comprovantes(session, sessao, sequencia, dados.comprovantes)
    for entrega in alvo:
        entrega.recebedor_nome = dados.recebedor.nome
        entrega.recebedor_documento = dados.recebedor.documento
        entrega.concluida_em = dados.capturado_em
        entrega.fora_do_raio = regras.fora_do_raio(
            dados.latitude, dados.longitude, entrega.latitude, entrega.longitude, entrega.raio_m
        )
        repo.mudar_status(
            session,
            entrega,
            StatusEntrega.CONCLUIDA,
            sessao_id=sessao.id,
            latitude=dados.latitude,
            longitude=dados.longitude,
            observacao=dados.observacao,
            ocorrido_em=dados.capturado_em,
        )
    corpo = _parada(sequencia, entregas)
    _gravar(session, sessao, chave, corpo)
    _publicar_entregas(rota, alvo)
    return corpo


@router.post("/entregas/{entrega_id}/ocorrencia", response_model=OcorrenciaRegistrada)
def ocorrencia(
    entrega_id: uuid.UUID,
    dados: OcorrenciaRequest,
    sessao: SessaoAtual,
    session: SessionDep,
    chave: ChaveIdempotencia,
) -> Any:
    """Registra por que a nota nao foi entregue (decisao D5)."""
    if (repetida := _repetida(session, sessao, chave)) is not None:
        return repetida
    regra = regras.REGRAS_OCORRENCIA[dados.motivo]
    if regra.exige_foto and not any(c.tipo == TipoComprovante.FOTO for c in dados.comprovantes):
        raise _erro(status.HTTP_422_UNPROCESSABLE_ENTITY, "Este motivo exige uma foto.")
    if regra.exige_observacao and not (dados.observacao or "").strip():
        raise _erro(status.HTTP_422_UNPROCESSABLE_ENTITY, "Descreva o motivo na observacao.")

    rota = sessao.rota
    _exigir_rota_aberta(rota)
    entrega = session.get(Entrega, entrega_id)
    if entrega is None or entrega.rota_id != sessao.rota_id:
        raise _erro(status.HTTP_404_NOT_FOUND, "Nota nao encontrada nesta rota.")
    if entrega.status in FINAIS:
        raise _erro(status.HTTP_409_CONFLICT, "Esta nota ja foi encerrada.")

    registro = repo.registrar_ocorrencia(
        session,
        entrega,
        motivo=dados.motivo,
        observacao=dados.observacao,
        latitude=dados.latitude,
        longitude=dados.longitude,
        capturado_em=dados.capturado_em,
        sessao_id=sessao.id,
    )
    _registrar_comprovantes(session, sessao, entrega.sequencia, dados.comprovantes, registro.id)
    novo = regras.status_apos_ocorrencia(dados.motivo, entrega.status)
    if novo != entrega.status:
        repo.mudar_status(
            session,
            entrega,
            novo,
            sessao_id=sessao.id,
            latitude=dados.latitude,
            longitude=dados.longitude,
            observacao=f"{dados.motivo}: {dados.observacao or ''}".strip(": "),
            ocorrido_em=dados.capturado_em,
        )
    corpo = OcorrenciaRegistrada(
        ocorrencia_id=registro.id, entrega_id=entrega.id, status=entrega.status
    )
    _gravar(session, sessao, chave, corpo)
    _publicar(
        rota,
        "ocorrencia",
        entrega_id=str(entrega.id),
        sequencia=entrega.sequencia,
        motivo=str(dados.motivo),
        status=str(entrega.status),
    )
    return corpo


# --------------------------------------------------------------------------- #
# Comprovantes (arquivo direto no bucket)
# --------------------------------------------------------------------------- #


@router.post("/comprovantes/{comprovante_id}/envio", response_model=EnvioComprovante)
def pedir_envio(
    comprovante_id: uuid.UUID,
    dados: EnvioComprovanteRequest,
    sessao: SessaoAtual,
    session: SessionDep,
) -> EnvioComprovante:
    """URL assinada (10 min) para o app enviar o arquivo direto ao B2."""
    bucket = _bucket()
    comprovante = _comprovante_da_rota(session, sessao, comprovante_id)
    if comprovante.recebido_em is not None:
        raise _erro(status.HTTP_409_CONFLICT, "Este comprovante ja foi recebido.")
    if dados.tipo != comprovante.tipo:
        raise _erro(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Este comprovante foi registrado como {comprovante.tipo}.",
        )
    formato = regras.FORMATOS_COMPROVANTE[comprovante.tipo]
    if dados.content_type != formato.content_type:
        raise _erro(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"{comprovante.tipo} deve ser {formato.content_type}.",
        )
    if dados.tamanho_bytes > formato.limite_bytes:
        raise _erro(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            f"Arquivo acima do limite de {formato.limite_bytes // 1024} KB.",
        )

    rota = sessao.rota
    comprovante.objeto = (
        f"{rota.tenant.licenciado_id}/{rota.id}/{comprovante.id}.{formato.extensao}"
    )
    comprovante.content_type = dados.content_type
    comprovante.tamanho_bytes = dados.tamanho_bytes
    comprovante.sha256 = dados.sha256
    session.commit()
    return EnvioComprovante(
        url=bucket.url_envio(comprovante.objeto, _VALIDADE_URL_ENVIO_S),
        expira_em=repo.agora() + datetime.timedelta(seconds=_VALIDADE_URL_ENVIO_S),
        cabecalhos={"Content-Type": formato.content_type},
    )


@router.post("/comprovantes/{comprovante_id}/confirmar", response_model=ComprovanteRecebido)
def confirmar_envio(
    comprovante_id: uuid.UUID, sessao: SessaoAtual, session: SessionDep
) -> ComprovanteRecebido:
    """Confere no bucket que o arquivo chegou com o tamanho informado."""
    bucket = _bucket()
    comprovante = _comprovante_da_rota(session, sessao, comprovante_id)
    if comprovante.recebido_em is not None:
        return ComprovanteRecebido(id=comprovante.id, recebido_em=comprovante.recebido_em)
    if comprovante.objeto is None:
        raise _erro(status.HTTP_409_CONFLICT, "Peca a URL de envio antes de confirmar.")
    try:
        tamanho = bucket.tamanho(comprovante.objeto)
    except httpx.HTTPError as exc:
        log.warning("comprovante.bucket_indisponivel", erro=str(exc))
        raise _erro(
            status.HTTP_502_BAD_GATEWAY, "Armazenamento indisponivel; tente de novo."
        ) from exc
    if tamanho is None:
        raise _erro(status.HTTP_409_CONFLICT, "O arquivo ainda nao chegou ao armazenamento.")
    if tamanho != comprovante.tamanho_bytes:
        raise _erro(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Arquivo com {tamanho} bytes; o informado foi {comprovante.tamanho_bytes}.",
        )
    comprovante.recebido_em = repo.agora()
    session.commit()
    _publicar(
        sessao.rota,
        "comprovante_recebido",
        comprovante_id=str(comprovante.id),
        sequencia=comprovante.sequencia,
        tipo_comprovante=str(comprovante.tipo),
    )
    return ComprovanteRecebido(id=comprovante.id, recebido_em=comprovante.recebido_em)


# --------------------------------------------------------------------------- #
# Telemetria
# --------------------------------------------------------------------------- #


@router.post("/telemetria", response_model=TelemetriaAceita)
def telemetria(
    dados: TelemetriaRequest, sessao: SessaoAtual, session: SessionDep
) -> TelemetriaAceita:
    """Posicoes em lote. Guarda no maximo uma a cada 30 s por rota.

    Rota encerrada nao recebe mais posicao, mas responde 200: e so a fila do app
    esvaziando depois do fim.
    """
    rota = sessao.rota
    total = len(dados.posicoes)
    if rota.status in _ROTA_ENCERRADA:
        return TelemetriaAceita(aceitas=0, descartadas=total)

    indices = regras.amostrar(
        [p.capturado_em for p in dados.posicoes], repo.ultimo_gps(session, rota.id)
    )
    pontos = [
        repo.PontoGps(
            latitude=p.latitude,
            longitude=p.longitude,
            capturado_em=p.capturado_em,
            precisao_m=p.precisao_m,
            velocidade_kmh=p.velocidade_kmh,
            direcao=p.direcao,
        )
        for p in (dados.posicoes[i] for i in indices)
    ]
    repo.gravar_posicoes(session, rota.id, sessao.id, pontos)
    session.commit()

    if pontos:
        ultimo = max(pontos, key=lambda p: p.capturado_em)
        _publicar(
            rota,
            "posicao",
            latitude=ultimo.latitude,
            longitude=ultimo.longitude,
            capturado_em=ultimo.capturado_em.isoformat(),
            velocidade_kmh=ultimo.velocidade_kmh,
            bateria_pct=dados.bateria_pct,
            sessao_id=str(sessao.id),
        )
    return TelemetriaAceita(aceitas=len(pontos), descartadas=total - len(pontos))
