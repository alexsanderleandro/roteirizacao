"""Geocodificacao: normalizacao, hash e traducao da precisao.

Sem rede e sem banco. Os casos de precisao usam o que o Nominatim realmente
devolveu para enderecos da base do cliente durante a calibracao.
"""

from __future__ import annotations

import pytest

from app.domain.enderecos import (
    chave_normalizada,
    hash_endereco,
    normalizar_logradouro,
    normalizar_numero,
)
from app.domain.geocoding import EnderecoConsulta, precisao_de

# ------------------------------------------------------------ normalizacao


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        ("R LEOCADIO FIGUEIREDO", "RUA LEOCADIO FIGUEIREDO"),
        ("R. LEOCADIO FIGUEIREDO", "RUA LEOCADIO FIGUEIREDO"),
        ("AV. BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        ("AVN BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        ("EST PLINIO CASADO", "ESTRADA PLINIO CASADO"),
        ("PRAÇA DA BANDEIRA", "PRACA DA BANDEIRA"),
        ("AVENIDA  BENTO RIBEIRO DANTAS", "AVENIDA BENTO RIBEIRO DANTAS"),
        # BR e nome de rodovia, nao abreviacao de "rodovia"
        ("BR 040", "BR 040"),
    ],
)
def test_normalizar_logradouro(entrada: str, esperado: str) -> None:
    assert normalizar_logradouro(entrada) == esperado


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [("S/N", "SN"), ("SN", "SN"), ("", "SN"), ("0", "SN"), ("00111", "111"), ("705", "705")],
)
def test_normalizar_numero(entrada: str, esperado: str) -> None:
    assert normalizar_numero(entrada) == esperado


# ------------------------------------------------------------------- hash


def test_hash_tem_64_caracteres():
    """A coluna hash_endereco e varchar(64), dimensionada para sha256."""
    assert len(hash_endereco("RUA X", "10", "CENTRO", "NITEROI", "RJ")) == 64


def test_mesmo_lugar_escrito_diferente_gera_o_mesmo_hash():
    """Contrato central: se falhar, o mesmo endereco vira duas linhas no cache."""
    a = hash_endereco("AVENIDA  BENTO RIBEIRO DANTAS", "555", "MARE", "RIO DE JANEIRO", "RJ")
    b = hash_endereco("AV. Bento Ribeiro Dantas", "00555", "MARÉ", "Rio de Janeiro", "rj")

    assert a == b


def test_enderecos_diferentes_geram_hashes_diferentes():
    a = hash_endereco("RUA X", "100", "CENTRO", "NITEROI", "RJ")
    b = hash_endereco("RUA X", "200", "CENTRO", "NITEROI", "RJ")

    assert a != b


def test_chave_normalizada_e_legivel():
    """Guardada em geocode_cache.endereco, ajuda a depurar o cache."""
    chave = chave_normalizada("AV. Bento Ribeiro", "555", "Maré", "Rio de Janeiro", "RJ")

    assert chave == "AVENIDA BENTO RIBEIRO|555|MARE|RIO DE JANEIRO|RJ"


# -------------------------------------------------------------- precisao


@pytest.mark.parametrize(
    ("resposta", "esperado"),
    [
        # O caso dominante na base real: 6 de 7 acertos vieram como 'road'
        ({"addresstype": "road", "class": "highway"}, "RUA"),
        ({"addresstype": "shop", "class": "shop"}, "EXATO"),
        ({"addresstype": "house", "class": "place"}, "EXATO"),
        ({"addresstype": "building"}, "EXATO"),
        ({"addresstype": "postcode"}, "CEP"),
        ({"addresstype": "city"}, "MUNICIPIO"),
        ({"addresstype": "administrative", "class": "boundary"}, "MUNICIPIO"),
        # Tipo desconhecido cai na classe
        ({"addresstype": "coisa_nova", "class": "highway"}, "RUA"),
        ({"addresstype": "coisa_nova", "class": "amenity"}, "EXATO"),
        # Sem nada reconhecivel: assume o pior, para o ponto pedir ajuste
        ({"addresstype": "coisa_nova", "class": "outra_coisa"}, "MUNICIPIO"),
        ({}, "MUNICIPIO"),
    ],
)
def test_precisao_de(resposta: dict, esperado: str) -> None:
    assert precisao_de(resposta) == esperado


def test_precisao_usa_type_quando_nao_ha_addresstype():
    assert precisao_de({"type": "road"}) == "RUA"


# ------------------------------------------------------- texto de busca


def test_texto_de_busca_preserva_acento_e_expande_abreviacao():
    consulta = EnderecoConsulta(
        endereco="AV. Bento Ribeiro Dantas", numero="555", bairro="Maré", cidade="Rio", uf="RJ"
    )

    texto = consulta.texto_para_busca()

    assert texto.startswith("AV. Bento Ribeiro Dantas, 555")
    assert "Maré" in texto


def test_texto_de_busca_omite_numero_ausente():
    """Mandar 'SN' ao Nominatim atrapalha a busca."""
    consulta = EnderecoConsulta(endereco="ROD BR 040", numero="S/N", cidade="Areal", uf="RJ")

    assert "SN" not in consulta.texto_para_busca()


def test_consulta_expoe_o_hash():
    consulta = EnderecoConsulta(endereco="RUA X", numero="10", cidade="NITEROI", uf="RJ")

    assert consulta.hash == hash_endereco("RUA X", "10", "", "NITEROI", "RJ")
