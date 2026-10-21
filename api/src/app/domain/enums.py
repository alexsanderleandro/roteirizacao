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
    #: Cancelada pelo escritorio. O que o motorista nao consegue entregar e
    #: ``NAO_ENTREGUE`` (decisao D4 da Etapa 3) — os relatorios separam os dois.
    CANCELADA = "CANCELADA"
    #: Acrescentado na migracao 0006: encerrada por ocorrencia registrada no app.
    NAO_ENTREGUE = "NAO_ENTREGUE"


class MotivoOcorrencia(StrEnum):
    """Por que a entrega nao aconteceu (decisao D5 da Etapa 3, migracao 0006)."""

    CLIENTE_AUSENTE = "CLIENTE_AUSENTE"
    ESTABELECIMENTO_FECHADO = "ESTABELECIMENTO_FECHADO"
    RECUSADA = "RECUSADA"
    ENDERECO_NAO_ENCONTRADO = "ENDERECO_NAO_ENCONTRADO"
    AVARIA = "AVARIA"
    OUTRO = "OUTRO"


class TipoComprovante(StrEnum):
    FOTO = "FOTO"
    ASSINATURA = "ASSINATURA"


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
