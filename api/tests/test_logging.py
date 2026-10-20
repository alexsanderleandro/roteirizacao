"""Formato do log: JSON fora de dev (filtravel no painel do provedor)."""

from __future__ import annotations

import structlog

from app.core.logging import configure_logging


def _renderer() -> object:
    return structlog.get_config()["processors"][-1]


def test_json_fora_de_dev() -> None:
    try:
        configure_logging("INFO", json=True)
        assert isinstance(_renderer(), structlog.processors.JSONRenderer)
    finally:
        configure_logging("INFO")


def test_console_em_dev() -> None:
    configure_logging("INFO")
    assert isinstance(_renderer(), structlog.dev.ConsoleRenderer)
