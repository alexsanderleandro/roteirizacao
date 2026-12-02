"""Limite de requisicoes por IP nos endpoints de autenticacao (forca bruta)."""

from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import get_settings

#: Contadores em memoria: bastam enquanto a API roda em uma instancia so. Com
#: mais de uma, cada instancia contaria separado — ai o ``storage_uri`` passa a
#: apontar para um Redis.
#:
#: Atras de proxy (Render), ``get_remote_address`` so enxerga o IP real se o
#: uvicorn subir com ``--proxy-headers``; sem isso todos os clientes dividem o
#: mesmo contador.
limiter = Limiter(key_func=get_remote_address)


def limite_auth() -> str:
    """Lido a cada requisicao, para o valor do ``.env`` valer sem recompilar o decorator."""
    return get_settings().rate_limit_auth
