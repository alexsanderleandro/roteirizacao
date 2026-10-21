"""Um dia de entrega de ponta a ponta contra PostgreSQL+PostGIS de verdade.

Roda no CI (job de migracoes), com ``INTEGRACAO=1`` e ``DATABASE_URL`` de um
banco migrado ate a ultima revisao. Localmente fica pulado: o que se testa aqui
e justamente o SQL (enums, PostGIS, transacoes), que nenhum fake cobre.
"""

from __future__ import annotations

import datetime
import os
import uuid

import pytest
from fastapi.testclient import TestClient

pytestmark = [
    pytest.mark.integracao,
    pytest.mark.skipif(
        os.environ.get("INTEGRACAO") != "1", reason="precisa de PostGIS migrado (roda no CI)"
    ),
]


@pytest.fixture(scope="module")
def cliente() -> TestClient:
    from app.main import app

    return TestClient(app)


def _estacao_nova(cliente: TestClient) -> dict[str, str]:
    """Licenciado e chave reais; devolve o cabecalho com o token da estacao."""
    from app.infrastructure.db import repositories as repo
    from app.infrastructure.db.base import SessionLocal
    from app.infrastructure.security import gerar_chave_estacao, hash_chave, prefixo_da_chave

    chave = gerar_chave_estacao()
    with SessionLocal() as session:
        licenciado = repo.criar_licenciado(session, f"Integracao {uuid.uuid4().hex[:8]}")
        repo.criar_chave(session, licenciado, "PDV-CI", hash_chave(chave), prefixo_da_chave(chave))
    r = cliente.post("/auth/estacao", json={"chave": chave, "estacao": "PDV-CI"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _criar_rota(cliente: TestClient, estacao: dict[str, str]) -> tuple[dict, dict, str]:
    tenant = cliente.post(
        "/tenants/resolver",
        json={
            "banco_ref": f"CI/{uuid.uuid4().hex[:6]}",
            "cod_empresa": 1,
            "nome_empresa": "EMPRESA CI",
        },
        headers=estacao,
    )
    assert tenant.status_code == 200, tenant.text
    hoje = datetime.date.today().isoformat()
    comum = {"cod_carga": 1, "cod_empresa": 1, "cep": "21042000", "uf": "RJ"}
    parada_1 = {
        **comum,
        "sequencia": 1,
        "cliente_nome": "CLIENTE A",
        "endereco": "AVENIDA X",
        "numero_end": "555",
        "bairro": "MARE",
        "cidade": "RIO DE JANEIRO",
        "latitude": -22.8612,
        "longitude": -43.2431,
        "geo_accuracy": "RUA",
    }
    payload = {
        "tenant_id": tenant.json()["id"],
        "placa_veiculo": "CIT1A23",
        "transportador_nome": "TRANSPORTADORA CI",
        "data_abertura": hoje,
        "idempotency_key": uuid.uuid4().hex,
        "raio_base_m": 100,
        "entregas": [
            {**parada_1, "numero_nota": "100", "peso_kg": 1000.0},
            {**parada_1, "numero_nota": "101", "peso_kg": 840.5},
            {
                **comum,
                "sequencia": 2,
                "numero_nota": "102",
                "cliente_nome": "CLIENTE B",
                "endereco": "RUA Y",
                "numero_end": "10",
                "bairro": "CENTRO",
                "cidade": "RIO DE JANEIRO",
                "latitude": -22.9000,
                "longitude": -43.2000,
                "geo_accuracy": "MANUAL",
                "peso_kg": 50.0,
            },
        ],
    }
    r = cliente.post("/rotas", json=payload, headers=estacao)
    assert r.status_code == 201, r.text
    return r.json(), payload, hoje


def test_dia_de_entrega_completo(cliente: TestClient) -> None:
    estacao = _estacao_nova(cliente)
    rota, payload, hoje = _criar_rota(cliente, estacao)
    codigo = rota["acesso"]["codigo"]
    assert sorted(e["raio_m"] for e in rota["entregas"]) == [100, 300, 300]

    # Reenvio apos timeout: mesma rota, mesmo codigo de QR.
    repetida = cliente.post("/rotas", json=payload, headers=estacao)
    assert repetida.status_code == 200
    assert repetida.json()["acesso"]["codigo"] == codigo

    # ---- o motorista escaneia o QR
    r = cliente.post(
        "/motorista/acesso",
        json={
            "codigo": f"RTZ:{codigo}",
            "aparelho": {
                "id": "ci-1",
                "plataforma": "ANDROID",
                "modelo": "CI",
                "versao_app": "1.0",
            },
            "motorista": {"nome": "Motorista CI"},
        },
    )
    assert r.status_code == 200, r.text
    tokens = r.json()
    app_h = {"Authorization": f"Bearer {tokens['access_token']}"}

    def com_chave(chave: str) -> dict[str, str]:
        return {**app_h, "Idempotency-Key": f"{chave}-{rota['id'][:8]}"}

    minha = cliente.get("/motorista/rota", headers=app_h).json()
    assert [p["sequencia"] for p in minha["paradas"]] == [1, 2]
    p1, p2 = minha["paradas"]
    assert [e["nota"] for e in p1["entregas"]] == ["100", "101"]
    assert p1["raio_m"] == 300 and p1["peso_kg"] == 1840.5
    assert p1["endereco"] == "AVENIDA X, 555"
    assert minha["deposito"]["nome"] == "EMPRESA CI"

    # ---- inicia (e o reenvio devolve a mesma resposta)
    iniciar = cliente.post("/motorista/rota/iniciar", headers=com_chave("iniciar"))
    assert iniciar.json()["status"] == "EM_ANDAMENTO"
    assert cliente.post("/motorista/rota/iniciar", headers=com_chave("iniciar")).json() == (
        iniciar.json()
    )

    # ---- GPS: um ponto a cada 30 s
    t0 = datetime.datetime.now(tz=datetime.UTC).replace(microsecond=0)

    def ponto(segundos: int) -> dict:
        quando = t0 + datetime.timedelta(seconds=segundos)
        return {
            "latitude": -22.86,
            "longitude": -43.24,
            "precisao_m": 8,
            "capturado_em": quando.isoformat(),
        }

    r = cliente.post(
        "/motorista/telemetria", json={"posicoes": [ponto(0), ponto(10), ponto(20)]}, headers=app_h
    )
    assert r.json() == {"aceitas": 1, "descartadas": 2}
    r = cliente.post("/motorista/telemetria", json={"posicoes": [ponto(40)]}, headers=app_h)
    assert r.json() == {"aceitas": 1, "descartadas": 0}

    # ---- parada 1: chegada e conclusao com foto e assinatura
    chegada = cliente.post(
        "/motorista/paradas/1/chegada",
        json={"latitude": -22.8609, "longitude": -43.2437, "capturado_em": t0.isoformat()},
        headers=com_chave("chegada-1"),
    )
    assert chegada.status_code == 200, chegada.text
    assert chegada.json()["dentro_do_raio"] is True

    foto, assinatura = str(uuid.uuid4()), str(uuid.uuid4())
    concluir = {
        "recebedor": {"nome": "Recebedor CI"},
        "comprovantes": [{"id": foto, "tipo": "FOTO"}],
        "latitude": -22.8610,
        "longitude": -43.2433,
        "capturado_em": t0.isoformat(),
    }
    sem_assinatura = cliente.post(
        "/motorista/paradas/1/concluir", json=concluir, headers=com_chave("concluir-0")
    )
    assert sem_assinatura.status_code == 422
    concluir["comprovantes"].append({"id": assinatura, "tipo": "ASSINATURA"})
    r = cliente.post(
        "/motorista/paradas/1/concluir", json=concluir, headers=com_chave("concluir-1")
    )
    assert r.status_code == 200, r.text
    assert {e["status"] for e in r.json()["entregas"]} == {"CONCLUIDA"}

    # ---- parada 2: ausente (continua pendente), finalizar recusa, depois recusada
    nota_102 = p2["entregas"][0]["id"]
    r = cliente.post(
        f"/motorista/entregas/{nota_102}/ocorrencia",
        json={"motivo": "CLIENTE_AUSENTE", "capturado_em": t0.isoformat()},
        headers=com_chave("ocorrencia-1"),
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PENDENTE"

    r = cliente.post("/motorista/rota/finalizar", headers=com_chave("finalizar-1"))
    assert r.status_code == 409
    assert r.json()["detail"]["paradas_pendentes"] == [2]

    r = cliente.post(
        f"/motorista/entregas/{nota_102}/ocorrencia",
        json={
            "motivo": "RECUSADA",
            "observacao": "cliente recusou",
            "capturado_em": t0.isoformat(),
        },
        headers=com_chave("ocorrencia-2"),
    )
    assert r.json()["status"] == "NAO_ENTREGUE"

    r = cliente.post("/motorista/rota/finalizar", headers=com_chave("finalizar-2"))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "CONCLUIDA"

    # ---- depois do fim
    r = cliente.post("/motorista/telemetria", json={"posicoes": [ponto(200)]}, headers=app_h)
    assert r.json() == {"aceitas": 0, "descartadas": 1}
    assert (
        cliente.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )
    assert cliente.post(f"/rotas/{rota['id']}/acesso", headers=estacao).status_code == 409
    envio = cliente.post(
        f"/motorista/comprovantes/{foto}/envio",
        json={
            "tipo": "FOTO",
            "content_type": "image/jpeg",
            "tamanho_bytes": 1000,
            "sha256": "0" * 64,
        },
        headers=app_h,
    )
    assert envio.status_code == 503  # bucket nao configurado no CI

    # ---- painel do desktop
    painel = cliente.get(f"/painel/rotas?data={hoje}", headers=estacao)
    assert painel.status_code == 200, painel.text
    resumo = next(item for item in painel.json() if item["id"] == rota["id"])
    assert resumo["status"] == "CONCLUIDA"
    assert (resumo["concluidas"], resumo["nao_entregues"], resumo["pendentes"]) == (2, 1, 0)
    assert resumo["comprovantes_pendentes"] == 2
    assert resumo["ultima_posicao"]["latitude"] == pytest.approx(-22.86)
    assert [a["motorista_nome"] for a in resumo["aparelhos"]] == ["Motorista CI"]

    trajeto = cliente.get(f"/rotas/{rota['id']}/trajeto", headers=estacao).json()
    assert len(trajeto) == 2

    entrega_100 = next(e["id"] for e in rota["entregas"] if e["numero_nota"] == "100")
    comprovantes = cliente.get(f"/entregas/{entrega_100}/comprovantes", headers=estacao).json()
    assert {c["tipo"] for c in comprovantes} == {"FOTO", "ASSINATURA"}
    assert all(c["url"] is None and not c["recebido"] for c in comprovantes)


def test_qr_novo_desliga_o_aparelho_antigo(cliente: TestClient) -> None:
    estacao = _estacao_nova(cliente)
    rota, _, _ = _criar_rota(cliente, estacao)
    entrada = {
        "codigo": rota["acesso"]["codigo"],
        "aparelho": {"id": "ci-velho", "plataforma": "IOS"},
    }
    token = cliente.post("/motorista/acesso", json=entrada).json()["access_token"]

    novo = cliente.post(f"/rotas/{rota['id']}/acesso", headers=estacao)
    assert novo.status_code == 200
    assert novo.json()["codigo"] != rota["acesso"]["codigo"]

    antigo = cliente.get("/motorista/rota", headers={"Authorization": f"Bearer {token}"})
    assert antigo.status_code == 401
    assert cliente.post("/motorista/acesso", json=entrada).status_code == 401


def test_outro_licenciado_nao_enxerga_a_rota(cliente: TestClient) -> None:
    dono = _estacao_nova(cliente)
    rota, _, hoje = _criar_rota(cliente, dono)
    intruso = _estacao_nova(cliente)

    assert cliente.get(f"/rotas/{rota['id']}", headers=intruso).status_code == 404
    assert cliente.post(f"/rotas/{rota['id']}/acesso", headers=intruso).status_code == 404
    assert cliente.get(f"/rotas/{rota['id']}/trajeto", headers=intruso).status_code == 404
    ids = [r["id"] for r in cliente.get(f"/painel/rotas?data={hoje}", headers=intruso).json()]
    assert rota["id"] not in ids
