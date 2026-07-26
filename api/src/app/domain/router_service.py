"""PARQUEADO — Fase 4 (otimizacao de sequencia via OSRM, ADR-06).

Movido de ``desktop/src/app/domain/`` na Fase 0: o ADR-06 coloca o OSRM atras da
API, nao no desktop. Pendencias da Fase 4:

* ``base_url`` fixo em ``http://localhost:5000`` — usar ``settings.osrm_base_url``,
  que ja existe em ``app.core.config``.
* A ordenacao por ``trips_index`` esta errada: no ``/trip`` do OSRM o array
  ``waypoints`` vem na ordem de entrada e ``waypoint_index`` e a posicao na viagem
  otimizada. Validar contra um OSRM real antes de confiar no resultado.
* ``print`` deve virar ``structlog``.
"""

import httpx


class OSRMService:
    """Integração com OSRM (ADR-06)."""

    def __init__(self, base_url: str = "http://localhost:5000"):
        self.base_url = base_url

    async def otimizar_sequencia(self, coordenadas: list[dict[str, float]]) -> list[int]:
        """
        Utiliza o endpoint /trip do OSRM para resolver o Problema do Caixeiro Viajante (TSP).
        Retorna a lista de índices na ordem otimizada.
        """
        if len(coordenadas) < 2:
            return list(range(len(coordenadas)))

        # Formato: lon,lat;lon,lat...
        coords_str = ";".join([f"{c['lon']},{c['lat']}" for c in coordenadas])
        url = (
            f"{self.base_url}/trip/v1/driving/{coords_str}"
            "?source=first&destination=last&roundtrip=false"
        )

        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url)
                data = response.json()

                if data.get("code") == "Ok":
                    trip_waypoints = sorted(data["waypoints"], key=lambda x: x["trips_index"])
                    return [wp["waypoint_index"] for wp in trip_waypoints]

        except Exception as e:
            print(f"Erro no OSRM: {e}")

        return list(range(len(coordenadas)))  # Fallback para ordem original
