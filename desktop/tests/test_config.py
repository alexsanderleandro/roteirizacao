"""Configuracao do Desktop — foco na tolerancia de geolocalizacao."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import (
    GEOFENCE_TOLERANCIA_MAX_M,
    GEOFENCE_TOLERANCIA_MIN_M,
    GEOFENCE_TOLERANCIA_PADRAO_M,
    Settings,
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
