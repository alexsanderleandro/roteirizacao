"""Cabecalho X-App-Version: leitura, comparacao e o 426 para versao velha."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.versao_cliente import abaixo_do_minimo, interpretar
from app.main import CABECALHO_REQUEST_ID, app


@pytest.mark.parametrize(
    ("cabecalho", "esperado"),
    [
        ("desktop/0.2.0", ("desktop", (0, 2, 0))),
        ("Mobile/1.10", ("mobile", (1, 10))),
        ("desktop/0.2.0-beta+abc", ("desktop", (0, 2, 0))),
        ("", None),
        (None, None),
        ("curl/8.0", ("curl", (8, 0))),
        ("lixo", None),
    ],
)
def test_interpretar(cabecalho: str | None, esperado: object) -> None:
    assert interpretar(cabecalho) == esperado


@pytest.mark.parametrize(
    ("versao", "minimo", "abaixo"),
    [
        ((0, 9, 0), "0.10.0", True),  # numerico, nao alfabetico
        ((0, 10, 0), "0.10.0", False),
        ((0, 10), "0.10.0", False),
        ((1, 0, 0), "0.10.0", False),
        ((0, 1, 0), "", False),  # sem minimo configurado
    ],
)
def test_abaixo_do_minimo(versao: tuple[int, ...], minimo: str, abaixo: bool) -> None:
    assert abaixo_do_minimo(versao, minimo) is abaixo


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(get_settings(), "versao_minima_desktop", "0.2.0")
    return TestClient(app)


def test_desktop_abaixo_do_minimo_recebe_426(cliente: TestClient) -> None:
    r = cliente.get("/health", headers={"X-App-Version": "desktop/0.1.9"})

    assert r.status_code == 426
    assert "0.2.0" in r.json()["detail"]
    assert r.headers[CABECALHO_REQUEST_ID]


def test_desktop_atualizado_passa(cliente: TestClient) -> None:
    assert cliente.get("/health", headers={"X-App-Version": "desktop/0.2.0"}).status_code == 200


def test_sem_cabecalho_passa(cliente: TestClient) -> None:
    """Health check do Render e do UptimeRobot nao mandam versao."""
    assert cliente.get("/health").status_code == 200


def test_minimo_do_desktop_nao_vale_para_o_mobile(cliente: TestClient) -> None:
    assert cliente.get("/health", headers={"X-App-Version": "mobile/0.0.1"}).status_code == 200
