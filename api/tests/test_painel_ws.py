"""WebSocket do painel: autenticacao pela primeira mensagem e entrega de eventos."""

from __future__ import annotations

import time
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.infrastructure.security import criar_access_token
from app.infrastructure.tempo_real import hub
from app.main import app

LICENCIADO = uuid.uuid4()


@pytest.fixture
def cliente() -> TestClient:
    return TestClient(app)


def _token_estacao(licenciado: uuid.UUID = LICENCIADO) -> str:
    return criar_access_token("estacao:PDV-01", perfil="OPERADOR", licenciado_id=str(licenciado))


def test_token_invalido_fecha_com_4401(cliente: TestClient) -> None:
    with cliente.websocket_connect("/ws/painel") as ws:
        ws.send_json({"token": "invalido"})
        with pytest.raises(WebSocketDisconnect) as erro:
            ws.receive_json()
    assert erro.value.code == 4401


def test_token_do_app_do_motorista_nao_abre_o_painel(cliente: TestClient) -> None:
    motorista = criar_access_token("sessao:x", perfil="MOTORISTA", sessao_id="x", rota_id="y")
    with cliente.websocket_connect("/ws/painel") as ws:
        ws.send_json({"token": motorista})
        with pytest.raises(WebSocketDisconnect) as erro:
            ws.receive_json()
    assert erro.value.code == 4401


def test_evento_do_licenciado_chega_e_o_de_outro_nao(cliente: TestClient) -> None:
    with cliente.websocket_connect("/ws/painel") as ws:
        ws.send_json({"token": _token_estacao()})
        assert ws.receive_json() == {"tipo": "conectado"}

        hub.publicar(uuid.uuid4(), {"tipo": "posicao", "rota_id": "de-outro-cliente"})
        hub.publicar(LICENCIADO, {"tipo": "posicao", "rota_id": "minha"})

        assert ws.receive_json() == {"tipo": "posicao", "rota_id": "minha"}

    # Fechar do lado do desktop limpa o registro (o servidor percebe na hora).
    for _ in range(50):
        if hub.total_conexoes() == 0:
            break
        time.sleep(0.02)
    assert hub.total_conexoes() == 0
