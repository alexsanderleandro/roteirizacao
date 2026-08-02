"""Autenticacao da estacao (instalacao do Desktop) por chave de aplicacao.

A pessoa e autenticada no ERP do cliente, que a API nao alcanca. Esta chave
autentica a **instalacao**, nao o operador.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.infrastructure.security import decodificar_token
from app.main import app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_api_key", CHAVE)
    return TestClient(app)


@pytest.fixture
def cliente_sem_chave(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_api_key", "")
    return TestClient(app)


def test_chave_correta_emite_token(cliente: TestClient) -> None:
    r = cliente.post(
        "/auth/estacao",
        json={"chave": CHAVE, "estacao": "PDV-01", "usuario": "alex"},
    )

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["token_type"] == "bearer"

    payload = decodificar_token(corpo["access_token"])
    assert payload["sub"] == "estacao:PDV-01"
    assert payload["perfil"] == "OPERADOR"
    # usuario viaja so para rastreabilidade no log; nao e credencial
    assert payload["usuario"] == "alex"


def test_chave_errada_e_recusada(cliente: TestClient) -> None:
    r = cliente.post("/auth/estacao", json={"chave": "chute", "estacao": "PDV-01"})

    assert r.status_code == 401


def test_chave_vazia_e_recusada(cliente: TestClient) -> None:
    r = cliente.post("/auth/estacao", json={"chave": "", "estacao": "PDV-01"})

    assert r.status_code == 401


def test_api_sem_chave_configurada_nega_tudo(cliente_sem_chave: TestClient) -> None:
    """Esquecer de configurar nao pode virar porta aberta."""
    r = cliente_sem_chave.post("/auth/estacao", json={"chave": "", "estacao": "PDV-01"})

    assert r.status_code == 503
    assert "nao configurada" in r.json()["detail"]


def test_geocode_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/geocode", json={"enderecos": [{"endereco": "RUA X"}]})

    assert r.status_code in (401, 403)


def test_token_da_estacao_abre_o_geocode(cliente: TestClient, monkeypatch) -> None:
    """O token de estacao tem perfil OPERADOR e passa no exigir_perfil."""
    token = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["access_token"]

    # Nao queremos rede nem banco aqui: so provar que a autorizacao passou.
    # Um endereco vazio faz o schema recusar com 422, que ja e "passou do auth".
    r = cliente.post(
        "/geocode",
        json={"enderecos": []},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 422  # validacao do corpo, nao 401/403


def test_tenants_resolver_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/tenants/resolver", json={"banco_ref": "SRV/BANCO", "cod_empresa": 1})

    assert r.status_code in (401, 403)
