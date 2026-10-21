"""Acompanhamento das rotas no desktop (Etapa 3): resumo do dia, trajeto,
comprovantes e eventos ao vivo. Tudo restrito ao licenciado da estacao."""

from __future__ import annotations

import asyncio
import contextlib
import datetime
import uuid
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.domain.entregas import FINAIS
from app.domain.enums import PerfilUsuario, StatusEntrega
from app.infrastructure.armazenamento import Bucket
from app.infrastructure.db import repo_motorista
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import Entrega, Rota
from app.infrastructure.security import TOKEN_TYPE_ACCESS, decodificar_token
from app.infrastructure.tempo_real import hub
from app.presentation.deps import LicenciadoAtual, exigir_perfil
from app.presentation.schemas_motorista import (
    AparelhoConectado,
    ComprovanteParaLeitura,
    Ponto,
    RotaNoPainel,
)

log = get_logger(__name__)

router = APIRouter(tags=["painel"])

SessionDep = Annotated[Session, Depends(get_session)]
_PERFIS_PAINEL = frozenset(p.value for p in PerfilUsuario)
_do_painel = exigir_perfil(*_PERFIS_PAINEL)

#: Sem evento nesse intervalo, o servidor manda um ping: proxies (Render)
#: derrubam conexao parada, e o desktop percebe a queda mais cedo.
_INTERVALO_PING_S = 25.0
_PRAZO_AUTENTICACAO_S = 10.0


def _rota_do_licenciado(session: Session, rota_id: uuid.UUID, licenciado_id: uuid.UUID) -> Rota:
    rota = repo.obter_rota(session, rota_id)
    if rota is None or rota.tenant.licenciado_id != licenciado_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rota nao encontrada")
    return rota


def _resumo(session: Session, rota: Rota) -> RotaNoPainel:
    entregas: list[Entrega] = rota.entregas
    ultima = repo_motorista.ultima_posicao(session, rota.id)
    return RotaNoPainel(
        id=rota.id,
        codigo=rota.codigo,
        placa=rota.placa_veiculo,
        transportador=rota.transportador_nome,
        status=rota.status,
        paradas=len({e.sequencia for e in entregas}),
        entregas=len(entregas),
        concluidas=sum(e.status == StatusEntrega.CONCLUIDA for e in entregas),
        nao_entregues=sum(e.status == StatusEntrega.NAO_ENTREGUE for e in entregas),
        pendentes=sum(e.status not in FINAIS for e in entregas),
        fora_do_raio=sum(bool(e.fora_do_raio) for e in entregas),
        comprovantes_pendentes=repo_motorista.comprovantes_pendentes(session, rota.id),
        ultima_posicao=(
            Ponto(latitude=ultima[0], longitude=ultima[1], capturado_em=ultima[2])
            if ultima
            else None
        ),
        aparelhos=[
            AparelhoConectado.model_validate(s, from_attributes=True)
            for s in repo_motorista.sessoes_da_rota(session, rota.id)
        ],
    )


@router.get("/painel/rotas", response_model=list[RotaNoPainel], dependencies=[Depends(_do_painel)])
def rotas_do_dia(
    session: SessionDep,
    licenciado_id: LicenciadoAtual,
    data: Annotated[datetime.date, Query()],
) -> list[RotaNoPainel]:
    """Rotas da data com progresso, ultima posicao e aparelhos conectados."""
    return [_resumo(session, r) for r in repo_motorista.rotas_do_dia(session, licenciado_id, data)]


@router.get(
    "/rotas/{rota_id}/trajeto", response_model=list[Ponto], dependencies=[Depends(_do_painel)]
)
def trajeto(rota_id: uuid.UUID, session: SessionDep, licenciado_id: LicenciadoAtual) -> list[Ponto]:
    """Posicoes gravadas, na ordem em que foram capturadas."""
    rota = _rota_do_licenciado(session, rota_id, licenciado_id)
    return [
        Ponto(latitude=lat, longitude=lng, capturado_em=quando)
        for lat, lng, quando in repo_motorista.trajeto(session, rota.id)
    ]


