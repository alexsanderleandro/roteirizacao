"""Normalizacao de endereco do ERP.

Os enderecos vem digitados a mao, sem padrao: ``RUA``/``R``/``R.``,
``AVENIDA``/``AV``/``AV.``/``AVN``, numero como ``S/N``, ``SN``, vazio ou
``00111``, acentuacao inconsistente. Sem normalizar, o mesmo lugar vira dois
cards na tela e duas entradas no cache de geocode.

As regras foram **calibradas sobre os 46.751 enderecos reais** da base (medicao
completa em ``docs/ARQUITETURA.md`` secao 8.3). Contribuicao de cada uma, em
chaves distintas colapsadas:

===========================  ======
expandir abreviacao           803
remover acentos               579
numero (S/N e zeros)          287
remover pontuacao             221
colapsar espacos              118
maiusculas                     15
**todas juntas**             2.031 (6,2%)
===========================  ======

A ordem surpreende: **abreviacao rende mais que acento**. A variacao de
acentuacao existe mas e cauda longa — ``TRES RIOS`` aparece 2.938 vezes contra 6
de ``tres rios`` minusculo.

.. important::
   Ha **duas** saidas, com finalidades opostas:

   * :func:`chave_endereco` — agressiva, para agrupar cards e indexar o
     ``geocode_cache``. Precisa ser a mesma nos dois usos.
   * :func:`endereco_para_geocode` — limpa mas **natural**, preservando acentos.
     O Nominatim lida bem com acentuacao; expandir ``R`` para ``RUA`` ajuda a
     busca, tirar o acento nao.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.domain.entities import EntregaERP

#: Primeira palavra do logradouro -> forma canonica. Levantado por frequencia na
#: base real; ``BR`` fica de fora de proposito (``BR 040`` e nome de rodovia, nao
#: abreviacao de "rodovia").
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

#: Grafias de "sem numero" encontradas na base. 21,7% dos enderecos caem aqui.
SEM_NUMERO = {"", "SN", "SNO", "S N", "S NO", "0"}

#: Valor canonico para endereco sem numero utilizavel.
NUMERO_AUSENTE = "SN"


@dataclass(frozen=True)
class ChaveEndereco:
    """Endereco normalizado. Igualdade define se duas notas sao a mesma parada."""

    logradouro: str
    numero: str
    bairro: str
    cidade: str
    uf: str

    @property
    def sem_numero(self) -> bool:
        """Endereco sem numero geocodifica no maximo em nivel de rua."""
        return self.numero == NUMERO_AUSENTE


def remover_acentos(texto: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn"
    )


def normalizar_texto(texto: str | None) -> str:
    """Maiusculas, sem acento, sem pontuacao, espacos colapsados."""
    limpo = remover_acentos((texto or "").upper())
    limpo = re.sub(r"[^A-Z0-9 ]", " ", limpo)
    return re.sub(r"\s+", " ", limpo).strip()


def normalizar_logradouro(texto: str | None) -> str:
    """Normaliza e expande a abreviacao da primeira palavra."""
    limpo = normalizar_texto(texto)
    if not limpo:
        return ""
    partes = limpo.split(" ")
    partes[0] = ABREVIACOES.get(partes[0], partes[0])
    return " ".join(partes)


def normalizar_numero(texto: str | None) -> str:
    """``S/N``, vazio e ``0`` viram ``SN``; ``00111`` vira ``111``.

    Numero com sufixo (``123A``, ``45 FUNDOS``) mantem o sufixo: sao enderecos
    diferentes de verdade.
    """
    limpo = normalizar_texto(texto)
    if limpo in SEM_NUMERO:
        return NUMERO_AUSENTE

    compacto = limpo.replace(" ", "")
    if set(compacto) == {"0"}:  # 00, 000...
        return NUMERO_AUSENTE

    correspondencia = re.match(r"^0*(\d+)(.*)$", compacto)
    if correspondencia:
        return correspondencia.group(1) + correspondencia.group(2)
    return compacto


def chave_endereco(entrega: EntregaERP) -> ChaveEndereco:
    """Chave de agrupamento. Duas notas com a mesma chave sao uma parada so."""
    return ChaveEndereco(
        logradouro=normalizar_logradouro(entrega.endereco),
        numero=normalizar_numero(entrega.numero_end),
        bairro=normalizar_texto(entrega.bairro),
        cidade=normalizar_texto(entrega.cidade),
        uf=normalizar_texto(entrega.uf),
    )


def endereco_para_geocode(entrega: EntregaERP) -> str:
    """Texto para o Nominatim: limpo, mas preservando acentos.

    Diferente da chave: aqui expandimos a abreviacao (ajuda a busca) e mantemos a
    acentuacao (o Nominatim usa). Numero ausente simplesmente nao entra — mandar
    "SN" atrapalharia a busca.
    """
    logradouro = _expandir_preservando_acento(entrega.endereco)
    numero = normalizar_numero(entrega.numero_end)

    partes = [f"{logradouro}, {numero}" if numero != NUMERO_AUSENTE else logradouro]
    for campo in (entrega.bairro, entrega.cidade, entrega.uf):
        valor = (campo or "").strip()
        if valor:
            partes.append(valor)
    return ", ".join(p for p in partes if p)


def endereco_legivel(entrega: EntregaERP) -> str:
    """Endereco como o operador espera ver no card.

    Preserva maiusculas e acentos do ERP — ele precisa reconhecer o cadastro —,
    mas colapsa espacos repetidos, que sao erro de digitacao e aparecem como
    falha na tela.
    """
    logradouro = _aparar(entrega.endereco or "")
    numero = _aparar(entrega.numero_end or "")
    primeiro = f"{logradouro}, {numero}" if numero else logradouro

    resto = [_aparar(v or "") for v in (entrega.bairro, entrega.cidade) if (v or "").strip()]
    texto = " - ".join([primeiro, *resto]) if resto else primeiro
    uf = _aparar(entrega.uf or "")
    return f"{texto}/{uf}" if uf else texto


def _aparar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def _expandir_preservando_acento(texto: str | None) -> str:
    """Expande a abreviacao inicial sem destruir a acentuacao do restante."""
    limpo = re.sub(r"\s+", " ", (texto or "").strip())
    if not limpo:
        return ""
    partes = limpo.split(" ")
    canonica = ABREVIACOES.get(normalizar_texto(partes[0]))
    if canonica:
        partes[0] = canonica.capitalize()
    return " ".join(partes)


__all__ = [
    "ABREVIACOES",
    "NUMERO_AUSENTE",
    "ChaveEndereco",
    "chave_endereco",
    "endereco_legivel",
    "endereco_para_geocode",
    "normalizar_logradouro",
    "normalizar_numero",
    "normalizar_texto",
    "remover_acentos",
]
