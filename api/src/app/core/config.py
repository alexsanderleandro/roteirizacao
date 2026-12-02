"""Configuracao da aplicacao a partir de variaveis de ambiente (.env)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

#: Chaves que so fazem sentido em desenvolvimento — nunca em produção.
_JWT_SECRET_FRACOS = {"change-me", "changeme", "secret", ""}
#: Comprimento minimo recomendado (RFC 7518 §3.2) para uma chave HS256.
_JWT_SECRET_TAMANHO_MINIMO = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "api/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Banco central
    database_url: str = Field(..., alias="DATABASE_URL")
    #: Endpoint DIRECT do Neon, so para o Alembic. Opcional de proposito: o
    #: servico web nao precisa (nem deve ter) a URL que roda DDL.
    migration_database_url: str | None = Field(None, alias="MIGRATION_DATABASE_URL")

    @field_validator("database_url", "migration_database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value: Any) -> Any:
        """Aceita URLs copiadas como postgresql:// e usa o driver psycopg instalado."""
        if isinstance(value, str) and value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    # Auth / JWT
    jwt_secret: str = Field("change-me", alias="JWT_SECRET")

    # Chaves de estacao ficam no banco (tabela estacao_chave, uma por instalacao,
    # cada uma de um licenciado) — gerenciadas pela CLI ``python -m app.cli``.
    jwt_algorithm: str = Field("HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(60, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(30, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    # App
    #: ``prod`` por padrao: esquecer a variavel no servidor tem que cair no modo
    #: estrito (segredo forte obrigatorio, log em JSON), nunca no permissivo.
    #: Desenvolvimento declara ``APP_ENV=dev`` no ``.env``.
    app_env: str = Field("prod", alias="APP_ENV")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    cors_origins: str = Field("http://localhost", alias="CORS_ORIGINS")

    #: Tentativas por IP nos endpoints de autenticacao (sintaxe do ``limits``:
    #: "20/minute", "100/hour"). Folgado o bastante para varias estacoes de um
    #: mesmo cliente saindo pelo mesmo IP de NAT.
    rate_limit_auth: str = Field("20/minute", alias="RATE_LIMIT_AUTH")

    #: Projeto do Sentry (plano gratuito). Vazio = nada e enviado.
    sentry_dsn: str = Field("", alias="SENTRY_DSN")

    #: Versao minima aceita de cada app (cabecalho X-App-Version). Abaixo dela a
    #: API responde 426 pedindo atualizacao. Vazio = aceita qualquer versao.
    versao_minima_desktop: str = Field("", alias="VERSAO_MINIMA_DESKTOP")
    versao_minima_mobile: str = Field("", alias="VERSAO_MINIMA_MOBILE")

    # Comprovantes (foto e assinatura) em bucket S3 — Backblaze B2 (decisao D7).
    # Sem configurar, a API recusa o envio com 503 em vez de perder o arquivo.
    armazenamento_endpoint: str = Field("", alias="ARMAZENAMENTO_ENDPOINT")
    armazenamento_regiao: str = Field("", alias="ARMAZENAMENTO_REGIAO")
    armazenamento_bucket: str = Field("", alias="ARMAZENAMENTO_BUCKET")
    armazenamento_chave_id: str = Field("", alias="ARMAZENAMENTO_CHAVE_ID")
    armazenamento_chave_secreta: str = Field("", alias="ARMAZENAMENTO_CHAVE_SECRETA")

    #: Chave do ``POST /admin/manutencao`` (chamado pelo agendamento do GitHub
    #: Actions). Vazia = endpoint desligado.
    admin_chave: str = Field("", alias="ADMIN_CHAVE")
    #: Decisao D6: posicoes GPS por 60 dias (fotos: regra de ciclo de vida do bucket).
    retencao_gps_dias: int = Field(60, alias="RETENCAO_GPS_DIAS", ge=1)
    retencao_idempotencia_dias: int = Field(7, alias="RETENCAO_IDEMPOTENCIA_DIAS", ge=1)

    @property
    def armazenamento_configurado(self) -> bool:
        return all(
            (
                self.armazenamento_endpoint,
                self.armazenamento_regiao,
                self.armazenamento_bucket,
                self.armazenamento_chave_id,
                self.armazenamento_chave_secreta,
            )
        )

    # Servicos de geo
    osrm_base_url: str = Field("http://localhost:5000", alias="OSRM_BASE_URL")

    # Nominatim publico por padrao: instancia propria nao resolveria o problema
    # brasileiro (o OSM nao tem numeracao predial na maior parte das ruas), entao
    # nao ha ganho em exigir um servidor local para comecar.
    nominatim_base_url: str = Field(
        "https://nominatim.openstreetmap.org", alias="NOMINATIM_BASE_URL"
    )
    #: A politica de uso do Nominatim exige User-Agent identificavel, com contato.
    #: Trocar pelo contato real antes de distribuir ao cliente.
    nominatim_user_agent: str = Field(
        "RoteirizacaoApp/0.1 (+https://ceosoftware.com.br)", alias="NOMINATIM_USER_AGENT"
    )

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @model_validator(mode="after")
    def _recusar_segredo_fraco_fora_de_dev(self) -> Settings:
        """``change-me`` sem ninguem notar e o jeito mais silencioso de vazar a API inteira.

        Um JWT assinado com chave fraca ou padrao pode ser forjado por qualquer
        um — quem tiver a chave (publica no repositorio) emite token de
        ``ADMIN`` para si mesmo. Fora de ``dev``, recusa subir em vez de logar
        um aviso que ninguem le antes do primeiro incidente.
        """
        if self.app_env == "dev":
            return self
        fraco = self.jwt_secret.lower() in _JWT_SECRET_FRACOS
        curto = len(self.jwt_secret) < _JWT_SECRET_TAMANHO_MINIMO
        if fraco or curto:
            raise ValueError(
                f"JWT_SECRET invalido para APP_ENV={self.app_env!r}: precisa de pelo menos "
                f"{_JWT_SECRET_TAMANHO_MINIMO} caracteres e nao pode ser um valor padrao/fraco "
                '(gere um com `python -c "import secrets; print(secrets.token_urlsafe(48))"`).'
            )
        return self


@lru_cache
def get_settings() -> Settings:
    """Settings em cache — uma instancia por processo."""
    return Settings()  # type: ignore[call-arg]
