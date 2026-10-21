# Setup

Pré-requisitos e comandos para rodar cada projeto localmente. Para publicar a API, veja
[docs/DEPLOY.md](docs/DEPLOY.md).

Os projetos Python usam o **[uv](https://docs.astral.sh/uv/)**: ele cria o ambiente com a
versão exata de cada pacote registrada no `uv.lock`, a mesma do CI e da imagem Docker.

```bash
py -3.13 -m pip install --user uv     # uma vez por máquina
```

> Rede com inspeção de HTTPS (antivírus ou proxy corporativo)? Defina `UV_SYSTEM_CERTS=1`
> para o uv usar os certificados do Windows.

## Banco central (Neon)

O schema já está aplicado no Neon (ver [infra/sql/NEON.md](infra/sql/NEON.md)).
Para alinhar o Alembic ao banco existente **sem recriar nada**, faça o *stamp* da
baseline — instruções em [api/README.md](api/README.md#alembic-baseline-stamp).

## api/ (FastAPI)

```bash
cd api
uv sync                           # cria .venv (Python 3.13) com as dependências travadas
copy .env.example .env            # edite com as connection strings do Neon
uv run uvicorn app.main:app --reload   # http://127.0.0.1:8000/health  e  /docs
```

## desktop/ (PySide6)

Exige Python 3.13. O assistente lê o `cslogin.xml` (padrão: `C:\ceosoftware`) e
conecta ao SQL Server por Windows Authentication.

```bash
cd desktop
uv sync
uv run python -m app.main
```

## mobile/ (Flutter)

```bash
cd mobile
flutter pub get
flutter run
```

## infra/ (Docker)

PostgreSQL+PostGIS local (alternativa ao Neon para dev) e OSRM:

```bash
cd infra
copy .env.example .env
docker compose up -d db          # sobe só o Postgres+PostGIS
# OSRM exige baixar/preparar um .osm.pbf antes — ver infra/README.md
```

## Qualidade

Em `api/` ou `desktop/`:

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov
```

- Pacote novo: `uv add <pacote>` (ou `uv add --group dev <pacote>`) — atualiza o
  `pyproject.toml` e o `uv.lock` juntos. Commite os dois.
- O CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) roda tudo isso, mais auditoria
  de vulnerabilidades, as migrações num PostgreSQL real e o build da imagem Docker.
