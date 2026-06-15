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
os.environ.setdefault("JWT_SECRET", "test-secret")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    from app.main import create_app

    return TestClient(create_app())
