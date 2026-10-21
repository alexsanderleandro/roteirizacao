# Setup no Neon (Postgres serverless)

> **Histórico — foi assim que o banco atual foi criado.** Para um projeto Neon **novo**,
> não rode o `001_schema.sql` (está defasado): aponte `MIGRATION_DATABASE_URL` para o
> endpoint DIRECT e rode `uv run alembic upgrade head` em `api/` — ou o workflow
> "Migrar banco (Neon)" do GitHub Actions (ver [docs/DEPLOY.md](../../docs/DEPLOY.md)).

No Neon o banco e o role já vêm prontos com o projeto, então **não** se usa o
`000_create_database.sql`. Basta rodar o `001_schema.sql` no banco do projeto.

## Passo a passo

1. **Crie o projeto** no console do Neon. Anote:
   - host (ex.: `ep-xxx-123456.sa-east-1.aws.neon.tech`)
   - database (ex.: `neondb`)
   - role/owner (ex.: `neondb_owner`) e a senha
   - Prefira a região mais próxima (ex.: `sa-east-1` São Paulo) para menor latência.

2. **Confirme o PostGIS disponível** (SQL Editor do Neon ou psql):
   ```sql
   SELECT * FROM pg_available_extensions WHERE name = 'postgis';
   ```
   O Neon oferece PostGIS; o `001_schema.sql` cria a extensão sozinho.

3. **Rode o schema** usando a connection string **DIRECT** (sem `-pooler`):
   ```bash
   psql "postgresql://neondb_owner:SENHA@ep-xxx.sa-east-1.aws.neon.tech/neondb?sslmode=require" \
        -f 001_schema.sql
   ```
   Ou cole o conteúdo no **SQL Editor** do console do Neon.

4. (Opcional) **Role de aplicação separado.** Por padrão a API pode usar o próprio
   `neondb_owner`. Se quiser um usuário com menos privilégios:
   ```sql
   CREATE ROLE roteirizacao_app LOGIN PASSWORD 'TROCAR';
   ```
   Rode isso **antes** do `001_schema.sql` — o bloco de GRANT do schema o detecta e
   aplica as permissões automaticamente.

## Connection strings (guardar para a API — Fase 1)

O Neon expõe dois endpoints:

| Uso | Endpoint | Por quê |
|-----|----------|---------|
| **Migrações Alembic** e este schema | **DIRECT** (host sem `-pooler`) | DDL e migrações não funcionam bem atrás do pooler. |
| **API em runtime** (FastAPI) | **POOLED** (host com `-pooler`) | PgBouncer aguenta muitas conexões simultâneas (serverless). |

Exemplo (a API guardará isto em variável de ambiente, nunca no código):
```
# runtime (pooled)
DATABASE_URL=postgresql+psycopg://neondb_owner:SENHA@ep-xxx-pooler.sa-east-1.aws.neon.tech/neondb?sslmode=require

# migrações (direct)
MIGRATION_DATABASE_URL=postgresql+psycopg://neondb_owner:SENHA@ep-xxx.sa-east-1.aws.neon.tech/neondb?sslmode=require
```

## Observações Neon

- **SSL é obrigatório** — sempre `?sslmode=require`.
- **Autosuspend:** o compute do Neon hiberna quando ocioso; a 1ª query após pausa tem
  *cold start* (~centenas de ms). Para o painel em tempo real (WebSocket ativo) isso não
  é problema; vale saber para os primeiros acessos do dia.
- **Branches:** dá para criar um branch `dev` do banco para testes sem afetar produção.
- Com pooled connection, evite recursos de sessão/`SET` persistente; a API já será stateless.
