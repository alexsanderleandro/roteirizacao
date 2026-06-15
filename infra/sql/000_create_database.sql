-- =====================================================================
-- 000_create_database.sql
-- Criação do banco e do usuário da aplicação (rodar conectado em "postgres").
-- Ajuste a senha antes de executar em produção.
-- =====================================================================

-- 1) Usuário da aplicação (login do serviço FastAPI)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'roteirizacao_app') THEN
        CREATE ROLE roteirizacao_app LOGIN PASSWORD 'TROCAR_ESTA_SENHA';
    END IF;
END
$$;

-- 2) Banco de dados
--    (CREATE DATABASE não pode rodar dentro de bloco/transação; execute solto)
--
--    Por padrão herda o locale do servidor (portável: funciona em Windows, Linux,
--    Azure Database e AWS RDS). Mantemos apenas ENCODING = UTF8.
CREATE DATABASE roteirizacao
    WITH OWNER = roteirizacao_app
         ENCODING = 'UTF8'
         TEMPLATE = template0;

--    Se quiser forçar o locale explicitamente, use UMA das opções abaixo
--    (substitua o CREATE acima). Os nomes de locale diferem por sistema:
--
--    -- Linux / servidores gerenciados (locale instalado):
--    -- CREATE DATABASE roteirizacao WITH OWNER = roteirizacao_app
--    --     ENCODING = 'UTF8' TEMPLATE = template0
--    --     LC_COLLATE = 'pt_BR.UTF-8' LC_CTYPE = 'pt_BR.UTF-8';
--
--    -- Windows (PostgreSQL nativo):
--    -- CREATE DATABASE roteirizacao WITH OWNER = roteirizacao_app
--    --     ENCODING = 'UTF8' TEMPLATE = template0
--    --     LC_COLLATE = 'Portuguese_Brazil.1252' LC_CTYPE = 'Portuguese_Brazil.1252';

-- 3) Em seguida conecte-se ao banco "roteirizacao" e rode 001_schema.sql:
--      \c roteirizacao
--      \i 001_schema.sql
