"""Regra de excesso de peso.

Os numeros vem de veiculos e cargas reais do PEDREIRA, coletados ao desenhar a
regra.
"""

from __future__ import annotations

import pytest

from app.application.capacidade import avaliar_capacidade
from app.application.models import TransportadorRef


def _veiculo(capacidade: float, tara: float = 0.0) -> TransportadorRef:
    return TransportadorRef(placa="ABC1D23", nome="Teste", capacidade_kg=capacidade, tara=tara)


# ------------------------------------------------------------------ excesso


def test_carreta_real_excede():
    """KZQ0237: tara 14.500, capacidade 32.000, carga de 39.780."""
    a = avaliar_capacidade(_veiculo(32_000, tara=14_500), 39_780)

    assert a.avaliavel
    assert a.excedeu
    assert a.excesso_kg == pytest.approx(7_780)
    assert a.folga_kg == 0
    assert a.resumo() == "excede 7.780 kg"


def test_truck_real_excede():
    """KTC0180: tara 7.500, capacidade 14.000, carga de 48.261."""
    a = avaliar_capacidade(_veiculo(14_000, tara=7_500), 48_261)

    assert a.excedeu
    assert a.excesso_kg == pytest.approx(34_261)


def test_tara_nao_entra_no_calculo():
    """O ponto central da regra: capacidade e carga util, nao PBT.

    30 t numa carreta de 32 t de capacidade CABE, mesmo com tara de 14,5 t —
    somar a tara daria um alarme falso.
    """
    a = avaliar_capacidade(_veiculo(32_000, tara=14_500), 30_000)

    assert not a.excedeu
    assert a.folga_kg == pytest.approx(2_000)
    assert a.pbt_kg == pytest.approx(44_500)  # exibido, mas nao usado na regra


# --------------------------------------------------------------------- folga


def test_folga():
    a = avaliar_capacidade(_veiculo(32_000), 19_780)

    assert a.avaliavel and not a.excedeu
    assert a.folga_kg == pytest.approx(12_220)
    assert a.resumo() == "folga 12.220 kg"


def test_limite_exato_nao_alerta():
    """Peso igual a capacidade cabe: a comparacao e estritamente maior."""
    a = avaliar_capacidade(_veiculo(32_000), 32_000)

    assert not a.excedeu
    assert a.folga_kg == 0


def test_um_quilo_acima_alerta():
    assert avaliar_capacidade(_veiculo(32_000), 32_001).excedeu


# ------------------------------------------------------- sem como avaliar


@pytest.mark.parametrize("capacidade", [0, 0.0, -1])
def test_capacidade_ausente_nao_e_avaliavel(capacidade: float):
    """Caso de 95% dos transportadores: LUX7043 tem CapacidadeKG = 0."""
    a = avaliar_capacidade(_veiculo(capacidade), 40_000)

    assert not a.avaliavel
    assert not a.excedeu  # nunca alerta sem base para alertar
    assert a.resumo() == "não cadastrada"


def test_sem_transportador_nao_e_avaliavel():
    a = avaliar_capacidade(None, 40_000)

    assert not a.avaliavel
    assert not a.excedeu


def test_peso_zero_nao_alerta():
    """Carga sem notas: peso 0 cabe em qualquer veiculo."""
    assert not avaliar_capacidade(_veiculo(32_000), 0).excedeu


# ------------------------------------------------------- cadastro absurdo


def test_cadastro_implausivel_alerta_em_vez_de_ser_filtrado():
    """KPH5010 tem CapacidadeKG = 100. Nao ha piso de sanidade de proposito:
    o alerta expoe o cadastro errado em vez de escondê-lo."""
    a = avaliar_capacidade(_veiculo(100, tara=100), 212_950)

    assert a.avaliavel
    assert a.excedeu


def test_capacidade_absurdamente_alta_nao_alerta():
    """QQN7D86 tem CapacidadeKG = 420.000 — nenhuma carga real a excede."""
    a = avaliar_capacidade(_veiculo(420_000, tara=23_000), 56_560)

    assert not a.excedeu


# ------------------------------------------------------------------ textos


def test_detalhe_menciona_tara_e_pbt_quando_ha_tara():
    d = avaliar_capacidade(_veiculo(32_000, tara=14_500), 39_780).detalhe()

    assert "39.780 kg" in d and "32.000 kg" in d
    assert "tara 14.500 kg" in d and "PBT 54.280 kg" in d
    assert "Excede em 7.780 kg" in d


def test_detalhe_sem_cadastro_explica_o_motivo():
    d = avaliar_capacidade(_veiculo(0), 1_000).detalhe()

    assert "não cadastrada" in d
