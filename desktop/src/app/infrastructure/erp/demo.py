"""Repositorio ERP em memoria — para testes automatizados.

O CI nao tem SQL Server, entao os testes do fluxo de selecao rodam contra esta
implementacao. Os dados sao **reais**, coletados da base PEDREIRA e da amostra de
notas levantada na auditoria da Fase 0: mesmas placas, mesmas empresas, mistura de
NFe Autorizada/Pendente e ate os casos torto que o ERP produz (carga sem nota,
``SituacaoCarga`` gravada ora como ``'1'`` ora como ``'01'``).

Nao e usado em producao: o app real monta ``SQLAlchemyErpRepository``.
"""

from __future__ import annotations

from datetime import date

from app.application.models import CargaRef, TransportadorRef
from app.domain.entities import EntregaERP

# Placas reais observadas nas cargas do PEDREIRA.
_TRANSPORTADORES = [
    # Caso de 95% da base: sem capacidade cadastrada, nao da para avaliar peso.
    TransportadorRef(
        placa="LUX7043",
        nome="LEANDRO PIRES DO COUTO",
        motorista="LEANDRO PIRES DO COUTO",
        capacidade_kg=0.0,
        tara=0.0,
    ),
    # Numeros da carreta KZQ0237 do PEDREIRA: com estes, a carga de 56.560 kg
    # abaixo estoura em 24.560 kg — e o que exercita o alerta.
    TransportadorRef(
        placa="KZM1D34",
        nome="TRANSPORTES SANTA RITA LTDA",
        motorista="JOSE CARLOS",
        capacidade_kg=32000.0,
        tara=14500.0,
    ),
]

_DATA_BASE = date(2026, 7, 16)

_CARGAS = [
    # Carga normal, com uma nota.
    CargaRef(
        cod_empresa=1,
        cod_carga=26070005,
        placa="LUX7043",
        data_abertura=_DATA_BASE,
        peso_bruto=40.0,
        total_notas=1,
        total_valor=1250.0,
        motorista="LEANDRO PIRES DO COUTO",
        situacao="",
    ),
    # Caso real: carga com peso mas TotalNotas = 0 — geraria rota vazia.
    CargaRef(
        cod_empresa=1,
        cod_carga=126070001,
        placa="LUX7043",
        data_abertura=_DATA_BASE,
        peso_bruto=1760.0,
        total_notas=0,
        total_valor=0.0,
        motorista="LEANDRO PIRES DO COUTO",
        situacao="",
    ),
    # Outra empresa e outro transportador, para exercitar os filtros.
    # 56.560 kg numa carreta de 32.000 kg de capacidade: excede em 24.560 kg.
    CargaRef(
        cod_empresa=3,
        cod_carga=26060004,
        placa="KZM1D34",
        data_abertura=_DATA_BASE,
        peso_bruto=56560.0,
        total_notas=8,
        total_valor=98700.0,
        motorista="JOSE CARLOS",
        situacao="01",
    ),
    # Mesma carreta, carga que cabe — o contraste com a de cima e o que mostra
    # o alerta funcionando (uma linha destacada, a outra normal).
    CargaRef(
        cod_empresa=3,
        cod_carga=26060005,
        placa="KZM1D34",
        data_abertura=_DATA_BASE,
        peso_bruto=19780.0,
        total_notas=4,
        total_valor=31200.0,
        motorista="JOSE CARLOS",
        situacao="1",
    ),
]

