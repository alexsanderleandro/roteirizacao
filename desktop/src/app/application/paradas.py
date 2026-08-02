"""Agrupamento das notas da carga em paradas de rota.

Uma parada e um lugar onde o caminhao encosta. Varias notas do mesmo cliente no
mesmo endereco sao **uma parada so** — sem isso o motorista faria seis viagens ao
mesmo portao.

Medido na base real (1.789 cargas do PEDREIRA):

* **58,2% das cargas** tem pelo menos duas notas no mesmo endereco;
* 3.204 notas viram 2.415 paradas, **24,6% a menos**;
* houve casos de **6 notas numa unica parada**.

A chave e (``cod_cliente``, endereco normalizado). O codigo do cliente entra por
seguranca: nos 3.211 grupos analisados nenhum endereco tinha mais de um cliente,
entao hoje ele nao altera agrupamento nenhum, mas evita que um shopping ou
condominio junte dois clientes num card so — o que seria grave, porque a regra de
bloqueio por NFe pendente trata a parada como unidade indivisivel.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace

from app.application.capacidade import AvaliacaoCapacidade, avaliar_capacidade
from app.application.enderecos import ChaveEndereco, chave_endereco, endereco_legivel
from app.application.models import TransportadorRef
from app.domain.entities import EntregaERP

#: Status da NFe que libera a nota para entrar na rota.
STATUS_AUTORIZADA = "Autorizada"

#: Precisoes que nao servem para guiar o motorista. Espelha PRECISOES_INSERVIVEIS
#: de ``api/src/app/domain/geocoding.py``.
PRECISOES_INSUFICIENTES = frozenset({"MUNICIPIO", "FALHOU"})

#: Como cada precisao aparece para o operador.
ROTULO_PRECISAO = {
    "EXATO": "endereço exato",
    "MANUAL": "pino ajustado",
    "RUA": "nível de rua",
    "CEP": "nível de CEP",
    "MUNICIPIO": "só o município",
    "FALHOU": "não localizado",
    "": "sem geocodificação",
}


@dataclass(frozen=True)
class Parada:
    """Um endereco com uma ou mais notas."""

    chave: ChaveEndereco
    cod_cliente: str
    cliente_nome: str
    endereco: str
    entregas: tuple[EntregaERP, ...] = field(default_factory=tuple)

    #: Posicao (1-based) na ordem geografica que ``agrupar_por_endereco`` produziu
    #: na leitura da carga, ANTES de qualquer arraste do operador. Gravada aqui,
    #: na propria Parada, para sobreviver a reordenacao: se fosse recalculada a
    #: partir da posicao atual na lista, uma segunda reordenacao apagaria a
    #: informacao de qual foi a sugestao automatica original.
    ordem_original: int = 0

    # Preenchidos pela geocodificacao (API Central). Ficam vazios ate a consulta.
    latitude: float | None = None
    longitude: float | None = None
    #: EXATO | RUA | CEP | MUNICIPIO | MANUAL | FALHOU | "" (nao consultado)
    accuracy: str = ""
    hash_endereco: str = ""

    @property
    def geocodificada(self) -> bool:
        return self.latitude is not None and self.longitude is not None

    @property
    def precisao_insuficiente(self) -> bool:
        """Ponto que nao serve para guiar o motorista ate a porta.

        Medicao na base real: o Nominatim acha ~58% dos enderecos e praticamente
        nenhum no numero da casa. Exigir precisao EXATA travaria tudo, entao so
        MUNICIPIO e FALHOU — e a ausencia de coordenada — impedem gerar a rota.
        RUA e CEP passam com aviso.
        """
        return self.accuracy in PRECISOES_INSUFICIENTES or not self.geocodificada

    @property
    def qtd_entregas(self) -> int:
        return len(self.entregas)

    @property
    def peso_bruto(self) -> float:
        return sum(e.peso_bruto for e in self.entregas)

    @property
    def valor_total(self) -> float:
        return sum(e.valor_nota for e in self.entregas)

    @property
    def notas_pendentes(self) -> tuple[EntregaERP, ...]:
        return tuple(e for e in self.entregas if e.status_nfe != STATUS_AUTORIZADA)

    @property
    def bloqueada(self) -> bool:
        """Qualquer nota pendente bloqueia a parada inteira.

        A parada e indivisivel: mandar o motorista entregar so parte do que esta
        no mesmo endereco cria mais problema do que resolve.
        """
        return bool(self.notas_pendentes)

    @property
    def motivo_bloqueio(self) -> str:
        pendentes = self.notas_pendentes
        if not pendentes:
            return ""
        numeros = ", ".join(e.numero_nota for e in pendentes)
        if len(pendentes) == len(self.entregas):
            return f"NFe pendente: {numeros}"
        return f"{len(pendentes)} de {self.qtd_entregas} notas com NFe pendente: {numeros}"

    @property
    def sem_numero(self) -> bool:
        """Endereco sem numero — geocodifica no maximo em nivel de rua."""
        return self.chave.sem_numero


@dataclass(frozen=True)
class ResumoRota:
    """Totais da rota montada, ja separando o que entra do que fica de fora."""

    paradas: tuple[Parada, ...]
    capacidade: AvaliacaoCapacidade

    @property
    def liberadas(self) -> tuple[Parada, ...]:
        return tuple(p for p in self.paradas if not p.bloqueada)

    @property
    def bloqueadas(self) -> tuple[Parada, ...]:
        return tuple(p for p in self.paradas if p.bloqueada)

    @property
    def peso_rota(self) -> float:
        """Soma apenas das paradas liberadas — e o que o caminhao vai carregar.

        Difere de ``Cargas.PesoBruto``, usado na tela de cargas, sempre que houver
        nota pendente. Os dois numeros estao certos, medem coisas diferentes.
        """
        return sum(p.peso_bruto for p in self.liberadas)

    @property
    def sem_numero(self) -> tuple[Parada, ...]:
        """Paradas cujo endereco nao tem numero (21,7% da base)."""
        return tuple(p for p in self.liberadas if p.sem_numero)

    @property
    def geocodificadas(self) -> bool:
        """A geocodificacao ja rodou para esta rota?"""
        return any(p.accuracy for p in self.paradas)

    @property
    def imprecisas(self) -> tuple[Parada, ...]:
        """Liberadas cujo ponto nao serve para guiar o motorista.

        Sao as que exigem ajuste do pino antes de gerar a rota.
        """
        if not self.geocodificadas:
            return ()
        return tuple(p for p in self.liberadas if p.precisao_insuficiente)

    @property
    def pode_gerar(self) -> bool:
        """Precisa de parada liberada e, se ja geocodificou, de ponto utilizavel.

        Enquanto a geocodificacao nao rodou, nao ha o que exigir — o operador
        ainda vai clicar em Geocodificar.
        """
        return bool(self.liberadas) and not self.imprecisas


def agrupar_por_endereco(entregas: list[EntregaERP]) -> list[Parada]:
    """Agrupa notas em paradas, ordenadas por cidade, bairro, logradouro e numero.

    A ordenacao e geografica grosseira — mantem entregas do mesmo bairro juntas.
    A otimizacao pelo OSRM substitui isso quando o mapa entrar.
    """
    grupos: OrderedDict[tuple[str, ChaveEndereco], list[EntregaERP]] = OrderedDict()
    for entrega in entregas:
        chave = (entrega.cod_cliente, chave_endereco(entrega))
        grupos.setdefault(chave, []).append(entrega)

    paradas = [
        Parada(
            chave=chave,
            cod_cliente=cod_cliente,
            cliente_nome=notas[0].cliente_nome,
            endereco=endereco_legivel(notas[0]),
            entregas=tuple(notas),
        )
        for (cod_cliente, chave), notas in grupos.items()
    ]
    ordenadas = sorted(paradas, key=_ordem_geografica)
    return [replace(p, ordem_original=i) for i, p in enumerate(ordenadas, start=1)]


def resumir_rota(paradas: list[Parada], transportador: TransportadorRef | None) -> ResumoRota:
    """Totais da rota e a checagem de capacidade sobre o peso realmente embarcado."""
    peso = sum(p.peso_bruto for p in paradas if not p.bloqueada)
    return ResumoRota(
        paradas=tuple(paradas),
        capacidade=avaliar_capacidade(transportador, peso),
    )


def aplicar_coordenadas(paradas: list[Parada], coordenadas: list) -> list[Parada]:
    """Casa as coordenadas devolvidas pela API com as paradas, na mesma ordem.

    ``Parada`` e imutavel; devolve novas instancias em vez de mutar as antigas.
    """
    if len(coordenadas) != len(paradas):
        raise ValueError(
            f"A API devolveu {len(coordenadas)} coordenadas para {len(paradas)} paradas."
        )
    return [
        replace(
            parada,
            latitude=coord.latitude,
            longitude=coord.longitude,
            accuracy=coord.accuracy,
            hash_endereco=coord.hash_endereco,
        )
        for parada, coord in zip(paradas, coordenadas, strict=True)
    ]


def _ordem_geografica(parada: Parada) -> tuple:
    chave = parada.chave
    # Numero como inteiro quando der, para 9 vir antes de 10.
    try:
        numero = (0, int(chave.numero))
    except ValueError:
        numero = (1, 0)  # 'SN' e sufixos vao para o fim da rua
    return (chave.uf, chave.cidade, chave.bairro, chave.logradouro, numero)


__all__ = [
    "PRECISOES_INSUFICIENTES",
    "ROTULO_PRECISAO",
    "STATUS_AUTORIZADA",
    "Parada",
    "ResumoRota",
    "agrupar_por_endereco",
    "aplicar_coordenadas",
    "resumir_rota",
]
