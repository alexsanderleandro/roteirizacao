"""Models ORM do banco central (Fase 1).

Junto com as migracoes em ``api/alembic/versions`` sao a fonte da verdade do schema
(``infra/sql/001_schema.sql`` e so o historico da criacao inicial). Os tipos ENUM
e a extensao PostGIS ja existem no banco; por isso os ``Enum`` usam
``create_type=False`` e as colunas geograficas usam ``geoalchemy2.Geography``.
"""

from __future__ import annotations

import datetime
import uuid
from typing import Any

import sqlalchemy as sa
from geoalchemy2 import Geography
from sqlalchemy import Enum as SAEnum
from sqlalchemy import ForeignKey, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import (
    GeoAccuracy,
    MotivoOcorrencia,
    OrigemEvento,
    PerfilUsuario,
    PlataformaDevice,
    StatusEntrega,
    StatusRota,
    TipoComprovante,
)
from app.infrastructure.db.base import Base

# Enums do banco (create_type=False: os tipos ja foram criados pelo schema SQL).
perfil_usuario_enum = SAEnum(PerfilUsuario, name="perfil_usuario", create_type=False)
plataforma_device_enum = SAEnum(PlataformaDevice, name="plataforma_device", create_type=False)
status_rota_enum = SAEnum(StatusRota, name="status_rota", create_type=False)
status_entrega_enum = SAEnum(StatusEntrega, name="status_entrega", create_type=False)
geo_accuracy_enum = SAEnum(GeoAccuracy, name="geo_accuracy", create_type=False)
origem_evento_enum = SAEnum(OrigemEvento, name="origem_evento", create_type=False)
motivo_ocorrencia_enum = SAEnum(MotivoOcorrencia, name="motivo_ocorrencia", create_type=False)
tipo_comprovante_enum = SAEnum(TipoComprovante, name="tipo_comprovante", create_type=False)


class Licenciado(Base):
    """Quem tem a licenca do produto. Dono das chaves de estacao e dos tenants.

    Nao confundir com ``Clientes`` do ERP, que sao os destinatarios das entregas.
    """

    __tablename__ = "licenciado"
    __table_args__ = (sa.UniqueConstraint("nome", name="uq_licenciado_nome"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    nome: Mapped[str] = mapped_column(sa.String(200), nullable=False)
    ativo: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=text("true"))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class EstacaoChave(Base):
    """Chave com que uma instalacao do Desktop se autentica (migracao 0005).

    So o SHA-256 fica no banco; a chave em si aparece uma vez, na criacao.
    """

    __tablename__ = "estacao_chave"
    __table_args__ = (sa.UniqueConstraint("chave_hash", name="uq_estacao_chave_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    licenciado_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("licenciado.id", ondelete="CASCADE"), nullable=False
    )
    descricao: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    #: Inicio da chave, para reconhece-la numa listagem sem revela-la.
    prefixo: Mapped[str] = mapped_column(sa.String(12), nullable=False)
    chave_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    ativa: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=text("true"))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ultimo_uso_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revogada_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))

    licenciado: Mapped[Licenciado] = relationship()


