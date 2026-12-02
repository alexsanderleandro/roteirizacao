"""Router de entregas: transicao de status (com gravacao de historico)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.domain.entregas import transicao_permitida
from app.domain.enums import PERFIL_MOTORISTA, OrigemEvento, PerfilUsuario, StatusEntrega
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.presentation.deps import CurrentSubject
from app.presentation.schemas import EntregaRead, EntregaStatusUpdate

router = APIRouter(prefix="/entregas", tags=["entregas"])

SessionDep = Annotated[Session, Depends(get_session)]

_PERFIS_PAINEL = frozenset(p.value for p in PerfilUsuario)


@router.patch("/{entrega_id}/status", response_model=EntregaRead)
def atualizar_status(
    entrega_id: uuid.UUID,
    dados: EntregaStatusUpdate,
    session: SessionDep,
    subject: CurrentSubject,
) -> EntregaRead:
    """Aplica transicao de status na entrega e grava o historico.

    O motorista so mexe nas entregas da rota atribuida a ele; o painel, nas
    entregas dos tenants do seu licenciado. A ``origem`` do historico vem do
    token, nao do corpo — senao o app poderia registrar um evento como se fosse
    do painel.
    """
    perfil = subject.get("perfil")
    if perfil not in _PERFIS_PAINEL and perfil != PERFIL_MOTORISTA:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perfil sem permissao para esta operacao",
        )
    if "sessao_id" in subject:
        # O app pelo QR conclui por /motorista/paradas/{n}/concluir, que exige
        # foto e assinatura. Por aqui ele concluiria sem comprovante nenhum.
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Use os endpoints /motorista para registrar entregas",
        )

    entrega = repo.obter_entrega(session, entrega_id)
    # Entrega fora do alcance responde 404, igual a inexistente: 403 confirmaria
    # que o id existe, e ids validos sao o que alguem testando o app procuraria.
    if entrega is None or not _alcanca(subject, perfil, entrega):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entrega nao encontrada")

    atual = StatusEntrega(entrega.status)
    if dados.status == atual:
        # Reenvio (fila offline, retry apos timeout): nao e erro e nao duplica historico.
        return EntregaRead.model_validate(entrega)
    if not transicao_permitida(atual, dados.status):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Entrega {atual.value} nao pode passar para {dados.status.value}",
        )

    entrega = repo.atualizar_status_entrega(
        session,
        entrega,
        status=dados.status,
        latitude=dados.latitude,
        longitude=dados.longitude,
        observacao=dados.observacao,
        origem=OrigemEvento.MOBILE if perfil == PERFIL_MOTORISTA else OrigemEvento.PAINEL,
    )
    return EntregaRead.model_validate(entrega)


def _alcanca(subject: dict[str, Any], perfil: str | None, entrega: Any) -> bool:
    """Motorista: entrega da rota dele. Painel: entrega de tenant do seu licenciado."""
    if perfil == PERFIL_MOTORISTA:
        return str(entrega.rota.motorista_id) == subject.get("sub")
    return str(entrega.rota.tenant.licenciado_id) == subject.get("licenciado_id")
