"""Configuracao da aplicacao a partir de variaveis de ambiente (.env)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "api/.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Banco central
    database_url: str = Field(..., alias="DATABASE_URL")
    migration_database_url: str = Field(..., alias="MIGRATION_DATABASE_URL")

    @field_validator("database_url", "migration_database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value: Any) -> Any:
        """Aceita URLs copiadas como postgresql:// e usa o driver psycopg instalado."""
        if isinstance(value, str) and value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    # Auth / JWT
    jwt_secret: str = Field("change-me", alias="JWT_SECRET")

    #: Chave que cada instalacao do Desktop apresenta para obter um JWT de
    #: estacao. Quem autentica a PESSOA continua sendo o ERP do cliente; esta
    #: chave autentica a INSTALACAO perante a API.
    #:
    #: Vazia por padrao de proposito: sem chave configurada o endpoint recusa
    #: tudo, em vez de aceitar tudo.
    app_api_key: str = Field("", alias="APP_API_KEY")
    jwt_algorithm: str = Field("HS256", alias="JWT_ALGORITHM")
    access_token_expire_minutes: int = Field(60, alias="ACCESS_TOKEN_EXPIRE_MINUTES")
    refresh_token_expire_days: int = Field(30, alias="REFRESH_TOKEN_EXPIRE_DAYS")

    # App
    app_env: str = Field("dev", alias="APP_ENV")
    log_level: str = Field("INFO", alias="LOG_LEVEL")
    cors_origins: str = Field("http://localhost", alias="CORS_ORIGINS")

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


@lru_cache
def get_settings() -> Settings:
    """Settings em cache — uma instancia por processo."""
    return Settings()  # type: ignore[call-arg]
