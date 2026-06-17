"""Repositorios: funcoes finas de query/persistencia. Routers chamam aqui."""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.domain.enums import OrigemEvento, StatusEntrega, StatusRota
from app.infrastructure.db.models import Entrega, EntregaStatusHist, Rota
from app.presentation.schemas import RotaCreate

# --------------------------------------------------------------------------- #
# Rota
# --------------------------------------------------------------------------- #


def criar_rota(session: Session, dados: RotaCreate, criado_por: uuid.UUID | None = None) -> Rota:
    """Cria a rota com suas entregas (snapshot) em uma unica transacao."""
    rota = Rota(
        tenant_id=dados.tenant_id,
        placa_veiculo=dados.placa_veiculo,
        transportador_nome=dados.transportador_nome,
        motorista_id=dados.motorista_id,
        data_abertura=dados.data_abertura,
        distancia_total_m=dados.distancia_total_m,
        tempo_estimado_s=dados.tempo_estimado_s,
        criado_por=criado_por,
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
            )
        )
    session.add(rota)
    session.commit()
    session.refresh(rota)
    return rota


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
