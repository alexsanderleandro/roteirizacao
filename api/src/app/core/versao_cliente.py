"""Versao do app que chama a API (cabecalho ``X-App-Version``).

Formato: ``<app>/<versao>``, ex. ``desktop/0.2.0`` ou ``mobile/1.0.3``. Serve
para dois fins: saber, no log e no Sentry, de qual versao veio cada erro; e
recusar (HTTP 426) uma versao velha demais quando o contrato da API mudar.
"""

from __future__ import annotations

import re

CABECALHO_VERSAO = "X-App-Version"

_FORMATO = re.compile(r"^(?P<app>[a-z]+)/(?P<versao>\d+(?:\.\d+)*)")


def interpretar(cabecalho: str | None) -> tuple[str, tuple[int, ...]] | None:
    """``"desktop/0.2.0"`` -> ``("desktop", (0, 2, 0))``. Ilegivel ou ausente -> None.

    Sufixos depois dos numeros (``0.2.0-beta``, ``0.2.0+abc``) sao ignorados.
    """
    if not cabecalho:
        return None
    casou = _FORMATO.match(cabecalho.strip().lower())
    if casou is None:
        return None
    return casou["app"], tuple(int(parte) for parte in casou["versao"].split("."))


def abaixo_do_minimo(versao: tuple[int, ...], minimo: str) -> bool:
    """Compara numericamente (``0.10.0`` > ``0.9.0``). Minimo vazio = sem exigencia."""
    if not minimo:
        return False
    alvo = tuple(int(parte) for parte in minimo.split("."))
    tamanho = max(len(versao), len(alvo))
    return versao + (0,) * (tamanho - len(versao)) < alvo + (0,) * (tamanho - len(alvo))
