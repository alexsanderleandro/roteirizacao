"""PARQUEADO — Fase 7 (tempo real). NAO registrado em main.py.

Movido de ``desktop/src/app/domain/`` na Fase 0. Pendencias da Fase 7:

* ``app.infrastructure.database.get_db`` nao existe; o correto e
  ``app.infrastructure.db.base.get_session``.
* ``manager`` exige Redis (``settings.REDIS_URL``, ainda inexistente) e a
  dependencia ``redis`` nao esta no pyproject.
* Sem autenticacao: o WebSocket aceita qualquer conexao sem validar o JWT.
"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db
from app.infrastructure.persistence.telemetry_repository import TelemetryRepository
from app.infrastructure.websocket.manager import manager

router = APIRouter(prefix="/ws", tags=["Telemetria"])

SessionDep = Annotated[Session, Depends(get_db)]


@router.websocket("/tracking/{rota_id}")
async def websocket_endpoint(websocket: WebSocket, rota_id: str, db: SessionDep):
    """
    Endpoint de WebSocket para telemetria.
    O Mobile envia as posições; o Desktop apenas escuta.
    """
    await manager.connect(websocket, rota_id)
    repository = TelemetryRepository(db)

    try:
        while True:
            data = await websocket.receive_text()
            payload = json.loads(data)

            if payload.get("type") == "position_update":
                # Persiste no histórico de telemetria via repositório especializado
                repository.salvar_posicao(
                    rota_id=rota_id,
                    lat=payload["lat"],
                    lon=payload["lon"],
                    velocidade=payload.get("speed", 0),
                    capturado_em=payload.get("timestamp"),
                )

                # 3. Publicar para o Redis (Fase 8)
                await manager.publish_to_redis(rota_id, payload)

            elif payload.get("type") == "geofence_event":
                # Registrar evento automático de chegada
                repository.registrar_evento_geofence(
                    entrega_id=payload["entrega_id"],
                    evento=payload["event"],
                    lat=payload["lat"],
                    lon=payload["lon"],
                    timestamp=payload["timestamp"],
                )
                await manager.publish_to_redis(rota_id, payload)

    except WebSocketDisconnect:
        manager.disconnect(websocket, rota_id)
