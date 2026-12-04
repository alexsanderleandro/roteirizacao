"""Rota repetida para a mesma carga: consulta por origem e substituicao.

Contra PostGIS de verdade (CI, ``INTEGRACAO=1``): o que importa aqui e o SQL —
casar carga/pedido, ignorar cancelada e cancelar a antiga no mesmo commit.
"""

from __future__ import annotations

import datetime
import os
import uuid

import pytest
from fastapi.testclient import TestClient

from tests.integracao.test_fluxo_motorista import _estacao_nova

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


def _gravar(cliente, estacao, tenant_id, *, substitui=(), pedido=False) -> dict:
    entrega = {
        "sequencia": 1,
        "cod_empresa": 1,
        "cod_carga": 0 if pedido else 7413,
        "num_pedido": "260967PE" if pedido else "260881PE",
        "numero_nota": "000003NFH",
        "cliente_nome": "CLIENTE CI",
        "endereco": "AVENIDA DARCI PRATA",
        "cidade": "PIRAUBA",
        "uf": "MG",
        "latitude": -21.28,
        "longitude": -42.92,
        "geo_accuracy": "CEP",
    }
    r = cliente.post(
        "/rotas",
        json={
            "tenant_id": tenant_id,
            "placa_veiculo": "GUO4545",
            "data_abertura": datetime.date.today().isoformat(),
            "idempotency_key": uuid.uuid4().hex,
            "substitui": list(substitui),
            "entregas": [entrega],
        },
        headers=estacao,
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_carga_com_rota_aparece_e_a_substituida_sai(cliente: TestClient) -> None:
    estacao = _estacao_nova(cliente)
    banco = f"CI/{uuid.uuid4().hex[:6]}"
    tenant = cliente.post(
        "/tenants/resolver", json={"banco_ref": banco, "cod_empresa": 1}, headers=estacao
    ).json()["id"]

    def consultar(*itens) -> list:
        r = cliente.post(
            "/rotas/por-origem", json={"banco_ref": banco, "itens": list(itens)}, headers=estacao
        )
        assert r.status_code == 200, r.text
        return r.json()

    carga = {"cod_empresa": 1, "cod_carga": 7413}
    pedido = {"cod_empresa": 1, "num_pedido": "260967PE"}
    assert consultar(carga, pedido) == []

    antiga = _gravar(cliente, estacao, tenant)
    _gravar(cliente, estacao, tenant, pedido=True)
    achados = consultar(carga, pedido, {"cod_empresa": 1, "cod_carga": 9999})
    assert [(a["cod_carga"], a["num_pedido"]) for a in achados] == [(7413, ""), (0, "260967PE")]
    assert achados[0]["rotas"][0]["codigo"] == antiga["codigo"]
    assert achados[0]["rotas"][0]["iniciada"] is False

    # Outro banco ERP com os mesmos codigos nao se mistura.
    r = cliente.post(
        "/rotas/por-origem", json={"banco_ref": "OUTRO/BANCO", "itens": [carga]}, headers=estacao
    )
    assert r.json() == []

    nova = _gravar(cliente, estacao, tenant, substitui=[antiga["id"]])
    (so_carga,) = consultar(carga)
    assert [r["codigo"] for r in so_carga["rotas"]] == [nova["codigo"]]
    detalhe = cliente.get(f"/rotas/{antiga['id']}", headers=estacao).json()
    assert detalhe["status"] == "CANCELADA"

    # O QR da antiga parou de funcionar.
    r = cliente.post(
        "/motorista/acesso",
        json={
            "codigo": f"RTZ:{antiga['acesso']['codigo']}",
            "aparelho": {"id": "ci-x", "plataforma": "ANDROID", "modelo": "CI", "versao_app": "1"},
            "motorista": {"nome": "Motorista CI"},
        },
    )
    assert r.status_code in (401, 403, 404, 409, 410), r.text
