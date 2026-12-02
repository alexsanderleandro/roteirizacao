"""Router de autenticacao: estacao do Desktop, login motorista e refresh."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.rate_limit import limite_auth, limiter
from app.domain.enums import PERFIL_MOTORISTA, PerfilUsuario
from app.infrastructure.db import repo_motorista
from app.infrastructure.db import repositories as repo
from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import Motorista
from app.infrastructure.security import (
    TOKEN_TYPE_REFRESH,
    criar_access_token,
    criar_refresh_token,
    decodificar_token,
    hash_chave,
    verificar_senha,
)
from app.presentation.schemas import (
    EstacaoLoginRequest,
    LoginRequest,
    RefreshRequest,
    Token,
)

log = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

SessionDep = Annotated[Session, Depends(get_session)]

#: Claims que definem o escopo do token e precisam sobreviver ao refresh.
#: ``usuario`` fica fora: e so rastreabilidade, e o refresh token nao o carrega.
_CLAIMS_DE_ESCOPO = ("licenciado_id", "chave_id", "rota_id", "sessao_id")


def _emitir_token(subject: str, perfil: str, **escopo: Any) -> Token:
    return Token(
        access_token=criar_access_token(subject, perfil=perfil, **escopo),
        refresh_token=criar_refresh_token(subject, perfil=perfil, **escopo),
    )


def _nao_autorizado(detalhe: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detalhe)


# Nao ha login de pessoa do painel aqui: quem valida a pessoa e o ERP do cliente,
# que a API nao alcanca. Um ``POST /auth/login`` provisorio existiu e emitia token
# (ate ADMIN) so pelo nome de login, sem senha — removido.


@router.post("/estacao", response_model=Token)
@limiter.limit(limite_auth)
def login_estacao(request: Request, dados: EstacaoLoginRequest, session: SessionDep) -> Token:
    """Autentica a **instalacao** do Desktop, nao a pessoa.

    A pessoa e validada no ERP do cliente (cslogin.xml + tabela Usuarios); a API
    nao tem como reproduzir essa verificacao, porque nao alcanca os bancos
    on-premise. Cada instalacao recebe uma chave de estacao (CLI ``app.cli``),
    que pertence a um licenciado: o token emitido so enxerga os tenants dele.

    ``estacao`` e ``usuario`` viajam no token so para aparecerem no log e
    permitirem rastrear quem disparou o que — nao sao credencial.
    """
    chave = repo.obter_chave_ativa(session, hash_chave(dados.chave))
    if chave is None:
        log.warning("auth.estacao.chave_invalida", estacao=dados.estacao)
        raise _nao_autorizado("Chave de estacao invalida ou revogada")
    repo.registrar_uso_chave(session, chave)

    subject = f"estacao:{dados.estacao or 'desconhecida'}"
    escopo = {"licenciado_id": str(chave.licenciado_id), "chave_id": str(chave.id)}
    log.info("auth.estacao.ok", estacao=dados.estacao, usuario=dados.usuario, **escopo)
    perfil = PerfilUsuario.OPERADOR.value
    return Token(
        access_token=criar_access_token(subject, perfil=perfil, usuario=dados.usuario, **escopo),
        refresh_token=criar_refresh_token(subject, perfil=perfil, **escopo),
    )


@router.post("/motorista/login", response_model=Token)
@limiter.limit(limite_auth)
def login_motorista(request: Request, dados: LoginRequest, session: SessionDep) -> Token:
    """Login do app do motorista: valida login + senha_hash (bcrypt)."""
    if not dados.senha:
        raise _nao_autorizado("Credenciais invalidas")
    stmt = select(Motorista).where(Motorista.login == dados.login)
    motorista = session.scalars(stmt).first()
    if (
        motorista is None
        or not motorista.ativo
        or motorista.senha_hash is None
        or not verificar_senha(dados.senha, motorista.senha_hash)
    ):
        raise _nao_autorizado("Credenciais invalidas")
    return _emitir_token(str(motorista.id), PERFIL_MOTORISTA)


@router.post("/refresh", response_model=Token)
@limiter.limit(limite_auth)
def refresh(request: Request, dados: RefreshRequest, session: SessionDep) -> Token:
    """Troca um refresh token valido por um novo par access+refresh.

    Reconfere a credencial de origem: chave de estacao revogada ou motorista
    desligado nao renovam — sem isso o acesso duraria os 30 dias do refresh.
    """
    try:
        payload = decodificar_token(dados.refresh_token)
    except jwt.PyJWTError as exc:
        raise _nao_autorizado("Refresh token invalido ou expirado") from exc

    if payload.get("type") != TOKEN_TYPE_REFRESH:
        raise _nao_autorizado("Tipo de token invalido")

    subject = payload.get("sub")
    if not subject:
        raise _nao_autorizado("Token sem subject")
    perfil = payload.get("perfil", "")

    try:
        if "chave_id" in payload and not repo.chave_esta_ativa(
            session, uuid.UUID(payload["chave_id"])
        ):
            raise _nao_autorizado("Chave de estacao revogada")
        if "sessao_id" in payload:
            # App pelo QR: aparelho ativo, codigo valendo e rota ainda aberta.
            if not repo_motorista.sessao_pode_renovar(session, uuid.UUID(payload["sessao_id"])):
                raise _nao_autorizado("O acesso a esta rota foi encerrado")
        elif perfil == PERFIL_MOTORISTA and not repo.motorista_esta_ativo(
            session, uuid.UUID(subject)
        ):
            raise _nao_autorizado("Motorista inativo")
    except ValueError as exc:  # uuid malformado: token forjado ou antigo
        raise _nao_autorizado("Token invalido") from exc

    escopo = {k: payload[k] for k in _CLAIMS_DE_ESCOPO if k in payload}
    return _emitir_token(subject, perfil, **escopo)
