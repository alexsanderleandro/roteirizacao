# Infra — Docker

Ambiente de desenvolvimento. **Em produção o banco é o Neon** (serverless,
ver [sql/NEON.md](sql/NEON.md)); o Postgres+PostGIS local aqui é só para dev/teste offline.

## PostgreSQL + PostGIS

```bash
copy .env.example .env          # edite a senha
docker compose up -d db
```

O banco sobe vazio; as tabelas vêm das migrações do Alembic, as mesmas aplicadas
em produção (uma fonte só de schema):

```bash
cd ../api
# no api/.env: DATABASE_URL e MIGRATION_DATABASE_URL apontando para o banco local
uv run alembic upgrade head
```

Connection string local (API): `postgresql+psycopg://roteirizacao_app:SENHA@localhost:5432/roteirizacao`

Para recomeçar do zero: `docker compose down -v` (apaga o volume) e repita os passos.

## OSRM (Fase 4 — opcional)

Roteamento/otimização self-hosted. Precisa preparar um extrato `.osm.pbf` (ex.: Geofabrik)
em `infra/osrm/` antes de subir:

```bash
cd infra/osrm
# 1) baixe o extrato da regiao, ex.: sudeste-latest.osm.pbf -> regiao.osm.pbf
docker run -t -v "${PWD}:/data" osrm/osrm-backend osrm-extract -p /opt/car.lua /data/regiao.osm.pbf
docker run -t -v "${PWD}:/data" osrm/osrm-backend osrm-partition /data/regiao.osrm
docker run -t -v "${PWD}:/data" osrm/osrm-backend osrm-customize /data/regiao.osrm
# 2) suba o servico
cd ..
docker compose --profile osrm up -d osrm   # http://localhost:5000
```

Ajuste `OSRM_PBF_NAME` no `.env` se o arquivo não se chamar `regiao`.

## Nominatim (Fase 3)

Geocodificação self-hosted entra na Fase 3 (alto uso de RAM/disco); até lá, usa-se
o Nominatim público com cache agressivo (`geocode_cache`).
