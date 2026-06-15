"""Models ORM do banco central.

Vazio na Fase 0 — o schema ja existe no Neon (aplicado via 001_schema.sql) e o
Alembic foi alinhado por *stamp* da baseline 0001. Na Fase 1 os models declarativos
(rota, entrega, motorista, ...) sao adicionados aqui, herdando de ``Base``, e passam
a ser a fonte para autogeracao de migracoes.
"""

from __future__ import annotations

# from app.infrastructure.db.base import Base  # noqa: ERA001 (Fase 1)
