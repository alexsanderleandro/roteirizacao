"""Testa o parser do cslogin.xml (nao depende de pyodbc nem de banco)."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.infrastructure.auth import cslogin
from app.infrastructure.auth.cslogin import read_connections


@pytest.fixture
def sem_paths_padrao(monkeypatch: pytest.MonkeyPatch):
    """Isola os testes do cslogin.xml real da maquina (C:\\ceosoftware, cwd...)."""
    monkeypatch.setattr(cslogin, "DEFAULT_PATHS", [])


_XML = """<?xml version="1.0" encoding="utf-8"?>
<Root>
  <Configuracao LoginID="1">
    <TipoBanco>MSSQL</TipoBanco>
    <NomeServidor>SRV01</NomeServidor>
    <NomeBanco>CEO_DB</NomeBanco>
    <UltimoUsuario>admin</UltimoUsuario>
  </Configuracao>
  <Configuracao LoginID="2">
    <TipoBanco>MSSQL</TipoBanco>
    <NomeServidor>SRV02</NomeServidor>
    <NomeBanco>CEO_DB2</NomeBanco>
  </Configuracao>
</Root>
"""


def test_read_connections(tmp_path: Path) -> None:
    xml = tmp_path / "cslogin.xml"
    xml.write_text(_XML, encoding="utf-8")

    conns = read_connections(str(xml))

    assert len(conns) == 2
    assert conns[0].login_id == "1"
    assert conns[0].servidor == "SRV01"
    assert conns[0].banco == "CEO_DB"
    assert conns[0].ultimo_usuario == "admin"
    assert conns[1].servidor == "SRV02"


def test_read_connections_missing_file(sem_paths_padrao) -> None:
    assert read_connections("/caminho/inexistente/cslogin.xml") == []


def test_read_connections_xml_corrompido(tmp_path: Path, sem_paths_padrao) -> None:
    xml = tmp_path / "cslogin.xml"
    xml.write_text("<Root><Configuracao>", encoding="utf-8")

    assert read_connections(str(xml)) == []


def test_path_informado_inexistente_cai_nos_paths_padrao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CSLOGIN_XML_PATH default e ./cslogin.xml; se nao existir, usa C:\\ceosoftware."""
    fallback = tmp_path / "cslogin.xml"
    fallback.write_text(_XML, encoding="utf-8")
    monkeypatch.setattr(cslogin, "DEFAULT_PATHS", [str(fallback)])

    conns = read_connections("/caminho/inexistente/cslogin.xml")

    assert [c.servidor for c in conns] == ["SRV01", "SRV02"]
