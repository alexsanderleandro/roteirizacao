"""Testes de validacao dos schemas Pydantic (sem banco)."""

from __future__ import annotations

import uuid

import pytest
from pydantic import ValidationError

from app.domain.enums import GeoAccuracy, StatusEntrega
from app.presentation.schemas import (
    EntregaCreate,
    EntregaStatusUpdate,
    RotaCreate,
    TenantResolveRequest,
)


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
    assert upd.latitude is None


def test_entrega_status_update_ignora_origem_do_cliente() -> None:
    """A origem do historico vem do token; o corpo nao pode se declarar PAINEL."""
    upd = EntregaStatusUpdate(status="CONCLUIDA", origem="PAINEL")
    assert not hasattr(upd, "origem")


def test_entrega_status_update_status_invalido() -> None:
    with pytest.raises(ValidationError):
        EntregaStatusUpdate(status="XPTO")


# --------------------------------------------------------- geo_accuracy


def test_geo_accuracy_tem_rua():
    """Migracao 0002: nivel de rua e o caso dominante no Brasil, nao excecao."""
    assert GeoAccuracy.RUA == "RUA"
    assert set(GeoAccuracy) == {
        GeoAccuracy.EXATO,
        GeoAccuracy.RUA,
        GeoAccuracy.CEP,
        GeoAccuracy.MUNICIPIO,
        GeoAccuracy.MANUAL,
        GeoAccuracy.FALHOU,
    }


def test_entrega_create_aceita_geo_accuracy():
    entrega = EntregaCreate(
        sequencia=1, numero_nota="123", geo_accuracy="RUA", geo_provider="nominatim"
    )

    assert entrega.geo_accuracy == "RUA"
    assert entrega.geo_provider == "nominatim"


def test_entrega_create_geo_accuracy_e_opcional():
    entrega = EntregaCreate(sequencia=1, numero_nota="123")

    assert entrega.geo_accuracy is None


# --------------------------------------------------- rastreabilidade da rota


def test_rota_create_aceita_criado_por_nome_e_estacao():
    rota = RotaCreate(
        tenant_id=uuid.uuid4(),
        placa_veiculo="ABC1D23",
        data_abertura="2026-06-15",
        criado_por_nome="Alex Leandro",
        estacao="CEOSOFT-SERV1/PEDREIRA",
    )

    assert rota.criado_por_nome == "Alex Leandro"
    assert rota.estacao == "CEOSOFT-SERV1/PEDREIRA"


def test_rota_create_sem_rastreabilidade_fica_none():
    rota = RotaCreate(tenant_id=uuid.uuid4(), placa_veiculo="ABC1D23", data_abertura="2026-06-15")

    assert rota.criado_por_nome is None
    assert rota.estacao is None


# ------------------------------------------------------------------ tenant


def test_tenant_resolve_request_exige_banco_ref_e_empresa():
    with pytest.raises(ValidationError):
        TenantResolveRequest()  # type: ignore[call-arg]


def test_tenant_resolve_request_valido():
    dados = TenantResolveRequest(banco_ref="CEOSOFT-SERV1/PEDREIRA", cod_empresa=3)

    assert dados.cod_empresa == 3
    assert dados.nome_empresa is None
