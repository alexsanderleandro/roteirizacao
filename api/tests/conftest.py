"""Fixtures de teste.

Define variaveis de ambiente minimas ANTES de importar o app, para que
``get_settings()`` valide sem exigir um .env real no CI.
"""

from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/roteirizacao_test"
)
os.environ.setdefault(
    "MIGRATION_DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/roteirizacao_test"
)
os.environ.setdefault("JWT_SECRET", "segredo-de-teste-com-mais-de-32-caracteres")
# O padrao e "prod"; os testes rodam como dev.
os.environ.setdefault("APP_ENV", "dev")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(autouse=True)
def _zerar_rate_limit() -> None:
    """O limitador e global ao processo: sem zerar, a soma de logins de todos os
    testes estouraria o limite e um teste falharia por causa dos anteriores."""
    from app.core.rate_limit import limiter

    limiter.reset()


@pytest.fixture
def client() -> TestClient:
    from app.main import create_app

    return TestClient(create_app())
