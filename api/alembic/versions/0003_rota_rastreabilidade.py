"""rota: criado_por_nome e estacao (rastreabilidade sem FK invalida)

Revision ID: 0003
Revises: 0002
Create Date: 2026-07-27

Motivo: ``rota.criado_por`` e FK para ``usuario_painel``, que esta vazia — a
estacao do Desktop se autentica por chave de aplicacao (ADR de auth de estacao),
nao como um usuario real dessa tabela. Nao ha ID valido para referenciar.

Em vez de forcar uma FK contra uma linha que nao existe, a rastreabilidade do
operador e da estacao fica em duas colunas de texto simples — informativas, sem
integridade referencial. ``criado_por`` continua existindo e sera preenchido
quando o login por usuario_painel entrar (Fase 9+); por ora fica NULL.

Aditivo, sem risco para dados existentes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("rota", sa.Column("criado_por_nome", sa.String(200), nullable=True))
    op.add_column("rota", sa.Column("estacao", sa.String(120), nullable=True))


def downgrade() -> None:
    op.drop_column("rota", "estacao")
    op.drop_column("rota", "criado_por_nome")
