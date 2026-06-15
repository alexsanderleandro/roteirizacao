"""baseline — schema do banco central (espelho de infra/sql/001_schema.sql)

Revision ID: 0001
Revises:
Create Date: 2026-06-15

NOTA (Fase 0): o schema ja foi aplicado manualmente no Neon. Para alinhar o Alembic
sem recriar nada, faca o *stamp* desta revisao (NAO rode upgrade no Neon):

    alembic stamp 0001        # ou: alembic stamp head

O ``upgrade()`` abaixo existe para reconstruir o schema do zero em ambientes novos
(ex.: banco de teste/CI, branch de dev). E idempotente (IF NOT EXISTS / EXCEPTION),
entao roda-lo num banco que ja tem o schema nao causa erro.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


# Cada item e um statement isolado (o DBAPI executa um por vez).
_STATEMENTS: list[str] = [
    # ---------- Extensoes ----------
    "CREATE EXTENSION IF NOT EXISTS pgcrypto",
    "CREATE EXTENSION IF NOT EXISTS postgis",
    # ---------- Tipos enumerados ----------
    "DO $$ BEGIN CREATE TYPE perfil_usuario AS ENUM ('OPERADOR','GERENTE','ADMIN'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    "DO $$ BEGIN CREATE TYPE plataforma_device AS ENUM ('ANDROID','IOS'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    "DO $$ BEGIN CREATE TYPE status_rota AS ENUM "
    "('RASCUNHO','ROTA_GERADA','EM_ANDAMENTO','CONCLUIDA','CANCELADA'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    "DO $$ BEGIN CREATE TYPE status_entrega AS ENUM "
    "('PENDENTE','EM_ANDAMENTO','CONCLUIDA','CANCELADA'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    "DO $$ BEGIN CREATE TYPE geo_accuracy AS ENUM "
    "('EXATO','CEP','MUNICIPIO','MANUAL','FALHOU'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    "DO $$ BEGIN CREATE TYPE origem_evento AS ENUM ('MOBILE','PAINEL','SISTEMA'); "
    "EXCEPTION WHEN duplicate_object THEN NULL; END $$",
    # ---------- Funcao utilitaria ----------
    "CREATE OR REPLACE FUNCTION set_atualizado_em() RETURNS trigger AS $$ "
    "BEGIN NEW.atualizado_em = now(); RETURN NEW; END; $$ LANGUAGE plpgsql",
    # ---------- tenant_origem ----------
    """CREATE TABLE IF NOT EXISTS tenant_origem (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        banco_ref     varchar(120) NOT NULL,
        cod_empresa   integer      NOT NULL,
        nome_empresa  varchar(200),
        ativo         boolean      NOT NULL DEFAULT true,
        criado_em     timestamptz  NOT NULL DEFAULT now(),
        CONSTRAINT uq_tenant_banco_empresa UNIQUE (banco_ref, cod_empresa)
    )""",
    # ---------- usuario_painel ----------
    """CREATE TABLE IF NOT EXISTS usuario_painel (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        login         varchar(120) NOT NULL,
        nome          varchar(200),
        perfil        perfil_usuario NOT NULL DEFAULT 'OPERADOR',
        ativo         boolean      NOT NULL DEFAULT true,
        criado_em     timestamptz  NOT NULL DEFAULT now(),
        CONSTRAINT uq_usuario_painel_login UNIQUE (login)
    )""",
    # ---------- motorista ----------
    """CREATE TABLE IF NOT EXISTS motorista (
        id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id         uuid NOT NULL REFERENCES tenant_origem(id),
        cod_transportador integer NOT NULL,
        nome              varchar(200),
        documento         varchar(40),
        telefone          varchar(40),
        placa_veiculo     varchar(10),
        login             varchar(120) NOT NULL,
        senha_hash        varchar(255),
        ativo             boolean NOT NULL DEFAULT true,
        criado_em         timestamptz NOT NULL DEFAULT now(),
        atualizado_em     timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_motorista_login UNIQUE (login),
        CONSTRAINT uq_motorista_transportador UNIQUE (tenant_id, cod_transportador)
    )""",
    "DROP TRIGGER IF EXISTS trg_motorista_upd ON motorista",
    "CREATE TRIGGER trg_motorista_upd BEFORE UPDATE ON motorista "
    "FOR EACH ROW EXECUTE FUNCTION set_atualizado_em()",
    "CREATE INDEX IF NOT EXISTS ix_motorista_placa ON motorista (placa_veiculo)",
    # ---------- device ----------
    """CREATE TABLE IF NOT EXISTS device (
        id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        motorista_id  uuid NOT NULL REFERENCES motorista(id) ON DELETE CASCADE,
        plataforma    plataforma_device NOT NULL,
        push_token    varchar(255),
        ultimo_login  timestamptz,
        criado_em     timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX IF NOT EXISTS ix_device_motorista ON device (motorista_id)",
    # ---------- rota ----------
    """CREATE TABLE IF NOT EXISTS rota (
        id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id          uuid NOT NULL REFERENCES tenant_origem(id),
        codigo             bigint GENERATED ALWAYS AS IDENTITY,
        placa_veiculo      varchar(10)  NOT NULL,
        transportador_nome varchar(200),
        motorista_id       uuid REFERENCES motorista(id),
        data_abertura      date NOT NULL,
        status             status_rota NOT NULL DEFAULT 'RASCUNHO',
        distancia_total_m  integer,
        tempo_estimado_s   integer,
        geometria          geography(LineString, 4326),
        criado_por         uuid REFERENCES usuario_painel(id),
        criado_em          timestamptz NOT NULL DEFAULT now(),
        atualizado_em      timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_rota_codigo UNIQUE (codigo)
    )""",
    "DROP TRIGGER IF EXISTS trg_rota_upd ON rota",
    "CREATE TRIGGER trg_rota_upd BEFORE UPDATE ON rota "
    "FOR EACH ROW EXECUTE FUNCTION set_atualizado_em()",
    "CREATE INDEX IF NOT EXISTS ix_rota_tenant_data ON rota (tenant_id, data_abertura)",
    "CREATE INDEX IF NOT EXISTS ix_rota_placa_data  ON rota (placa_veiculo, data_abertura)",
    "CREATE INDEX IF NOT EXISTS ix_rota_status      ON rota (status)",
    "CREATE INDEX IF NOT EXISTS ix_rota_motorista   ON rota (motorista_id, status)",
    # ---------- entrega ----------
    """CREATE TABLE IF NOT EXISTS entrega (
        id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        rota_id            uuid NOT NULL REFERENCES rota(id) ON DELETE CASCADE,
        sequencia          integer NOT NULL,
        sequencia_original integer,
        cod_carga          integer,
        cod_empresa        integer,
        numero_nota        varchar(30),
        num_pedido         varchar(30),
        nfe_tipo_serie     integer,
        nfe_chave_acesso   varchar(60),
        cep                varchar(12),
        endereco           varchar(255),
        numero_end         varchar(20),
        latitude           double precision,
        longitude          double precision,
        geo_ponto          geography(Point, 4326),
        geo_accuracy       geo_accuracy DEFAULT 'FALHOU',
        geo_provider       varchar(40),
        status             status_entrega NOT NULL DEFAULT 'PENDENTE',
        criado_em          timestamptz NOT NULL DEFAULT now(),
        atualizado_em      timestamptz NOT NULL DEFAULT now()
    )""",
    "DROP TRIGGER IF EXISTS trg_entrega_upd ON entrega",
    "CREATE TRIGGER trg_entrega_upd BEFORE UPDATE ON entrega "
    "FOR EACH ROW EXECUTE FUNCTION set_atualizado_em()",
    "CREATE INDEX IF NOT EXISTS ix_entrega_rota_seq    ON entrega (rota_id, sequencia)",
    "CREATE INDEX IF NOT EXISTS ix_entrega_rota_status ON entrega (rota_id, status)",
    "CREATE INDEX IF NOT EXISTS ix_entrega_cep         ON entrega (cep)",
    "CREATE INDEX IF NOT EXISTS gix_entrega_ponto      ON entrega USING gist (geo_ponto)",
    # ---------- entrega_status_hist ----------
    """CREATE TABLE IF NOT EXISTS entrega_status_hist (
        id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        entrega_id  uuid NOT NULL REFERENCES entrega(id) ON DELETE CASCADE,
        status      status_entrega NOT NULL,
        latitude    double precision,
        longitude   double precision,
        ocorrido_em timestamptz NOT NULL DEFAULT now(),
        origem      origem_evento NOT NULL DEFAULT 'MOBILE',
        observacao  text
    )""",
    "CREATE INDEX IF NOT EXISTS ix_entrega_hist_entrega "
    "ON entrega_status_hist (entrega_id, ocorrido_em)",
    # ---------- posicao_veiculo ----------
    """CREATE TABLE IF NOT EXISTS posicao_veiculo (
        id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        rota_id       uuid REFERENCES rota(id) ON DELETE SET NULL,
        motorista_id  uuid REFERENCES motorista(id) ON DELETE SET NULL,
        posicao       geography(Point, 4326) NOT NULL,
        velocidade    real,
        direcao       real,
        precisao_m    real,
        capturado_em  timestamptz NOT NULL,
        recebido_em   timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX IF NOT EXISTS ix_posicao_rota_tempo ON posicao_veiculo (rota_id, capturado_em)",
    "CREATE INDEX IF NOT EXISTS gix_posicao_ponto     ON posicao_veiculo USING gist (posicao)",
    # ---------- geocode_cache ----------
    """CREATE TABLE IF NOT EXISTS geocode_cache (
        id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        hash_endereco  varchar(64) NOT NULL,
        cep            varchar(12),
        endereco       varchar(255),
        numero         varchar(20),
        latitude       double precision NOT NULL,
        longitude      double precision NOT NULL,
        accuracy       geo_accuracy NOT NULL DEFAULT 'EXATO',
        provider       varchar(40) NOT NULL DEFAULT 'nominatim',
        criado_em      timestamptz NOT NULL DEFAULT now(),
        ult_uso        timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_geocode_hash UNIQUE (hash_endereco)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_geocode_cep ON geocode_cache (cep)",
]

# Ordem inversa de drop respeitando dependencias de FK.
_DROP_TABLES: list[str] = [
    "geocode_cache",
    "posicao_veiculo",
    "entrega_status_hist",
    "entrega",
    "rota",
    "device",
    "motorista",
    "usuario_painel",
    "tenant_origem",
]

_DROP_TYPES: list[str] = [
    "origem_evento",
    "geo_accuracy",
    "status_entrega",
    "status_rota",
    "plataforma_device",
    "perfil_usuario",
]


def upgrade() -> None:
    for stmt in _STATEMENTS:
        op.execute(stmt)


def downgrade() -> None:
    for table in _DROP_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS set_atualizado_em() CASCADE")
    for enum in _DROP_TYPES:
        op.execute(f"DROP TYPE IF EXISTS {enum}")
    # Extensoes (pgcrypto/postgis) sao deixadas intactas de proposito.
