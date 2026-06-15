"""Configuracao do Desktop a partir de variaveis de ambiente (.env)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    api_base_url: str = Field("http://127.0.0.1:8000", alias="API_BASE_URL")
    license_key_path: str = Field("./licenca.key", alias="LICENSE_KEY_PATH")
    cslogin_xml_path: str = Field("./cslogin.xml", alias="CSLOGIN_XML_PATH")
    log_level: str = Field("INFO", alias="LOG_LEVEL")


@lru_cache
def get_settings() -> Settings:
    return Settings()
