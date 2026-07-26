"""Normalizacao de endereco.

Todos os casos vieram da base real (PEDREIRA, 46.751 enderecos) durante a
calibracao das regras.
"""

from __future__ import annotations

import pytest

from app.application.enderecos import (
    NUMERO_AUSENTE,
    chave_endereco,
    endereco_legivel,
    endereco_para_geocode,
    normalizar_logradouro,
    normalizar_numero,
    normalizar_texto,
)
from app.domain.entities import EntregaERP


def _entrega(**campos) -> EntregaERP:
    base = {
        "cod_empresa": 1,
        "cod_carga": 1,
        "cod_cliente": "C1",
        "numero_nota": "1",
        "num_pedido": "",
        "data_emissao": None,
        "cliente_nome": "CLIENTE",
        "cep": "21042000",
        "endereco": "RUA X",
        "numero_end": "10",
        "bairro": "CENTRO",
        "cidade": "RIO DE JANEIRO",
        "uf": "RJ",
        "peso_bruto": 0.0,
    }
    return EntregaERP(**{**base, **campos})


# ------------------------------------------------------------ logradouro


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        # As tres grafias de rua encontradas na base (13287 / 2847 / 51 ocorrencias)
        ("RUA NILTON DE SOUZA FILHO", "RUA NILTON DE SOUZA FILHO"),
        ("R LEOCADIO FIGUEIREDO", "RUA LEOCADIO FIGUEIREDO"),
        ("R. LEOCADIO FIGUEIREDO", "RUA LEOCADIO FIGUEIREDO"),
        # Avenida: AVENIDA / AV / AV. / AVN
        ("AVENIDA BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        ("AV BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        ("AV. BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        ("AVN BENTO RIBEIRO", "AVENIDA BENTO RIBEIRO"),
        # Estrada: ESTRADA / EST / EST. / ETR / ESTR.
        ("EST PLINIO CASADO", "ESTRADA PLINIO CASADO"),
        ("ETR PLINIO CASADO", "ESTRADA PLINIO CASADO"),
        ("ESTR. PLINIO CASADO", "ESTRADA PLINIO CASADO"),
        # Praca: com e sem cedilha (164 e 147 ocorrencias)
        ("PRAÇA DA BANDEIRA", "PRACA DA BANDEIRA"),
        ("PRACA DA BANDEIRA", "PRACA DA BANDEIRA"),
        ("PC DA BANDEIRA", "PRACA DA BANDEIRA"),
        # Espaco duplo (caso real: "AVENIDA  BENTO RIBEIRO DANTAS")
        ("AVENIDA  BENTO RIBEIRO DANTAS", "AVENIDA BENTO RIBEIRO DANTAS"),
        # Minusculas com acento: "tres rios" (6 ocorrencias) vs "TRES RIOS" (2938)
        ("rua três rios", "RUA TRES RIOS"),
        ("", ""),
    ],
)
def test_normalizar_logradouro(entrada: str, esperado: str) -> None:
    assert normalizar_logradouro(entrada) == esperado


def test_br_nao_e_expandido():
    """BR 040 e nome de rodovia, nao abreviacao de 'rodovia'."""
    assert normalizar_logradouro("ROD BR 040") == "RODOVIA BR 040"
    assert normalizar_logradouro("BR 040") == "BR 040"


# ---------------------------------------------------------------- numero


@pytest.mark.parametrize(
    ("entrada", "esperado"),
    [
        # As grafias de "sem numero" da base: vazio 3393, S/N 2343, SN 826, S/Nº 107
        ("", NUMERO_AUSENTE),
        ("   ", NUMERO_AUSENTE),
        ("S/N", NUMERO_AUSENTE),
        ("SN", NUMERO_AUSENTE),
        ("S/Nº", NUMERO_AUSENTE),
        ("s/n", NUMERO_AUSENTE),
        ("0", NUMERO_AUSENTE),
        ("00", NUMERO_AUSENTE),
        ("000", NUMERO_AUSENTE),
        # Zeros a esquerda: 1145 ocorrencias
        ("00111", "111"),
        ("00325", "325"),
        ("01", "1"),
        ("705", "705"),
        # Sufixo e endereco diferente de verdade: nao pode ser descartado
        ("123A", "123A"),
        ("45 FUNDOS", "45FUNDOS"),
    ],
)
def test_normalizar_numero(entrada: str, esperado: str) -> None:
    assert normalizar_numero(entrada) == esperado


def test_normalizar_texto_remove_acento_e_pontuacao():
    assert normalizar_texto("MARÉ") == "MARE"
    assert normalizar_texto("São Gonçalo") == "SAO GONCALO"
    assert normalizar_texto("NOVA IGUAÇU") == normalizar_texto("NOVA IGUACU")


# ----------------------------------------------------------------- chave


def test_mesmo_lugar_escrito_de_formas_diferentes_tem_a_mesma_chave():
    """O caso que motivou a normalizacao: MARE/MARÉ e AVENIDA/AV."""
    a = _entrega(endereco="AVENIDA  BENTO RIBEIRO DANTAS", numero_end="555", bairro="MARE")
    b = _entrega(endereco="AV. Bento Ribeiro Dantas", numero_end="00555", bairro="MARÉ")

    assert chave_endereco(a) == chave_endereco(b)


def test_numeros_diferentes_nao_agrupam():
    a = _entrega(numero_end="100")
    b = _entrega(numero_end="200")

    assert chave_endereco(a) != chave_endereco(b)


def test_sem_numero_e_sinalizado():
    """21,7% da base cai aqui — a rodada do mapa precisa saber."""
    chave = chave_endereco(_entrega(numero_end="S/N"))

    assert chave.sem_numero
    assert not chave_endereco(_entrega(numero_end="705")).sem_numero


def test_ruas_de_cidades_diferentes_nao_agrupam():
    a = _entrega(cidade="NITEROI")
    b = _entrega(cidade="SAO GONCALO")

    assert chave_endereco(a) != chave_endereco(b)


# ------------------------------------------------------- texto do geocode


def test_geocode_preserva_acento_mas_expande_abreviacao():
    """A chave e agressiva; o texto do Nominatim e natural."""
    texto = endereco_para_geocode(
        _entrega(endereco="AV. Bento Ribeiro Dantas", numero_end="555", bairro="Maré")
    )

    assert texto.startswith("Avenida Bento Ribeiro Dantas, 555")
    assert "Maré" in texto  # acento preservado de proposito


def test_geocode_omite_numero_ausente():
    """Mandar 'SN' ao Nominatim atrapalha a busca."""
    texto = endereco_para_geocode(_entrega(endereco="ROD BR 040", numero_end="S/N"))

    assert "SN" not in texto
    assert texto.startswith("Rodovia BR 040,")


def test_legivel_preserva_caixa_e_acento():
    """No card o operador precisa reconhecer o cadastro do ERP."""
    texto = endereco_legivel(
        _entrega(endereco="AVENIDA BENTO RIBEIRO DANTAS", numero_end="555", bairro="MARÉ")
    )

    assert "AVENIDA BENTO RIBEIRO DANTAS, 555" in texto
    assert "MARÉ" in texto
    assert texto.endswith("/RJ")


def test_legivel_colapsa_espaco_duplo():
    """Espaco duplo e erro de digitacao do ERP e aparece como falha na tela."""
    texto = endereco_legivel(_entrega(endereco="AVENIDA  BENTO RIBEIRO DANTAS"))

    assert "AVENIDA BENTO RIBEIRO DANTAS" in texto
    assert "  " not in texto
