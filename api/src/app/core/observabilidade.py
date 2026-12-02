"""Envio de erros ao Sentry (plano gratuito) — desligado enquanto ``SENTRY_DSN`` estiver vazio."""

from __future__ import annotations

import sentry_sdk

from app import __version__


def configurar_sentry(dsn: str, ambiente: str) -> bool:
    """Liga o Sentry se houver DSN. Devolve se ligou.

    Sem DSN nada e enviado — desenvolvimento e testes nao precisam de conta.
    """
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=ambiente,
        release=f"roteirizacao-api@{__version__}",
        # So erros: a cota gratuita e contada por evento, e tracing a consumiria.
        traces_sample_rate=0.0,
        # Nada de IP, cabecalho Authorization ou corpo: o JWT e a posicao do
        # motorista sao dado pessoal (LGPD).
        send_default_pii=False,
    )
    return True
