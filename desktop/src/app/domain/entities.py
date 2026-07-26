from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class EntregaERP:
    """Representa o snapshot de uma nota fiscal vinda do ERP."""

    cod_empresa: int
    cod_carga: int
    #: NotaSaida.CodCliente (nvarchar 8). Entra na chave de agrupamento para que
    #: dois clientes no mesmo endereco — shopping, condominio — nao virem um card
    #: so. Na base medida isso nunca ocorreu, mas custa nada proteger.
    cod_cliente: str
    numero_nota: str
    num_pedido: str
    data_emissao: date
    cliente_nome: str
    cep: str
    endereco: str
    numero_end: str
    bairro: str
    cidade: str
    uf: str
    peso_bruto: float
    # A coluna no ERP e NotaSaida.ValorNota (money) — nao existe ValorTotal.
    valor_nota: float = 0.0
    nfe_chave: str | None = None
    status_nfe: str = "Pendente"  # Autorizada, etc.
    sequencia: int = 0
    latitude: float | None = None
    longitude: float | None = None
    geo_confianca: str = "Não Geocodificado"  # EXATO, CEP, MUNICIPIO, FALHOU
    geocodificado: bool = False
