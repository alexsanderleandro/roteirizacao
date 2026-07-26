"""acrescenta RUA ao enum geo_accuracy

Revision ID: 0002
Revises: 0001
Create Date: 2026-07-26

Motivo, medido com enderecos reais da base do cliente: o Nominatim encontrou 7 de
12 enderecos e **nenhum no numero da casa** — 6 vieram como ``road``, nivel de
rua. A causa nao e o servidor: o OpenStreetMap brasileiro nao tem numeracao
predial na maior parte das ruas.

Nivel de rua sera, portanto, o caso dominante, e o enum nao tinha como registra-lo
com honestidade: sobrava chamar de ``CEP`` algo que veio do endereco, o que
falsearia qualquer analise posterior. A precisao tambem define a tolerancia de
geolocalizacao que o motorista recebe, entao a distincao tem efeito pratico.

E aditivo e nao mexe em dado existente (a tabela geocode_cache esta vazia).

NOTA: o Postgres nao permite **usar** um valor de enum na mesma transacao que o
cria. Por isso esta migracao so acrescenta o valor; quem grava 'RUA' e o codigo
da aplicacao, em transacoes posteriores.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # IF NOT EXISTS torna a migracao idempotente — util porque o Neon foi
    # alinhado por stamp e pode receber o schema por caminhos diferentes.
    op.execute("ALTER TYPE geo_accuracy ADD VALUE IF NOT EXISTS 'RUA'")


def downgrade() -> None:
    """Sem volta.

    O Postgres nao remove valor de enum. Desfazer exigiria recriar o tipo e
    reescrever todas as colunas que o usam — destrutivo e desproporcional para
    uma adicao. Se precisar mesmo, faca manualmente e com backup.
    """
