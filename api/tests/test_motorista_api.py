"""App do motorista sem banco: autenticacao, renovacao, bloqueios e manutencao.

O fluxo completo (QR -> rota -> conclusao -> painel) roda contra um PostGIS de
verdade em tests/integracao, no CI.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.infrastructure.db import repo_motorista
from app.infrastructure.security import (
    criar_access_token,
    criar_refresh_token,
    decodificar_token,
)
from app.main import app

ROTA_ID = str(uuid.uuid4())
SESSAO_ID = str(uuid.uuid4())


@pytest.fixture
def cliente() -> TestClient:
    return TestClient(app)


def _token_do_app(**extra: str) -> str:
    claims = {"rota_id": ROTA_ID, "sessao_id": SESSAO_ID, **extra}
    return criar_access_token(f"sessao:{SESSAO_ID}", perfil="MOTORISTA", **claims)


def _cabecalho(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Idempotency-Key": "chave-da-acao-0001"}


# ------------------------------------------------------------------- acesso


def test_codigo_mal_formado_e_recusado_sem_consultar_o_banco(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    consultas: list = []
    monkeypatch.setattr(repo_motorista, "obter_acesso_por_hash", lambda *a: consultas.append(a))

    r = cliente.post(
        "/motorista/acesso",
        json={"codigo": "K7M2Q", "aparelho": {"id": "a1", "plataforma": "ANDROID"}},
    )

    assert r.status_code == 401
    assert consultas == []


def test_codigo_desconhecido_e_401(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(repo_motorista, "obter_acesso_por_hash", lambda _s, _h: None)

    r = cliente.post(
        "/motorista/acesso",
        json={"codigo": "K7M2Q-9XDTA", "aparelho": {"id": "a1", "plataforma": "IOS"}},
    )

    assert r.status_code == 401
    assert "manifesto" in r.json()["detail"]


def test_acesso_tem_limite_de_tentativas(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "rate_limit_auth", "2/minute")
    monkeypatch.setattr(repo_motorista, "obter_acesso_por_hash", lambda _s, _h: None)
    corpo = {"codigo": "K7M2Q-9XDTA", "aparelho": {"id": "a1", "plataforma": "ANDROID"}}

    codigos = [cliente.post("/motorista/acesso", json=corpo).status_code for _ in range(3)]

    assert codigos == [401, 401, 429]


# ------------------------------------------------------------------- sessao


def test_sessao_encerrada_recebe_401(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Desktop gerou QR novo: o aparelho antigo para na proxima chamada."""
    monkeypatch.setattr(repo_motorista, "obter_sessao", lambda _s, _id: None)

    r = cliente.get("/motorista/rota", headers=_cabecalho(_token_do_app()))

    assert r.status_code == 401
    assert "QR novo" in r.json()["detail"]


def test_token_da_estacao_nao_abre_o_app(cliente: TestClient) -> None:
    estacao = criar_access_token("estacao:PDV-01", perfil="OPERADOR", licenciado_id=ROTA_ID)

    r = cliente.get("/motorista/rota", headers=_cabecalho(estacao))

    assert r.status_code == 403


def _sessao_valida(rota: object = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.UUID(SESSAO_ID),
        rota_id=uuid.UUID(ROTA_ID),
        revogada_em=None,
        acesso=SimpleNamespace(revogado_em=None),
        ultimo_contato_em=repo_motorista.agora(),
        rota=rota,
    )


def test_acao_sem_chave_de_idempotencia_e_recusada(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem a chave, um reenvio da fila offline gravaria duas vezes."""
    monkeypatch.setattr(repo_motorista, "obter_sessao", lambda _s, _id: _sessao_valida())
    r = cliente.post(
        "/motorista/rota/iniciar", headers={"Authorization": f"Bearer {_token_do_app()}"}
    )

    assert r.status_code == 422


def test_resposta_guardada_e_devolvida_sem_executar_de_novo(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sessao = _sessao_valida(rota=None)  # se o endpoint executasse de novo, quebraria aqui
    guardada = SimpleNamespace(status_code=200, resposta={"id": ROTA_ID, "status": "EM_ANDAMENTO"})
    monkeypatch.setattr(repo_motorista, "obter_sessao", lambda _s, _id: sessao)
    monkeypatch.setattr(repo_motorista, "resposta_guardada", lambda _s, _sid, _c: guardada)

    r = cliente.post("/motorista/rota/iniciar", headers=_cabecalho(_token_do_app()))

    assert r.status_code == 200
    assert r.json() == {"id": ROTA_ID, "status": "EM_ANDAMENTO"}


# ------------------------------------------------------------------- renovacao


def test_refresh_do_app_mantem_rota_e_sessao(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo_motorista, "sessao_pode_renovar", lambda _s, _id: True)
    refresh = criar_refresh_token(
        f"sessao:{SESSAO_ID}", perfil="MOTORISTA", rota_id=ROTA_ID, sessao_id=SESSAO_ID
    )

    r = cliente.post("/auth/refresh", json={"refresh_token": refresh})

    assert r.status_code == 200
    payload = decodificar_token(r.json()["access_token"])
    assert payload["rota_id"] == ROTA_ID
    assert payload["sessao_id"] == SESSAO_ID


def test_refresh_do_app_com_rota_encerrada_e_401(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo_motorista, "sessao_pode_renovar", lambda _s, _id: False)
    refresh = criar_refresh_token(
        f"sessao:{SESSAO_ID}", perfil="MOTORISTA", rota_id=ROTA_ID, sessao_id=SESSAO_ID
    )

    r = cliente.post("/auth/refresh", json={"refresh_token": refresh})

    assert r.status_code == 401


# ------------------------------------------------------------------- bloqueios


def test_app_pelo_qr_nao_conclui_entrega_pelo_patch_generico(cliente: TestClient) -> None:
    """Por ali ele concluiria sem foto nem assinatura."""
    r = cliente.patch(
        f"/entregas/{uuid.uuid4()}/status",
        json={"status": "CONCLUIDA"},
        headers={"Authorization": f"Bearer {_token_do_app()}"},
    )

    assert r.status_code == 403


# ------------------------------------------------------------------- manutencao


def test_manutencao_desligada_sem_chave(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "admin_chave", "")
    assert cliente.post("/admin/manutencao", headers={"X-Admin-Chave": "x"}).status_code == 503


def test_manutencao_com_chave_errada(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "admin_chave", "chave-certa")
    assert cliente.post("/admin/manutencao", headers={"X-Admin-Chave": "x"}).status_code == 401


def test_manutencao_apaga_conforme_os_prazos(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "admin_chave", "chave-certa")
    cortes: dict = {}
    monkeypatch.setattr(
        repo_motorista, "apagar_posicoes_antigas", lambda _s, antes: cortes.update(gps=antes) or 7
    )
    monkeypatch.setattr(
        repo_motorista, "apagar_respostas_antigas", lambda _s, antes: cortes.update(idem=antes) or 3
    )

    r = cliente.post("/admin/manutencao", headers={"X-Admin-Chave": "chave-certa"})

    assert r.json() == {"posicoes_apagadas": 7, "respostas_apagadas": 3}
    agora = repo_motorista.agora()
    assert 59 <= (agora - cortes["gps"]).days <= 60  # decisao D6: 60 dias
    assert 6 <= (agora - cortes["idem"]).days <= 7
