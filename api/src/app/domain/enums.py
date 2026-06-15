"""Enums do dominio — espelham os tipos ENUM do banco central (001_schema.sql)."""

from __future__ import annotations

from enum import Enum


class PerfilUsuario(str, Enum):
    OPERADOR = "OPERADOR"
    GERENTE = "GERENTE"
    ADMIN = "ADMIN"


class PlataformaDevice(str, Enum):
    ANDROID = "ANDROID"
    IOS = "IOS"


class StatusRota(str, Enum):
    RASCUNHO = "RASCUNHO"
    ROTA_GERADA = "ROTA_GERADA"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


class StatusEntrega(str, Enum):
    PENDENTE = "PENDENTE"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


class GeoAccuracy(str, Enum):
    EXATO = "EXATO"
    CEP = "CEP"
    MUNICIPIO = "MUNICIPIO"
    MANUAL = "MANUAL"
    FALHOU = "FALHOU"


class OrigemEvento(str, Enum):
    MOBILE = "MOBILE"
    PAINEL = "PAINEL"
    SISTEMA = "SISTEMA"