@router.get(
    "/entregas/{entrega_id}/comprovantes",
    response_model=list[ComprovanteParaLeitura],
    dependencies=[Depends(_do_painel)],
)
def comprovantes(
    entrega_id: uuid.UUID, session: SessionDep, licenciado_id: LicenciadoAtual
) -> list[ComprovanteParaLeitura]:
    """Foto e assinatura da parada da nota, com URL de leitura de 5 minutos."""
    entrega = session.get(Entrega, entrega_id)
    if entrega is None or entrega.rota.tenant.licenciado_id != licenciado_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entrega nao encontrada")
    settings = get_settings()
    bucket = (
        Bucket(
            endpoint=settings.armazenamento_endpoint,
            regiao=settings.armazenamento_regiao,
            nome=settings.armazenamento_bucket,
            chave_id=settings.armazenamento_chave_id,
            chave_secreta=settings.armazenamento_chave_secreta,
        )
        if settings.armazenamento_configurado
        else None
    )
    itens = repo_motorista.comprovantes_da_parada(session, entrega.rota_id, entrega.sequencia)
    return [
        ComprovanteParaLeitura(
            id=c.id,
            tipo=c.tipo,
            recebido=c.recebido_em is not None,
            url=(
                bucket.url_leitura(c.objeto)
                if bucket and c.recebido_em is not None and c.objeto
                else None
            ),
        )
        for c in itens
    ]


def _licenciado_do_token_ws(token: Any) -> uuid.UUID | None:
    """Mesmas regras do REST: access token de perfil do painel, com licenciado."""
    if not isinstance(token, str):
        return None
    try:
        payload = decodificar_token(token)
    except jwt.PyJWTError:
        return None
    if payload.get("type") != TOKEN_TYPE_ACCESS or payload.get("perfil") not in _PERFIS_PAINEL:
        return None
    try:
        return uuid.UUID(str(payload.get("licenciado_id")))
    except ValueError:
        return None


@router.websocket("/ws/painel")
async def painel_ao_vivo(ws: WebSocket) -> None:
    """Eventos ao vivo do licenciado: posicao, entrega_status, ocorrencia,
    rota_status, comprovante_recebido, aparelho_conectado.

    O token vem na primeira mensagem (``{"token": "..."}``), nao na URL, para nao
    aparecer em log de proxy. Sem token valido em 10 s, fecha com 4401.
    """
    await ws.accept()
    try:
        primeira = await asyncio.wait_for(ws.receive_json(), timeout=_PRAZO_AUTENTICACAO_S)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        with contextlib.suppress(RuntimeError):
            await ws.close(code=4401)
        return
    licenciado_id = _licenciado_do_token_ws(
        primeira.get("token") if isinstance(primeira, dict) else None
    )
    if licenciado_id is None:
        await ws.close(code=4401)
        return

    conexao = hub.conectar(licenciado_id)
    log.info("painel.conectado", licenciado_id=str(licenciado_id))
    # Escuta o desktop em paralelo com a fila: sem isso a queda so seria
    # percebida na proxima tentativa de envio, ate 25 s depois.
    escuta = asyncio.create_task(_ate_desconectar(ws))
    proximo = asyncio.create_task(conexao.fila.get())
    try:
        await ws.send_json({"tipo": "conectado"})
        while True:
            feitos, _ = await asyncio.wait(
                {escuta, proximo}, timeout=_INTERVALO_PING_S, return_when=asyncio.FIRST_COMPLETED
            )
            if escuta in feitos:
                break
            if proximo in feitos:
                await ws.send_json(proximo.result())
                proximo = asyncio.create_task(conexao.fila.get())
            else:
                await ws.send_json({"tipo": "ping"})
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        escuta.cancel()
        proximo.cancel()
        hub.desconectar(conexao)
        log.info("painel.desconectado", licenciado_id=str(licenciado_id))


async def _ate_desconectar(ws: WebSocket) -> None:
    """Termina quando o desktop fecha a conexao (o que ele mandar e ignorado)."""
    while True:
        mensagem = await ws.receive()
        if mensagem["type"] == "websocket.disconnect":
            return
