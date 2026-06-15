# Setup — Fase 0

Esqueleto dos três projetos + infra. Pré-requisitos por projeto abaixo.

## Banco central (Neon)

O schema já está aplicado no Neon (ver [infra/sql/NEON.md](infra/sql/NEON.md)).
Para alinhar o Alembic ao banco existente **sem recriar nada**, faça o *stamp* da
baseline — instruções em [api/README.md](api/README.md#alembic-baseline-stamp).

## api/ (FastAPI)

```bash
cd api
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env            # edite com as connection strings do Neon
uvicorn app.main:app --reload     # http://127.0.0.1:8000/health  e  /docs
```

## desktop/ (Kivy/KivyMD)

```bash
cd desktop
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"
python -m app.main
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

- Lint/format Python: `ruff check .` e `ruff format .` (config em cada `pyproject.toml`).
- Testes Python: `pytest` em `api/` e `desktop/`.
- CI roda lint + testes automaticamente (ver [.github/workflows/ci.yml](.github/workflows/ci.yml)).
