"""Schemas Pydantic v2 (DTOs de entrada/saida da API)."""

from __future__ import annotations

import datetime
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import OrigemEvento, StatusEntrega, StatusRota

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


class TokenData(BaseModel):
    sub: str
    type: str
    perfil: str | None = None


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
    status: StatusEntrega
    criado_em: datetime.datetime


class EntregaStatusUpdate(BaseModel):
    status: StatusEntrega
    latitude: float | None = None
    longitude: float | None = None
    observacao: str | None = None
    origem: OrigemEvento = OrigemEvento.MOBILE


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
    entregas: list[EntregaCreate] = Field(default_factory=list)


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
    criado_em: datetime.datetime
    entregas: list[EntregaRead] = Field(default_factory=list)
