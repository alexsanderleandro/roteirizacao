"""Leitura direta do ERP do cliente (read-only, ADR-03).

Nomes de coluna conferidos contra o schema real do ERP (ver
``desktop/sql/validacao_colunas_erp.sql``).

O endereco de entrega vem de ``NotaSaida.CodEndereco``:

* ``CodEndereco = 0``  -> endereco principal do cliente (``Clientes``)
* ``CodEndereco > 0``  -> ``ClientesEnderecosAdicionais``

Nao ha fallback para ``NotaSaidaAdicionaisNFe``: a amostra da base real mostrou
2896 notas com CodEndereco=0, 94 com >0 e nenhuma NULL, entao as duas tabelas de
cliente cobrem 100% dos casos.

Atencao aos nomes: e ``Cep``/``Estado`` (nao CEP/UF), o valor e ``ValorNota`` (nao
ValorTotal), a placa do veiculo e ``PlacaTransportador`` (``Cargas`` nao tem
PlacaVeiculo nem CodTransportador) e a chave da NFe fica em
``NotaSaida.NFeChaveAcesso``, nao em ``SerieNotaFiscal``.

Pendente para a Fase 3: filtrar por ``TipoSerie`` 12/18 (= NFe) exige juntar
``SerieNotaFiscal`` por (``CodEmpresa``, ``Serie``) — a coluna ``NotaSaida.Serie``
existe (nvarchar 3). Hoje o status Autorizada/Pendente sai so da chave da NFe.
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import bindparam, create_engine, text

from app.application.models import CargaRef, TransportadorRef
from app.domain.entities import EntregaERP


def _to_float(valor) -> float:
    """Campos numericos do ERP chegam NULL com frequencia; NULL vale zero aqui."""
    return 0.0 if valor is None else float(valor)


def _to_str(valor) -> str:
    return "" if valor is None else str(valor).strip()


class SQLAlchemyErpRepository:
    """Le dados do ERP via SQLAlchemy (somente leitura)."""

    def __init__(self, connection_string: str):
        # O Desktop roda na rede do cliente, acessando o SQL Server/PG direto.
        self.engine = create_engine(connection_string)

    def listar_entregas_por_carga(self, cod_empresa: int, cod_carga: int) -> list[EntregaERP]:
        """Entregas de uma carga, com o endereco resolvido por ``CodEndereco``.

        A carga e identificada por (CodEmpresa, CodCarga): ``CodCarga`` se repete
        entre empresas, entao filtrar so por ele misturaria entregas de empresas
        diferentes numa mesma rota.
        """
        query = text("""
            SELECT
                n.CodEmpresa, n.CodCarga, n.CodCliente,
                n.Numero, n.NumPedido, n.DataEmissao,
                n.NomeCliente, n.PesoBruto, n.ValorNota, n.NFeChaveAcesso,
                COALESCE(ea.Cep, c.Cep)             AS Cep,
                COALESCE(ea.Endereco, c.Endereco)   AS Endereco,
                COALESCE(ea.NumeroEnd, c.NumeroEnd) AS NumeroEnd,
                COALESCE(ea.Bairro, c.Bairro)       AS Bairro,
                COALESCE(ea.Cidade, c.Cidade)       AS Cidade,
                COALESCE(ea.Estado, c.Estado)       AS Estado
            FROM NotaSaida n WITH (NOLOCK)
            -- CodEndereco = 0: endereco principal do cliente
            LEFT JOIN Clientes c WITH (NOLOCK)
                   ON c.CodCliente = n.CodCliente
                  AND n.CodEndereco = 0
            -- CodEndereco > 0: endereco adicional especifico
            LEFT JOIN ClientesEnderecosAdicionais ea WITH (NOLOCK)
                   ON ea.CodCliente = n.CodCliente
                  AND ea.CodEndereco = n.CodEndereco
                  AND n.CodEndereco > 0
            WHERE n.CodEmpresa = :empresa
              AND n.CodCarga = :carga
              AND n.Situacao = 'F'
        """)

        with self.engine.connect() as conn:
            result = conn.execute(query, {"empresa": cod_empresa, "carga": cod_carga})
            return [
                EntregaERP(
                    cod_empresa=row.CodEmpresa,
                    cod_carga=row.CodCarga,
                    cod_cliente=_to_str(row.CodCliente),
                    numero_nota=_to_str(row.Numero),
                    num_pedido=_to_str(row.NumPedido),
                    data_emissao=row.DataEmissao,
                    cliente_nome=_to_str(row.NomeCliente),
                    cep=_to_str(row.Cep),
                    endereco=_to_str(row.Endereco),
                    numero_end=_to_str(row.NumeroEnd),
                    bairro=_to_str(row.Bairro),
                    cidade=_to_str(row.Cidade),
                    uf=_to_str(row.Estado),
                    peso_bruto=_to_float(row.PesoBruto),
                    valor_nota=_to_float(row.ValorNota),
                    nfe_chave=row.NFeChaveAcesso,
                    status_nfe="Autorizada" if _to_str(row.NFeChaveAcesso) else "Pendente",
                )
                for row in result
            ]

    def listar_transportadores_com_carga(
        self, empresas: list[int], data: date
    ) -> list[TransportadorRef]:
        """Transportadores que tem carga aberta nas empresas e data informadas.

        ``Transportadores`` tem PK so em ``PlacaVeiculo`` (nao e por empresa), e o
        vinculo com a carga e ``Cargas.PlacaTransportador``. Listar so quem tem
        carga evita rolar centenas de placas e garante que a tela seguinte nao vem
        vazia.
        """
        if not empresas:
            return []

        query = text("""
            SELECT DISTINCT
                t.PlacaVeiculo, t.NomeTransportador, t.NomeMotorista,
                t.CapacidadeKG, t.Tara
            FROM Cargas c WITH (NOLOCK)
            INNER JOIN Transportadores t WITH (NOLOCK)
                    ON t.PlacaVeiculo = c.PlacaTransportador
            WHERE c.CodEmpresa IN :empresas
              AND c.DataAbertura >= :inicio
              AND c.DataAbertura < :fim
            ORDER BY t.NomeTransportador, t.PlacaVeiculo
        """).bindparams(bindparam("empresas", expanding=True))

        with self.engine.connect() as conn:
            result = conn.execute(
                query,
                {
                    "empresas": list(empresas),
                    "inicio": data,
                    "fim": data + timedelta(days=1),
                },
            )
            return [
                TransportadorRef(
                    placa=_to_str(row.PlacaVeiculo),
                    nome=_to_str(row.NomeTransportador),
                    motorista=_to_str(row.NomeMotorista),
                    capacidade_kg=_to_float(row.CapacidadeKG),
                    tara=_to_float(row.Tara),
                )
                for row in result
            ]

    def listar_cargas_disponiveis(
        self, data: date, empresas: list[int], placa_transportador: str | None = None
    ) -> list[CargaRef]:
        """Cargas do dia, opcionalmente so as do transportador selecionado.

        ``DataAbertura`` e ``datetime``: comparar com igualdade perderia todas as
        cargas que tem hora preenchida, entao filtramos pelo intervalo do dia.

        ``SituacaoCarga`` e trazida para exibicao mas **nao** filtra: os valores de
        dominio ainda nao foram levantados no ERP (pendencia da auditoria). Assim
        que forem, entra o filtro de carga ja despachada/faturada.
        """
        if not empresas:
            return []

        filtro_placa = "AND PlacaTransportador = :placa" if placa_transportador else ""
        query = text(f"""
            SELECT CodCarga, CodEmpresa, PlacaTransportador, DataAbertura,
                   PesoBruto, TotalNotas, TotalValor, NomeMotorista, SituacaoCarga
            FROM Cargas WITH (NOLOCK)
            WHERE DataAbertura >= :inicio
              AND DataAbertura < :fim
              AND CodEmpresa IN :empresas
              {filtro_placa}
            ORDER BY CodEmpresa, CodCarga
        """).bindparams(bindparam("empresas", expanding=True))

        params: dict = {
            "inicio": data,
            "fim": data + timedelta(days=1),
            "empresas": list(empresas),
        }
        if placa_transportador:
            params["placa"] = placa_transportador

        with self.engine.connect() as conn:
            result = conn.execute(query, params)
            return [
                CargaRef(
                    cod_empresa=row.CodEmpresa,
                    cod_carga=row.CodCarga,
                    placa=_to_str(row.PlacaTransportador),
                    data_abertura=row.DataAbertura,
                    peso_bruto=_to_float(row.PesoBruto),
                    total_notas=int(row.TotalNotas or 0),
                    total_valor=_to_float(row.TotalValor),
                    motorista=_to_str(row.NomeMotorista),
                    situacao=_to_str(row.SituacaoCarga),
                )
                for row in result
            ]
