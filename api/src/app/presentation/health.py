"""Healthcheck — liveness e readiness (checa o banco central)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import __version__
from app.infrastructure.db.base import get_session

router = APIRouter(tags=["health"])

SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness: o processo esta de pe."""
    return {"status": "ok", "version": __version__}


@router.get("/health/db")
def health_db(session: SessionDep) -> dict[str, str]:
    """Readiness: o banco central responde (1a query pode ter cold start no Neon)."""
    session.execute(text("SELECT 1"))
    return {"status": "ok", "db": "up"}
