"""Configuracao do Desktop a partir de variaveis de ambiente (.env)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Tolerancia de geolocalizacao (metros). Expostos para a UI montar o campo de
# configuracao com os mesmos limites que o Settings valida.
GEOFENCE_TOLERANCIA_MIN_M = 10
GEOFENCE_TOLERANCIA_MAX_M = 500
GEOFENCE_TOLERANCIA_PADRAO_M = 100


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    api_base_url: str = Field("http://127.0.0.1:8000", alias="API_BASE_URL")
    #: Chave desta instalacao perante a API Central. A pessoa continua sendo
    #: autenticada no ERP; esta chave autentica a estacao. Sem ela nao ha
    #: geocodificacao — e o mapa avisa em vez de falhar em silencio.
    app_api_key: str = Field("", alias="APP_API_KEY")
    license_key_path: str = Field("./licenca.key", alias="LICENSE_KEY_PATH")
    cslogin_xml_path: str = Field("./cslogin.xml", alias="CSLOGIN_XML_PATH")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    #: Pasta sugerida para salvar o manifesto em PDF. O operador ainda escolhe o
    #: arquivo pelo dialogo — isto so preenche o ponto de partida.
    pdf_output_dir: str = Field("~/Documents/Roteirizacao", alias="PDF_OUTPUT_DIR")

    # Raio, em metros, dentro do qual o motorista pode marcar a entrega como
    # concluida no Mobile. Definido aqui no Desktop e enviado junto com a rota.
    #
    # Limites: o GPS de celular erra 5-10 m em ceu aberto e 20-50 m entre predios
    # altos, entao abaixo de ~30 m o motorista tende a nao conseguir confirmar
    # mesmo estando no local; acima de 500 m a validacao perde o sentido.
    # Apps de comprovacao de entrega costumam usar 50-150 m.
    geofence_tolerancia_m: int = Field(
        GEOFENCE_TOLERANCIA_PADRAO_M,
        alias="GEOFENCE_TOLERANCIA_M",
        ge=GEOFENCE_TOLERANCIA_MIN_M,
        le=GEOFENCE_TOLERANCIA_MAX_M,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
