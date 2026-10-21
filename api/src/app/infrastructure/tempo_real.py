"""Eventos ao vivo para o painel do desktop (``WS /ws/painel``).

Em memoria, por processo: basta enquanto a API roda numa instancia so (Render
free). Com mais de uma, cada instancia so veria os proprios eventos — ai entra
um pub/sub (Redis ou LISTEN/NOTIFY do Postgres).

Os endpoints do app sao funcoes sincronas (rodam numa thread do pool); a
conexao WebSocket vive no laco asyncio. ``publicar`` atravessa essa fronteira
com ``call_soon_threadsafe``.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from dataclasses import dataclass, field
from threading import Lock
from typing import Any

#: Eventos acumulados por conexao lenta antes de descartar os mais novos. Um
#: painel que nao le em 500 eventos esta travado; perder posicoes intermediarias
#: e melhor que segurar memoria sem limite.
LIMITE_FILA = 500


@dataclass(eq=False)
class Conexao:
    licenciado_id: uuid.UUID
    laco: asyncio.AbstractEventLoop
    fila: asyncio.Queue[dict[str, Any]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=LIMITE_FILA)
    )


class Hub:
    def __init__(self) -> None:
        self._conexoes: dict[uuid.UUID, set[Conexao]] = {}
        self._trava = Lock()

    def conectar(self, licenciado_id: uuid.UUID) -> Conexao:
        """Chamado de dentro do laco asyncio da conexao WebSocket."""
        conexao = Conexao(licenciado_id, asyncio.get_running_loop())
        with self._trava:
            self._conexoes.setdefault(licenciado_id, set()).add(conexao)
        return conexao

    def desconectar(self, conexao: Conexao) -> None:
        with self._trava:
            conjunto = self._conexoes.get(conexao.licenciado_id)
            if conjunto is not None:
                conjunto.discard(conexao)
                if not conjunto:
                    del self._conexoes[conexao.licenciado_id]

    def publicar(self, licenciado_id: uuid.UUID, evento: dict[str, Any]) -> None:
        """Entrega o evento a todo painel conectado do licenciado. Seguro em qualquer thread."""
        with self._trava:
            destinos = list(self._conexoes.get(licenciado_id, ()))
        for conexao in destinos:
            try:
                conexao.laco.call_soon_threadsafe(_enfileirar, conexao.fila, evento)
            except RuntimeError:  # laco ja encerrado: a conexao esta caindo
                self.desconectar(conexao)

    def total_conexoes(self) -> int:
        with self._trava:
            return sum(len(c) for c in self._conexoes.values())


def _enfileirar(fila: asyncio.Queue[dict[str, Any]], evento: dict[str, Any]) -> None:
    with contextlib.suppress(asyncio.QueueFull):
        fila.put_nowait(evento)


hub = Hub()
