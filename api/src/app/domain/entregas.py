"""Regras puras do ciclo de vida da entrega (sem framework)."""

from __future__ import annotations

from app.domain.enums import StatusEntrega

_S = StatusEntrega

#: Status em que a entrega nao muda mais. Uma entrega concluida que "volta" a
#: pendente apagaria a prova de que foi feita.
FINAIS: frozenset[StatusEntrega] = frozenset({_S.CONCLUIDA, _S.CANCELADA, _S.NAO_ENTREGUE})

#: Para onde cada status pode ir.
#:
#: ``PENDENTE -> CONCLUIDA`` direto e permitido de proposito: o motorista que
#: chega e entrega sem ter tocado em "chegada" nao pode ficar travado, ainda mais
#: com a acao vindo de uma fila offline. ``EM_ANDAMENTO -> PENDENTE`` cobre o
#: cliente ausente ou o estabelecimento fechado ("tento de novo depois").
#: ``CANCELADA`` e do escritorio; ``NAO_ENTREGUE``, do motorista (ocorrencia).
TRANSICOES: dict[StatusEntrega, frozenset[StatusEntrega]] = {
    _S.PENDENTE: frozenset({_S.EM_ANDAMENTO, _S.CONCLUIDA, _S.CANCELADA, _S.NAO_ENTREGUE}),
    _S.EM_ANDAMENTO: frozenset({_S.PENDENTE, _S.CONCLUIDA, _S.CANCELADA, _S.NAO_ENTREGUE}),
    **{final: frozenset() for final in FINAIS},
}


def transicao_permitida(atual: StatusEntrega, novo: StatusEntrega) -> bool:
    """``True`` se a entrega pode sair de ``atual`` para ``novo``.

    Repetir o status atual nao e transicao — quem chama trata como no-op
    (reenvio de uma fila offline nao pode virar erro nem duplicar historico).
    """
    return novo in TRANSICOES[atual]
