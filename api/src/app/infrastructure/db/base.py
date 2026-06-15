"""Base declarativa e engine/session do SQLAlchemy.

Os models ORM (Fase 1) herdam de ``Base``. O Alembic importa ``Base.metadata``
para autogerar migracoes. Em runtime a API usa o endpoint POOLED do Neon.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base declarativa comum a todos os models ORM."""


_settings = get_settings()

# pool_pre_ping: o compute do Neon hiberna; revalida a conexao antes de usar.
engine = create_engine(
    _settings.database_url,
    pool_pre_ping=True,
    future=True,
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, class_=Session)


def get_session() -> Iterator[Session]:
    """Dependencia FastAPI: abre uma sessao por request e garante o fechamento."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
