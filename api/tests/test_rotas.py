"""POST/GET /rotas: autorizacao, serializacao e idempotencia.

Sem banco real de proposito (ver AUDITORIA-FASE0.md e o README): persistencia e
validada ao vivo contra o Neon. Aqui o repositorio e substituido por um fake —
o que se testa e o contrato HTTP (quem pode chamar, o formato da resposta, o
codigo de status da repeticao idempotente), nao o SQL.
"""

from __future__ import annotations

import datetime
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


@pytest.fixture(autouse=True)
def _tenants_do_licenciado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Por padrao o tenant do payload e da estacao; os testes de escopo trocam isto."""
    monkeypatch.setattr(repo, "tenant_do_licenciado", lambda _s, _t, _l: True)


def _rota_fake(**extra) -> SimpleNamespace:
    base = {
        "id": uuid.uuid4(),
        "tenant_id": uuid.uuid4(),
        "codigo": 42,
        "placa_veiculo": "ABC1D23",
        "transportador_nome": "TRANSPORTADORA X",
        "motorista_id": None,
        "data_abertura": datetime.date(2026, 7, 16),
        "status": "ROTA_GERADA",
        "distancia_total_m": None,
        "tempo_estimado_s": None,
        "criado_por": None,
        "criado_por_nome": "Alex",
        "estacao": "SRV/BANCO",
        "criado_em": datetime.datetime.now(tz=datetime.UTC),
        "entregas": [],
    }
    base.update(extra)
    return SimpleNamespace(**base)


def _payload(**extra) -> dict:
    base = {
        "tenant_id": str(uuid.uuid4()),
        "placa_veiculo": "ABC1D23",
        "transportador_nome": "TRANSPORTADORA X",
        "data_abertura": "2026-07-16",
        "criado_por_nome": "Alex",
        "estacao": "SRV/BANCO",
        "idempotency_key": "chave-fixa-de-teste",
        "entregas": [],
    }
    base.update(extra)
    return base


def test_criar_rota_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/rotas", json=_payload())
    assert r.status_code in (401, 403)


def test_criar_rota_nova_devolve_201(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo, "criar_rota", lambda session, dados: (_rota_fake(), True))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 201
    assert r.json()["codigo"] == 42


def test_reenviar_a_mesma_idempotency_key_devolve_200_sem_duplicar(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O repositorio decide 'ja existe' (criada=False); o router so reflete no status."""
    monkeypatch.setattr(repo, "criar_rota", lambda session, dados: (_rota_fake(), False))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200
    assert r.json()["codigo"] == 42


def test_listar_rotas_exige_token(cliente: TestClient) -> None:
    r = cliente.get("/rotas")
    assert r.status_code in (401, 403)


def test_listar_rotas(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    rotas = [_rota_fake(), _rota_fake(codigo=43)]
    filtros: list[dict] = []
    monkeypatch.setattr(repo, "listar_rotas", lambda session, **kw: filtros.append(kw) or rotas)

    r = cliente.get("/rotas", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200
    assert [item["codigo"] for item in r.json()] == [42, 43]
    # A listagem e sempre recortada pelo licenciado da estacao.
    assert filtros[0]["licenciado_id"] == licenciado_teste


def test_criar_rota_em_tenant_de_outro_licenciado_e_404(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    gravadas: list = []
    monkeypatch.setattr(repo, "tenant_do_licenciado", lambda _s, _t, _l: False)
    monkeypatch.setattr(repo, "criar_rota", lambda s, d: gravadas.append(d) or (_rota_fake(), True))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 404
    assert gravadas == []


def test_obter_rota_do_proprio_licenciado(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    rota = _rota_fake(tenant=SimpleNamespace(licenciado_id=licenciado_teste))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: rota)

    r = cliente.get(f"/rotas/{rota.id}", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200


def test_rota_de_outro_licenciado_e_404(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    rota = _rota_fake(tenant=SimpleNamespace(licenciado_id=uuid.uuid4()))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: rota)

    r = cliente.get(f"/rotas/{rota.id}", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 404


def test_token_sem_licenciado_e_recusado(cliente: TestClient) -> None:
    """Token de estacao anterior a migracao 0005: o desktop reautentica no 401."""
    from app.infrastructure.security import criar_access_token

    antigo = criar_access_token("estacao:PDV-01", perfil="OPERADOR")

    r = cliente.get("/rotas", headers={"Authorization": f"Bearer {antigo}"})

    assert r.status_code == 401


def test_obter_rota_inexistente_e_404(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: None)

    r = cliente.get(f"/rotas/{uuid.uuid4()}", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 404
