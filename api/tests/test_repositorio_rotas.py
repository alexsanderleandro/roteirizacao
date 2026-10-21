"""Consultas do repositorio de rotas que guardam a separacao entre licenciados.

Sem banco: confere o SQL montado, nao o resultado — o comportamento em si roda
no job de migracoes do CI e ao vivo no Neon.
"""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy.dialects import postgresql

from app.infrastructure.db.repositories import consulta_rota_repetida
from app.presentation.schemas import RotaCreate


def test_reenvio_idempotente_so_acha_rota_do_mesmo_tenant() -> None:
    dados = RotaCreate(
        tenant_id=uuid.uuid4(),
        placa_veiculo="ABC1D23",
        data_abertura=datetime.date(2026, 10, 21),
        idempotency_key="chave-fixa",
        entregas=[],
    )

    sql = str(consulta_rota_repetida(dados).compile(dialect=postgresql.dialect()))

    assert "rota.idempotency_key = " in sql
    assert "rota.tenant_id = " in sql