# Amostra da auditoria: enderecos reais do RJ, com a bagunca de grafia que motiva
# a normalizacao antes do geocode (MARE/MARE, numero "S/N" e "00111").
_ENTREGAS: dict[tuple[int, int], list[EntregaERP]] = {
    (1, 26070005): [
        EntregaERP(
            cod_empresa=1,
            cod_carga=26070005,
            cod_cliente="00012345",
            numero_nota="045656NFH",
            num_pedido="",
            data_emissao=_DATA_BASE,
            cliente_nome="A L P MATURANA MATERIAIS DE CONSTRUCAO LTDA",
            cep="23065020",
            endereco="RUA NILTON DE SOUZA FILHO",
            numero_end="705",
            bairro="PACIENCIA",
            cidade="RIO DE JANEIRO",
            uf="RJ",
            peso_bruto=40.0,
            valor_nota=1250.0,
            nfe_chave=None,
            status_nfe="Pendente",
        )
    ],
    (1, 126070001): [],
    (3, 26060004): [
        EntregaERP(
            cod_empresa=3,
            cod_carga=26060004,
            cod_cliente="00045678",
            numero_nota="045606NFH",
            num_pedido="",
            data_emissao=_DATA_BASE,
            cliente_nome="LOJAO DE RAMOS COMERCIO DE MATERIAIS DE CONSTRUCAO",
            cep="21030010",
            endereco="RUA OURICURI",
            numero_end="00111",
            bairro="MARE",
            cidade="RIO DE JANEIRO",
            uf="RJ",
            peso_bruto=2200.0,
            valor_nota=8400.0,
            nfe_chave="3326" + "0" * 40,
            status_nfe="Autorizada",
        ),
        EntregaERP(
            cod_empresa=3,
            cod_carga=26060004,
            cod_cliente="00078901",
            numero_nota="045618NFH",
            num_pedido="",
            data_emissao=_DATA_BASE,
            cliente_nome="RIO WORD CONSTRUCENTER MATERIAL DE CONSTRUCAO LTDA",
            cep="21042000",
            endereco="AVENIDA  BENTO RIBEIRO DANTAS",
            numero_end="555",
            bairro="MARÉ",  # mesma localidade da nota acima, grafia diferente
            cidade="RIO DE JANEIRO",
            uf="RJ",
            peso_bruto=1200.0,
            valor_nota=5300.0,
            nfe_chave=None,
            status_nfe="Pendente",
        ),
        # Segunda nota do MESMO cliente e endereco, mas DIGITADA DE OUTRA FORMA:
        # "AV." em vez de "AVENIDA", numero com zero a esquerda e bairro sem
        # acento. Se a normalizacao falhar, aparecem dois cards em vez de um.
        EntregaERP(
            cod_empresa=3,
            cod_carga=26060004,
            cod_cliente="00078901",
            numero_nota="045619NFH",
            num_pedido="",
            data_emissao=_DATA_BASE,
            cliente_nome="RIO WORD CONSTRUCENTER MATERIAL DE CONSTRUCAO LTDA",
            cep="21042000",
            endereco="AV. Bento Ribeiro Dantas",
            numero_end="00555",
            bairro="MARE",
            cidade="RIO DE JANEIRO",
            uf="RJ",
            peso_bruto=18480.0,
            valor_nota=41200.0,
            nfe_chave=None,
            status_nfe="Pendente",
        ),
    ],
}


class DemoErpRepository:
    """Mesma interface do ``SQLAlchemyErpRepository``, sem banco."""

    #: Data em que existem cargas nos dados de demonstracao.
    DATA_COM_CARGAS = _DATA_BASE

    def listar_transportadores_com_carga(
        self, empresas: list[int], data: date
    ) -> list[TransportadorRef]:
        placas = {c.placa for c in self._cargas(data, empresas)}
        return sorted(
            (t for t in _TRANSPORTADORES if t.placa in placas),
            key=lambda t: (t.nome, t.placa),
        )

    def listar_cargas_disponiveis(
        self, data: date, empresas: list[int], placa_transportador: str | None = None
    ) -> list[CargaRef]:
        cargas = self._cargas(data, empresas)
        if placa_transportador:
            cargas = [c for c in cargas if c.placa == placa_transportador]
        return sorted(cargas, key=lambda c: (c.cod_empresa, c.cod_carga))

    def listar_entregas_por_carga(self, cod_empresa: int, cod_carga: int) -> list[EntregaERP]:
        return list(_ENTREGAS.get((cod_empresa, cod_carga), []))

    @staticmethod
    def _cargas(data: date, empresas: list[int]) -> list[CargaRef]:
        permitidas = set(empresas)
        return [c for c in _CARGAS if c.data_abertura == data and c.cod_empresa in permitidas]


__all__ = ["DemoErpRepository"]
