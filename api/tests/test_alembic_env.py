"""O ambiente do Alembic precisa enxergar os models.

Sem o import, ``Base.metadata`` fica vazio e ``alembic revision --autogenerate``
gera uma migracao que apaga todas as tabelas do banco central.
"""

from __future__ import annotations

import ast
from pathlib import Path

ENV_PY = Path(__file__).resolve().parents[1] / "alembic" / "env.py"


def test_env_importa_os_models() -> None:
    arvore = ast.parse(ENV_PY.read_text(encoding="utf-8"))
    importados = {
        alias.name for no in ast.walk(arvore) if isinstance(no, ast.Import) for alias in no.names
    }
    assert "app.infrastructure.db.models" in importados


def test_models_registram_as_tabelas_no_metadata() -> None:
    import app.infrastructure.db.models  # noqa: F401
    from app.infrastructure.db.base import Base

    esperadas = {"tenant_origem", "motorista", "rota", "entrega", "entrega_status_hist"}
    assert esperadas <= set(Base.metadata.tables)
