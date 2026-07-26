"""PARQUEADO — Fase 7/8 (tempo real + escala). NAO registrado em main.py.

Movido de ``desktop/src/app/domain/`` na Fase 0. Pendencias:

* ``settings.REDIS_URL`` nao existe em ``app.core.config.Settings``.
* ``redis`` nao esta declarado em ``api/pyproject.toml`` — este modulo nao importa.
* ``ConnectionManager()`` e instanciado no import do modulo, o que abriria a
  conexao Redis no boot; mover para o lifespan da app na Fase 7.
* ``print`` no listener deve virar ``structlog`` (ja usado em ``core/logging.py``).
"""

import asyncio
import json

import redis.asyncio as redis
from fastapi import WebSocket

from app.core.config import get_settings


class ConnectionManager:
    """Gerencia conexões WebSocket para monitoramento de rotas em tempo real."""

    def __init__(self):
        # Mapeia rota_id para uma lista de WebSockets (ex: painéis desktop monitorando a rota)
        self.active_connections: dict[str, list[WebSocket]] = {}
        settings = get_settings()
        self.redis = redis.from_url(settings.REDIS_URL, decode_responses=True)
        self.pubsub = self.redis.pubsub()
        self.listener_task = None  # To hold the background task

    async def _redis_listener(self):
        """Background task to listen for messages from Redis Pub/Sub."""
        try:
            await self.pubsub.subscribe("telemetry_broadcast")
            while True:
                try:
                    message = await self.pubsub.get_message(
                        ignore_subscribe_messages=True, timeout=1.0
                    )
                    if message and message["type"] == "message":
                        data = json.loads(message["data"])
                        rota_id = data.get("rota_id")
                        if rota_id:
                            await self.broadcast_to_local_clients(rota_id, data)
                except asyncio.CancelledError:
                    break
                except Exception as e:
                    # Usar o logger configurado em vez de print
                    print(f"Redis listener error: {e}")
                await asyncio.sleep(0.1)
        finally:
            await self.pubsub.unsubscribe("telemetry_broadcast")
            await self.pubsub.close()

    async def start_listener(self):
        """Ensures the Redis listener background task is running."""
        if not self.listener_task:
            self.listener_task = asyncio.create_task(self._redis_listener())

    async def connect(self, websocket: WebSocket, rota_id: str):
        await websocket.accept()
        if rota_id not in self.active_connections:
            self.active_connections[rota_id] = []
        self.active_connections[rota_id].append(websocket)
        await self.start_listener()  # Ensure listener is running when a client connects

    def disconnect(self, websocket: WebSocket, rota_id: str):
        if rota_id in self.active_connections:
            if websocket in self.active_connections[rota_id]:
                self.active_connections[rota_id].remove(websocket)
            if not self.active_connections[rota_id]:
                del self.active_connections[rota_id]
        # Note: Stopping the Redis listener if no connections across *all* instances
        # is more complex and usually managed by a separate orchestration layer.

    async def broadcast_to_local_clients(self, rota_id: str, message: dict):
        """Envia a mensagem aos WebSockets ligados a ESTA instancia para o rota_id dado."""
        if rota_id in self.active_connections:
            # Create a copy to avoid issues if list is modified during iteration
            connections_to_remove = []
            for connection in list(self.active_connections[rota_id]):
                try:
                    # 'rota_id' e interno ao manager: remover antes de enviar ao cliente
                    client_message = {k: v for k, v in message.items() if k != "rota_id"}
                    await connection.send_json(client_message)
                except Exception:
                    # Connection might have dropped, mark for removal
                    connections_to_remove.append(connection)

            for connection in connections_to_remove:
                self.active_connections[rota_id].remove(connection)
            if not self.active_connections[rota_id]:
                del self.active_connections[rota_id]

    async def publish_to_redis(self, rota_id: str, message: dict):
        """Publishes a message to Redis for broadcast across all instances."""
        # Add rota_id to the message so the listener can filter
        message_with_id = {"rota_id": rota_id, **message}
        await self.redis.publish("telemetry_broadcast", json.dumps(message_with_id))

    async def close(self):
        """Closes the Redis connections and stops background tasks."""
        if self.listener_task:
            self.listener_task.cancel()
        await self.redis.close()


manager = ConnectionManager()
