"""Sentry: desligado sem DSN, sem dados pessoais quando ligado, e vendo o 500 tratado."""

from __future__ import annotations

import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import __version__
from app.core import observabilidade
from app.main import create_app


def test_sem_dsn_nao_liga(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list = []
    monkeypatch.setattr(observabilidade.sentry_sdk, "init", lambda **kw: chamadas.append(kw))

    assert observabilidade.configurar_sentry("", "prod") is False
    assert chamadas == []


def test_com_dsn_liga_sem_dados_pessoais(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list = []
    monkeypatch.setattr(observabilidade.sentry_sdk, "init", lambda **kw: chamadas.append(kw))

    assert observabilidade.configurar_sentry("https://chave@o0.ingest.sentry.io/1", "prod")

    (kw,) = chamadas
    assert kw["environment"] == "prod"
    assert kw["release"] == f"roteirizacao-api@{__version__}"
    assert kw["send_default_pii"] is False
    assert kw["traces_sample_rate"] == 0.0


def test_erro_nao_tratado_vai_para_o_sentry(monkeypatch: pytest.MonkeyPatch) -> None:
    capturadas: list[BaseException] = []
    monkeypatch.setattr(sentry_sdk, "capture_exception", capturadas.append)

    app: FastAPI = create_app()

    @app.get("/explode")
    def explode() -> None:
        raise RuntimeError("bug")

    r = TestClient(app, raise_server_exceptions=False).get("/explode")

    assert r.status_code == 500
    assert [type(e) for e in capturadas] == [RuntimeError]
