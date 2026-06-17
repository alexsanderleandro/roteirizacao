"""Testes de seguranca: hash/verify e ciclo de vida dos tokens JWT."""

from __future__ import annotations

import datetime

import jwt
import pytest

from app.infrastructure.security import (
    TOKEN_TYPE_ACCESS,
    TOKEN_TYPE_REFRESH,
    criar_access_token,
    criar_refresh_token,
    decodificar_token,
    hash_senha,
    verificar_senha,
)


def test_hash_verify_round_trip() -> None:
    senha = "s3nh@-secreta"
    h = hash_senha(senha)
    assert h != senha
    assert verificar_senha(senha, h)
    assert not verificar_senha("errada", h)


def test_access_token_round_trip() -> None:
    token = criar_access_token("user-123", perfil="OPERADOR")
    payload = decodificar_token(token)
    assert payload["sub"] == "user-123"
    assert payload["type"] == TOKEN_TYPE_ACCESS
    assert payload["perfil"] == "OPERADOR"


def test_refresh_token_round_trip() -> None:
    token = criar_refresh_token("user-456")
    payload = decodificar_token(token)
    assert payload["sub"] == "user-456"
    assert payload["type"] == TOKEN_TYPE_REFRESH


def test_token_invalido() -> None:
    with pytest.raises(jwt.PyJWTError):
        decodificar_token("nao-e-um-token")


def test_token_expirado() -> None:
    from app.core.config import get_settings

    settings = get_settings()
    expirado = jwt.encode(
        {
            "sub": "x",
            "type": TOKEN_TYPE_ACCESS,
            "exp": datetime.datetime.now(tz=datetime.UTC) - datetime.timedelta(minutes=1),
        },
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(jwt.ExpiredSignatureError):
        decodificar_token(expirado)
