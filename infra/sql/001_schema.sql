-- =====================================================================
-- HISTÓRICO — NÃO USE PARA CRIAR BANCO NOVO.
-- Este é o schema inicial, aplicado à mão no Neon antes de existir a API.
-- Desde então o schema evolui SÓ por migrações Alembic (api/alembic/versions);
-- este arquivo não tem o que veio depois da 0001 (RUA em geo_accuracy,
-- rastreabilidade e idempotency_key da rota, ...). Banco novo:
--   cd api && uv run alembic upgrade head
-- =====================================================================
-- 001_schema.sql  —  Banco Central de Roteirização (PostgreSQL 15+ / PostGIS)
-- Rodar conectado AO BANCO "roteirizacao":  \c roteirizacao
--
-- Escopo: apenas o ciclo operacional (rota, entrega, telemetria).
-- Dados de origem (Cargas, NotaSaida, Transportadores) vêm do ERP do cliente
-- e são gravados como SNAPSHOT no momento de "GERAR ROTA" (documento imutável).
--
-- Convenções:
--   - PKs em UUID (gen_random_uuid()), exceto tabelas de alto volume (bigserial).
--   - Tempo sempre em timestamptz (UTC na aplicação).
--   - Coordenadas em geography(Point/LineString, 4326) para cálculos geoespaciais.
-- =====================================================================

-- ---------- Extensões ----------
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS postgis;    -- tipos/índices geoespaciais

-- ---------- Tipos enumerados ----------
DO $$ BEGIN
    CREATE TYPE perfil_usuario   AS ENUM ('OPERADOR', 'GERENTE', 'ADMIN');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE plataforma_device AS ENUM ('ANDROID', 'IOS');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE status_rota      AS ENUM
        ('RASCUNHO', 'ROTA_GERADA', 'EM_ANDAMENTO', 'CONCLUIDA', 'CANCELADA');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE status_entrega   AS ENUM
        ('PENDENTE', 'EM_ANDAMENTO', 'CONCLUIDA', 'CANCELADA');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE geo_accuracy     AS ENUM
        ('EXATO', 'CEP', 'MUNICIPIO', 'MANUAL', 'FALHOU');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE origem_evento    AS ENUM ('MOBILE', 'PAINEL', 'SISTEMA');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- ---------- Função utilitária: atualizar atualizado_em ----------
CREATE OR REPLACE FUNCTION set_atualizado_em()
RETURNS trigger AS $$
BEGIN
    NEW.atualizado_em = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- =====================================================================
-- tenant_origem — origem dos dados (banco ERP + empresa)
-- =====================================================================
CREATE TABLE IF NOT EXISTS tenant_origem (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    banco_ref     varchar(120) NOT NULL,   -- identificador do banco no cslogin.xml
    cod_empresa   integer      NOT NULL,   -- CodEmpresa no ERP
    nome_empresa  varchar(200),
    ativo         boolean      NOT NULL DEFAULT true,
    criado_em     timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT uq_tenant_banco_empresa UNIQUE (banco_ref, cod_empresa)
);
COMMENT ON TABLE  tenant_origem IS 'Multi-tenant lógico: combinação banco ERP + empresa.';
COMMENT ON COLUMN tenant_origem.banco_ref IS 'Chave do banco conforme cslogin.xml.';

-- =====================================================================
-- usuario_painel — operadores/gerentes do Desktop (espelho p/ JWT e auditoria)
-- A autenticação valida no ERP (Usuarios.InativoSN / EmpresasAutorizado);
-- aqui guardamos apenas a identidade para emitir token e auditar autoria.
-- =====================================================================
CREATE TABLE IF NOT EXISTS usuario_painel (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    login         varchar(120) NOT NULL,
    nome          varchar(200),
    perfil        perfil_usuario NOT NULL DEFAULT 'OPERADOR',
    ativo         boolean      NOT NULL DEFAULT true,
    criado_em     timestamptz  NOT NULL DEFAULT now(),
    CONSTRAINT uq_usuario_painel_login UNIQUE (login)
);

