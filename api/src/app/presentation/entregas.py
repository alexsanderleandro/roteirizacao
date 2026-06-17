"""Router de entregas: transicao de status (com gravacao de historico)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.presentation.deps import get_current_subject
from app.presentation.schemas import EntregaRead, EntregaStatusUpdate

router = APIRouter(prefix="/entregas", tags=["entregas"])

SessionDep = Annotated[Session, Depends(get_session)]


@router.patch(
    "/{entrega_id}/status",
    response_model=EntregaRead,
    dependencies=[Depends(get_current_subject)],
)
def atualizar_status(
    entrega_id: uuid.UUID, dados: EntregaStatusUpdate, session: SessionDep
) -> EntregaRead:
    """Aplica transicao de status na entrega e grava o historico."""
    entrega = repo.obter_entrega(session, entrega_id)
    if entrega is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entrega nao encontrada")
    entrega = repo.atualizar_status_entrega(
        session,
        entrega,
        status=dados.status,
        latitude=dados.latitude,
        longitude=dados.longitude,
        observacao=dados.observacao,
        origem=dados.origem,
    )
    return EntregaRead.model_validate(entrega)
