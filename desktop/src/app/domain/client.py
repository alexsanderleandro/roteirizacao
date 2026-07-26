import httpx

from app.domain.entities import EntregaERP


class RoteirizacaoApiClient:
    """Cliente para comunicação com a API Central."""

    def __init__(self, base_url: str):
        self.base_url = base_url

    async def otimizar_rota(self, entregas: list[EntregaERP]) -> list[dict]:
        """
        Envia a lista de entregas para a API geocodificar e otimizar.
        Retorna a lista de resultados (lat, lon, sequencia).
        """
        payload = [
            {
                "id_referencia": e.numero_nota,
                "endereco_completo": (
                    f"{e.endereco}, {e.numero_end}, {e.bairro}, {e.cidade} - {e.uf}"
                ),
                "cep": e.cep,
            }
            for e in entregas
        ]

        async with httpx.AsyncClient() as client:
            response = await client.post(
                f"{self.base_url}/rotas/otimizar", json=payload, timeout=60.0
            )
            response.raise_for_status()
            return response.json()["entregas"]
