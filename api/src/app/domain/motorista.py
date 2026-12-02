"""Regras puras do app do motorista (Etapa 3): codigo de acesso, raio, distancia,
amostragem do GPS e efeito de cada ocorrencia. Sem framework nem banco."""

from __future__ import annotations

import datetime
import hashlib
import hmac
import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from app.domain.enums import GeoAccuracy, MotivoOcorrencia, StatusEntrega, TipoComprovante

# --------------------------------------------------------------------------- #
# Codigo de acesso (QR do manifesto)
# --------------------------------------------------------------------------- #

#: Base32 de Crockford: sem I, L, O e U. Quem digita "O" ou "I" e corrigido para
#: 0 e 1 na leitura, entao nenhum par se confunde.
ALFABETO = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
TAMANHO_CODIGO = 10  # 50 bits: mais de um quatrilhao de combinacoes
#: Prefixo do conteudo do QR: o app recusa QR que nao seja de rota.
PREFIXO_QR = "RTZ:"

_TROCAS_DIGITACAO = str.maketrans({"O": "0", "I": "1", "L": "1"})

#: O Brasil nao tem horario de verao desde 2019: offset fixo evita depender da
#: base de fusos (tzdata) na imagem.
FUSO_BRASILIA = datetime.timezone(datetime.timedelta(hours=-3))
#: O acesso vale ate o fim do 2o dia depois da data da rota.
DIAS_DE_VALIDADE = 2


def codigo_do_acesso(segredo: str, acesso_id: uuid.UUID) -> str:
    """Codigo de 10 caracteres derivado (HMAC) do id do acesso.

    Deterministico: a API reconstroi o mesmo codigo para responder um reenvio
    idempotente de ``POST /rotas`` sem nunca guardar o codigo em claro — o banco
    so tem o hash.
    """
    chave = hashlib.sha256(f"acesso-motorista:{segredo}".encode()).digest()
    numero = int.from_bytes(hmac.new(chave, acesso_id.bytes, hashlib.sha256).digest()[:8], "big")
    numero >>= 64 - 5 * TAMANHO_CODIGO
    letras = []
    for _ in range(TAMANHO_CODIGO):
        numero, resto = divmod(numero, 32)
        letras.append(ALFABETO[resto])
    return "".join(reversed(letras))


def formatar_codigo(codigo: str) -> str:
    """``K7M2Q9XDTA`` -> ``K7M2Q-9XDTA`` (mais facil de ler e ditar)."""
    meio = TAMANHO_CODIGO // 2
    return f"{codigo[:meio]}-{codigo[meio:]}"


def normalizar_codigo(texto: str) -> str | None:
    """Aceita o conteudo do QR ou o que o motorista digitou. Invalido -> None."""
    limpo = texto.strip().upper()
    if limpo.startswith(PREFIXO_QR):
        limpo = limpo[len(PREFIXO_QR) :]
    limpo = limpo.replace("-", "").replace(" ", "").translate(_TROCAS_DIGITACAO)
    if len(limpo) != TAMANHO_CODIGO or any(c not in ALFABETO for c in limpo):
        return None
    return limpo


def hash_codigo(codigo: str) -> str:
    return hashlib.sha256(codigo.encode()).hexdigest()


def expiracao_do_acesso(data_rota: datetime.date) -> datetime.datetime:
    """Fim do dia (Brasilia), ``DIAS_DE_VALIDADE`` dias depois da data da rota."""
    ultimo_dia = data_rota + datetime.timedelta(days=DIAS_DE_VALIDADE)
    return datetime.datetime.combine(ultimo_dia, datetime.time(23, 59, 59), FUSO_BRASILIA)


# --------------------------------------------------------------------------- #
# Raio e distancia
# --------------------------------------------------------------------------- #

RAIO_BASE_PADRAO_M = 100
_RAIO_MINIMO_POR_PRECISAO = {GeoAccuracy.RUA: 300, GeoAccuracy.CEP: 1000}


def raio_por_precisao(precisao: str | None, base_m: int = RAIO_BASE_PADRAO_M) -> int | None:
    """Raio de tolerancia da parada (ARQUITETURA.md §8.3). ``None`` = sem verificacao.

    Ponto conferido (MANUAL) ou no numero (EXATO) usa a base do desktop; ponto
    no meio da rua ou do CEP precisa de folga, senao o motorista nunca estaria
    "no lugar". Municipio ou falha: o ponto nao diz onde e a porta.
    """
    try:
        nivel = GeoAccuracy(precisao) if precisao else None
    except ValueError:
        return None
    if nivel in (GeoAccuracy.MANUAL, GeoAccuracy.EXATO):
        return base_m
    minimo = _RAIO_MINIMO_POR_PRECISAO.get(nivel) if nivel else None
    return max(base_m, minimo) if minimo is not None else None


