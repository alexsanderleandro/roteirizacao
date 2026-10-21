"""Router de tenants: identifica banco ERP + empresa (ADR-08)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.domain.enums import PerfilUsuario
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.presentation.deps import LicenciadoAtual, exigir_perfil
from app.presentation.schemas import TenantRead, TenantResolveRequest

router = APIRouter(prefix="/tenants", tags=["tenants"])

SessionDep = Annotated[Session, Depends(get_session)]

_operador_ou_gerente = exigir_perfil(
    PerfilUsuario.OPERADOR.value, PerfilUsuario.GERENTE.value, PerfilUsuario.ADMIN.value
)


@router.post(
    "/resolver",
    response_model=TenantRead,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(_operador_ou_gerente)],
)
def resolver_tenant(
    dados: TenantResolveRequest, session: SessionDep, licenciado_id: LicenciadoAtual
) -> TenantRead:
    """Busca o tenant por (banco_ref, cod_empresa); cria na primeira vez.

    O desktop so conhece servidor/banco (do cslogin.xml) e o codigo da empresa
    escolhida — nunca um tenant_id. Este endpoint faz a ponte de forma
    transparente, sem exigir cadastro manual previo.
    """
    tenant = repo.resolver_tenant(session, dados, licenciado_id)
    return TenantRead.model_validate(tenant)
