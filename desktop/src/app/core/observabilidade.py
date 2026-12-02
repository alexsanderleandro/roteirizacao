"""Envio de erros ao Sentry (plano gratuito) — desligado enquanto ``SENTRY_DSN`` estiver vazio.

Complementa o log em arquivo: o log so e lido quando alguem abre um chamado; o
Sentry avisa do erro na hora, com a versao e o traceback, de todas as estacoes.
"""

from __future__ import annotations

import sentry_sdk

from app import __version__


def configurar_sentry(dsn: str, ambiente: str) -> bool:
    """Liga o Sentry se houver DSN. Devolve se ligou.

    Deve rodar **antes** de ``sys.excepthook`` ser trocado no ``main``: o Sentry
    instala o proprio hook, e o do app encadeia nele.
    """
    if not dsn:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=ambiente,
        release=f"roteirizacao-desktop@{__version__}",
        # So erros: a cota gratuita e contada por evento.
        traces_sample_rate=0.0,
        # Sem dados pessoais: nome de usuario do ERP e endereco de cliente ficam fora.
        send_default_pii=False,
    )
    return True
