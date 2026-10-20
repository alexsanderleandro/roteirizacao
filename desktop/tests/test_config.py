"""Configuracao do Desktop: tolerancia de geolocalizacao e onde o .env e procurado."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import (
    GEOFENCE_TOLERANCIA_MAX_M,
    GEOFENCE_TOLERANCIA_MIN_M,
    GEOFENCE_TOLERANCIA_PADRAO_M,
    Settings,
    arquivos_env,
)


def _settings(**env: str) -> Settings:
    # _env_file=None isola o teste de um .env presente na maquina.
    return Settings(_env_file=None, **env)


def test_tolerancia_padrao() -> None:
    assert _settings().geofence_tolerancia_m == GEOFENCE_TOLERANCIA_PADRAO_M


@pytest.mark.parametrize("valor", [GEOFENCE_TOLERANCIA_MIN_M, 100, GEOFENCE_TOLERANCIA_MAX_M])
def test_tolerancia_aceita_faixa_valida(valor: int) -> None:
    assert _settings(GEOFENCE_TOLERANCIA_M=str(valor)).geofence_tolerancia_m == valor


@pytest.mark.parametrize(
    "valor",
    [GEOFENCE_TOLERANCIA_MIN_M - 1, GEOFENCE_TOLERANCIA_MAX_M + 1, 0, -5],
)
def test_tolerancia_rejeita_fora_da_faixa(valor: int) -> None:
    with pytest.raises(ValidationError):
        _settings(GEOFENCE_TOLERANCIA_M=str(valor))


def test_env_da_maquina_vem_antes_do_da_pasta_atual(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PROGRAMDATA", str(tmp_path))

    assert arquivos_env() == (str(tmp_path / "CEOSoftware" / "Roteirizacao" / ".env"), ".env")


def test_env_da_maquina_vale_numa_instalacao(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Atalho do Windows abre fora da pasta do app: sem isto a API caia no padrao local."""
    maquina = tmp_path / "ProgramData"
    pasta = maquina / "CEOSoftware" / "Roteirizacao"
    pasta.mkdir(parents=True)
    (pasta / ".env").write_text(
        "API_BASE_URL=https://api.exemplo.com.br\n"
        "MSSQL_ODBC_DRIVER=ODBC Driver 18 for SQL Server\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PROGRAMDATA", str(maquina))
    monkeypatch.chdir(tmp_path)  # pasta atual sem .env

    settings = Settings(_env_file=arquivos_env())

    assert settings.api_base_url == "https://api.exemplo.com.br"
    assert settings.mssql_odbc_driver == "ODBC Driver 18 for SQL Server"


def test_env_da_pasta_atual_sobrepoe_o_da_maquina(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    maquina = tmp_path / "ProgramData"
    pasta = maquina / "CEOSoftware" / "Roteirizacao"
    pasta.mkdir(parents=True)
    (pasta / ".env").write_text("API_BASE_URL=https://maquina\n", encoding="utf-8")
    projeto = tmp_path / "projeto"
    projeto.mkdir()
    (projeto / ".env").write_text("API_BASE_URL=http://127.0.0.1:9000\n", encoding="utf-8")
    monkeypatch.setenv("PROGRAMDATA", str(maquina))
    monkeypatch.chdir(projeto)

    assert Settings(_env_file=arquivos_env()).api_base_url == "http://127.0.0.1:9000"


def test_dbconfig_usa_o_driver_do_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Antes era os.getenv no import: um MSSQL_* no .env era ignorado."""
    from app.core import config
    from app.infrastructure.auth.erp_connection import DBConfig

    falso = Settings(_env_file=None, MSSQL_ODBC_DRIVER="Driver X", MSSQL_ENCRYPT="yes")
    monkeypatch.setattr(config, "get_settings", lambda: falso)
    monkeypatch.setattr("app.infrastructure.auth.erp_connection.get_settings", lambda: falso)

    cfg = DBConfig(server="SRV", database="DB")

    assert cfg.driver == "Driver X"
    assert cfg.encrypt == "yes"
