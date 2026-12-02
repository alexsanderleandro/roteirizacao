"""Router de rotas: criacao (com entregas snapshot), listagem e detalhe."""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.domain.enums import PerfilUsuario, StatusRota
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.presentation.deps import exigir_perfil
from app.presentation.schemas import RotaCreate, RotaRead

router = APIRouter(prefix="/rotas", tags=["rotas"])

SessionDep = Annotated[Session, Depends(get_session)]

# Operacoes de rota exigem operador ou gerente (admin tambem).
_operador_ou_gerente = exigir_perfil(
    PerfilUsuario.OPERADOR.value, PerfilUsuario.GERENTE.value, PerfilUsuario.ADMIN.value
)


@router.post(
    "",
    response_model=RotaRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_operador_ou_gerente)],
)
def criar_rota(dados: RotaCreate, session: SessionDep, response: Response) -> RotaRead:
    """Cria a rota e suas entregas (snapshot do ERP).

    Reenviar o mesmo ``idempotency_key`` (retry apos timeout) devolve a rota ja
    gravada com 200 em vez de duplicar com um novo 201.
    """
    rota, criada = repo.criar_rota(session, dados)
    response.status_code = status.HTTP_201_CREATED if criada else status.HTTP_200_OK
    return RotaRead.model_validate(rota)


@router.get("", response_model=list[RotaRead], dependencies=[Depends(_operador_ou_gerente)])
def listar_rotas(
    session: SessionDep,
    tenant_id: Annotated[uuid.UUID | None, Query()] = None,
    data_abertura: Annotated[datetime.date | None, Query()] = None,
    status: Annotated[StatusRota | None, Query()] = None,
) -> list[RotaRead]:
    """Lista rotas com filtros opcionais por tenant/data/status."""
    rotas = repo.listar_rotas(
        session, tenant_id=tenant_id, data_abertura=data_abertura, status=status
    )
    return [RotaRead.model_validate(r) for r in rotas]


@router.get("/{rota_id}", response_model=RotaRead, dependencies=[Depends(_operador_ou_gerente)])
def obter_rota(rota_id: uuid.UUID, session: SessionDep) -> RotaRead:
    """Detalhe de uma rota por id."""
    rota = repo.obter_rota(session, rota_id)
    if rota is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rota nao encontrada")
    return RotaRead.model_validate(rota)