-- =====================================================================
-- motorista — PROJEÇÃO do Transportador do ERP (não há cadastro novo).
-- Mapeia o cadastro existente (Transportadores) e guarda apenas o
-- necessário para autenticar o app e vincular dispositivos.
-- =====================================================================
CREATE TABLE IF NOT EXISTS motorista (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id         uuid NOT NULL REFERENCES tenant_origem(id),
    cod_transportador integer NOT NULL,        -- chave no ERP (Transportadores)
    nome              varchar(200),
    documento         varchar(40),             -- mascarável na serialização (LGPD)
    telefone          varchar(40),             -- mascarável (LGPD)
    placa_veiculo     varchar(10),             -- Transportadores.PlacaVeiculo
    login             varchar(120) NOT NULL,   -- credencial de acesso ao app
    senha_hash        varchar(255),            -- bcrypt/argon2; null até 1º acesso
    ativo             boolean NOT NULL DEFAULT true,
    criado_em         timestamptz NOT NULL DEFAULT now(),
    atualizado_em     timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_motorista_login UNIQUE (login),
    CONSTRAINT uq_motorista_transportador UNIQUE (tenant_id, cod_transportador)
);
COMMENT ON TABLE motorista IS 'Projeção do Transportador do ERP + credenciais de app.';
CREATE TRIGGER trg_motorista_upd BEFORE UPDATE ON motorista
    FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();
CREATE INDEX IF NOT EXISTS ix_motorista_placa ON motorista (placa_veiculo);

