"""Testa o parser do cslogin.xml (nao depende de pyodbc nem de banco)."""

from __future__ import annotations

from pathlib import Path

from app.infrastructure.auth.cslogin import read_connections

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


def test_read_connections_missing_file() -> None:
    assert read_connections("/caminho/inexistente/cslogin.xml") == []
