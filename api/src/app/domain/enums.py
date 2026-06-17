"""Enums do dominio — espelham os tipos ENUM do banco central (001_schema.sql)."""

from __future__ import annotations

from enum import StrEnum


class PerfilUsuario(StrEnum):
    OPERADOR = "OPERADOR"
    GERENTE = "GERENTE"
    ADMIN = "ADMIN"


class PlataformaDevice(StrEnum):
    ANDROID = "ANDROID"
    IOS = "IOS"


class StatusRota(StrEnum):
    RASCUNHO = "RASCUNHO"
    ROTA_GERADA = "ROTA_GERADA"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


class StatusEntrega(StrEnum):
    PENDENTE = "PENDENTE"
    EM_ANDAMENTO = "EM_ANDAMENTO"
    CONCLUIDA = "CONCLUIDA"
    CANCELADA = "CANCELADA"


class GeoAccuracy(StrEnum):
    EXATO = "EXATO"
    CEP = "CEP"
    MUNICIPIO = "MUNICIPIO"
    MANUAL = "MANUAL"
    FALHOU = "FALHOU"


class OrigemEvento(StrEnum):
    MOBILE = "MOBILE"
    PAINEL = "PAINEL"
    SISTEMA = "SISTEMA"
