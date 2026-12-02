"""app do motorista: acesso por QR, sessoes, ocorrencias, comprovantes e idempotencia

Revision ID: 0006
Revises: 0005
Create Date: 2026-10-21

Contrato aprovado na Etapa 3 (artefato "Contrato da API do Motorista"). So
acrescimos — nada existente e alterado ou apagado.

- ``rota_acesso``: codigo do QR do manifesto (so o hash) e validade.
- ``sessao_motorista``: cada aparelho que entrou na rota com o codigo (D1:
  qualquer aparelho com o QR).
- ``ocorrencia``: motivo de nao entregar (D5).
- ``comprovante``: foto ou assinatura; o id vem do aparelho, o arquivo fica no
  armazenamento S3 (B2), aqui so caminho, tamanho e hash.
- ``requisicao_idempotente``: resposta de cada acao do app por 7 dias, para a
  fila offline poder reenviar sem duplicar.
- ``entrega``: dados do cliente para o motorista, raio, recebedor, conclusao.
- ``status_entrega`` ganha ``NAO_ENTREGUE`` (D4). Valor de enum nao sai no
  downgrade (o Postgres nao remove valor de enum).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MOTIVOS = (
    "CLIENTE_AUSENTE",
    "ESTABELECIMENTO_FECHADO",
    "RECUSADA",
    "ENDERECO_NAO_ENCONTRADO",
    "AVARIA",
    "OUTRO",
)
motivo_ocorrencia = postgresql.ENUM(*_MOTIVOS, name="motivo_ocorrencia", create_type=False)
tipo_comprovante = postgresql.ENUM("FOTO", "ASSINATURA", name="tipo_comprovante", create_type=False)
plataforma_device = postgresql.ENUM(name="plataforma_device", create_type=False)


def _uuid_pk() -> sa.Column:
    return sa.Column(
        "id", UUID(as_uuid=True), primary_key=True, server_default=sa.text("gen_random_uuid()")
    )


def _agora(nome: str) -> sa.Column:
    return sa.Column(
        nome, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")
    )


def upgrade() -> None:
    op.execute("ALTER TYPE status_entrega ADD VALUE IF NOT EXISTS 'NAO_ENTREGUE'")
    # SQL explicito (e nao ENUM.create) para a migracao tambem gerar script no
    # modo offline (alembic upgrade --sql), sem conexao.
    valores = ", ".join(f"'{m}'" for m in _MOTIVOS)
    op.execute(f"CREATE TYPE motivo_ocorrencia AS ENUM ({valores})")
    op.execute("CREATE TYPE tipo_comprovante AS ENUM ('FOTO', 'ASSINATURA')")

    op.create_table(
        "rota_acesso",
        _uuid_pk(),
        sa.Column(
            "rota_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rota.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("codigo_hash", sa.String(64), nullable=False),
        _agora("criado_em"),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revogado_em", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("codigo_hash", name="uq_rota_acesso_codigo"),
    )
    op.create_index("ix_rota_acesso_rota", "rota_acesso", ["rota_id"])

    op.create_table(
        "sessao_motorista",
        _uuid_pk(),
        sa.Column(
            "rota_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rota.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "acesso_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rota_acesso.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("aparelho_id", sa.String(80), nullable=False),
        sa.Column("plataforma", plataforma_device, nullable=False),
        sa.Column("modelo", sa.String(80)),
        sa.Column("versao_app", sa.String(30)),
        sa.Column("motorista_nome", sa.String(200)),
        sa.Column("motorista_telefone", sa.String(40)),
        _agora("iniciada_em"),
        sa.Column("ultimo_contato_em", sa.DateTime(timezone=True)),
        sa.Column("revogada_em", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("acesso_id", "aparelho_id", name="uq_sessao_acesso_aparelho"),
    )
    op.create_index("ix_sessao_motorista_rota", "sessao_motorista", ["rota_id"])

    op.create_table(
        "ocorrencia",
        _uuid_pk(),
        sa.Column(
            "entrega_id",
            UUID(as_uuid=True),
            sa.ForeignKey("entrega.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "sessao_id",
            UUID(as_uuid=True),
            sa.ForeignKey("sessao_motorista.id", ondelete="SET NULL"),
        ),
        sa.Column("motivo", motivo_ocorrencia, nullable=False),
        sa.Column("observacao", sa.Text),
        sa.Column("latitude", sa.Float),
        sa.Column("longitude", sa.Float),
        sa.Column("capturado_em", sa.DateTime(timezone=True), nullable=False),
        _agora("registrada_em"),
    )
    op.create_index("ix_ocorrencia_entrega", "ocorrencia", ["entrega_id"])

    op.create_table(
        "comprovante",
        # Sem default: o id e gerado no aparelho, para a conclusao poder subir
        # antes do arquivo (fila offline).
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "rota_id",
            UUID(as_uuid=True),
            sa.ForeignKey("rota.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("sequencia", sa.Integer, nullable=False),
        sa.Column(
            "ocorrencia_id", UUID(as_uuid=True), sa.ForeignKey("ocorrencia.id", ondelete="CASCADE")
        ),
        sa.Column(
            "sessao_id",
            UUID(as_uuid=True),
            sa.ForeignKey("sessao_motorista.id", ondelete="SET NULL"),
        ),
        sa.Column("tipo", tipo_comprovante, nullable=False),
        sa.Column("objeto", sa.String(255)),
        sa.Column("content_type", sa.String(40)),
        sa.Column("tamanho_bytes", sa.Integer),
        sa.Column("sha256", sa.String(64)),
        _agora("criado_em"),
        sa.Column("recebido_em", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_comprovante_rota_parada", "comprovante", ["rota_id", "sequencia"])

    op.create_table(
        "requisicao_idempotente",
        sa.Column("id", sa.BigInteger, sa.Identity(always=True), primary_key=True),
        sa.Column(
            "sessao_id",
            UUID(as_uuid=True),
            sa.ForeignKey("sessao_motorista.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chave", sa.String(64), nullable=False),
        sa.Column("status_code", sa.Integer, nullable=False),
        sa.Column("resposta", JSONB, nullable=False),
        _agora("criado_em"),
        sa.UniqueConstraint("sessao_id", "chave", name="uq_requisicao_sessao_chave"),
    )
    op.create_index("ix_requisicao_criado_em", "requisicao_idempotente", ["criado_em"])

    for coluna in (
        sa.Column("cliente_nome", sa.String(200)),
        sa.Column("bairro", sa.String(120)),
        sa.Column("cidade", sa.String(120)),
        sa.Column("uf", sa.String(2)),
        sa.Column("peso_kg", sa.Float),
        sa.Column("raio_m", sa.Integer),
        sa.Column("recebedor_nome", sa.String(200)),
        sa.Column("recebedor_documento", sa.String(40)),
        sa.Column("concluida_em", sa.DateTime(timezone=True)),
        sa.Column("fora_do_raio", sa.Boolean),
    ):
        op.add_column("entrega", coluna)

    for tabela in ("posicao_veiculo", "entrega_status_hist"):
        op.add_column(
            tabela,
            sa.Column(
                "sessao_id",
                UUID(as_uuid=True),
                sa.ForeignKey("sessao_motorista.id", ondelete="SET NULL"),
            ),
        )


def downgrade() -> None:
    for tabela in ("entrega_status_hist", "posicao_veiculo"):
        op.drop_column(tabela, "sessao_id")
    for coluna in (
        "fora_do_raio",
        "concluida_em",
        "recebedor_documento",
        "recebedor_nome",
        "raio_m",
        "peso_kg",
        "uf",
        "cidade",
        "bairro",
        "cliente_nome",
    ):
        op.drop_column("entrega", coluna)
    op.drop_table("requisicao_idempotente")
    op.drop_table("comprovante")
    op.drop_table("ocorrencia")
    op.drop_table("sessao_motorista")
    op.drop_table("rota_acesso")
    op.execute("DROP TYPE IF EXISTS tipo_comprovante")
    op.execute("DROP TYPE IF EXISTS motivo_ocorrencia")
    # 'NAO_ENTREGUE' fica no enum status_entrega: o Postgres nao remove valor.
