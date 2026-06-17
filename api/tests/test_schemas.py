"""Testes de validacao dos schemas Pydantic (sem banco)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.domain.enums import OrigemEvento, StatusEntrega
from app.presentation.schemas import EntregaCreate, EntregaStatusUpdate, RotaCreate


def test_rota_create_valida_com_entregas() -> None:
    rota = RotaCreate(
        tenant_id=uuid.uuid4(),
        placa_veiculo="ABC1D23",
        data_abertura="2026-06-15",
        entregas=[{"sequencia": 1, "numero_nota": "123"}],
    )
    assert rota.placa_veiculo == "ABC1D23"
    assert len(rota.entregas) == 1
    assert isinstance(rota.entregas[0], EntregaCreate)
    assert rota.entregas[0].sequencia == 1


def test_rota_create_sem_entregas_usa_lista_vazia() -> None:
    rota = RotaCreate(tenant_id=uuid.uuid4(), placa_veiculo="ABC1D23", data_abertura="2026-06-15")
    assert rota.entregas == []


def test_rota_create_exige_campos_obrigatorios() -> None:
    with pytest.raises(ValidationError):
        RotaCreate(placa_veiculo="ABC1D23")  # type: ignore[call-arg]


def test_entrega_create_exige_sequencia() -> None:
    with pytest.raises(ValidationError):
        EntregaCreate()  # type: ignore[call-arg]


def test_entrega_status_update_defaults() -> None:
    upd = EntregaStatusUpdate(status="CONCLUIDA")
    assert upd.status is StatusEntrega.CONCLUIDA
    assert upd.origem is OrigemEvento.MOBILE
    assert upd.latitude is None


def test_entrega_status_update_status_invalido() -> None:
    with pytest.raises(ValidationError):
        EntregaStatusUpdate(status="XPTO")