_RAIO_TERRA_M = 6_371_008.8


def distancia_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Distancia em linha reta (haversine). Erro desprezivel nas distancias de uma parada."""
    fi1, fi2 = math.radians(lat1), math.radians(lat2)
    dfi = fi2 - fi1
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dfi / 2) ** 2 + math.cos(fi1) * math.cos(fi2) * math.sin(dlambda / 2) ** 2
    return 2 * _RAIO_TERRA_M * math.asin(math.sqrt(a))


def fora_do_raio(
    lat: float | None,
    lng: float | None,
    alvo_lat: float | None,
    alvo_lng: float | None,
    raio_m: int | None,
) -> bool | None:
    """``None`` quando nao da para avaliar (sem GPS, sem ponto ou parada sem raio)."""
    if lat is None or lng is None or alvo_lat is None or alvo_lng is None or raio_m is None:
        return None
    return distancia_m(lat, lng, alvo_lat, alvo_lng) > raio_m


# --------------------------------------------------------------------------- #
# Telemetria
# --------------------------------------------------------------------------- #

#: Um ponto a cada 30 s por rota (estimativa do contrato: ~150 MB em 60 dias).
INTERVALO_MINIMO_GPS_S = 30


def amostrar(
    instantes: Iterable[datetime.datetime],
    ultimo_gravado: datetime.datetime | None,
    intervalo_s: int = INTERVALO_MINIMO_GPS_S,
) -> list[int]:
    """Indices (na ordem recebida) dos pontos a gravar.

    Guarda o primeiro ponto de cada janela de ``intervalo_s`` e descarta o resto,
    inclusive pontos mais antigos que o ultimo ja gravado (lote repetido).
    """
    ordenados = sorted(enumerate(instantes), key=lambda par: par[1])
    passo = datetime.timedelta(seconds=intervalo_s)
    aceitos: list[int] = []
    referencia = ultimo_gravado
    for indice, instante in ordenados:
        if referencia is None or instante >= referencia + passo:
            aceitos.append(indice)
            referencia = instante
    return sorted(aceitos)


# --------------------------------------------------------------------------- #
# Comprovantes
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class FormatoComprovante:
    content_type: str
    extensao: str
    limite_bytes: int


#: O app reduz a foto para 1280 px antes de enviar; a assinatura e um PNG pequeno.
FORMATOS_COMPROVANTE: dict[TipoComprovante, FormatoComprovante] = {
    TipoComprovante.FOTO: FormatoComprovante("image/jpeg", "jpg", 400 * 1024),
    TipoComprovante.ASSINATURA: FormatoComprovante("image/png", "png", 60 * 1024),
}


# --------------------------------------------------------------------------- #
# Ocorrencias (decisao D5)
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class RegraOcorrencia:
    encerra: bool
    exige_foto: bool = False
    exige_observacao: bool = False


REGRAS_OCORRENCIA: dict[MotivoOcorrencia, RegraOcorrencia] = {
    MotivoOcorrencia.CLIENTE_AUSENTE: RegraOcorrencia(encerra=False),
    MotivoOcorrencia.ESTABELECIMENTO_FECHADO: RegraOcorrencia(encerra=False),
    MotivoOcorrencia.RECUSADA: RegraOcorrencia(encerra=True),
    MotivoOcorrencia.ENDERECO_NAO_ENCONTRADO: RegraOcorrencia(encerra=True),
    MotivoOcorrencia.AVARIA: RegraOcorrencia(encerra=True, exige_foto=True),
    MotivoOcorrencia.OUTRO: RegraOcorrencia(encerra=True, exige_observacao=True),
}


def status_apos_ocorrencia(motivo: MotivoOcorrencia, atual: StatusEntrega) -> StatusEntrega:
    """Motivo que encerra -> ``NAO_ENTREGUE``; os demais devolvem a entrega a pendente."""
    if REGRAS_OCORRENCIA[motivo].encerra:
        return StatusEntrega.NAO_ENTREGUE
    return StatusEntrega.PENDENTE if atual == StatusEntrega.EM_ANDAMENTO else atual
