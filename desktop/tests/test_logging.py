"""Logging do Desktop: pasta previsivel e configuracao que nao falha."""

from __future__ import annotations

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