class TenantOrigem(Base):
    """Multi-tenant logico: combinacao banco ERP + empresa, dentro de um licenciado."""

    __tablename__ = "tenant_origem"
    __table_args__ = (
        sa.UniqueConstraint(
            "licenciado_id",
            "banco_ref",
            "cod_empresa",
            name="uq_tenant_licenciado_banco_empresa",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    licenciado_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("licenciado.id", name="fk_tenant_licenciado"), nullable=False
    )
    banco_ref: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    cod_empresa: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    nome_empresa: Mapped[str | None] = mapped_column(sa.String(200))
    ativo: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=text("true"))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class UsuarioPainel(Base):
    """Espelho de operadores/gerentes do Desktop (identidade p/ JWT e auditoria)."""

    __tablename__ = "usuario_painel"
    __table_args__ = (sa.UniqueConstraint("login", name="uq_usuario_painel_login"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    login: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    nome: Mapped[str | None] = mapped_column(sa.String(200))
    perfil: Mapped[PerfilUsuario] = mapped_column(
        perfil_usuario_enum, nullable=False, server_default=text("'OPERADOR'")
    )
    ativo: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=text("true"))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Motorista(Base):
    """Projecao do Transportador do ERP + credenciais de app."""

    __tablename__ = "motorista"
    __table_args__ = (
        sa.UniqueConstraint("login", name="uq_motorista_login"),
        sa.UniqueConstraint("tenant_id", "cod_transportador", name="uq_motorista_transportador"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_origem.id"), nullable=False
    )
    cod_transportador: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    nome: Mapped[str | None] = mapped_column(sa.String(200))
    documento: Mapped[str | None] = mapped_column(sa.String(40))
    telefone: Mapped[str | None] = mapped_column(sa.String(40))
    placa_veiculo: Mapped[str | None] = mapped_column(sa.String(10))
    login: Mapped[str] = mapped_column(sa.String(120), nullable=False)
    senha_hash: Mapped[str | None] = mapped_column(sa.String(255))
    ativo: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=text("true"))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    atualizado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Device(Base):
    """Dispositivo do motorista (push / sessao)."""

    __tablename__ = "device"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    motorista_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("motorista.id", ondelete="CASCADE"), nullable=False
    )
    plataforma: Mapped[PlataformaDevice] = mapped_column(plataforma_device_enum, nullable=False)
    push_token: Mapped[str | None] = mapped_column(sa.String(255))
    ultimo_login: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Rota(Base):
    """Cabecalho da rota (snapshot do transportador/carga)."""

    __tablename__ = "rota"
    __table_args__ = (sa.UniqueConstraint("codigo", name="uq_rota_codigo"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenant_origem.id"), nullable=False
    )
    codigo: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), nullable=False)
    placa_veiculo: Mapped[str] = mapped_column(sa.String(10), nullable=False)
    transportador_nome: Mapped[str | None] = mapped_column(sa.String(200))
    motorista_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("motorista.id")
    )
    data_abertura: Mapped[datetime.date] = mapped_column(sa.Date, nullable=False)
    status: Mapped[StatusRota] = mapped_column(
        status_rota_enum, nullable=False, server_default=text("'RASCUNHO'")
    )
    distancia_total_m: Mapped[int | None] = mapped_column(sa.Integer)
    tempo_estimado_s: Mapped[int | None] = mapped_column(sa.Integer)
    geometria: Mapped[str | None] = mapped_column(Geography(geometry_type="LINESTRING", srid=4326))
    criado_por: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("usuario_painel.id")
    )
    #: Nome do operador e identificador da estacao, sem FK: a estacao se
    #: autentica por chave de aplicacao, nao como linha de usuario_painel (que
    #: hoje esta vazia). Ver migracao 0003.
    criado_por_nome: Mapped[str | None] = mapped_column(sa.String(200))
    estacao: Mapped[str | None] = mapped_column(sa.String(120))
    #: Hash deterministico do conteudo da rota (tenant+placa+data+notas), enviado
    #: pelo desktop. Repetir a chave devolve a rota existente em vez de duplicar
    #: — protege contra reenvio apos timeout. Ver migracao 0004.
    idempotency_key: Mapped[str | None] = mapped_column(sa.String(64), unique=True)
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    atualizado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    tenant: Mapped[TenantOrigem] = relationship()
    entregas: Mapped[list[Entrega]] = relationship(
        back_populates="rota", cascade="all, delete-orphan", order_by="Entrega.sequencia"
    )


