"""Persistencia do app do motorista (Etapa 3).

Diferente de ``repositories.py``, nenhuma funcao aqui faz commit: o endpoint
grava tudo de uma acao — inclusive a resposta guardada para o reenvio
idempotente — numa transacao so, e confirma no fim.
"""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from geoalchemy2 import WKTElement
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.domain.enums import (
    MotivoOcorrencia,
    OrigemEvento,
    PlataformaDevice,
    StatusEntrega,
    StatusRota,
    TipoComprovante,
)
from app.domain.motorista import codigo_do_acesso, expiracao_do_acesso, hash_codigo
from app.infrastructure.db.models import (
    Comprovante,
    Entrega,
    EntregaStatusHist,
    Ocorrencia,
    PosicaoVeiculo,
    RequisicaoIdempotente,
    Rota,
    RotaAcesso,
    SessaoMotorista,
    TenantOrigem,
)


def agora() -> datetime.datetime:
    return datetime.datetime.now(tz=datetime.UTC)


# --------------------------------------------------------------------------- #
# Acesso (codigo do QR)
# --------------------------------------------------------------------------- #


def criar_acesso(session: Session, rota: Rota, segredo: str) -> tuple[RotaAcesso, str]:
    """Novo acesso para a rota. Devolve o registro e o codigo (sem hifen)."""
    acesso_id = uuid.uuid4()
    codigo = codigo_do_acesso(segredo, acesso_id)
    acesso = RotaAcesso(
        id=acesso_id,
        rota_id=rota.id,
        codigo_hash=hash_codigo(codigo),
        expira_em=expiracao_do_acesso(rota.data_abertura),
    )
    session.add(acesso)
    session.flush()
    return acesso, codigo


def acesso_vigente(session: Session, rota_id: uuid.UUID) -> RotaAcesso | None:
    """O acesso mais recente da rota que ainda vale."""
    stmt = (
        select(RotaAcesso)
        .where(
            RotaAcesso.rota_id == rota_id,
            RotaAcesso.revogado_em.is_(None),
            RotaAcesso.expira_em > agora(),
        )
        .order_by(RotaAcesso.criado_em.desc())
    )
    return session.scalars(stmt).first()


def revogar_acessos(session: Session, rota_id: uuid.UUID) -> None:
    """Desliga todos os codigos da rota e os aparelhos que entraram com eles."""
    momento = agora()
    for acesso in session.scalars(
        select(RotaAcesso).where(RotaAcesso.rota_id == rota_id, RotaAcesso.revogado_em.is_(None))
    ):
        acesso.revogado_em = momento
    for sessao in session.scalars(
        select(SessaoMotorista).where(
            SessaoMotorista.rota_id == rota_id, SessaoMotorista.revogada_em.is_(None)
        )
    ):
        sessao.revogada_em = momento


def obter_acesso_por_hash(session: Session, codigo_hash: str) -> RotaAcesso | None:
    stmt = (
        select(RotaAcesso)
        .options(selectinload(RotaAcesso.rota))
        .where(RotaAcesso.codigo_hash == codigo_hash)
    )
    return session.scalars(stmt).first()


# --------------------------------------------------------------------------- #
# Sessao (aparelho)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class DadosAparelho:
    aparelho_id: str
    plataforma: PlataformaDevice
    modelo: str | None
    versao_app: str | None
    motorista_nome: str | None
    motorista_telefone: str | None


def abrir_sessao(session: Session, acesso: RotaAcesso, dados: DadosAparelho) -> SessaoMotorista:
    """Sessao do aparelho com este codigo. O mesmo aparelho escaneando de novo
    reaproveita a sessao (atualiza nome, versao) em vez de criar outra."""
    sessao = session.scalars(
        select(SessaoMotorista).where(
            SessaoMotorista.acesso_id == acesso.id,
            SessaoMotorista.aparelho_id == dados.aparelho_id,
        )
    ).first()
    if sessao is None:
        sessao = SessaoMotorista(
            rota_id=acesso.rota_id, acesso_id=acesso.id, aparelho_id=dados.aparelho_id
        )
        session.add(sessao)
    sessao.plataforma = dados.plataforma
    sessao.modelo = dados.modelo
    sessao.versao_app = dados.versao_app
    sessao.motorista_nome = dados.motorista_nome or sessao.motorista_nome
    sessao.motorista_telefone = dados.motorista_telefone or sessao.motorista_telefone
    sessao.ultimo_contato_em = agora()
    session.flush()
    return sessao


def obter_sessao(session: Session, sessao_id: uuid.UUID) -> SessaoMotorista | None:
    stmt = (
        select(SessaoMotorista)
        .options(selectinload(SessaoMotorista.acesso), selectinload(SessaoMotorista.rota))
        .where(SessaoMotorista.id == sessao_id)
    )
    return session.scalars(stmt).first()


