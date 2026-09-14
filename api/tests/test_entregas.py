"""PATCH /entregas/{id}/status: autorizacao, 404 e transicao de status.

Sem banco real (mesma razao de test_rotas.py) — o historico gravado por
``atualizar_status_entrega`` e conferido ao vivo contra o Neon.
"""

from __future__ import annotations

import datetime
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.infrastructure.db import repositories as repo
from app.main import app

CHAVE = "chave-de-teste-bem-longa-para-nao-colidir"


@pytest.fixture
def cliente(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(get_settings(), "app_api_key", CHAVE)
    return TestClient(app)


@pytest.fixture
def token(cliente: TestClient) -> str:
    r = cliente.post("/auth/estacao", json={"chave": CHAVE, "estacao": "PDV-01"})
    return r.json()["access_token"]


def _entrega_fake(**extra) -> SimpleNamespace:
    base = {
        "id": uuid.uuid4(),
        "rota_id": uuid.uuid4(),
        "sequencia": 1,
        "sequencia_original": 1,
        "cod_carga": 1,
        "cod_empresa": 3,
        "numero_nota": "100",
        "num_pedido": "PED1",
        "nfe_tipo_serie": 12,
        "nfe_chave_acesso": "chave-nfe",
        "cep": "21042000",
        "endereco": "AVENIDA X",
        "numero_end": "555",
        "latitude": -22.86,
        "longitude": -43.24,
        "geo_accuracy": "RUA",
        "geo_provider": "nominatim",
        "status": "EM_ANDAMENTO",
        "criado_em": datetime.datetime.now(tz=datetime.UTC),
    }
    base.update(extra)
    return SimpleNamespace(**base)


def test_atualizar_status_exige_token(cliente: TestClient) -> None:
    r = cliente.patch(f"/entregas/{uuid.uuid4()}/status", json={"status": "CONCLUIDA"})
    assert r.status_code in (401, 403)


def test_entrega_inexistente_e_404(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo, "obter_entrega", lambda session, entrega_id: None)

    r = cliente.patch(
        f"/entregas/{uuid.uuid4()}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 404


def test_atualizar_status_devolve_entrega_atualizada(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entrega_id = uuid.uuid4()
    monkeypatch.setattr(repo, "obter_entrega", lambda session, eid: _entrega_fake(id=entrega_id))
    monkeypatch.setattr(
        repo,
        "atualizar_status_entrega",
        lambda session, entrega, **kw: _entrega_fake(id=entrega_id, status=kw["status"]),
    )

    r = cliente.patch(
        f"/entregas/{entrega_id}/status",
        json={"status": "CONCLUIDA", "latitude": -22.86, "longitude": -43.24},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    corpo = r.json()
    assert corpo["id"] == str(entrega_id)
    assert corpo["status"] == "CONCLUIDA"
