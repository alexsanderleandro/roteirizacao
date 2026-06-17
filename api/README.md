# API Central — Roteirização (FastAPI)

Único ponto de escrita no banco central. Clean Architecture, JWT, REST + WebSocket.

## Estrutura

```
src/app/
├─ core/             # config (pydantic-settings), logging estruturado
├─ domain/           # entidades, enums, regras puras (sem framework)
├─ application/      # casos de uso, ports (interfaces), DTOs
├─ infrastructure/   # SQLAlchemy (db/base, db/models), repos, clients OSRM/Nominatim, JWT
└─ presentation/     # routers REST, WebSocket, schemas Pydantic
alembic/             # migrações (env.py usa MIGRATION_DATABASE_URL — endpoint DIRECT)
tests/
```

## Rodar local

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows
pip install -e ".[dev]"
copy .env.example .env              # preencha as connection strings do Neon
uvicorn app.main:app --reload
```

- Liveness: <http://127.0.0.1:8000/health>
- Readiness (checa o banco): <http://127.0.0.1:8000/health/db>
- Swagger: <http://127.0.0.1:8000/docs>

## Qualidade

```bash
ruff check . && ruff format --check .
mypy
pytest
```

## Alembic — baseline (stamp)

O schema já está aplicado no Neon (via `infra/sql/001_schema.sql`). Para o Alembic
reconhecer o banco como **já migrado sem recriar nada**, faça o *stamp* da baseline:

```bash
# .env preenchido com MIGRATION_DATABASE_URL (endpoint DIRECT, sem -pooler)
alembic stamp 0001
alembic current        # deve mostrar 0001 (head)
```

Se estiver na raiz do repositorio, use a venv da API e o `alembic.ini` da raiz:

```bash
.\api\.venv\Scripts\python.exe -m alembic current
.\api\.venv\Scripts\python.exe -m alembic stamp 0001
```

> ⚠️ **Não** rode `alembic upgrade head` contra o Neon agora — o schema já existe.
> O `upgrade()` da `0001` serve para reconstruir o schema do zero em bancos novos
> (CI, branch de dev) e é idempotente.

A partir da **Fase 1**, os models ORM entram em `infrastructure/db/models.py` e as
mudanças de schema passam a ser geradas por `alembic revision --autogenerate`.
