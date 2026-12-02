"""Repositorios: funcoes finas de query/persistencia. Routers chamam aqui."""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.domain.enums import OrigemEvento, StatusEntrega, StatusRota
from app.infrastructure.db.models import Entrega, EntregaStatusHist, Rota, TenantOrigem
from app.presentation.schemas import RotaCreate, TenantResolveRequest

# --------------------------------------------------------------------------- #
# Rota
# --------------------------------------------------------------------------- #


def criar_rota(
    session: Session, dados: RotaCreate, criado_por: uuid.UUID | None = None
) -> tuple[Rota, bool]:
    """Cria a rota com suas entregas (snapshot) em uma unica transacao.

    Nasce com status ROTA_GERADA: e o desktop quem decide quando a rota esta
    pronta para o motorista, entao nao ha rascunho intermediario no banco central.

    Devolve ``(rota, criada)``. Quando ``dados.idempotency_key`` repete uma chave
    ja gravada — reenvio apos timeout, por exemplo — a rota existente e
    devolvida com ``criada=False`` em vez de duplicar (mesmo padrao de
    ``resolver_tenant``: idempotente, tolerante a corrida entre duas estacoes).
    """
    if dados.idempotency_key is not None:
        existente = session.scalars(
            select(Rota)
            .options(selectinload(Rota.entregas))
            .where(Rota.idempotency_key == dados.idempotency_key)
        ).first()
        if existente is not None:
            return existente, False

    rota = Rota(
        tenant_id=dados.tenant_id,
        placa_veiculo=dados.placa_veiculo,
        transportador_nome=dados.transportador_nome,
        motorista_id=dados.motorista_id,
        data_abertura=dados.data_abertura,
        distancia_total_m=dados.distancia_total_m,
        tempo_estimado_s=dados.tempo_estimado_s,
        criado_por=criado_por,
        criado_por_nome=dados.criado_por_nome,
        estacao=dados.estacao,
        idempotency_key=dados.idempotency_key,
        status=StatusRota.ROTA_GERADA,
    )
    for item in dados.entregas:
        rota.entregas.append(
            Entrega(
                sequencia=item.sequencia,
                sequencia_original=item.sequencia_original,
                cod_carga=item.cod_carga,
                cod_empresa=item.cod_empresa,
                numero_nota=item.numero_nota,
                num_pedido=item.num_pedido,
                nfe_tipo_serie=item.nfe_tipo_serie,
                nfe_chave_acesso=item.nfe_chave_acesso,
                cep=item.cep,
                endereco=item.endereco,
                numero_end=item.numero_end,
                latitude=item.latitude,
                longitude=item.longitude,
                geo_accuracy=item.geo_accuracy,
                geo_provider=item.geo_provider,
            )
        )
    session.add(rota)
    try:
        session.commit()
    except IntegrityError:
        # Duas tentativas com a mesma chave colidiram (retry duplo em paralelo,
        # ou corrida real): a que perdeu so precisa reler o que a outra gravou.
        session.rollback()
        if dados.idempotency_key is not None:
            existente = session.scalars(
                select(Rota)
                .options(selectinload(Rota.entregas))
                .where(Rota.idempotency_key == dados.idempotency_key)
            ).first()
            if existente is not None:
                return existente, False
        raise
    session.refresh(rota)
    return rota, True


def listar_rotas(
    session: Session,
    *,
    tenant_id: uuid.UUID | None = None,
    data_abertura: datetime.date | None = None,
    status: StatusRota | None = None,
) -> list[Rota]:
    """Lista rotas com filtros opcionais por tenant/data/status."""
    stmt = select(Rota).options(selectinload(Rota.entregas)).order_by(Rota.criado_em.desc())
    if tenant_id is not None:
        stmt = stmt.where(Rota.tenant_id == tenant_id)
    if data_abertura is not None:
        stmt = stmt.where(Rota.data_abertura == data_abertura)
    if status is not None:
        stmt = stmt.where(Rota.status == status)
    return list(session.scalars(stmt).all())


def obter_rota(session: Session, rota_id: uuid.UUID) -> Rota | None:
    """Recupera uma rota por id com suas entregas."""
    stmt = select(Rota).options(selectinload(Rota.entregas)).where(Rota.id == rota_id)
    return session.scalars(stmt).first()


# --------------------------------------------------------------------------- #
# Tenant
# --------------------------------------------------------------------------- #


def resolver_tenant(session: Session, dados: TenantResolveRequest) -> TenantOrigem:
    """Busca o tenant por (banco_ref, cod_empresa); cria se for a primeira vez.

    Idempotente: chamar de novo com o mesmo par devolve a mesma linha. E o que
    permite o desktop resolver o tenant a cada rota sem se preocupar com
    duplicar cadastro.
    """
    stmt = select(TenantOrigem).where(
        TenantOrigem.banco_ref == dados.banco_ref,
        TenantOrigem.cod_empresa == dados.cod_empresa,
    )
    tenant = session.scalars(stmt).first()
    if tenant is not None:
        return tenant

    tenant = TenantOrigem(
        banco_ref=dados.banco_ref,
        cod_empresa=dados.cod_empresa,
        nome_empresa=dados.nome_empresa,
    )
    session.add(tenant)
    try:
        session.commit()
    except IntegrityError:
        # Duas estacoes resolvendo o mesmo tenant pela primeira vez ao mesmo
        # tempo: a UniqueConstraint pega a segunda, que so precisa reler a
        # linha que a primeira acabou de criar.
        session.rollback()
        tenant = session.scalars(stmt).first()
        if tenant is None:
            raise
        return tenant
    session.refresh(tenant)
    return tenant


# --------------------------------------------------------------------------- #
# Entrega
# --------------------------------------------------------------------------- #


def obter_entrega(session: Session, entrega_id: uuid.UUID) -> Entrega | None:
    """Recupera uma entrega por id."""
    return session.get(Entrega, entrega_id)


def atualizar_status_entrega(
    session: Session,
    entrega: Entrega,
    *,
    status: StatusEntrega,
    latitude: float | None = None,
    longitude: float | None = None,
    observacao: str | None = None,
    origem: OrigemEvento = OrigemEvento.MOBILE,
) -> Entrega:
    """Atualiza o status da entrega e grava o registro de historico."""
    entrega.status = status
    session.add(
        EntregaStatusHist(
            entrega_id=entrega.id,
            status=status,
            latitude=latitude,
            longitude=longitude,
            observacao=observacao,
            origem=origem,
        )
    )
    session.commit()
    session.refresh(entrega)
    return entrega
