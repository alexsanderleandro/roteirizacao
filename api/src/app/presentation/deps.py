"""Dependencias de autenticacao/autorizacao (FastAPI)."""

from __future__ import annotations

import datetime
import uuid
from collections.abc import Callable
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.domain.enums import PERFIL_MOTORISTA
from app.infrastructure.db import repo_motorista
from app.infrastructure.db.base import get_session
from app.infrastructure.db.models import SessaoMotorista
from app.infrastructure.security import TOKEN_TYPE_ACCESS, decodificar_token

_bearer = HTTPBearer(auto_error=True)


def get_current_subject(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> dict[str, Any]:
    """Decodifica o Bearer token (access) e retorna o payload."""
    try:
        payload = decodificar_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido ou expirado",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != TOKEN_TYPE_ACCESS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tipo de token invalido",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


CurrentSubject = Annotated[dict[str, Any], Depends(get_current_subject)]


def licenciado_do_token(subject: CurrentSubject) -> uuid.UUID:
    """Licenciado dono da estacao que fez a chamada — o escopo de tudo que ela ve.

    Token de estacao sem o claim (emitido antes da migracao 0005) e recusado com
    401: o desktop reautentica sozinho e recebe um token novo, ja com escopo.
    """
    valor = subject.get("licenciado_id")
    try:
        return uuid.UUID(str(valor))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token sem licenciado; autentique a estacao novamente",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


LicenciadoAtual = Annotated[uuid.UUID, Depends(licenciado_do_token)]

#: Atualizar o "ultimo contato" a cada chamada seria uma escrita por posicao de
#: GPS; uma por minuto basta para o painel saber se o aparelho esta vivo.
_INTERVALO_CONTATO = datetime.timedelta(seconds=60)


def sessao_do_motorista(
    subject: CurrentSubject, session: Annotated[Session, Depends(get_session)]
) -> SessaoMotorista:
    """Aparelho que entrou na rota pelo QR. Codigo trocado no desktop desliga na hora."""
    if subject.get("perfil") != PERFIL_MOTORISTA or "sessao_id" not in subject:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Token nao e de acesso a rota"
        )
    try:
        sessao = repo_motorista.obter_sessao(session, uuid.UUID(str(subject["sessao_id"])))
    except ValueError:
        sessao = None
    if sessao is None or not repo_motorista.sessao_valida(sessao):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="O acesso a esta rota foi encerrado. Escaneie o QR novo do manifesto.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    agora = repo_motorista.agora()
    if sessao.ultimo_contato_em is None or agora - sessao.ultimo_contato_em > _INTERVALO_CONTATO:
        sessao.ultimo_contato_em = agora
        session.commit()
    return sessao


SessaoAtual = Annotated[SessaoMotorista, Depends(sessao_do_motorista)]


def exigir_perfil(*perfis: str) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Cria uma dependencia que exige que o token tenha um dos perfis informados."""

    def _checker(subject: CurrentSubject) -> dict[str, Any]:
        perfil = subject.get("perfil")
        if perfil not in perfis:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Perfil sem permissao para esta operacao",
            )
        return subject

    return _checker
