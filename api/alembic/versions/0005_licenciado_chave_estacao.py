"""licenciado e chave de estacao: cada cliente do produto so enxerga os proprios tenants

Revision ID: 0005
Revises: 0004
Create Date: 2026-10-21

Motivo: a API tinha uma unica ``APP_API_KEY``. Qualquer estacao que a tivesse
listava as rotas de **todos** os tenants (``GET /rotas``) e gravava em qualquer
um. Com mais de um cliente usando o produto, isso vaza dados entre empresas.

- ``licenciado``: quem tem a licenca do produto (nao confundir com ``Clientes``
  do ERP, que sao os destinatarios das entregas).
- ``estacao_chave``: chaves de estacao de cada licenciado. Guarda so o SHA-256
  da chave (ela e aleatoria de 256 bits; hash lento nao acrescenta nada) e um
  prefixo para identificar a chave sem revela-la.
- ``tenant_origem.licenciado_id``: todo tenant pertence a um licenciado. A
  unicidade passa a ser (licenciado, banco_ref, cod_empresa): dois clientes
  podem ter o mesmo "SRV01/CEO_DB" sem colidir.

Dados existentes: os tenants ja gravados vao para um licenciado criado aqui,
"Cliente inicial" (renomeavel pela CLI). A chave atual das estacoes e cadastrada
depois com ``python -m app.cli chave importar`` — ver docs/DEPLOY.md.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LICENCIADO_INICIAL = "Cliente inicial"


def upgrade() -> None:
    op.create_table(
        "licenciado",
        sa.Column(
            "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("nome", sa.String(200), nullable=False),
        sa.Column("ativo", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.UniqueConstraint("nome", name="uq_licenciado_nome"),
    )
    op.create_table(
        "estacao_chave",
        sa.Column(
            "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column(
            "licenciado_id",
            UUID(as_uuid=True),
            sa.ForeignKey("licenciado.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("descricao", sa.String(120), nullable=False),
        sa.Column("prefixo", sa.String(12), nullable=False),
        sa.Column("chave_hash", sa.String(64), nullable=False),
        sa.Column("ativa", sa.Boolean, nullable=False, server_default=sa.text("true")),
        sa.Column(
            "criado_em", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
        ),
        sa.Column("ultimo_uso_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revogada_em", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("chave_hash", name="uq_estacao_chave_hash"),
    )
    op.create_index("ix_estacao_chave_licenciado", "estacao_chave", ["licenciado_id"])

    op.add_column(
        "tenant_origem",
        sa.Column(
            "licenciado_id",
            UUID(as_uuid=True),
            sa.ForeignKey("licenciado.id", name="fk_tenant_licenciado"),
            nullable=True,
        ),
    )
    # Tenants que ja existem vao para um licenciado inicial — so se houver algum,
    # para um banco novo (CI, dev) nao nascer com um licenciado fantasma.
    op.execute(
        sa.text(
            "INSERT INTO licenciado (nome) SELECT :nome WHERE EXISTS (SELECT 1 FROM tenant_origem)"
        ).bindparams(nome=LICENCIADO_INICIAL)
    )
    op.execute(
        sa.text(
            "UPDATE tenant_origem"
            " SET licenciado_id = (SELECT id FROM licenciado WHERE nome = :nome)"
            " WHERE licenciado_id IS NULL"
        ).bindparams(nome=LICENCIADO_INICIAL)
    )
    op.alter_column("tenant_origem", "licenciado_id", nullable=False)

    op.drop_constraint("uq_tenant_banco_empresa", "tenant_origem", type_="unique")
    op.create_unique_constraint(
        "uq_tenant_licenciado_banco_empresa",
        "tenant_origem",
        ["licenciado_id", "banco_ref", "cod_empresa"],
    )


def downgrade() -> None:
    # Volta a unicidade global: falha (de proposito) se dois licenciados tiverem
    # o mesmo banco_ref/cod_empresa — juntar os dois apagaria a separacao.
    op.drop_constraint("uq_tenant_licenciado_banco_empresa", "tenant_origem", type_="unique")
    op.create_unique_constraint(
        "uq_tenant_banco_empresa", "tenant_origem", ["banco_ref", "cod_empresa"]
    )
    op.drop_constraint("fk_tenant_licenciado", "tenant_origem", type_="foreignkey")
    op.drop_column("tenant_origem", "licenciado_id")
    op.drop_index("ix_estacao_chave_licenciado", table_name="estacao_chave")
    op.drop_table("estacao_chave")
    op.drop_table("licenciado")
