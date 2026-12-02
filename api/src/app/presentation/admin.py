"""Rotina diaria de limpeza, chamada pelo agendamento do GitHub Actions."""

from __future__ import annotations

import datetime
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.infrastructure.db import repo_motorista
from app.infrastructure.db.base import get_session
from app.presentation.schemas_motorista import ManutencaoFeita

log = get_logger(__name__)

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/manutencao", response_model=ManutencaoFeita)
def manutencao(
    session: Annotated[Session, Depends(get_session)],
    chave: Annotated[str, Header(alias="X-Admin-Chave")] = "",
) -> ManutencaoFeita:
    """Apaga posicoes GPS alem do prazo (decisao D6) e respostas idempotentes velhas.

    Fotos e assinaturas nao passam por aqui: quem as apaga e a regra de ciclo de
    vida do proprio bucket.
    """
    settings = get_settings()
    if not settings.admin_chave:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Manutencao desligada"
        )
    if not secrets.compare_digest(chave, settings.admin_chave):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Chave invalida")

    agora = repo_motorista.agora()
    posicoes = repo_motorista.apagar_posicoes_antigas(
        session, agora - datetime.timedelta(days=settings.retencao_gps_dias)
    )
    respostas = repo_motorista.apagar_respostas_antigas(
        session, agora - datetime.timedelta(days=settings.retencao_idempotencia_dias)
    )
    session.commit()
    log.info("admin.manutencao", posicoes_apagadas=posicoes, respostas_apagadas=respostas)
    return ManutencaoFeita(posicoes_apagadas=posicoes, respostas_apagadas=respostas)
