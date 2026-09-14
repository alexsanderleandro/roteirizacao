"""Request-id e handlers de erro globais (main.py).

Sem eles, um bug nao previsto vazava stack trace/mensagem de driver para quem
chamou, e nao havia como correlacionar "deu erro" no desktop com uma linha
especifica do log da API.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.infrastructure.db import repositories as repo
from app.main import CABECALHO_REQUEST_ID, app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(get_settings(), "app_api_key", CHAVE)
    # raise_server_exceptions=False: o handler de 500 ja converteu a excecao em
    # resposta (e e isso que estes testes verificam); o padrao do TestClient e
    # relancar mesmo assim, o que so faz sentido para depurar em desenvolvimento.
    return TestClient(app, raise_server_exceptions=False)


def test_toda_resposta_carrega_request_id(cliente: TestClient) -> None:
    r = cliente.get("/health")
    assert r.status_code == 200
    assert r.headers[CABECALHO_REQUEST_ID]


def test_request_id_informado_e_respeitado(cliente: TestClient) -> None:
    """Permite o desktop propagar o mesmo id numa cadeia de chamadas."""
    r = cliente.get("/health", headers={CABECALHO_REQUEST_ID: "meu-id-fixo"})
    assert r.headers[CABECALHO_REQUEST_ID] == "meu-id-fixo"


def test_erro_inesperado_vira_500_limpo_com_request_id(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um bug nao previsto no repositorio nao pode vazar stack trace pro cliente."""

    def _explode(session, dados):
        raise RuntimeError("bug nao previsto, mensagem interna sensivel")

    monkeypatch.setattr(repo, "resolver_tenant", _explode)
    token = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["access_token"]

    r = cliente.post(
        "/tenants/resolver",
        json={"banco_ref": "SRV/BANCO", "cod_empresa": 1},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 500
    corpo = r.json()
    assert "bug nao previsto" not in corpo["detail"]
    assert corpo["request_id"]
    assert r.headers[CABECALHO_REQUEST_ID] == corpo["request_id"]


def test_conflito_de_integridade_vira_409(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Uma UniqueConstraint furando a janela de retry vira 409, nao 500 cru."""

    def _explode(session, dados):
        raise IntegrityError("insert", {}, Exception("duplicate key"))

    monkeypatch.setattr(repo, "resolver_tenant", _explode)
    token = cliente.post("/auth/estacao", json={"chave": CHAVE}).json()["access_token"]

    r = cliente.post(
        "/tenants/resolver",
        json={"banco_ref": "SRV/BANCO", "cod_empresa": 1},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 409


def test_http_exception_nao_e_engolida_pelo_handler_generico(cliente: TestClient) -> None:
    """404/401/422 continuam com seu proprio status, nao viram 500."""
    r = cliente.post("/auth/estacao", json={"chave": "chute"})
    assert r.status_code == 401
