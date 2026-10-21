"""DTOs do app do motorista e do painel de acompanhamento (Etapa 3)."""

from __future__ import annotations

import datetime
import uuid
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field

from app.domain.enums import (
    MotivoOcorrencia,
    PlataformaDevice,
    StatusEntrega,
    StatusRota,
    TipoComprovante,
)
from app.presentation.schemas import Token

Latitude = Annotated[float, Field(ge=-90, le=90)]
Longitude = Annotated[float, Field(ge=-180, le=180)]

# --------------------------------------------------------------------------- #
# Acesso
# --------------------------------------------------------------------------- #


class Aparelho(BaseModel):
    #: Gerado pelo app na instalacao; identifica o celular entre reconexoes.
    id: str = Field(min_length=1, max_length=80)
    plataforma: PlataformaDevice
    modelo: str | None = Field(default=None, max_length=80)
    versao_app: str | None = Field(default=None, max_length=30)


class QuemDirige(BaseModel):
    """Opcional (LGPD): identifica quem dirigiu, sem cadastro previo."""

    nome: str | None = Field(default=None, max_length=200)
    telefone: str | None = Field(default=None, max_length=40)


class AcessoMotoristaRequest(BaseModel):
    #: Conteudo do QR ("RTZ:K7M2Q-9XDTA") ou o codigo digitado.
    codigo: str = Field(max_length=40)
    aparelho: Aparelho
    motorista: QuemDirige = Field(default_factory=QuemDirige)


class TokenMotorista(Token):
    rota_id: uuid.UUID


# --------------------------------------------------------------------------- #
# Rota e paradas
# --------------------------------------------------------------------------- #


class EntregaDaParada(BaseModel):
    id: uuid.UUID
    nota: str | None
    status: StatusEntrega


class Parada(BaseModel):
    sequencia: int
    cliente: str | None
    endereco: str | None
    bairro: str | None
    cidade: str | None
    uf: str | None
    cep: str | None
    latitude: float | None
    longitude: float | None
    precisao: str | None
    #: None = parada sem verificacao de raio (ponto no nivel de municipio).
    raio_m: int | None
    peso_kg: float
    entregas: list[EntregaDaParada]


class Deposito(BaseModel):
    nome: str | None
    #: Ficam vazias ate o desktop ler Empresas.Latitude/Longitude (Etapa 6).
    latitude: float | None = None
    longitude: float | None = None


class RotaMotorista(BaseModel):
    id: uuid.UUID
    codigo: int
    placa: str
    data: datetime.date
    status: StatusRota
    deposito: Deposito
    paradas: list[Parada]


class RotaStatus(BaseModel):
    id: uuid.UUID
    status: StatusRota


# --------------------------------------------------------------------------- #
# Acoes do motorista
# --------------------------------------------------------------------------- #


class ChegadaRequest(BaseModel):
    latitude: Latitude
    longitude: Longitude
    precisao_m: float | None = Field(default=None, ge=0)
    capturado_em: AwareDatetime


class Chegada(BaseModel):
    distancia_m: float | None
    dentro_do_raio: bool | None
    raio_m: int | None


class ComprovanteRef(BaseModel):
    #: Gerado no aparelho: a conclusao pode subir antes do arquivo.
    id: uuid.UUID
    tipo: TipoComprovante


class Recebedor(BaseModel):
    nome: str = Field(min_length=1, max_length=200)
    documento: str | None = Field(default=None, max_length=40)


class ConcluirParadaRequest(BaseModel):
    #: None = todas as notas ainda abertas da parada.
    entrega_ids: list[uuid.UUID] | None = None
    recebedor: Recebedor
    comprovantes: list[ComprovanteRef] = Field(max_length=10)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    precisao_m: float | None = Field(default=None, ge=0)
    capturado_em: AwareDatetime
    observacao: str | None = Field(default=None, max_length=500)


class OcorrenciaRequest(BaseModel):
    motivo: MotivoOcorrencia
    observacao: str | None = Field(default=None, max_length=1000)
    comprovantes: list[ComprovanteRef] = Field(default_factory=list, max_length=10)
    latitude: Latitude | None = None
    longitude: Longitude | None = None
    capturado_em: AwareDatetime


class OcorrenciaRegistrada(BaseModel):
    ocorrencia_id: uuid.UUID
    entrega_id: uuid.UUID
    status: StatusEntrega


class EnvioComprovanteRequest(BaseModel):
    tipo: TipoComprovante
    content_type: Literal["image/jpeg", "image/png"]
    tamanho_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EnvioComprovante(BaseModel):
    url: str
    metodo: Literal["PUT"] = "PUT"
    expira_em: datetime.datetime
    #: Cabecalhos que o app deve mandar no PUT.
    cabecalhos: dict[str, str]


class ComprovanteRecebido(BaseModel):
    id: uuid.UUID
    recebido_em: datetime.datetime


class PosicaoGps(BaseModel):
    latitude: Latitude
    longitude: Longitude
    precisao_m: float | None = Field(default=None, ge=0)
    velocidade_kmh: float | None = Field(default=None, ge=0)
    direcao: float | None = Field(default=None, ge=0, le=360)
    capturado_em: AwareDatetime


class TelemetriaRequest(BaseModel):
    posicoes: list[PosicaoGps] = Field(min_length=1, max_length=500)
    bateria_pct: int | None = Field(default=None, ge=0, le=100)


class TelemetriaAceita(BaseModel):
    aceitas: int
    descartadas: int


# --------------------------------------------------------------------------- #
# Painel (desktop)
# --------------------------------------------------------------------------- #


class AparelhoConectado(BaseModel):
    id: uuid.UUID
    plataforma: PlataformaDevice
    modelo: str | None
    versao_app: str | None
    motorista_nome: str | None
    ultimo_contato_em: datetime.datetime | None


class Ponto(BaseModel):
    latitude: float
    longitude: float
    capturado_em: datetime.datetime


class RotaNoPainel(BaseModel):
    id: uuid.UUID
    codigo: int
    placa: str
    transportador: str | None
    status: StatusRota
    paradas: int
    entregas: int
    concluidas: int
    nao_entregues: int
    pendentes: int
    fora_do_raio: int
    comprovantes_pendentes: int
    ultima_posicao: Ponto | None
    aparelhos: list[AparelhoConectado]


class ComprovanteParaLeitura(BaseModel):
    id: uuid.UUID
    tipo: TipoComprovante
    recebido: bool
    #: URL assinada de leitura (5 min); None enquanto o arquivo nao chegou.
    url: str | None


class ManutencaoFeita(BaseModel):
    posicoes_apagadas: int
    respostas_apagadas: int
