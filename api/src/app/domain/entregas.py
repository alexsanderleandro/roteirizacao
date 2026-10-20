"""Regras puras do ciclo de vida da entrega (sem framework)."""

from __future__ import annotations

from app.domain.enums import StatusEntrega

#: Para onde cada status pode ir. ``CONCLUIDA`` e ``CANCELADA`` sao finais: uma
#: entrega concluida que "volta" a pendente apagaria a prova de que foi feita.
#:
#: ``PENDENTE -> CONCLUIDA`` direto e permitido de proposito: o motorista que
#: chega e entrega sem ter tocado em "iniciar" nao pode ficar travado, ainda mais
#: com a acao vindo de uma fila offline. ``EM_ANDAMENTO -> PENDENTE`` cobre o
#: "comecei esta, mas vou fazer outra antes".
TRANSICOES: dict[StatusEntrega, frozenset[StatusEntrega]] = {
    StatusEntrega.PENDENTE: frozenset(
        {StatusEntrega.EM_ANDAMENTO, StatusEntrega.CONCLUIDA, StatusEntrega.CANCELADA}
    ),
    StatusEntrega.EM_ANDAMENTO: frozenset(
        {StatusEntrega.PENDENTE, StatusEntrega.CONCLUIDA, StatusEntrega.CANCELADA}
    ),
    StatusEntrega.CONCLUIDA: frozenset(),
    StatusEntrega.CANCELADA: frozenset(),
}


def transicao_permitida(atual: StatusEntrega, novo: StatusEntrega) -> bool:
    """``True`` se a entrega pode sair de ``atual`` para ``novo``.

    Repetir o status atual nao e transicao — quem chama trata como no-op
    (reenvio de uma fila offline nao pode virar erro nem duplicar historico).
    """
    return novo in TRANSICOES[atual]
