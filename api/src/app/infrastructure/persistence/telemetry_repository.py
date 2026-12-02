"""PARQUEADO — Fase 7 (tempo real). NAO registrado em main.py.

Movido de ``desktop/src/app/domain/`` na Fase 0. Pendencias a resolver na Fase 7:

* ``registrar_evento_geofence`` grava ``origem='sistema'`` e ``status='CHEGANDO'``,
  mas os enums em ``infra/sql/001_schema.sql`` sao ``origem_evento``
  ('MOBILE'|'PAINEL'|'SISTEMA') e ``status_entrega``
  ('PENDENTE'|'EM_ANDAMENTO'|'CONCLUIDA'|'CANCELADA') — os INSERTs falham hoje.
* Usar os models ORM de ``app.infrastructure.db.models`` em vez de SQL cru.
"""

from sqlalchemy import text
from sqlalchemy.orm import Session


class TelemetryRepository:
    """Encapsula a persistência de dados geográficos no PostGIS (ADR-04/07)."""

    def __init__(self, db: Session):
        self.db = db

    def salvar_posicao(
        self, rota_id: str, lat: float, lon: float, velocidade: float, capturado_em: str
    ):
        """Insere a posição utilizando funções espaciais do PostGIS para indexação eficiente."""
        query = text("""
            INSERT INTO posicao_veiculo (rota_id, posicao, velocidade, capturado_em, recebido_em)
            VALUES (
                :rota_id, 
                ST_SetSRID(ST_MakePoint(:lon, :lat), 4326), 
                :vel, 
                :cap, 
                now()
            )
        """)
        self.db.execute(
            query,
            {"rota_id": rota_id, "lat": lat, "lon": lon, "vel": velocidade, "cap": capturado_em},
        )
        self.db.commit()

    def registrar_evento_geofence(
        self, entrega_id: str, evento: str, lat: float, lon: float, timestamp: str
    ):
        """Registra a entrada/saída do raio do cliente no histórico de status."""
        query = text("""
            INSERT INTO entrega_status_hist
                (entrega_id, status, latitude, longitude, ocorrido_em, origem, observacao)
            VALUES (:entrega_id, :status, :lat, :lon, :ts, 'sistema', :obs)
        """)
        self.db.execute(
            query,
            {
                "entrega_id": entrega_id,
                "status": "CHEGANDO",
                "lat": lat,
                "lon": lon,
                "ts": timestamp,
                "obs": f"Geofence: {evento}",
            },
        )
        self.db.commit()
