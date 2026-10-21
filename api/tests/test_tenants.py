"""POST /tenants/resolver: autorizacao e formato da resposta.

Sem banco real (mesma razao de test_rotas.py) — a idempotencia de verdade
(mesmo par banco_ref+cod_empresa sempre devolve o mesmo id) e regra do
repositorio e ja e coberta ao vivo contra o Neon; aqui o que importa e o
contrato HTTP.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.infrastructure.db import repositories as repo
from app.main import app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    return TestClient(app)


@pytest.fixture
def token(cliente: TestClient) -> str:
    r = cliente.post("/auth/estacao", json={"chave": CHAVE, "estacao": "PDV-01"})
    return r.json()["access_token"]


def test_resolver_tenant_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/tenants/resolver", json={"banco_ref": "SRV/BANCO", "cod_empresa": 1})
    assert r.status_code in (401, 403)


def test_resolver_tenant_devolve_id(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    tenant_id = uuid.uuid4()
    recebidos: list = []
    monkeypatch.setattr(
        repo,
        "resolver_tenant",
        lambda session, dados, licenciado_id: (
            recebidos.append(licenciado_id)
            or SimpleNamespace(
                id=tenant_id,
                banco_ref=dados.banco_ref,
                cod_empresa=dados.cod_empresa,
                nome_empresa=dados.nome_empresa,
                ativo=True,
            )
        ),
    )

    r = cliente.post(
        "/tenants/resolver",
        json={"banco_ref": "SRV/PEDREIRA", "cod_empresa": 3, "nome_empresa": "PEDREIRA LTDA"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["id"] == str(tenant_id)
    assert corpo["banco_ref"] == "SRV/PEDREIRA"
    assert corpo["cod_empresa"] == 3
    # O tenant nasce (ou e buscado) dentro do licenciado da estacao.
    assert recebidos == [licenciado_teste]
