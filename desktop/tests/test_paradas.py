"""Agrupamento de notas em paradas e o resumo da rota.

Os casos reproduzem o que foi medido na base: notas do mesmo cliente e endereco
virando uma parada, mistura de NFe autorizada e pendente, e enderecos escritos de
formas diferentes.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.application.models import TransportadorRef
from app.application.paradas import agrupar_por_endereco, resumir_rota
from app.domain.entities import EntregaERP


def _nota(numero: str, **campos) -> EntregaERP:
    base = {
        "cod_empresa": 3,
        "cod_carga": 26060004,
        "cod_cliente": "C1",
        "numero_nota": numero,
        "num_pedido": "",
        "data_emissao": date(2026, 7, 16),
        "cliente_nome": "RIO WORD CONSTRUCENTER",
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


# ------------------------------------------------------------ agrupamento


def test_duas_notas_mesmo_endereco_viram_uma_parada():
    """Caso real: RIO WORD com 2 notas no mesmo endereco da mesma carga."""
    paradas = agrupar_por_endereco([_nota("1", peso_bruto=1200), _nota("2", peso_bruto=18480)])

    assert len(paradas) == 1
    assert paradas[0].qtd_entregas == 2
    assert paradas[0].peso_bruto == pytest.approx(19_680)


def test_grafias_diferentes_do_mesmo_endereco_agrupam():
    """AV/AVENIDA, MARE/MARÉ e 00555/555 sao o mesmo lugar."""
    paradas = agrupar_por_endereco(
        [
            _nota("1", endereco="AVENIDA  BENTO RIBEIRO DANTAS", numero_end="555", bairro="MARE"),
            _nota("2", endereco="AV. Bento Ribeiro Dantas", numero_end="00555", bairro="MARÉ"),
        ]
    )

    assert len(paradas) == 1


def test_clientes_diferentes_no_mesmo_endereco_nao_agrupam():
    """Shopping ou condominio: mesmo endereco, entregas distintas.

    Nunca ocorreu nos 3.211 grupos medidos, mas a parada e indivisivel para a
    regra de bloqueio, entao juntar dois clientes seria grave.
    """
    paradas = agrupar_por_endereco(
        [
            _nota("1", cod_cliente="C1", cliente_nome="LOJA A"),
            _nota("2", cod_cliente="C2", cliente_nome="LOJA B"),
        ]
    )

    assert len(paradas) == 2


def test_enderecos_diferentes_nao_agrupam():
    paradas = agrupar_por_endereco([_nota("1", numero_end="100"), _nota("2", numero_end="200")])

    assert len(paradas) == 2


def test_ordena_por_cidade_bairro_logradouro_e_numero():
    paradas = agrupar_por_endereco(
        [
            _nota("1", cidade="NITEROI", numero_end="10"),
            _nota("2", cidade="ANGRA DOS REIS", numero_end="5"),
            _nota("3", cidade="NITEROI", numero_end="9"),
        ]
    )

    assert [p.chave.cidade for p in paradas] == ["ANGRA DOS REIS", "NITEROI", "NITEROI"]
    # 9 antes de 10: o numero ordena como inteiro, nao como texto
    assert [p.chave.numero for p in paradas[1:]] == ["9", "10"]


def test_sem_numero_vai_para_o_fim_da_rua():
    paradas = agrupar_por_endereco([_nota("1", numero_end="S/N"), _nota("2", numero_end="10")])

    assert [p.chave.numero for p in paradas] == ["10", "SN"]
    assert paradas[1].sem_numero


# --------------------------------------------------------------- bloqueio


def test_nota_pendente_bloqueia_a_parada_inteira():
    parada = agrupar_por_endereco(
        [_nota("1", status_nfe="Autorizada"), _nota("2", status_nfe="Pendente")]
    )[0]

    assert parada.bloqueada
    assert "1 de 2 notas" in parada.motivo_bloqueio
    assert "2" in parada.motivo_bloqueio  # o numero da nota pendente


def test_parada_toda_autorizada_nao_bloqueia():
    parada = agrupar_por_endereco([_nota("1"), _nota("2")])[0]

    assert not parada.bloqueada
    assert parada.motivo_bloqueio == ""


# ----------------------------------------------------------------- resumo


def _veiculo(capacidade: float) -> TransportadorRef:
    return TransportadorRef(placa="ABC1D23", nome="T", capacidade_kg=capacidade, tara=14_500)


def test_peso_da_rota_conta_so_as_liberadas():
    """Nota pendente nao embarca, entao nao pesa."""
    paradas = agrupar_por_endereco(
        [
            _nota("1", cod_cliente="C1", peso_bruto=10_000),
            _nota("2", cod_cliente="C2", peso_bruto=90_000, status_nfe="Pendente"),
        ]
    )

    resumo = resumir_rota(paradas, _veiculo(32_000))

    assert resumo.peso_rota == pytest.approx(10_000)
    assert len(resumo.liberadas) == 1
    assert len(resumo.bloqueadas) == 1
    assert not resumo.capacidade.excedeu  # 90 t pendente nao pode disparar alerta


def test_capacidade_avalia_o_peso_embarcado():
    paradas = agrupar_por_endereco([_nota("1", peso_bruto=39_780)])

    resumo = resumir_rota(paradas, _veiculo(32_000))

    assert resumo.capacidade.excedeu
    assert resumo.capacidade.excesso_kg == pytest.approx(7_780)


def test_rota_sai_com_as_liberadas():
    paradas = agrupar_por_endereco(
        [_nota("1", cod_cliente="C1"), _nota("2", cod_cliente="C2", status_nfe="Pendente")]
    )

    assert resumir_rota(paradas, None).pode_gerar


def test_rota_nao_sai_se_tudo_estiver_bloqueado():
    paradas = agrupar_por_endereco([_nota("1", status_nfe="Pendente")])

    assert not resumir_rota(paradas, None).pode_gerar


def test_resumo_lista_paradas_sem_numero():
    """A rodada do mapa precisa saber quais pontos vao cair impreciso."""
    paradas = agrupar_por_endereco(
        [_nota("1", cod_cliente="C1", numero_end="S/N"), _nota("2", cod_cliente="C2")]
    )

    resumo = resumir_rota(paradas, None)

    assert len(resumo.sem_numero) == 1
