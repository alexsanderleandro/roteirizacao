"""Router de rotas: criacao (com entregas snapshot), listagem e detalhe."""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enums import PerfilUsuario, StatusRota
from app.domain.motorista import codigo_do_acesso, formatar_codigo
from app.infrastructure.db import repo_motorista
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import Rota
from app.presentation.deps import LicenciadoAtual, exigir_perfil
from app.presentation.schemas import (
    AcessoRead,
    RotaCreate,
    RotaExistente,
    RotaRead,
    RotasDaOrigem,
    RotasPorOrigemRequest,
)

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
def criar_rota(
    dados: RotaCreate, session: SessionDep, response: Response, licenciado_id: LicenciadoAtual
) -> RotaRead:
    """Cria a rota e suas entregas (snapshot do ERP).

    Reenviar o mesmo ``idempotency_key`` (retry apos timeout) devolve a rota ja
    gravada com 200 em vez de duplicar com um novo 201. O tenant tem que ser do
    licenciado da estacao.
    """
    if not repo.tenant_do_licenciado(session, dados.tenant_id, licenciado_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant nao encontrado")
    substituidas = _rotas_a_substituir(session, dados, licenciado_id)
    rota, criada = repo.criar_rota(session, dados, substituir=substituidas)
    response.status_code = status.HTTP_201_CREATED if criada else status.HTTP_200_OK
    resposta = RotaRead.model_validate(rota)
    resposta.acesso = _acesso_atual(session, rota)
    return resposta


def _rotas_a_substituir(
    session: Session, dados: RotaCreate, licenciado_id: uuid.UUID
) -> list[Rota]:
    """Valida ``substitui``: rotas do licenciado, ainda nao iniciadas.

    Ja canceladas sao ignoradas — e o caso do reenvio apos timeout, em que a
    primeira tentativa ja cancelou e gravou.
    """
    rotas: list[Rota] = []
    for rota_id in dict.fromkeys(dados.substitui):
        antiga = repo.obter_rota(session, rota_id)
        if antiga is None or antiga.tenant.licenciado_id != licenciado_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Rota a substituir nao encontrada"
            )
        if antiga.status == StatusRota.CANCELADA:
            continue
        if repo.rota_iniciada(antiga):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"A rota {antiga.codigo} ja comecou (ha entrega em andamento ou "
                    "concluida) e nao pode ser substituida."
                ),
            )
        rotas.append(antiga)
    return rotas


@router.post(
    "/por-origem",
    response_model=list[RotasDaOrigem],
    dependencies=[Depends(_operador_ou_gerente)],
)
def rotas_por_origem(
    dados: RotasPorOrigemRequest, session: SessionDep, licenciado_id: LicenciadoAtual
) -> list[RotasDaOrigem]:
    """Quais destas cargas/pedidos ja estao em rota (nao cancelada).

    POST porque a lista pode ter centenas de itens. Itens sem rota nao voltam.
    """
    achados = repo.rotas_por_origem(
        session, licenciado_id=licenciado_id, banco_ref=dados.banco_ref, itens=dados.itens
    )
    return [
        RotasDaOrigem(
            cod_empresa=item.cod_empresa,
            cod_carga=item.cod_carga,
            num_pedido=item.num_pedido,
            rotas=[
                RotaExistente.model_validate(r).model_copy(
                    update={"iniciada": repo.rota_iniciada(r)}
                )
                for r in rotas
            ],
        )
        for item, rotas in achados
    ]


def _acesso_atual(session: Session, rota: Rota) -> AcessoRead:
    """Codigo do QR da rota: o vigente (reenvio idempotente) ou um novo.

    O codigo e derivado do id do acesso, entao o reenvio apos timeout recebe o
    mesmo codigo que a primeira resposta perdida carregaria.
    """
    segredo = get_settings().jwt_secret
    acesso = repo_motorista.acesso_vigente(session, rota.id)
    if acesso is None:
        acesso, codigo = repo_motorista.criar_acesso(session, rota, segredo)
        session.commit()
    else:
        codigo = codigo_do_acesso(segredo, acesso.id)
    return AcessoRead(codigo=formatar_codigo(codigo), expira_em=acesso.expira_em)


@router.post(
    "/{rota_id}/acesso", response_model=AcessoRead, dependencies=[Depends(_operador_ou_gerente)]
)
def gerar_novo_acesso(
    rota_id: uuid.UUID, session: SessionDep, licenciado_id: LicenciadoAtual
) -> AcessoRead:
    """Codigo novo para o QR (manifesto perdido, motorista trocado).

    Desliga o codigo anterior e os aparelhos que entraram com ele.
    """
    rota = repo.obter_rota(session, rota_id)
    if rota is None or rota.tenant.licenciado_id != licenciado_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rota nao encontrada")
    if rota.status in (StatusRota.CONCLUIDA, StatusRota.CANCELADA):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Rota ja encerrada")
    repo_motorista.revogar_acessos(session, rota.id)
    acesso, codigo = repo_motorista.criar_acesso(session, rota, get_settings().jwt_secret)
    session.commit()
    return AcessoRead(codigo=formatar_codigo(codigo), expira_em=acesso.expira_em)


@router.get("", response_model=list[RotaRead], dependencies=[Depends(_operador_ou_gerente)])
def listar_rotas(
    session: SessionDep,
    licenciado_id: LicenciadoAtual,
    tenant_id: Annotated[uuid.UUID | None, Query()] = None,
    data_abertura: Annotated[datetime.date | None, Query()] = None,
    status: Annotated[StatusRota | None, Query()] = None,
) -> list[RotaRead]:
    """Lista as rotas do licenciado, com filtros opcionais por tenant/data/status."""
    rotas = repo.listar_rotas(
        session,
        licenciado_id=licenciado_id,
        tenant_id=tenant_id,
        data_abertura=data_abertura,
        status=status,
    )
    return [RotaRead.model_validate(r) for r in rotas]


@router.get("/{rota_id}", response_model=RotaRead, dependencies=[Depends(_operador_ou_gerente)])
def obter_rota(rota_id: uuid.UUID, session: SessionDep, licenciado_id: LicenciadoAtual) -> RotaRead:
    """Detalhe de uma rota por id. Rota de outro licenciado responde 404, como inexistente."""
    rota = repo.obter_rota(session, rota_id)
    if rota is None or rota.tenant.licenciado_id != licenciado_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rota nao encontrada")
    return RotaRead.model_validate(rota)
