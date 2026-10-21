"""Autenticacao da estacao (instalacao do Desktop) por chave de estacao.

A pessoa e autenticada no ERP do cliente, que a API nao alcanca. A chave
autentica a **instalacao** e pertence a um licenciado: o token so enxerga os
tenants dele. Sem banco: o ``conftest`` faz a chave de teste valer como ativa.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db import repositories as repo
from app.infrastructure.security import criar_refresh_token, decodificar_token
from app.main import app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente() -> TestClient:
    return TestClient(app)


def test_chave_valida_emite_token_com_escopo_do_licenciado(
    cliente: TestClient, licenciado_teste: uuid.UUID
) -> None:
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
    assert payload["licenciado_id"] == str(licenciado_teste)
    # usuario viaja so para rastreabilidade no log; nao e credencial
    assert payload["usuario"] == "alex"


def test_chave_errada_e_recusada(cliente: TestClient) -> None:
    r = cliente.post("/auth/estacao", json={"chave": "chute", "estacao": "PDV-01"})

    assert r.status_code == 401


def test_chave_vazia_e_recusada(cliente: TestClient) -> None:
    r = cliente.post("/auth/estacao", json={"chave": "", "estacao": "PDV-01"})

    assert r.status_code == 401


def test_uso_da_chave_e_registrado(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """``ultimo_uso_em`` mostra na CLI qual estacao esta viva antes de revogar."""
    usos: list = []
    monkeypatch.setattr(repo, "registrar_uso_chave", lambda _s, chave: usos.append(chave))

    cliente.post("/auth/estacao", json={"chave": CHAVE})

    assert len(usos) == 1


def test_refresh_mantem_o_escopo(cliente: TestClient, licenciado_teste: uuid.UUID) -> None:
    refresh = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["refresh_token"]

    r = cliente.post("/auth/refresh", json={"refresh_token": refresh})

    assert r.status_code == 200
    payload = decodificar_token(r.json()["access_token"])
    assert payload["licenciado_id"] == str(licenciado_teste)


def test_refresh_de_chave_revogada_e_recusado(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem a reconferencia, a estacao revogada seguiria 30 dias com o refresh antigo."""
    refresh = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["refresh_token"]
    monkeypatch.setattr(repo, "chave_esta_ativa", lambda _s, _cid: False)

    r = cliente.post("/auth/refresh", json={"refresh_token": refresh})

    assert r.status_code == 401


def test_refresh_de_motorista_inativo_e_recusado(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    refresh = criar_refresh_token(str(uuid.uuid4()), perfil="MOTORISTA")
    monkeypatch.setattr(repo, "motorista_esta_ativo", lambda _s, _mid: False)

    r = cliente.post("/auth/refresh", json={"refresh_token": refresh})

    assert r.status_code == 401


def test_geocode_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/geocode", json={"enderecos": [{"endereco": "RUA X"}]})

    assert r.status_code in (401, 403)


def test_token_da_estacao_abre_o_geocode(cliente: TestClient) -> None:
    """O token de estacao tem perfil OPERADOR e passa no exigir_perfil."""
    token = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["access_token"]

    # Nao queremos rede nem banco aqui: so provar que a autorizacao passou.
    # Uma lista vazia faz o schema recusar com 422, que ja e "passou do auth".
    r = cliente.post(
        "/geocode",
        json={"enderecos": []},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 422  # validacao do corpo, nao 401/403


def test_tenants_resolver_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/tenants/resolver", json={"banco_ref": "SRV/BANCO", "cod_empresa": 1})

    assert r.status_code in (401, 403)
