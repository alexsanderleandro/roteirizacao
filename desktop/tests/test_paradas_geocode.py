"""Coordenadas nas paradas e a regra de bloqueio por precisao.

A regra foi calibrada com a medicao do Nominatim contra a base real: ele acha
~58% dos enderecos e praticamente nenhum no numero da casa. Exigir precisao
exata travaria tudo, entao so MUNICIPIO, FALHOU e a ausencia de coordenada
impedem gerar a rota.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import pytest

from app.application.models import TransportadorRef
from app.application.paradas import agrupar_por_endereco, aplicar_coordenadas, resumir_rota
from app.domain.entities import EntregaERP


@dataclass(frozen=True)
class CoordFake:
    """Mesma forma de ``domain.client.Coordenada``, sem depender de httpx."""

    hash_endereco: str
    latitude: float | None
    longitude: float | None
    accuracy: str
    do_cache: bool = False


def _nota(numero: str, **campos) -> EntregaERP:
    base = {
        "cod_empresa": 3,
        "cod_carga": 1,
        "cod_cliente": "C1",
        "numero_nota": numero,
        "num_pedido": "",
        "data_emissao": date(2026, 7, 16),
        "cliente_nome": "CLIENTE",
        "cep": "21042000",
        "endereco": "AVENIDA BENTO RIBEIRO DANTAS",
        "numero_end": "555",
        "bairro": "MARE",
        "cidade": "RIO DE JANEIRO",
        "uf": "RJ",
        "peso_bruto": 1000.0,
        "status_nfe": "Autorizada",
    }
    return EntregaERP(**{**base, **campos})


def _paradas(*notas: EntregaERP):
    return agrupar_por_endereco(list(notas))


# ---------------------------------------------------- aplicar_coordenadas


def test_aplica_coordenadas_na_ordem():
    paradas = _paradas(_nota("1", cod_cliente="C1"), _nota("2", cod_cliente="C2"))
    coords = [
        CoordFake("h1", -22.85, -43.24, "RUA"),
        CoordFake("h2", -22.90, -43.17, "MANUAL"),
    ]

    resultado = aplicar_coordenadas(paradas, coords)

    assert [p.hash_endereco for p in resultado] == ["h1", "h2"]
    assert [p.accuracy for p in resultado] == ["RUA", "MANUAL"]
    assert resultado[0].latitude == pytest.approx(-22.85)


def test_paradas_originais_nao_sao_mutadas():
    """``Parada`` e imutavel; aplicar coordenadas devolve novas instancias."""
    paradas = _paradas(_nota("1"))

    aplicar_coordenadas(paradas, [CoordFake("h1", -22.85, -43.24, "RUA")])

    assert paradas[0].accuracy == ""
    assert paradas[0].latitude is None


def test_quantidade_diferente_e_erro():
    """Descasar coordenada com parada poria o pino no cliente errado."""
    paradas = _paradas(_nota("1", cod_cliente="C1"), _nota("2", cod_cliente="C2"))

    with pytest.raises(ValueError, match="2 paradas"):
        aplicar_coordenadas(paradas, [CoordFake("h1", -22.85, -43.24, "RUA")])


# --------------------------------------------------------- precisao


@pytest.mark.parametrize("accuracy", ["EXATO", "RUA", "CEP", "MANUAL"])
def test_precisoes_utilizaveis_nao_travam(accuracy: str):
    paradas = aplicar_coordenadas(_paradas(_nota("1")), [CoordFake("h1", -22.85, -43.24, accuracy)])

    assert not paradas[0].precisao_insuficiente
    assert resumir_rota(paradas, None).pode_gerar


@pytest.mark.parametrize("accuracy", ["MUNICIPIO", "FALHOU"])
def test_precisoes_inservives_travam(accuracy: str):
    paradas = aplicar_coordenadas(_paradas(_nota("1")), [CoordFake("h1", -22.85, -43.24, accuracy)])

    assert paradas[0].precisao_insuficiente
    resumo = resumir_rota(paradas, None)
    assert not resumo.pode_gerar
    assert len(resumo.imprecisas) == 1


def test_sem_coordenada_trava():
    paradas = aplicar_coordenadas(_paradas(_nota("1")), [CoordFake("h1", None, None, "FALHOU")])

    assert paradas[0].precisao_insuficiente
    assert not paradas[0].geocodificada


def test_antes_de_geocodificar_nada_trava():
    """O operador ainda vai clicar em Localizar no mapa — nao ha o que exigir."""
    resumo = resumir_rota(_paradas(_nota("1")), None)

    assert not resumo.geocodificadas
    assert resumo.imprecisas == ()
    assert resumo.pode_gerar


def test_parada_bloqueada_por_nfe_nao_conta_como_imprecisa():
    """Ela ja esta fora da rota; cobrar precisao dela seria ruido."""
    paradas = aplicar_coordenadas(
        _paradas(_nota("1", status_nfe="Pendente"), _nota("2", cod_cliente="C2")),
        [CoordFake("h1", -22.8, -43.2, "MUNICIPIO"), CoordFake("h2", -22.9, -43.1, "RUA")],
    )

    resumo = resumir_rota(paradas, None)

    assert len(resumo.bloqueadas) == 1
    assert resumo.imprecisas == ()
    assert resumo.pode_gerar


def test_ajuste_manual_libera_a_rota():
    """Fluxo real: ponto ruim trava, operador arrasta o pino, rota libera."""
    paradas = aplicar_coordenadas(
        _paradas(_nota("1")), [CoordFake("h1", -22.90, -43.17, "MUNICIPIO")]
    )
    assert not resumir_rota(paradas, None).pode_gerar

    ajustadas = aplicar_coordenadas(paradas, [CoordFake("h1", -22.8674, -43.2407, "MANUAL")])

    assert resumir_rota(ajustadas, None).pode_gerar


def test_capacidade_continua_valendo_com_geocode():
    """As duas regras convivem: peso e precisao travam por motivos diferentes."""
    veiculo = TransportadorRef(placa="ABC1D23", nome="T", capacidade_kg=500, tara=14_500)
    paradas = aplicar_coordenadas(
        _paradas(_nota("1", peso_bruto=39_780)), [CoordFake("h1", -22.85, -43.24, "RUA")]
    )

    resumo = resumir_rota(paradas, veiculo)

    assert resumo.capacidade.excedeu
    assert resumo.pode_gerar  # precisao esta ok; quem barra e o dialogo de peso
