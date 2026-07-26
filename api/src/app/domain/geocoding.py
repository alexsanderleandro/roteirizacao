"""PARQUEADO — Fase 4 (geocodificacao com cache, ADR-05).

Movido de ``desktop/src/app/domain/`` na Fase 0: recebe uma sessao do banco
CENTRAL (tabela ``geocode_cache``), logo pertence a API, nao ao desktop.
Pendencias da Fase 4:

* O cache usa ``md5(:addr)``, mas ``infra/sql/001_schema.sql`` documenta
  ``hash_endereco`` como sha256 — alinhar antes de popular o cache.
* ``accuracy`` recebe ``data[0]["type"]`` do Nominatim ("house", "residential"...),
  mas a coluna e o enum ``geo_accuracy``
  ('EXATO'|'CEP'|'MUNICIPIO'|'MANUAL'|'FALHOU') — o INSERT falha hoje.
* O parametro ``cep`` e recebido e nunca usado; falta o fallback em camadas
  endereco -> CEP -> municipio previsto no ADR-05.
* Falta o throttle de 1 req/s exigido pela politica de uso do Nominatim.
* ``base_url`` fixo — usar ``settings.nominatim_base_url``, que ja existe.
"""

import httpx
from sqlalchemy import text
from sqlalchemy.orm import Session


class GeocodingService:
    """Serviço de geocodificação com Cache (ADR-05)."""

    def __init__(self, db_session: Session):
        self.db = db_session
        self.base_url = "https://nominatim.openstreetmap.org/search"
        self.headers = {"User-Agent": "RoteirizacaoApp/1.0"}

    async def buscar_coordenadas(
        self, endereco_completo: str, cep: str
    ) -> tuple[float | None, float | None, str]:
        """
        Busca no cache local antes de consultar o Nominatim.
        """
        # 1. Tentar Cache
        cache_query = text("""
            SELECT latitude, longitude, accuracy FROM geocode_cache 
            WHERE hash_endereco = md5(:addr)
        """)
        cached = self.db.execute(cache_query, {"addr": endereco_completo.lower()}).fetchone()

        if cached:
            return cached.latitude, cached.longitude, cached.accuracy

        # 2. Consultar Nominatim (Fallback)
        try:
            async with httpx.AsyncClient() as client:
                params = {"q": endereco_completo, "format": "json", "limit": 1, "addressdetails": 1}
                response = await client.get(self.base_url, params=params, headers=self.headers)
                data = response.json()

                if data:
                    lat, lon = float(data[0]["lat"]), float(data[0]["lon"])
                    accuracy = data[0]["type"]

                    # Salvar no Cache
                    self.db.execute(
                        text("""
                        INSERT INTO geocode_cache
                            (id, hash_endereco, latitude, longitude, accuracy, criado_em)
                        VALUES (gen_random_uuid(), md5(:addr), :lat, :lon, :acc, now())
                    """),
                        {
                            "addr": endereco_completo.lower(),
                            "lat": lat,
                            "lon": lon,
                            "acc": accuracy,
                        },
                    )
                    self.db.commit()

                    return lat, lon, accuracy
        except Exception as e:
            print(f"Erro no geocode: {e}")

        return None, None, "FALHOU"
