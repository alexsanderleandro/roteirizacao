"""PARQUEADO — schemas das Fases 4/5, consumidos por ``rotas_otimizacao.py``.

Movido de ``desktop/src/app/infrastructure/erp/rota.py`` na Fase 0 (eram schemas
Pydantic da API, nao um repositorio de ERP). Pendencia: ``EntregaStatusUpdateRequest``
e importado por ``rotas_otimizacao`` mas nunca foi definido.
"""

from pydantic import BaseModel


class EntregaOtimizacaoRequest(BaseModel):
    """Dados de entrada para o processo de otimização."""

    id_referencia: str  # Número da nota ou ID interno
    endereco_completo: str
    cep: str


class EntregaOtimizadaResponse(BaseModel):
    """Resultado de uma entrega após geocodificação e ordenação."""

    id_referencia: str
    latitude: float | None
    longitude: float | None
    sequencia: int
    geo_confianca: str
    geocodificado: bool


class RotaOtimizadaResponse(BaseModel):
    """Resposta completa da otimização."""

    entregas: list[EntregaOtimizadaResponse]
    distancia_total_m: float = 0
    tempo_estimado_s: float = 0
    geometria: str | None = None  # Polyline para o mapa


class EntregaPersistRequest(BaseModel):
    cod_carga: int
    cod_empresa: int
    numero_nota: str
    num_pedido: str
    cliente_nome: str
    cep: str
    endereco: str
    numero_end: str
    bairro: str
    cidade: str
    uf: str
    peso_bruto: float
    valor_nota: float
    latitude: float | None
    longitude: float | None
    geo_confianca: str
    sequencia: int


class RotaPersistRequest(BaseModel):
    placa_veiculo: str
    transportador_nome: str
    distancia_total_m: int
    tempo_estimado_s: int
    entregas: list[EntregaPersistRequest]
