"""Router de autenticacao: login painel, login motorista e refresh."""

from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import Motorista, UsuarioPainel
from app.infrastructure.security import (
    TOKEN_TYPE_REFRESH,
    criar_access_token,
    criar_refresh_token,
    decodificar_token,
    verificar_senha,
)
from app.presentation.schemas import LoginRequest, RefreshRequest, Token

router = APIRouter(prefix="/auth", tags=["auth"])

SessionDep = Annotated[Session, Depends(get_session)]


def _emitir_token(subject: str, perfil: str) -> Token:
    return Token(
        access_token=criar_access_token(subject, perfil=perfil),
        refresh_token=criar_refresh_token(subject, perfil=perfil),
    )


@router.post("/login", response_model=Token)
def login_painel(dados: LoginRequest, session: SessionDep) -> Token:
    """Login de operador/gerente do painel.

    PROVISORIO (Fase 2): nao ha coluna de senha em ``usuario_painel`` e a
    autenticacao real ocorre no ERP. Aqui validamos apenas que o login existe e
    esta ativo; o fluxo ERP entra na Fase 2.
    """
    stmt = select(UsuarioPainel).where(UsuarioPainel.login == dados.login)
    usuario = session.scalars(stmt).first()
    if usuario is None or not usuario.ativo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario invalido ou inativo"
        )
    return _emitir_token(str(usuario.id), usuario.perfil.value)


@router.post("/motorista/login", response_model=Token)
def login_motorista(dados: LoginRequest, session: SessionDep) -> Token:
    """Login do app do motorista: valida login + senha_hash (bcrypt)."""
    if not dados.senha:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciais invalidas"
        )
    stmt = select(Motorista).where(Motorista.login == dados.login)
    motorista = session.scalars(stmt).first()
    if (
        motorista is None
        or not motorista.ativo
        or motorista.senha_hash is None
        or not verificar_senha(dados.senha, motorista.senha_hash)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Credenciais invalidas"
        )
    return _emitir_token(str(motorista.id), "MOTORISTA")


@router.post("/refresh", response_model=Token)
def refresh(dados: RefreshRequest) -> Token:
    """Troca um refresh token valido por um novo par access+refresh."""
    try:
        payload = decodificar_token(dados.refresh_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token invalido ou expirado"
        ) from exc

    if payload.get("type") != TOKEN_TYPE_REFRESH:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Tipo de token invalido"
        )

    subject = payload.get("sub")
    if not subject:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token sem subject")
    return _emitir_token(subject, payload.get("perfil", ""))