class Entrega(Base):
    """Uma por NotaSaida (origem do card). Snapshot do ERP."""

    __tablename__ = "entrega"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    rota_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota.id", ondelete="CASCADE"), nullable=False
    )
    sequencia: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    sequencia_original: Mapped[int | None] = mapped_column(sa.Integer)
    cod_carga: Mapped[int | None] = mapped_column(sa.Integer)
    cod_empresa: Mapped[int | None] = mapped_column(sa.Integer)
    numero_nota: Mapped[str | None] = mapped_column(sa.String(30))
    num_pedido: Mapped[str | None] = mapped_column(sa.String(30))
    nfe_tipo_serie: Mapped[int | None] = mapped_column(sa.Integer)
    nfe_chave_acesso: Mapped[str | None] = mapped_column(sa.String(60))
    cep: Mapped[str | None] = mapped_column(sa.String(12))
    endereco: Mapped[str | None] = mapped_column(sa.String(255))
    numero_end: Mapped[str | None] = mapped_column(sa.String(20))
    latitude: Mapped[float | None] = mapped_column(sa.Float)
    longitude: Mapped[float | None] = mapped_column(sa.Float)
    geo_ponto: Mapped[str | None] = mapped_column(Geography(geometry_type="POINT", srid=4326))
    geo_accuracy: Mapped[GeoAccuracy | None] = mapped_column(
        geo_accuracy_enum, server_default=text("'FALHOU'")
    )
    geo_provider: Mapped[str | None] = mapped_column(sa.String(40))
    status: Mapped[StatusEntrega] = mapped_column(
        status_entrega_enum, nullable=False, server_default=text("'PENDENTE'")
    )
    # Migracao 0006 — o que o motorista ve e o que ele registra.
    cliente_nome: Mapped[str | None] = mapped_column(sa.String(200))
    bairro: Mapped[str | None] = mapped_column(sa.String(120))
    cidade: Mapped[str | None] = mapped_column(sa.String(120))
    uf: Mapped[str | None] = mapped_column(sa.String(2))
    peso_kg: Mapped[float | None] = mapped_column(sa.Float)
    #: Tolerancia da parada, derivada da precisao do ponto. None = sem verificacao.
    raio_m: Mapped[int | None] = mapped_column(sa.Integer)
    recebedor_nome: Mapped[str | None] = mapped_column(sa.String(200))
    recebedor_documento: Mapped[str | None] = mapped_column(sa.String(40))
    concluida_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    #: Concluida longe do ponto (decisao D2: avisa e registra, nao bloqueia).
    fora_do_raio: Mapped[bool | None] = mapped_column(sa.Boolean)
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    atualizado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

    rota: Mapped[Rota] = relationship(back_populates="entregas")


class EntregaStatusHist(Base):
    """Auditoria de cada mudanca de status da entrega."""

    __tablename__ = "entrega_status_hist"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), primary_key=True)
    entrega_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("entrega.id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[StatusEntrega] = mapped_column(status_entrega_enum, nullable=False)
    latitude: Mapped[float | None] = mapped_column(sa.Float)
    longitude: Mapped[float | None] = mapped_column(sa.Float)
    ocorrido_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    origem: Mapped[OrigemEvento] = mapped_column(
        origem_evento_enum, nullable=False, server_default=text("'MOBILE'")
    )
    observacao: Mapped[str | None] = mapped_column(sa.Text)
    sessao_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessao_motorista.id", ondelete="SET NULL")
    )


class PosicaoVeiculo(Base):
    """Telemetria GPS (alto volume)."""

    __tablename__ = "posicao_veiculo"

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), primary_key=True)
    rota_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota.id", ondelete="SET NULL")
    )
    motorista_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("motorista.id", ondelete="SET NULL")
    )
    posicao: Mapped[str] = mapped_column(
        Geography(geometry_type="POINT", srid=4326), nullable=False
    )
    velocidade: Mapped[float | None] = mapped_column(sa.REAL)
    direcao: Mapped[float | None] = mapped_column(sa.REAL)
    precisao_m: Mapped[float | None] = mapped_column(sa.REAL)
    capturado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    recebido_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    sessao_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessao_motorista.id", ondelete="SET NULL")
    )


# --------------------------------------------------------------------------- #
# App do motorista (migracao 0006)
# --------------------------------------------------------------------------- #


class RotaAcesso(Base):
    """Codigo do QR do manifesto. So o hash fica aqui; o codigo e derivado do id."""

    __tablename__ = "rota_acesso"
    __table_args__ = (sa.UniqueConstraint("codigo_hash", name="uq_rota_acesso_codigo"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    rota_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota.id", ondelete="CASCADE"), nullable=False
    )
    codigo_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expira_em: Mapped[datetime.datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    revogado_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))

    rota: Mapped[Rota] = relationship()


