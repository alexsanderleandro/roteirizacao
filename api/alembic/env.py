"""Ambiente de migracao do Alembic.

A URL vem de ``MIGRATION_DATABASE_URL`` (endpoint DIRECT do Neon, sem -pooler).
``target_metadata`` aponta para ``Base.metadata``, populado pelo import dos models
abaixo — sem ele o metadata fica vazio e um ``--autogenerate`` proporia apagar
todas as tabelas.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

import app.infrastructure.db.models  # noqa: F401 — registra as tabelas no metadata
from app.core.config import get_settings
from app.infrastructure.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Injeta a URL de migracao (DIRECT) em runtime — nunca fica no alembic.ini.
_url_migracao = get_settings().migration_database_url
if not _url_migracao:
    raise RuntimeError(
        "MIGRATION_DATABASE_URL nao definida. O Alembic precisa do endpoint DIRECT do Neon "
        "(host sem -pooler); o pooled quebra DDL e advisory locks."
    )
config.set_main_option("sqlalchemy.url", _url_migracao)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Gera SQL sem conectar (modo --sql)."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Conecta e aplica as migracoes."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
