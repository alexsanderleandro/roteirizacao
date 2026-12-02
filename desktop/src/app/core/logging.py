"""Logging estruturado (structlog) do Desktop.

O app roda na rede do cliente, sem terminal aberto por perto. Uma falha (ERP
fora do ar, API inacessivel, PDF sem permissao de escrita) precisa deixar
rastro em disco — sem isso, o unico jeito de investigar um chamado de suporte
seria pedir para o operador reproduzir o erro descrevendo de memoria o que
apareceu na tela.
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import structlog

#: 5 MB por arquivo, 5 arquivos — cobre semanas de uso normal sem crescer sem limite.
_TAMANHO_MAX_BYTES = 5 * 1024 * 1024
_ARQUIVOS_MANTIDOS = 5


def pasta_logs() -> Path:
    """``%LOCALAPPDATA%\\CEOSoftware\\Roteirizacao\\logs`` — mesma raiz do QSettings.

    Fora do Windows (CI, desenvolvimento em outro SO) cai em ``~/.roteirizacao/logs``.
    """
    base = os.environ.get("LOCALAPPDATA")
    raiz = Path(base) / "CEOSoftware" / "Roteirizacao" if base else Path.home() / ".roteirizacao"
    pasta = raiz / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def configure_logging(level: str = "INFO") -> None:
    """Configura structlog com saida em arquivo rotativo e, havendo console, no console.

    Sem cor: a mesma mensagem renderizada vai para os dois destinos, e codigos
    ANSI viram ruido ilegivel quando o arquivo e aberto num editor de texto.
    """
    nivel = getattr(logging, level.upper(), logging.INFO)

    handler_arquivo = RotatingFileHandler(
        pasta_logs() / "roteirizacao.log",
        maxBytes=_TAMANHO_MAX_BYTES,
        backupCount=_ARQUIVOS_MANTIDOS,
        encoding="utf-8",
    )
    handler_arquivo.setFormatter(logging.Formatter("%(message)s"))
    handlers: list[logging.Handler] = [handler_arquivo]

    # Executavel sem console (pythonw, build "windowed" do PyInstaller): ali
    # ``sys.stderr`` e None, e um StreamHandler sobre ele derrubaria o app no boot.
    if sys.stderr is not None:
        handler_console = logging.StreamHandler(sys.stderr)
        handler_console.setFormatter(logging.Formatter("%(message)s"))
        handlers.insert(0, handler_console)

    raiz_logging = logging.getLogger()
    raiz_logging.setLevel(nivel)
    raiz_logging.handlers = handlers

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(colors=False),
        ],
        # LoggerFactory (em vez do PrintLogger padrao, que so escreve no stdout):
        # delega a mensagem ja renderizada para o logging padrao, que e quem
        # tem os handlers de arquivo/console configurados acima.
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.make_filtering_bound_logger(nivel),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    return structlog.get_logger(name)


__all__ = ["configure_logging", "get_logger", "pasta_logs"]
