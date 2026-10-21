# Scripts SQL — Banco Central

> **Histórico.** O schema evolui só por migrações Alembic (`api/alembic/versions`).
> `001_schema.sql` é o schema **inicial** e está defasado; para criar um banco novo use
> `uv run alembic upgrade head` em `api/`. O `000_create_database.sql` continua útil para
> criar banco e usuário num PostgreSQL próprio (fora do Neon).

Pré-requisito: **PostgreSQL 15+** com a extensão **PostGIS** disponível
(`postgresql-15-postgis-3` no Linux; no Windows o instalador do PostGIS via Stack Builder).

## Ordem de execução

```bash
# 1) Conecte como superusuário (postgres) e crie banco + usuário da aplicação.
#    Edite a senha em 000_create_database.sql antes.
psql -U postgres -h localhost -f 000_create_database.sql

# 2) Conecte ao banco recém-criado e crie o schema.
psql -U postgres -h localhost -d roteirizacao -f 001_schema.sql
```

No `psql` interativo, alternativa:

```sql
\i 000_create_database.sql
\c roteirizacao
\i 001_schema.sql
```

## Observações

- As extensões `pgcrypto` (para `gen_random_uuid()`) e `postgis` são criadas pelo `001`.
  Em serviços gerenciados (Azure Database / AWS RDS), habilite PostGIS pelo painel do provedor
  caso `CREATE EXTENSION` exija privilégio especial.
- O usuário `roteirizacao_app` é quem a API (FastAPI) usará — não use o superusuário na aplicação.
- Quando a API entrar (Fase 1), o versionamento do schema passa a ser feito por **Alembic**;
  estes scripts servem para a criação inicial manual que você pediu e como referência da
  migração `0001_initial`.
- `posicao_veiculo` é alto volume — na Fase 8 vira tabela particionada por `capturado_em`.
