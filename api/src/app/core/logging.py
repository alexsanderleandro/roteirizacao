"""Logging estruturado (structlog)."""

from __future__ import annotations

import logging

import structlog


def configure_logging(level: str = "INFO", *, json: bool = False) -> None:
    """Configura structlog: chave=valor colorido em dev, uma linha JSON por evento fora dele.

    JSON em producao porque o painel de logs do provedor (Render) e qualquer
    ferramenta de busca filtram por campo (``request_id``, ``event``) — texto
    colorido vira ruido com codigos ANSI.
    """
    nivel = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", level=nivel)
    renderer: structlog.typing.Processor = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer()
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            # Em JSON o traceback vira campo estruturado; o ConsoleRenderer
            # formata ``exc_info`` sozinho.
            *([structlog.processors.dict_tracebacks] if json else []),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(nivel),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)
