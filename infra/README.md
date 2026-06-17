# Infra — Docker

Ambiente de desenvolvimento. **Em produção o banco é o Neon** (serverless,
ver [sql/NEON.md](sql/NEON.md)); o Postgres+PostGIS local aqui é só para dev/teste offline.

## PostgreSQL + PostGIS

```bash
copy .env.example .env          # edite a senha
docker compose up -d db
```

O `sql/001_schema.sql` é aplicado automaticamente na **primeira** subida do volume
(via `docker-entrypoint-initdb.d`). Para reaplicar do zero:

```bash
docker compose down -v          # apaga o volume db_data
docker compose up -d db
```

Connection string local (API): `postgresql+psycopg://roteirizacao_app:SENHA@localhost:5432/roteirizacao`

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