-- =====================================================================
-- device — dispositivo do motorista (push / sessão)
-- =====================================================================
CREATE TABLE IF NOT EXISTS device (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    motorista_id  uuid NOT NULL REFERENCES motorista(id) ON DELETE CASCADE,
    plataforma    plataforma_device NOT NULL,
    push_token    varchar(255),
    ultimo_login  timestamptz,
    criado_em     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_device_motorista ON device (motorista_id);

-- =====================================================================
-- rota — cabeçalho da rota (snapshot do transportador/carga)
-- =====================================================================
CREATE TABLE IF NOT EXISTS rota (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id          uuid NOT NULL REFERENCES tenant_origem(id),
    codigo             bigint GENERATED ALWAYS AS IDENTITY,  -- número legível
    placa_veiculo      varchar(10)  NOT NULL,
    transportador_nome varchar(200),                          -- snapshot
    motorista_id       uuid REFERENCES motorista(id),
    data_abertura      date NOT NULL,                         -- Cargas.DataAbertura
    status             status_rota NOT NULL DEFAULT 'RASCUNHO',
    distancia_total_m  integer,                               -- OSRM
    tempo_estimado_s   integer,                               -- OSRM
    geometria          geography(LineString, 4326),           -- polyline da rota
    criado_por         uuid REFERENCES usuario_painel(id),
    criado_em          timestamptz NOT NULL DEFAULT now(),
    atualizado_em      timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_rota_codigo UNIQUE (codigo)
);
CREATE TRIGGER trg_rota_upd BEFORE UPDATE ON rota
    FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();
CREATE INDEX IF NOT EXISTS ix_rota_tenant_data ON rota (tenant_id, data_abertura);
CREATE INDEX IF NOT EXISTS ix_rota_placa_data  ON rota (placa_veiculo, data_abertura);
CREATE INDEX IF NOT EXISTS ix_rota_status      ON rota (status);
CREATE INDEX IF NOT EXISTS ix_rota_motorista   ON rota (motorista_id, status);

-- =====================================================================
-- entrega — uma por NotaSaida (origem do card). Snapshot do ERP.
-- =====================================================================
CREATE TABLE IF NOT EXISTS entrega (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    rota_id            uuid NOT NULL REFERENCES rota(id) ON DELETE CASCADE,
    sequencia          integer NOT NULL,           -- ordem atual (otimizada/ajustada)
    sequencia_original integer,                     -- ordem da otimização (rastreabilidade)
    cod_carga          integer,                     -- Cargas.CodCarga
    cod_empresa        integer,                     -- snapshot
    numero_nota        varchar(30),                 -- NotaSaida.Numero
    num_pedido         varchar(30),                 -- NotaSaida.NumPedido
    nfe_tipo_serie     integer,                     -- SerieNotaFiscal.TipoSerie (12/18 => NFe)
    nfe_chave_acesso   varchar(60),                 -- '' => não autorizada
    cep                varchar(12),
    endereco           varchar(255),
    numero_end         varchar(20),
    latitude           double precision,
    longitude          double precision,
    geo_ponto          geography(Point, 4326),      -- derivado de lat/lng
    geo_accuracy       geo_accuracy DEFAULT 'FALHOU',
    geo_provider       varchar(40),
    status             status_entrega NOT NULL DEFAULT 'PENDENTE',
    criado_em          timestamptz NOT NULL DEFAULT now(),
    atualizado_em      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN entrega.nfe_chave_acesso IS 'NFEChaveAcesso; quando NFe (tipo 12/18) e != '''' => status Autorizada.';
CREATE TRIGGER trg_entrega_upd BEFORE UPDATE ON entrega
    FOR EACH ROW EXECUTE FUNCTION set_atualizado_em();
CREATE INDEX IF NOT EXISTS ix_entrega_rota_seq    ON entrega (rota_id, sequencia);
CREATE INDEX IF NOT EXISTS ix_entrega_rota_status ON entrega (rota_id, status);
CREATE INDEX IF NOT EXISTS ix_entrega_cep         ON entrega (cep);
CREATE INDEX IF NOT EXISTS gix_entrega_ponto      ON entrega USING gist (geo_ponto);

-- =====================================================================
-- entrega_status_hist — auditoria de cada mudança de status (escopo)
-- =====================================================================
CREATE TABLE IF NOT EXISTS entrega_status_hist (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entrega_id  uuid NOT NULL REFERENCES entrega(id) ON DELETE CASCADE,
    status      status_entrega NOT NULL,
    latitude    double precision,
    longitude   double precision,
    ocorrido_em timestamptz NOT NULL DEFAULT now(),
    origem      origem_evento NOT NULL DEFAULT 'MOBILE',
    observacao  text
);
CREATE INDEX IF NOT EXISTS ix_entrega_hist_entrega ON entrega_status_hist (entrega_id, ocorrido_em);

-- =====================================================================
-- posicao_veiculo — telemetria GPS (alto volume).
-- Particionamento por tempo recomendado no roadmap (Fase 8). Tabela base abaixo.
-- =====================================================================
CREATE TABLE IF NOT EXISTS posicao_veiculo (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rota_id       uuid REFERENCES rota(id) ON DELETE SET NULL,
    motorista_id  uuid REFERENCES motorista(id) ON DELETE SET NULL,
    posicao       geography(Point, 4326) NOT NULL,
    velocidade    real,                 -- m/s
    direcao       real,                 -- graus (0-360)
    precisao_m    real,
    capturado_em  timestamptz NOT NULL, -- horário do GPS no dispositivo
    recebido_em   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_posicao_rota_tempo ON posicao_veiculo (rota_id, capturado_em);
CREATE INDEX IF NOT EXISTS gix_posicao_ponto     ON posicao_veiculo USING gist (posicao);

-- =====================================================================
-- geocode_cache — endereço normalizado -> coordenada (compartilhado, central)
-- =====================================================================
CREATE TABLE IF NOT EXISTS geocode_cache (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    hash_endereco  varchar(64) NOT NULL,  -- sha256 do endereço normalizado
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
);
CREATE INDEX IF NOT EXISTS ix_geocode_cep ON geocode_cache (cep);

-- =====================================================================
-- Permissões para o usuário da aplicação (somente se o role existir).
-- No Neon, se você usar o role padrão (ex.: neondb_owner) como usuário da
-- aplicação, este bloco é simplesmente ignorado — sem erro.
-- =====================================================================
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'roteirizacao_app') THEN
        EXECUTE 'GRANT USAGE ON SCHEMA public TO roteirizacao_app';
        EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO roteirizacao_app';
        EXECUTE 'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO roteirizacao_app';
        EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO roteirizacao_app';
        EXECUTE 'ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO roteirizacao_app';
    END IF;
END
$$;

-- Fim do schema.
