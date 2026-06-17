"""Autenticacao do Desktop: cslogin.xml + validacao no ERP (Usuarios).

Reuso dos modulos padrao CEOSoftware (adaptados de authentication.py/login.py):

- ``cslogin``        — descoberta de conexoes no cslogin.xml e preferencias.
- ``erp_connection`` — conexao pyodbc e ``verify_user`` (csspValidaSenha + Usuarios).

``CsLoginErpAuthProvider`` amarra os dois e implementa o port ``IAuthProvider``
(app.application.ports), mantendo a regra de negocio desacoplada do ERP.
"""

from __future__ import annotations

from typing import Any

from app.infrastructure.auth.cslogin import (
    ConnectionEntry,
    choose_initial_company,
    choose_initial_connection,
    read_connections,
    save_last_login,
)
from app.infrastructure.auth.erp_connection import (
    DBConfig,
    list_companies,
    test_connection,
    verify_user,
)

__all__ = [
    "ConnectionEntry",
    "CsLoginErpAuthProvider",
    "DBConfig",
    "choose_initial_company",
    "choose_initial_connection",
    "read_connections",
]


class CsLoginErpAuthProvider:
    """Implementa ``IAuthProvider`` validando o usuario no ERP da conexao selecionada.

    A conexao (servidor/banco) vem de uma ``ConnectionEntry`` do cslogin.xml. O ultimo
    usuario autenticado com sucesso e persistido via ``save_last_login`` para a UI.
    """

    def __init__(self, conn: ConnectionEntry, *, require_active: bool = True) -> None:
        self._conn = conn
        self._require_active = require_active
        self._db = DBConfig(server=conn.servidor, database=conn.banco)
        self._last_user: dict[str, Any] | None = None

    @classmethod
    def from_cslogin(
        cls, cslogin_path: str | None = None, *, require_active: bool = True
    ) -> CsLoginErpAuthProvider | None:
        """Cria o provider a partir da conexao inicial do cslogin.xml (ou None se ausente)."""
        selected, _all = choose_initial_connection(cslogin_path)
        if selected is None:
            return None
        return cls(selected, require_active=require_active)

    @property
    def last_user(self) -> dict[str, Any] | None:
        """Dados do ultimo usuario autenticado (CodUsuario, NomeUsuario, flags)."""
        return self._last_user

    def authenticate(self, login: str, senha: str) -> bool:
        """Valida login/senha no ERP. True em sucesso; persiste o ultimo login."""
        user = verify_user(login, senha, self._db, require_active=self._require_active)
        self._last_user = user
        if user is None:
            return False
        save_last_login(
            user=str(user.get("NomeUsuario") or login),
            srv=self._conn.servidor,
            db=self._conn.banco,
            codempresa=self._conn.codempresa,
            nomeempresa=self._conn.nomeempresa,
        )
        return True

    def test_connection(self) -> tuple[bool, str]:
        """Diagnostico: a conexao com o ERP responde?"""
        return test_connection(self._db)

    def companies(self) -> list[tuple[str, str]]:
        """Empresas disponiveis no banco selecionado (para a tela multi-empresa)."""
        return list_companies(self._db)
