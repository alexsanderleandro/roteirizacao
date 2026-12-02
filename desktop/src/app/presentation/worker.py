"""Execução de consultas fora da thread da interface.

O ERP fica na rede do cliente e uma consulta pode levar segundos. Rodá-la na
thread do Qt congela a janela inteira, sem sequer indicar que algo acontece — era
o comportamento da versão anterior, que passou despercebido porque a base de teste
responde rápido.

Uso típico numa página::

    self._executar(
        lambda: self._use_case.transportadores_disponiveis(self._state),
        ao_concluir=self._preencher_tabela,
        mensagem="Buscando transportadores...",
    )
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from app.core.logging import get_logger

log = get_logger(__name__)


class _Sinais(QObject):
    """Sinais do worker. QRunnable não é QObject, então eles moram aqui."""

    concluido = Signal(object)
    falhou = Signal(Exception)


class Worker(QRunnable):
    """Roda uma função no pool de threads e devolve o resultado por sinal.

    Só a função recebida roda fora da thread da UI; os sinais são entregues na
    thread do Qt, então os slots podem tocar widgets à vontade.
    """

    def __init__(self, funcao: Callable[[], Any]) -> None:
        super().__init__()
        self._funcao = funcao
        self.sinais = _Sinais()
        # Com autoDelete ligado (o padrao), o C++ destroi o QRunnable assim que
        # run() retorna. Os sinais sao entregues de forma assincrona na thread da
        # UI, entao `_Sinais` morria antes da entrega e o resultado se perdia em
        # silencio — a tela ficava eternamente em "Carregando...". Quem chama
        # segura a referencia e libera no callback.
        self.setAutoDelete(False)

    @Slot()
    def run(self) -> None:
        try:
            resultado = self._funcao()
        except Exception as exc:  # noqa: BLE001 - a página decide como exibir
            log.warning("worker.falhou", erro=str(exc), tipo=type(exc).__name__)
            self.sinais.falhou.emit(exc)
        else:
            self.sinais.concluido.emit(resultado)


__all__ = ["Worker"]
