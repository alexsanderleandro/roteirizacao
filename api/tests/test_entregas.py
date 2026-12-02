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


#: Mesmo licenciado da chave de teste (conftest): a entrega e "da estacao".
_DA_ESTACAO = SimpleNamespace(
    motorista_id=None,
    tenant=SimpleNamespace(licenciado_id=uuid.UUID("11111111-1111-4111-8111-111111111111")),
)


def _entrega_fake(**extra) -> SimpleNamespace:
    base = {
        "rota": _DA_ESTACAO,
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


def _token(perfil: str, subject: str = "alguem") -> str:
    from app.infrastructure.security import criar_access_token

    return criar_access_token(subject, perfil=perfil)


def _registrar_gravacao(monkeypatch: pytest.MonkeyPatch, entrega: SimpleNamespace) -> list[dict]:
    """Troca a gravacao por um fake que anota os argumentos recebidos."""
    chamadas: list[dict] = []

    def _gravar(session, alvo, **kw):
        chamadas.append(kw)
        alvo.status = kw["status"]
        return alvo

    monkeypatch.setattr(repo, "obter_entrega", lambda session, eid: entrega)
    monkeypatch.setattr(repo, "atualizar_status_entrega", _gravar)
    return chamadas


def test_perfil_desconhecido_e_403(cliente: TestClient) -> None:
    r = cliente.patch(
        f"/entregas/{uuid.uuid4()}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {_token('VISITANTE')}"},
    )
    assert r.status_code == 403


def test_motorista_altera_entrega_da_propria_rota(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    motorista_id = uuid.uuid4()
    entrega = _entrega_fake(status="PENDENTE", rota=SimpleNamespace(motorista_id=motorista_id))
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "CONCLUIDA", "origem": "PAINEL"},
        headers={"Authorization": f"Bearer {_token('MOTORISTA', str(motorista_id))}"},
    )

    assert r.status_code == 200
    # O corpo pediu PAINEL, mas o token e de motorista: a origem gravada e MOBILE.
    assert chamadas[0]["origem"] == "MOBILE"


def test_motorista_nao_enxerga_entrega_de_outra_rota(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    entrega = _entrega_fake(status="PENDENTE", rota=SimpleNamespace(motorista_id=uuid.uuid4()))
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {_token('MOTORISTA', str(uuid.uuid4()))}"},
    )

    assert r.status_code == 404
    assert chamadas == []


def test_painel_nao_enxerga_entrega_de_outro_licenciado(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    outra = SimpleNamespace(motorista_id=None, tenant=SimpleNamespace(licenciado_id=uuid.uuid4()))
    entrega = _entrega_fake(status="PENDENTE", rota=outra)
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 404
    assert chamadas == []


def test_painel_grava_origem_painel(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entrega = _entrega_fake(status="EM_ANDAMENTO")
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "CANCELADA", "observacao": "cliente fechado"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    assert chamadas[0]["origem"] == "PAINEL"


def test_transicao_invalida_e_409(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entrega = _entrega_fake(status="CONCLUIDA")
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "PENDENTE"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 409
    assert "CONCLUIDA" in r.json()["detail"]
    assert chamadas == []


def test_reenvio_do_mesmo_status_nao_duplica_historico(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    entrega = _entrega_fake(status="CONCLUIDA")
    chamadas = _registrar_gravacao(monkeypatch, entrega)

    r = cliente.patch(
        f"/entregas/{entrega.id}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    assert r.json()["status"] == "CONCLUIDA"
    assert chamadas == []
