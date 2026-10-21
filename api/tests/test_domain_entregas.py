"""Regra de transicao de status da entrega (funcao pura)."""

from __future__ import annotations

import pytest

from app.domain.entregas import TRANSICOES, transicao_permitida
from app.domain.enums import StatusEntrega as S


def test_todo_status_tem_regra() -> None:
    assert set(TRANSICOES) == set(S)


@pytest.mark.parametrize(
    ("atual", "novo"),
    [
        (S.PENDENTE, S.EM_ANDAMENTO),
        (S.PENDENTE, S.CONCLUIDA),
        (S.PENDENTE, S.CANCELADA),
        (S.EM_ANDAMENTO, S.CONCLUIDA),
        (S.EM_ANDAMENTO, S.CANCELADA),
        (S.EM_ANDAMENTO, S.PENDENTE),
    ],
)
def test_transicoes_permitidas(atual: S, novo: S) -> None:
    assert transicao_permitida(atual, novo)


@pytest.mark.parametrize("final", [S.CONCLUIDA, S.CANCELADA, S.NAO_ENTREGUE])
@pytest.mark.parametrize("novo", list(S))
def test_status_final_nao_sai_do_lugar(final: S, novo: S) -> None:
    assert not transicao_permitida(final, novo)


@pytest.mark.parametrize("status", list(S))
def test_repetir_o_status_nao_e_transicao(status: S) -> None:
    assert not transicao_permitida(status, status)