def sessao_valida(sessao: SessaoMotorista | None) -> bool:
    """Aparelho ainda pode agir na rota: nao foi desligado, codigo nao trocado."""
    return sessao is not None and sessao.revogada_em is None and sessao.acesso.revogado_em is None


def sessao_pode_renovar(session: Session, sessao_id: uuid.UUID) -> bool:
    """Refresh do app: aparelho ativo, codigo valendo e rota ainda aberta."""
    sessao = obter_sessao(session, sessao_id)
    if sessao is None or not sessao_valida(sessao):
        return False
    if sessao.acesso.expira_em <= agora():
        return False
    return sessao.rota.status not in (StatusRota.CONCLUIDA, StatusRota.CANCELADA)


def sessoes_da_rota(session: Session, rota_id: uuid.UUID) -> list[SessaoMotorista]:
    stmt = (
        select(SessaoMotorista)
        .where(SessaoMotorista.rota_id == rota_id, SessaoMotorista.revogada_em.is_(None))
        .order_by(SessaoMotorista.iniciada_em)
    )
    return list(session.scalars(stmt).all())


# --------------------------------------------------------------------------- #
# Idempotencia
# --------------------------------------------------------------------------- #


def resposta_guardada(
    session: Session, sessao_id: uuid.UUID, chave: str
) -> RequisicaoIdempotente | None:
    stmt = select(RequisicaoIdempotente).where(
        RequisicaoIdempotente.sessao_id == sessao_id, RequisicaoIdempotente.chave == chave
    )
    return session.scalars(stmt).first()


def guardar_resposta(
    session: Session, sessao_id: uuid.UUID, chave: str, status_code: int, corpo: dict[str, Any]
) -> None:
    session.add(
        RequisicaoIdempotente(
            sessao_id=sessao_id, chave=chave, status_code=status_code, resposta=corpo
        )
    )


# --------------------------------------------------------------------------- #
# Rota, parada e entrega
# --------------------------------------------------------------------------- #


def obter_rota_completa(session: Session, rota_id: uuid.UUID) -> Rota | None:
    stmt = (
        select(Rota)
        .options(selectinload(Rota.entregas), selectinload(Rota.tenant))
        .where(Rota.id == rota_id)
    )
    return session.scalars(stmt).first()


def entregas_da_parada(session: Session, rota_id: uuid.UUID, sequencia: int) -> list[Entrega]:
    stmt = (
        select(Entrega)
        .where(Entrega.rota_id == rota_id, Entrega.sequencia == sequencia)
        .order_by(Entrega.numero_nota)
    )
    return list(session.scalars(stmt).all())


def mudar_status(
    session: Session,
    entrega: Entrega,
    status: StatusEntrega,
    *,
    sessao_id: uuid.UUID | None,
    latitude: float | None = None,
    longitude: float | None = None,
    observacao: str | None = None,
    ocorrido_em: datetime.datetime | None = None,
) -> None:
    """Muda o status e registra o historico (origem MOBILE, com o aparelho)."""
    entrega.status = status
    session.add(
        EntregaStatusHist(
            entrega_id=entrega.id,
            status=status,
            latitude=latitude,
            longitude=longitude,
            observacao=observacao,
            origem=OrigemEvento.MOBILE,
            sessao_id=sessao_id,
            ocorrido_em=ocorrido_em or agora(),
        )
    )


def registrar_ocorrencia(
    session: Session,
    entrega: Entrega,
    *,
    motivo: MotivoOcorrencia,
    observacao: str | None,
    latitude: float | None,
    longitude: float | None,
    capturado_em: datetime.datetime,
    sessao_id: uuid.UUID,
) -> Ocorrencia:
    ocorrencia = Ocorrencia(
        entrega_id=entrega.id,
        sessao_id=sessao_id,
        motivo=motivo,
        observacao=observacao,
        latitude=latitude,
        longitude=longitude,
        capturado_em=capturado_em,
    )
    session.add(ocorrencia)
    session.flush()
    return ocorrencia


# --------------------------------------------------------------------------- #
# Comprovantes
# --------------------------------------------------------------------------- #


class ComprovanteEmUso(ValueError):
    """O id ja pertence a outro comprovante (outra parada ou outra rota)."""


def registrar_comprovantes(
    session: Session,
    *,
    rota_id: uuid.UUID,
    sequencia: int,
    itens: Sequence[tuple[uuid.UUID, TipoComprovante]],
    sessao_id: uuid.UUID,
    ocorrencia_id: uuid.UUID | None = None,
) -> None:
    for comprovante_id, tipo in itens:
        existente = session.get(Comprovante, comprovante_id)
        if existente is not None:
            if existente.rota_id != rota_id or existente.sequencia != sequencia:
                raise ComprovanteEmUso(str(comprovante_id))
            continue
        session.add(
            Comprovante(
                id=comprovante_id,
                rota_id=rota_id,
                sequencia=sequencia,
                ocorrencia_id=ocorrencia_id,
                sessao_id=sessao_id,
                tipo=tipo,
            )
        )