class SessaoMotorista(Base):
    """Um aparelho que entrou na rota com o codigo (decisao D1: qualquer aparelho)."""

    __tablename__ = "sessao_motorista"
    __table_args__ = (
        sa.UniqueConstraint("acesso_id", "aparelho_id", name="uq_sessao_acesso_aparelho"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    rota_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota.id", ondelete="CASCADE"), nullable=False
    )
    acesso_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota_acesso.id", ondelete="CASCADE"), nullable=False
    )
    aparelho_id: Mapped[str] = mapped_column(sa.String(80), nullable=False)
    plataforma: Mapped[PlataformaDevice] = mapped_column(plataforma_device_enum, nullable=False)
    modelo: Mapped[str | None] = mapped_column(sa.String(80))
    versao_app: Mapped[str | None] = mapped_column(sa.String(30))
    motorista_nome: Mapped[str | None] = mapped_column(sa.String(200))
    motorista_telefone: Mapped[str | None] = mapped_column(sa.String(40))
    iniciada_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ultimo_contato_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))
    revogada_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))

    rota: Mapped[Rota] = relationship()
    acesso: Mapped[RotaAcesso] = relationship()


class Ocorrencia(Base):
    """Por que a entrega nao aconteceu (decisao D5)."""

    __tablename__ = "ocorrencia"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    entrega_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("entrega.id", ondelete="CASCADE"), nullable=False
    )
    sessao_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessao_motorista.id", ondelete="SET NULL")
    )
    motivo: Mapped[MotivoOcorrencia] = mapped_column(motivo_ocorrencia_enum, nullable=False)
    observacao: Mapped[str | None] = mapped_column(sa.Text)
    latitude: Mapped[float | None] = mapped_column(sa.Float)
    longitude: Mapped[float | None] = mapped_column(sa.Float)
    capturado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False
    )
    registrada_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class Comprovante(Base):
    """Foto ou assinatura de uma parada. O id vem do aparelho; o arquivo fica no B2."""

    __tablename__ = "comprovante"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    rota_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rota.id", ondelete="CASCADE"), nullable=False
    )
    sequencia: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    ocorrencia_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ocorrencia.id", ondelete="CASCADE")
    )
    sessao_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessao_motorista.id", ondelete="SET NULL")
    )
    tipo: Mapped[TipoComprovante] = mapped_column(tipo_comprovante_enum, nullable=False)
    #: Caminho no bucket, definido quando o app pede a URL de envio.
    objeto: Mapped[str | None] = mapped_column(sa.String(255))
    content_type: Mapped[str | None] = mapped_column(sa.String(40))
    tamanho_bytes: Mapped[int | None] = mapped_column(sa.Integer)
    sha256: Mapped[str | None] = mapped_column(sa.String(64))
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    #: Preenchido quando a API confere que o arquivo chegou ao bucket.
    recebido_em: Mapped[datetime.datetime | None] = mapped_column(sa.DateTime(timezone=True))


class RequisicaoIdempotente(Base):
    """Resposta de cada acao do app, para o reenvio da fila offline nao duplicar."""

    __tablename__ = "requisicao_idempotente"
    __table_args__ = (sa.UniqueConstraint("sessao_id", "chave", name="uq_requisicao_sessao_chave"),)

    id: Mapped[int] = mapped_column(sa.BigInteger, sa.Identity(always=True), primary_key=True)
    sessao_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sessao_motorista.id", ondelete="CASCADE"), nullable=False
    )
    chave: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status_code: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    resposta: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class GeocodeCache(Base):
    """Endereco normalizado -> coordenada (compartilhado, central)."""

    __tablename__ = "geocode_cache"
    __table_args__ = (sa.UniqueConstraint("hash_endereco", name="uq_geocode_hash"),)

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    hash_endereco: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    cep: Mapped[str | None] = mapped_column(sa.String(12))
    endereco: Mapped[str | None] = mapped_column(sa.String(255))
    numero: Mapped[str | None] = mapped_column(sa.String(20))
    latitude: Mapped[float] = mapped_column(sa.Float, nullable=False)
    longitude: Mapped[float] = mapped_column(sa.Float, nullable=False)
    accuracy: Mapped[GeoAccuracy] = mapped_column(
        geo_accuracy_enum, nullable=False, server_default=text("'EXATO'")
    )
    provider: Mapped[str] = mapped_column(
        sa.String(40), nullable=False, server_default=text("'nominatim'")
    )
    criado_em: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    ult_uso: Mapped[datetime.datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
