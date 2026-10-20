"""Logging do Desktop: pasta previsivel e configuracao que nao falha."""

from __future__ import annotations

import io
import logging
import sys
from pathlib import Path

import pytest

from app.core.logging import configure_logging, get_logger, pasta_logs


def test_pasta_logs_fica_sob_localappdata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    pasta = pasta_logs()

    assert pasta == tmp_path / "CEOSoftware" / "Roteirizacao" / "logs"
    assert pasta.is_dir()


def test_configure_logging_grava_arquivo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))

    configure_logging("INFO")
    get_logger("teste").info("evento.de.teste", chave="valor")

    arquivo = pasta_logs() / "roteirizacao.log"
    assert arquivo.exists()
    assert "evento.de.teste" in arquivo.read_text(encoding="utf-8")


def test_sem_console_nao_derruba_o_boot(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No executavel "windowed" ``sys.stderr`` e None: o log segue so para o arquivo."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "stderr", None)

    configure_logging("INFO")
    get_logger("teste").info("evento.sem.console")

    assert all(
        not isinstance(h, logging.StreamHandler) or isinstance(h, logging.FileHandler)
        for h in logging.getLogger().handlers
    )
    assert "evento.sem.console" in (pasta_logs() / "roteirizacao.log").read_text(encoding="utf-8")


class _Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def test_arquivo_sem_codigos_de_cor(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Rodando num terminal, a cor do console nao pode vazar para o arquivo."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(sys, "stderr", _Terminal())

    configure_logging("INFO")
    get_logger("teste").info("evento.colorido", chave="valor")

    assert "[" not in (pasta_logs() / "roteirizacao.log").read_text(encoding="utf-8")