def obter_comprovante(session: Session, comprovante_id: uuid.UUID) -> Comprovante | None:
    return session.get(Comprovante, comprovante_id)


def comprovantes_da_parada(
    session: Session, rota_id: uuid.UUID, sequencia: int
) -> list[Comprovante]:
    stmt = (
        select(Comprovante)
        .where(Comprovante.rota_id == rota_id, Comprovante.sequencia == sequencia)
        .order_by(Comprovante.criado_em)
    )
    return list(session.scalars(stmt).all())


def comprovantes_pendentes(session: Session, rota_id: uuid.UUID) -> int:
    stmt = select(func.count(Comprovante.id)).where(
        Comprovante.rota_id == rota_id, Comprovante.recebido_em.is_(None)
    )
    return int(session.scalar(stmt) or 0)


# --------------------------------------------------------------------------- #
# Telemetria
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class PontoGps:
    latitude: float
    longitude: float
    capturado_em: datetime.datetime
    precisao_m: float | None = None
    velocidade_kmh: float | None = None
    direcao: float | None = None


def ultimo_gps(session: Session, rota_id: uuid.UUID) -> datetime.datetime | None:
    stmt = select(func.max(PosicaoVeiculo.capturado_em)).where(PosicaoVeiculo.rota_id == rota_id)
    return session.scalar(stmt)


def gravar_posicoes(
    session: Session, rota_id: uuid.UUID, sessao_id: uuid.UUID, pontos: Sequence[PontoGps]
) -> None:
    for ponto in pontos:
        session.add(
            PosicaoVeiculo(
                rota_id=rota_id,
                sessao_id=sessao_id,
                posicao=WKTElement(f"POINT({ponto.longitude} {ponto.latitude})", srid=4326),
                precisao_m=ponto.precisao_m,
                velocidade=ponto.velocidade_kmh,
                direcao=ponto.direcao,
                capturado_em=ponto.capturado_em,
            )
        )


def _coordenadas() -> tuple[Any, Any, Any]:
    # geometry(geography) e a funcao do PostGIS por tras do cast oficial; ST_X/ST_Y
    # so aceitam geometry, e um CAST tipado poria um SRID na conta.
    geometria = func.geometry(PosicaoVeiculo.posicao)
    return func.ST_Y(geometria), func.ST_X(geometria), PosicaoVeiculo.capturado_em


def trajeto(
    session: Session, rota_id: uuid.UUID, limite: int = 5000
) -> list[tuple[float, float, datetime.datetime]]:
    """(latitude, longitude, capturado_em) na ordem em que foram capturados."""
    stmt = (
        select(*_coordenadas())
        .where(PosicaoVeiculo.rota_id == rota_id)
        .order_by(PosicaoVeiculo.capturado_em)
        .limit(limite)
    )
    return [(lat, lng, quando) for lat, lng, quando in session.execute(stmt).all()]


def ultima_posicao(
    session: Session, rota_id: uuid.UUID
) -> tuple[float, float, datetime.datetime] | None:
    stmt = (
        select(*_coordenadas())
        .where(PosicaoVeiculo.rota_id == rota_id)
        .order_by(PosicaoVeiculo.capturado_em.desc())
        .limit(1)
    )
    linha = session.execute(stmt).first()
    return (linha[0], linha[1], linha[2]) if linha else None


# --------------------------------------------------------------------------- #
# Painel e manutencao
# --------------------------------------------------------------------------- #


def rotas_do_dia(session: Session, licenciado_id: uuid.UUID, data: datetime.date) -> list[Rota]:
    stmt = (
        select(Rota)
        .join(TenantOrigem, Rota.tenant_id == TenantOrigem.id)
        .where(TenantOrigem.licenciado_id == licenciado_id, Rota.data_abertura == data)
        .options(selectinload(Rota.entregas))
        .order_by(Rota.codigo)
    )
    return list(session.scalars(stmt).all())


def apagar_posicoes_antigas(session: Session, antes_de: datetime.datetime) -> int:
    resultado = session.execute(
        delete(PosicaoVeiculo).where(PosicaoVeiculo.capturado_em < antes_de)
    )
    return int(resultado.rowcount or 0)  # type: ignore[attr-defined]


def apagar_respostas_antigas(session: Session, antes_de: datetime.datetime) -> int:
    resultado = session.execute(
        delete(RequisicaoIdempotente).where(RequisicaoIdempotente.criado_em < antes_de)
    )
    return int(resultado.rowcount or 0)  # type: ignore[attr-defined]
