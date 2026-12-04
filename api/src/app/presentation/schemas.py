"""Schemas Pydantic v2 (DTOs de entrada/saida da API)."""

from __future__ import annotations

import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import StatusEntrega, StatusRota

# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #


class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class LoginRequest(BaseModel):
    login: str
    senha: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class EstacaoLoginRequest(BaseModel):
    """Login da instalacao do Desktop, nao da pessoa.

    A pessoa e autenticada no ERP do cliente. ``estacao`` e ``usuario`` entram no
    token apenas para rastreabilidade nos logs — nao valem como credencial.
    """

    chave: str
    estacao: str = ""
    usuario: str = ""


class TokenData(BaseModel):
    sub: str
    type: str
    perfil: str | None = None


# --------------------------------------------------------------------------- #
# Geocodificacao
# --------------------------------------------------------------------------- #


class EnderecoParaGeocode(BaseModel):
    """Um endereco cru do ERP. A normalizacao acontece na API."""

    endereco: str
    numero: str = ""
    bairro: str = ""
    cidade: str = ""
    uf: str = ""
    cep: str = ""


class GeocodeRequest(BaseModel):
    #: Todas as paradas da rota de uma vez: enderecos repetidos sao resolvidos
    #: uma unica vez, e o cache atende a maioria.
    enderecos: list[EnderecoParaGeocode] = Field(min_length=1, max_length=500)


class GeocodeResultado(BaseModel):
    hash_endereco: str
    latitude: float | None
    longitude: float | None
    #: EXATO | RUA | CEP | MUNICIPIO | MANUAL | FALHOU
    accuracy: str
    provider: str
    #: Veio do cache (nao consumiu quota do Nominatim)?
    do_cache: bool
    #: Serve para guiar o motorista? MUNICIPIO e FALHOU nao servem.
    utilizavel: bool


class GeocodeResponse(BaseModel):
    #: Na mesma ordem dos enderecos enviados.
    resultados: list[GeocodeResultado]


class AjusteManualRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


# --------------------------------------------------------------------------- #
# Entrega
# --------------------------------------------------------------------------- #


class EntregaCreate(BaseModel):
    sequencia: int
    sequencia_original: int | None = None
    cod_carga: int | None = None
    cod_empresa: int | None = None
    numero_nota: str | None = None
    num_pedido: str | None = None
    nfe_tipo_serie: int | None = None
    nfe_chave_acesso: str | None = None
    cep: str | None = None
    endereco: str | None = None
    numero_end: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    #: EXATO | RUA | CEP | MUNICIPIO | MANUAL | FALHOU
    geo_accuracy: str | None = None
    geo_provider: str | None = None
    # Etapa 3: o que o motorista precisa ver na parada (snapshot do ERP).
    cliente_nome: str | None = Field(default=None, max_length=200)
    bairro: str | None = Field(default=None, max_length=120)
    cidade: str | None = Field(default=None, max_length=120)
    uf: str | None = Field(default=None, max_length=2)
    peso_kg: float | None = None


class EntregaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rota_id: uuid.UUID
    sequencia: int
    sequencia_original: int | None = None
    cod_carga: int | None = None
    cod_empresa: int | None = None
    numero_nota: str | None = None
    num_pedido: str | None = None
    nfe_tipo_serie: int | None = None
    nfe_chave_acesso: str | None = None
    cep: str | None = None
    endereco: str | None = None
    numero_end: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    geo_accuracy: str | None = None
    geo_provider: str | None = None
    status: StatusEntrega
    cliente_nome: str | None = None
    bairro: str | None = None
    cidade: str | None = None
    uf: str | None = None
    peso_kg: float | None = None
    raio_m: int | None = None
    recebedor_nome: str | None = None
    concluida_em: datetime.datetime | None = None
    fora_do_raio: bool | None = None
    criado_em: datetime.datetime


class EntregaStatusUpdate(BaseModel):
    """A ``origem`` do evento nao vem daqui: a API deriva do perfil do token."""

    status: StatusEntrega
    latitude: float | None = None
    longitude: float | None = None
    observacao: str | None = None


