"""Normalizacao de endereco e hash do cache de geocodificacao.

**Espelha `desktop/src/app/application/enderecos.py`.** Os dois lados precisam
produzir exatamente a mesma chave: o desktop a usa para agrupar cards, a API para
indexar o ``geocode_cache``. Se divergirem, o mesmo lugar vira dois cards na tela
e duas entradas no cache — o problema que a normalizacao existe para evitar.

As regras foram calibradas sobre os 46.751 enderecos reais da base do cliente;
a medicao completa esta em ``docs/ARQUITETURA.md`` secao 8.3.

O hash e **sha256**: a coluna ``geocode_cache.hash_endereco`` e ``varchar(64)``,
dimensionada exatamente para o hexadecimal de 64 caracteres do sha256.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

#: Primeira palavra do logradouro -> forma canonica. ``BR`` fica de fora de
#: proposito: ``BR 040`` e nome de rodovia, nao abreviacao de "rodovia".
ABREVIACOES = {
    "R": "RUA",
    "R.": "RUA",
    "RUA": "RUA",
    "AV": "AVENIDA",
    "AV.": "AVENIDA",
    "AVN": "AVENIDA",
    "AVE": "AVENIDA",
    "AVENIDA": "AVENIDA",
    "EST": "ESTRADA",
    "EST.": "ESTRADA",
    "ESTR": "ESTRADA",
    "ESTR.": "ESTRADA",
    "ETR": "ESTRADA",
    "ESTRADA": "ESTRADA",
    "ROD": "RODOVIA",
    "ROD.": "RODOVIA",
    "RODOVIA": "RODOVIA",
    "TV": "TRAVESSA",
    "TV.": "TRAVESSA",
    "TRAV": "TRAVESSA",
    "TRAVESSA": "TRAVESSA",
    "PC": "PRACA",
    "PC.": "PRACA",
    "PRACA": "PRACA",
    "AL": "ALAMEDA",
    "AL.": "ALAMEDA",
    "ALAMEDA": "ALAMEDA",
}

#: Grafias de "sem numero" na base. 21,7% dos enderecos caem aqui.
SEM_NUMERO = {"", "SN", "SNO", "S N", "S NO", "0"}

NUMERO_AUSENTE = "SN"


def normalizar_texto(texto: str | None) -> str:
    """Maiusculas, sem acento, sem pontuacao, espacos colapsados."""
    limpo = "".join(
        c
        for c in unicodedata.normalize("NFD", (texto or "").upper())
        if unicodedata.category(c) != "Mn"
    )
    limpo = re.sub(r"[^A-Z0-9 ]", " ", limpo)
    return re.sub(r"\s+", " ", limpo).strip()


def normalizar_logradouro(texto: str | None) -> str:
    limpo = normalizar_texto(texto)
    if not limpo:
        return ""
    partes = limpo.split(" ")
    partes[0] = ABREVIACOES.get(partes[0], partes[0])
    return " ".join(partes)


def normalizar_numero(texto: str | None) -> str:
    """``S/N``, vazio e ``0`` viram ``SN``; ``00111`` vira ``111``."""
    limpo = normalizar_texto(texto)
    if limpo in SEM_NUMERO:
        return NUMERO_AUSENTE

    compacto = limpo.replace(" ", "")
    if compacto and set(compacto) == {"0"}:
        return NUMERO_AUSENTE

    correspondencia = re.match(r"^0*(\d+)(.*)$", compacto)
    if correspondencia:
        return correspondencia.group(1) + correspondencia.group(2)
    return compacto


def chave_normalizada(
    endereco: str | None,
    numero: str | None,
    bairro: str | None,
    cidade: str | None,
    uf: str | None,
) -> str:
    """Texto canonico do endereco. Base do hash e do agrupamento."""
    return "|".join(
        (
            normalizar_logradouro(endereco),
            normalizar_numero(numero),
            normalizar_texto(bairro),
            normalizar_texto(cidade),
            normalizar_texto(uf),
        )
    )


def hash_endereco(
    endereco: str | None,
    numero: str | None,
    bairro: str | None,
    cidade: str | None,
    uf: str | None,
) -> str:
    """sha256 da chave normalizada — 64 caracteres, como a coluna espera."""
    chave = chave_normalizada(endereco, numero, bairro, cidade, uf)
    return hashlib.sha256(chave.encode("utf-8")).hexdigest()


__all__ = [
    "ABREVIACOES",
    "NUMERO_AUSENTE",
    "chave_normalizada",
    "hash_endereco",
    "normalizar_logradouro",
    "normalizar_numero",
    "normalizar_texto",
]
