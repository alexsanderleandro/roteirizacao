"""Fixtures de teste.

Define variaveis de ambiente minimas ANTES de importar o app, para que
``get_settings()`` valide sem exigir um .env real no CI.
"""

from __future__ import annotations

import os
import uuid
from types import SimpleNamespace

os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://user:pass@localhost:5432/roteirizacao_test?connect_timeout=1",
)
os.environ.setdefault(
    "MIGRATION_DATABASE_URL",
    "postgresql+psycopg://user:pass@localhost:5432/roteirizacao_test?connect_timeout=1",
)
os.environ.setdefault("JWT_SECRET", "segredo-de-teste-com-mais-de-32-caracteres")
# O padrao e "prod"; os testes rodam como dev.
os.environ.setdefault("APP_ENV", "dev")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

#: Chave de estacao aceita nos testes e o licenciado a que ela pertence. Com o
#: fixture abaixo, ``POST /auth/estacao`` com esta chave funciona sem banco.
CHAVE_TESTE = "chave-de-teste-bem-longa-para-nao-colidir"
LICENCIADO_TESTE = uuid.UUID("11111111-1111-4111-8111-111111111111")
CHAVE_ID_TESTE = uuid.UUID("22222222-2222-4222-8222-222222222222")


@pytest.fixture(autouse=True)
def _chave_de_estacao_falsa(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Troca a consulta da tabela ``estacao_chave`` por um fake em memoria.

    Os testes de integracao (marcador ``integracao``) usam o banco de verdade.
    """
    if request.node.get_closest_marker("integracao"):
        return
    from app.infrastructure.db import repositories as repo
    from app.infrastructure.security import hash_chave

    chave = SimpleNamespace(id=CHAVE_ID_TESTE, licenciado_id=LICENCIADO_TESTE)
    hash_valido = hash_chave(CHAVE_TESTE)
    monkeypatch.setattr(
        repo, "obter_chave_ativa", lambda _s, h: chave if h == hash_valido else None
    )
    monkeypatch.setattr(repo, "registrar_uso_chave", lambda _s, _c: None)
    monkeypatch.setattr(repo, "chave_esta_ativa", lambda _s, cid: cid == CHAVE_ID_TESTE)


@pytest.fixture
def licenciado_teste() -> uuid.UUID:
    return LICENCIADO_TESTE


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
