"""rota: idempotency_key evita duplicar ao reenviar POST /rotas

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-14

Motivo: ``POST /rotas`` sempre inseria. Se a resposta se perder num timeout (o
desktop espera ate 30s) e o operador clicar em "Confirmar e gravar" de novo, a
mesma rota nasce duas vezes com codigos diferentes — o motorista recebe dois
manifestos para a mesma carga.

O desktop passa a mandar uma chave deterministica, calculada a partir do
conteudo da rota (tenant + placa + data + notas). Repetir a mesma chave dentro
da janela de retry devolve a rota ja gravada em vez de duplicar. Nula para
chamadas antigas/externas que ainda nao mandam a chave — sem quebrar
compatibilidade.

Aditivo, sem risco para dados existentes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("rota", sa.Column("idempotency_key", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_rota_idempotency_key", "rota", ["idempotency_key"])


def downgrade() -> None:
    op.drop_constraint("uq_rota_idempotency_key", "rota", type_="unique")
    op.drop_column("rota", "idempotency_key")
