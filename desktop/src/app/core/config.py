"""Configuracao do Desktop a partir de variaveis de ambiente e arquivos ``.env``.

Onde o ``.env`` e procurado (o de baixo vence o de cima; variavel de ambiente
do sistema vence os dois):

1. ``%PROGRAMDATA%\\CEOSoftware\\Roteirizacao\\.env`` — configuracao da maquina,
   a que vale numa instalacao (o atalho do Windows nao abre na pasta do app);
2. ``.env`` na pasta atual — desenvolvimento.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Tolerancia de geolocalizacao (metros). Expostos para a UI montar o campo de
# configuracao com os mesmos limites que o Settings valida.
GEOFENCE_TOLERANCIA_MIN_M = 10
GEOFENCE_TOLERANCIA_MAX_M = 500
GEOFENCE_TOLERANCIA_PADRAO_M = 100


def pasta_config_maquina() -> Path | None:
    """``%PROGRAMDATA%\\CEOSoftware\\Roteirizacao`` — vale para todos os usuarios da maquina."""
    base = os.environ.get("PROGRAMDATA")
    return Path(base) / "CEOSoftware" / "Roteirizacao" if base else None


def arquivos_env() -> tuple[str, ...]:
    """Arquivos ``.env`` em ordem crescente de prioridade (o ultimo vence)."""
    pasta = pasta_config_maquina()
    maquina = (str(pasta / ".env"),) if pasta else ()
    return (*maquina, ".env")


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

    #: Projeto do Sentry (plano gratuito). Vazio = nada e enviado.
    sentry_dsn: str = Field("", alias="SENTRY_DSN")
    #: Separa no Sentry o que vem de campo do que vem de teste interno.
    sentry_ambiente: str = Field("producao", alias="SENTRY_AMBIENTE")

    # Conexao com o SQL Server do ERP. Encrypt=no/TrustServerCertificate=yes e o
    # padrao das instalacoes CEOSoftware na LAN do cliente (decisao registrada na
    # auditoria da Fase 0); quem tiver certificado no servidor liga aqui.
    mssql_odbc_driver: str = Field("ODBC Driver 17 for SQL Server", alias="MSSQL_ODBC_DRIVER")
    mssql_encrypt: str = Field("no", alias="MSSQL_ENCRYPT")
    mssql_trust_server_certificate: str = Field("yes", alias="MSSQL_TRUST_SERVER_CERTIFICATE")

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
    return Settings(_env_file=arquivos_env())  # type: ignore[call-arg]
