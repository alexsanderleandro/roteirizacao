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

from app.core.config import get_settings
from app.domain.motorista import codigo_do_acesso, formatar_codigo
from app.infrastructure.db import repo_motorista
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


EXPIRA = datetime.datetime(2026, 7, 19, 2, 59, 59, tzinfo=datetime.UTC)


@pytest.fixture(autouse=True)
def acessos(monkeypatch: pytest.MonkeyPatch) -> list:
    """Codigo do QR sem banco: guarda os acessos criados numa lista."""
    criados: list = []

    def _criar(_s, rota, segredo):
        acesso = SimpleNamespace(id=uuid.uuid4(), rota_id=rota.id, expira_em=EXPIRA)
        criados.append(acesso)
        return acesso, codigo_do_acesso(segredo, acesso.id)

    monkeypatch.setattr(repo_motorista, "acesso_vigente", lambda _s, _r: None)
    monkeypatch.setattr(repo_motorista, "criar_acesso", _criar)
    monkeypatch.setattr(repo_motorista, "revogar_acessos", lambda _s, _r: criados.clear())
    return criados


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
    monkeypatch.setattr(repo, "criar_rota", lambda session, dados, **_: (_rota_fake(), True))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 201
    assert r.json()["codigo"] == 42
    # O codigo do QR do manifesto vem junto, ja formatado para leitura.
    codigo = r.json()["acesso"]["codigo"]
    assert len(codigo) == 11 and codigo[5] == "-"


def test_reenviar_a_mesma_idempotency_key_devolve_200_sem_duplicar(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O repositorio decide 'ja existe' (criada=False); o router so reflete no status."""
    monkeypatch.setattr(repo, "criar_rota", lambda session, dados, **_: (_rota_fake(), False))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200
    assert r.json()["codigo"] == 42


def test_reenvio_devolve_o_mesmo_codigo_do_qr(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retry apos timeout: o manifesto impresso com a 1a resposta continua valendo."""
    vigente = SimpleNamespace(id=uuid.uuid4(), expira_em=EXPIRA)
    monkeypatch.setattr(repo_motorista, "acesso_vigente", lambda _s, _r: vigente)
    monkeypatch.setattr(repo, "criar_rota", lambda session, dados, **_: (_rota_fake(), False))

    r = cliente.post("/rotas", json=_payload(), headers={"Authorization": f"Bearer {token}"})

    esperado = formatar_codigo(codigo_do_acesso(get_settings().jwt_secret, vigente.id))
    assert r.json()["acesso"]["codigo"] == esperado


def test_gerar_novo_codigo_revoga_o_anterior(
    cliente: TestClient,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    licenciado_teste,
    acessos: list,
) -> None:
    rota = _rota_fake(tenant=SimpleNamespace(licenciado_id=licenciado_teste))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: rota)
    acessos.append("anterior")

    r = cliente.post(f"/rotas/{rota.id}/acesso", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 200
    assert "anterior" not in acessos  # revogar_acessos foi chamado antes de criar
    assert len(acessos) == 1


def test_novo_codigo_de_rota_encerrada_e_409(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    rota = _rota_fake(status="CONCLUIDA", tenant=SimpleNamespace(licenciado_id=licenciado_teste))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: rota)

    r = cliente.post(f"/rotas/{rota.id}/acesso", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 409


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
    monkeypatch.setattr(
        repo, "criar_rota", lambda s, d, **_: gravadas.append(d) or (_rota_fake(), True)
    )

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


# ------------------------------------------- rota repetida para a mesma carga


def _entrega_fake(status: str = "PENDENTE") -> SimpleNamespace:
    return SimpleNamespace(status=status)


def test_substituir_rota_nao_iniciada_cancela_junto(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    antiga = _rota_fake(
        tenant=SimpleNamespace(licenciado_id=licenciado_teste), entregas=[_entrega_fake()]
    )
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: antiga)
    recebido: dict = {}

    def _criar(session, dados, **kw):
        recebido.update(kw)
        return _rota_fake(), True

    monkeypatch.setattr(repo, "criar_rota", _criar)

    r = cliente.post(
        "/rotas",
        json=_payload(substitui=[str(antiga.id)]),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 201
    assert recebido["substituir"] == [antiga]


def test_substituir_rota_ja_iniciada_e_409_e_nada_e_gravado(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    antiga = _rota_fake(
        codigo=15,
        tenant=SimpleNamespace(licenciado_id=licenciado_teste),
        entregas=[_entrega_fake("CONCLUIDA"), _entrega_fake()],
    )
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: antiga)
    gravadas: list = []
    monkeypatch.setattr(repo, "criar_rota", lambda s, d, **_: gravadas.append(d))

    r = cliente.post(
        "/rotas",
        json=_payload(substitui=[str(antiga.id)]),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 409
    assert "rota 15" in r.json()["detail"].lower()
    assert gravadas == []


def test_substituir_rota_de_outro_licenciado_e_404(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    alheia = _rota_fake(tenant=SimpleNamespace(licenciado_id=uuid.uuid4()))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: alheia)

    r = cliente.post(
        "/rotas",
        json=_payload(substitui=[str(alheia.id)]),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 404


def test_reenvio_com_a_antiga_ja_cancelada_nao_falha(
    cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch, licenciado_teste
) -> None:
    """Retry apos timeout: a 1a tentativa ja cancelou a antiga e gravou a nova."""
    antiga = _rota_fake(status="CANCELADA", tenant=SimpleNamespace(licenciado_id=licenciado_teste))
    monkeypatch.setattr(repo, "obter_rota", lambda session, rota_id: antiga)
    recebido: dict = {}
    monkeypatch.setattr(
        repo, "criar_rota", lambda s, d, **kw: recebido.update(kw) or (_rota_fake(), False)
    )

    r = cliente.post(
        "/rotas",
        json=_payload(substitui=[str(antiga.id)]),
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    assert recebido["substituir"] == []


def test_rotas_por_origem(cliente: TestClient, token: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.presentation.schemas import OrigemRota

    rota = _rota_fake(codigo=15, entregas=[_entrega_fake("EM_ANDAMENTO")])
    chamadas: list = []

    def _consultar(session, **kw):
        chamadas.append(kw)
        return [(OrigemRota(cod_empresa=1, cod_carga=7413), [rota])]

    monkeypatch.setattr(repo, "rotas_por_origem", _consultar)

    r = cliente.post(
        "/rotas/por-origem",
        json={"banco_ref": "SRV/BANCO", "itens": [{"cod_empresa": 1, "cod_carga": 7413}]},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert r.status_code == 200
    (item,) = r.json()
    assert (item["cod_carga"], item["num_pedido"]) == (7413, "")
    assert item["rotas"][0]["codigo"] == 15
    assert item["rotas"][0]["iniciada"] is True
    assert chamadas[0]["banco_ref"] == "SRV/BANCO"


def test_rotas_por_origem_exige_token(cliente: TestClient) -> None:
    r = cliente.post("/rotas/por-origem", json={"banco_ref": "X", "itens": []})
    assert r.status_code in (401, 403)