# --------------------------------------------------------------------------- #
# Rota
# --------------------------------------------------------------------------- #


class RotaCreate(BaseModel):
    tenant_id: uuid.UUID
    placa_veiculo: str
    transportador_nome: str | None = None
    motorista_id: uuid.UUID | None = None
    data_abertura: datetime.date
    distancia_total_m: int | None = None
    tempo_estimado_s: int | None = None
    #: Sem FK para usuario_painel (a estacao autentica por chave, nao por
    #: usuario real dessa tabela) — texto simples, so para rastreabilidade.
    criado_por_nome: str | None = None
    estacao: str | None = None
    #: Hash deterministico do conteudo da rota, calculado pelo desktop. Reenviar
    #: a mesma chave (retry apos timeout) devolve a rota ja gravada, sem duplicar.
    #: None para chamadas que ainda nao mandam a chave.
    idempotency_key: str | None = Field(default=None, max_length=64)
    #: GEOFENCE_TOLERANCIA_M do desktop: raio das paradas com ponto exato ou
    #: ajustado a mao; as demais precisoes derivam dele (domain/motorista.py).
    raio_base_m: int = Field(default=100, ge=10, le=500)
    entregas: list[EntregaCreate] = Field(default_factory=list)
    #: Rotas antigas das mesmas cargas/pedidos que esta substitui. Sao canceladas
    #: na mesma transacao (e o QR delas para de funcionar) — so se nenhuma
    #: entrega delas comecou; senao a API responde 409 e nada e gravado.
    substitui: list[uuid.UUID] = Field(default_factory=list, max_length=50)


class AcessoRead(BaseModel):
    """Codigo do QR do manifesto. So aparece na resposta de quem gera a rota."""

    codigo: str
    expira_em: datetime.datetime


class RotaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    tenant_id: uuid.UUID
    codigo: int
    placa_veiculo: str
    transportador_nome: str | None = None
    motorista_id: uuid.UUID | None = None
    data_abertura: datetime.date
    status: StatusRota
    distancia_total_m: int | None = None
    tempo_estimado_s: int | None = None
    criado_por: uuid.UUID | None = None
    criado_por_nome: str | None = None
    estacao: str | None = None
    criado_em: datetime.datetime
    entregas: list[EntregaRead] = Field(default_factory=list)
    #: Preenchido em POST /rotas e POST /rotas/{id}/acesso.
    acesso: AcessoRead | None = None


class OrigemRota(BaseModel):
    """Uma carga (``cod_carga`` > 0) ou um pedido sem carga (``num_pedido``) do ERP."""

    cod_empresa: int
    cod_carga: int = 0
    num_pedido: str = Field(default="", max_length=30)


class RotasPorOrigemRequest(BaseModel):
    """Cargas/pedidos listados no desktop; a API diz quais ja tem rota."""

    #: Mesmo ``banco_ref`` do ``/tenants/resolver``: o codigo da empresa e da
    #: carga so e unico dentro de um banco ERP.
    banco_ref: str = Field(max_length=120)
    itens: list[OrigemRota] = Field(default_factory=list, max_length=500)


class RotaExistente(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    codigo: int
    data_abertura: datetime.date
    placa_veiculo: str
    transportador_nome: str | None = None
    status: StatusRota
    criado_em: datetime.datetime
    criado_por_nome: str | None = None
    #: Alguma entrega ja saiu de PENDENTE (ou a rota esta em andamento/concluida):
    #: nao pode mais ser substituida.
    iniciada: bool = False


class RotasDaOrigem(BaseModel):
    cod_empresa: int
    cod_carga: int
    num_pedido: str
    rotas: list[RotaExistente]


# --------------------------------------------------------------------------- #
# Tenant
# --------------------------------------------------------------------------- #


class TenantResolveRequest(BaseModel):
    """Identifica o par banco ERP + empresa. Resolvido para um tenant_id."""

    banco_ref: str
    cod_empresa: int
    nome_empresa: str | None = None


class TenantRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    banco_ref: str
    cod_empresa: int
    nome_empresa: str | None = None
    ativo: bool
