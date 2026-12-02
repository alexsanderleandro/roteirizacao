"""Seguranca: hash de senha (bcrypt) e tokens JWT (pyjwt)."""

from __future__ import annotations

import datetime
import hashlib
import secrets
from typing import Any

import bcrypt
import jwt

from app.core.config import get_settings

# bcrypt e usado diretamente (sem passlib): o backend bcrypt do passlib 1.7.x
# e incompativel com bcrypt >= 5.

# Tipos de token emitidos (claim "type" no payload).
TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"

# bcrypt so considera os primeiros 72 bytes da senha.
_BCRYPT_MAX_BYTES = 72


def _truncar(senha: str) -> bytes:
    return senha.encode("utf-8")[:_BCRYPT_MAX_BYTES]


def hash_senha(senha: str) -> str:
    """Gera o hash bcrypt de uma senha em texto puro."""
    return bcrypt.hashpw(_truncar(senha), bcrypt.gensalt()).decode("utf-8")


def verificar_senha(senha: str, senha_hash: str) -> bool:
    """Verifica se a senha corresponde ao hash bcrypt armazenado."""
    try:
        return bcrypt.checkpw(_truncar(senha), senha_hash.encode("utf-8"))
    except ValueError:
        return False


# --------------------------------------------------------------------------- #
# Chave de estacao (migracao 0005)
# --------------------------------------------------------------------------- #

#: Marca as chaves geradas por este sistema (facilita achar uma vazada num log).
PREFIXO_CHAVE = "rtz_"
#: Quantos caracteres do inicio identificam a chave numa listagem.
TAMANHO_PREFIXO = 12


def gerar_chave_estacao() -> str:
    """Chave nova: 256 bits aleatorios. Mostrada uma vez; o banco guarda so o hash."""
    return PREFIXO_CHAVE + secrets.token_urlsafe(32)


def hash_chave(chave: str) -> str:
    """SHA-256 em hex. Sem sal nem hash lento: a chave ja tem 256 bits de entropia,
    nao ha dicionario para atacar — diferente de uma senha escolhida por gente."""
    return hashlib.sha256(chave.encode("utf-8")).hexdigest()


def prefixo_da_chave(chave: str) -> str:
    return chave[:TAMANHO_PREFIXO]


# --------------------------------------------------------------------------- #
# JWT
# --------------------------------------------------------------------------- #


def _criar_token(subject: str, token_type: str, expira: datetime.timedelta, **extra: Any) -> str:
    settings = get_settings()
    agora = datetime.datetime.now(tz=datetime.UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": agora,
        "exp": agora + expira,
        **extra,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def criar_access_token(subject: str, **extra: Any) -> str:
    """Emite um access token de curta duracao."""
    settings = get_settings()
    expira = datetime.timedelta(minutes=settings.access_token_expire_minutes)
    return _criar_token(subject, TOKEN_TYPE_ACCESS, expira, **extra)


def criar_refresh_token(subject: str, **extra: Any) -> str:
    """Emite um refresh token de longa duracao."""
    settings = get_settings()
    expira = datetime.timedelta(days=settings.refresh_token_expire_days)
    return _criar_token(subject, TOKEN_TYPE_REFRESH, expira, **extra)


def decodificar_token(token: str) -> dict[str, Any]:
    """Decodifica e valida um JWT. Lanca jwt.PyJWTError se invalido/expirado."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
