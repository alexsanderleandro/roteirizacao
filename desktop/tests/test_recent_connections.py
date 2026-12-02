"""Historico de bases recentes no login.json (tela de selecao de base)."""

from __future__ import annotations

import json
from pathlib import Path

from app.infrastructure.auth.cslogin import (
    MAX_RECENTES,
    load_recent_connections,
    push_recent_connection,
)


def test_sem_arquivo_devolve_vazio(tmp_path: Path) -> None:
    assert load_recent_connections(str(tmp_path / "login.json")) == []


def test_push_coloca_no_topo(tmp_path: Path) -> None:
    pref = str(tmp_path / "login.json")
    push_recent_connection("SRV1", "PEDREIRA", pref)
    push_recent_connection("SRV2", "ALEX", pref)

    assert load_recent_connections(pref) == [
        {"srv": "SRV2", "db": "ALEX"},
        {"srv": "SRV1", "db": "PEDREIRA"},
    ]


def test_reuso_promove_sem_duplicar(tmp_path: Path) -> None:
    pref = str(tmp_path / "login.json")
    push_recent_connection("SRV1", "PEDREIRA", pref)
    push_recent_connection("SRV2", "ALEX", pref)
    push_recent_connection("SRV1", "PEDREIRA", pref)

    assert load_recent_connections(pref) == [
        {"srv": "SRV1", "db": "PEDREIRA"},
        {"srv": "SRV2", "db": "ALEX"},
    ]


def test_mesmo_banco_em_servidores_diferentes_sao_entradas_distintas(tmp_path: Path) -> None:
    """No cslogin.xml real 'ALEX' existe em dois servidores."""
    pref = str(tmp_path / "login.json")
    push_recent_connection("CEOSOFT-059", "ALEX", pref)
    push_recent_connection("CEOSOFT-059\\SQL2025", "ALEX", pref)

    assert len(load_recent_connections(pref)) == 2


def test_lista_e_truncada(tmp_path: Path) -> None:
    pref = str(tmp_path / "login.json")
    for i in range(MAX_RECENTES + 3):
        push_recent_connection("SRV", f"BANCO{i}", pref)

    recentes = load_recent_connections(pref)
    assert len(recentes) == MAX_RECENTES
    assert recentes[0] == {"srv": "SRV", "db": f"BANCO{MAX_RECENTES + 2}"}


def test_preserva_outras_chaves_do_login_json(tmp_path: Path) -> None:
    """login.json de instalacao antiga nao pode perder last_login."""
    pref = tmp_path / "login.json"
    pref.write_text(json.dumps({"last_login": {"user": "alex"}}), encoding="utf-8")

    push_recent_connection("SRV", "PEDREIRA", str(pref))

    data = json.loads(pref.read_text(encoding="utf-8"))
    assert data["last_login"] == {"user": "alex"}
    assert data["recent_connections"] == [{"srv": "SRV", "db": "PEDREIRA"}]


def test_entrada_incompleta_e_descartada(tmp_path: Path) -> None:
    pref = tmp_path / "login.json"
    pref.write_text(
        json.dumps({"recent_connections": [{"srv": "SRV"}, {"srv": "S2", "db": "B"}, "lixo"]}),
        encoding="utf-8",
    )

    assert load_recent_connections(str(pref)) == [{"srv": "S2", "db": "B"}]
