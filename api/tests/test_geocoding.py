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


# ------------------------------------------------- tentativas em sequencia

# Endereco real da base EMBALART que falhava: o "bairro" e uma referencia.
_PIRAUBA = EnderecoConsulta(
    endereco="Avenida Darci Prata",
    numero="10133",
    bairro="RODOVIA, DEPOIS DO POSTO, TREVO 100M",
    cidade="Pirauba",
    uf="MG",
    cep="36170000",
)


def test_tentativas_vao_do_completo_ao_municipio() -> None:
    tentativas = _PIRAUBA.tentativas()

    assert [t.nome for t in tentativas] == [
        "completo",
        "sem_bairro",
        "sem_numero",
        "cep",
        "municipio",
    ]
    assert tentativas[1].parametros == {"q": "Avenida Darci Prata, 10133, Pirauba, MG"}
    assert tentativas[2].parametros == {"q": "Avenida Darci Prata, Pirauba, MG"}
    assert tentativas[3].parametros == {"postalcode": "36170-000", "country": "Brasil"}
    assert [t.teto for t in tentativas] == ["EXATO", "EXATO", "RUA", "CEP", "MUNICIPIO"]


def test_degraus_repetidos_sao_pulados() -> None:
    consulta = EnderecoConsulta(endereco="ROD BR 040", numero="S/N", cidade="Areal", uf="RJ")

    assert [t.nome for t in consulta.tentativas()] == ["completo", "municipio"]


class _BancoFalso:
    """Engole o INSERT do cache e lembra o que foi gravado."""

    def __init__(self) -> None:
        self.gravados: list[dict] = []

    def execute(self, _sql, parametros=None):
        self.gravados.append(parametros or {})

    def commit(self) -> None:
        pass


def _servico(respostas: list, monkeypatch: pytest.MonkeyPatch):
    """Servico com o Nominatim trocado por ``respostas`` (uma por chamada)."""
    import app.domain.geocoding as geocoding

    monkeypatch.setattr(geocoding, "INTERVALO_MINIMO_S", 0)
    banco = _BancoFalso()
    servico = geocoding.GeocodingService(banco)  # type: ignore[arg-type]
    chamadas: list[dict] = []

    async def falso_get(parametros, _cabecalhos):
        chamadas.append(parametros)
        resposta = respostas[len(chamadas) - 1]
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    servico._get = falso_get  # type: ignore[method-assign]
    return servico, banco, chamadas


def _rodar(servico, consulta: EnderecoConsulta):
    import asyncio

    return asyncio.run(servico._consultar_nominatim(consulta))


def test_para_na_primeira_tentativa_que_acha(monkeypatch: pytest.MonkeyPatch) -> None:
    rua = {"lat": "-21.28", "lon": "-42.92", "addresstype": "road"}
    servico, banco, chamadas = _servico([[], [rua]], monkeypatch)

    resultado = _rodar(servico, _PIRAUBA)

    assert len(chamadas) == 2
    assert chamadas[1]["q"] == "Avenida Darci Prata, 10133, Pirauba, MG"
    assert chamadas[1]["countrycodes"] == "br"
    assert resultado.accuracy == "RUA"
    assert resultado.utilizavel
    assert banco.gravados[0]["accuracy"] == "RUA"


def test_teto_impede_precisao_falsa(monkeypatch: pytest.MonkeyPatch) -> None:
    """Achar algo "exato" buscando sem o numero nao e exato."""
    loja = {"lat": "-21.28", "lon": "-42.92", "addresstype": "shop"}
    servico, _, _ = _servico([[], [], [loja]], monkeypatch)

    assert _rodar(servico, _PIRAUBA).accuracy == "RUA"


def test_so_o_municipio_continua_bloqueando(monkeypatch: pytest.MonkeyPatch) -> None:
    cidade = {"lat": "-21.28", "lon": "-42.92", "addresstype": "town"}
    servico, _, chamadas = _servico([[], [], [], [], [cidade]], monkeypatch)

    resultado = _rodar(servico, _PIRAUBA)

    assert chamadas[-1]["q"] == "Pirauba, MG"
    assert resultado.accuracy == "MUNICIPIO"
    assert not resultado.utilizavel


def test_nada_encontrado_falha_sem_gravar(monkeypatch: pytest.MonkeyPatch) -> None:
    servico, banco, chamadas = _servico([[]] * 5, monkeypatch)

    resultado = _rodar(servico, _PIRAUBA)

    assert len(chamadas) == 5
    assert resultado.accuracy == "FALHOU"
    assert banco.gravados == []


def test_erro_de_rede_nao_continua_nem_grava(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    servico, banco, chamadas = _servico([httpx.ConnectError("fora")], monkeypatch)

    assert _rodar(servico, _PIRAUBA).accuracy == "FALHOU"
    assert len(chamadas) == 1
    assert banco.gravados == []
