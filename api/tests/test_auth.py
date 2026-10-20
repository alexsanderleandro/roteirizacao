"""Endpoints /auth/*: login sem senha removido e limite contra forca bruta."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(get_settings(), "app_api_key", CHAVE)
    return TestClient(app)


def test_login_do_painel_sem_senha_nao_existe(cliente: TestClient) -> None:
    """Emitia token (ate ADMIN) so pelo nome de login. Nao pode voltar."""
    r = cliente.post("/auth/login", json={"login": "admin"})
    assert r.status_code == 404


def test_excesso_de_tentativas_e_429(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth", "3/minute")

    respostas = [
        cliente.post("/auth/estacao", json={"chave": "chute", "estacao": "PDV-01"})
        for _ in range(4)
    ]

    assert [r.status_code for r in respostas[:3]] == [401, 401, 401]
    bloqueada = respostas[3]
    assert bloqueada.status_code == 429
    assert bloqueada.headers["Retry-After"] == "60"
    assert "Aguarde" in bloqueada.json()["detail"]


def test_limite_vale_tambem_para_login_do_motorista(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth", "1/minute")

    # Sem senha a resposta e 401 antes de tocar no banco.
    primeira = cliente.post("/auth/motorista/login", json={"login": "x"})
    segunda = cliente.post("/auth/motorista/login", json={"login": "x"})

    assert primeira.status_code == 401
    assert segunda.status_code == 429
