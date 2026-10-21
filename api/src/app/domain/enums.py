"""Enums do dominio — espelham os tipos ENUM do banco central (migracoes em api/alembic)."""

from __future__ import annotations

from enum import StrEnum


class PerfilUsuario(StrEnum):
    OPERADOR = "OPERADOR"
    GERENTE = "GERENTE"
    ADMIN = "ADMIN"


#: Perfil gravado no token do app do motorista. Fica fora de ``PerfilUsuario``
#: porque aquele enum espelha o tipo ``perfil_usuario`` do banco, que so cobre
#: quem usa o painel — o motorista mora em outra tabela.
PERFIL_MOTORISTA = "MOTORISTA"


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
    #: Acrescentado na migracao 0002. Nivel de rua e o caso dominante no Brasil:
    #: o Nominatim achou 7 de 12 enderecos reais testados e nenhum no numero da
    #: casa — 6 vieram como 'road'. Ver docs/ARQUITETURA.md secao 8.3.
    RUA = "RUA"
    CEP = "CEP"
    MUNICIPIO = "MUNICIPIO"
    MANUAL = "MANUAL"
    FALHOU = "FALHOU"


class OrigemEvento(StrEnum):
    MOBILE = "MOBILE"
    PAINEL = "PAINEL"
    SISTEMA = "SISTEMA"
