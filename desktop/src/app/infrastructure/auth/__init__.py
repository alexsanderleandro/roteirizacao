"""Autenticacao do Desktop: cslogin.xml + validacao no ERP (Usuarios).

Reuso dos modulos padrao CEOSoftware (adaptados de authentication.py/login.py):

- ``cslogin``        — descoberta de conexoes no cslogin.xml e preferencias.
- ``erp_connection`` — conexao pyodbc e ``verify_user`` (csspValidaSenha + Usuarios).

``CsLoginErpAuthProvider`` amarra os dois e implementa o port ``IAuthProvider``
(app.application.ports), mantendo a regra de negocio desacoplada do ERP.
"""

from __future__ import annotations

from typing import Any

from app.application.empresas import parse_empresas_autorizado
from app.application.models import (
    AuthenticatedUser,
    CompanyRef,
    ErpConnectionRef,
    LoginSession,
)
from app.infrastructure.auth.cslogin import (
    ConnectionEntry,
    choose_initial_company,
    choose_initial_connection,
    read_connections,
    save_last_login,
)

__all__ = [
    "ConnectionEntry",
    "CsLoginErpAuthProvider",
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
        from app.infrastructure.auth.erp_connection import DBConfig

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

    @property
    def db_config(self):
        """Conexao ERP ja resolvida, para as consultas pos-login usarem a mesma."""
        return self._db

    def authenticate(
        self, login: str, senha: str, company: CompanyRef | None = None
    ) -> LoginSession | None:
        """Valida login/senha no ERP e retorna a sessao local em caso de sucesso."""
        from app.infrastructure.auth.erp_connection import verify_user

        user = verify_user(login, senha, self._db, require_active=self._require_active)
        self._last_user = user
        if user is None:
            return None
        selected_company = company or self._company_from_connection()
        save_last_login(
            user=str(user.get("NomeUsuario") or login),
            srv=self._conn.servidor,
            db=self._conn.banco,
            codempresa=selected_company.code if selected_company else "",
            nomeempresa=selected_company.name if selected_company else "",
        )
        return LoginSession(
            user=AuthenticatedUser(
                code=int(user.get("CodUsuario") or 0),
                login=login,
                name=str(user.get("NomeUsuario") or login),
                is_manager=int(user.get("PDVGerenteSN") or 0) == 1,
                empresas_autorizadas=parse_empresas_autorizado(user.get("EmpresasAutorizado")),
            ),
            connection=self._connection_ref(),
            company=selected_company,
        )

    def test_connection(self) -> tuple[bool, str]:
        """Diagnostico: a conexao com o ERP responde?"""
        from app.infrastructure.auth.erp_connection import test_connection

        return test_connection(self._db)

    def companies(self) -> list[CompanyRef]:
        """Empresas disponiveis no banco selecionado (para a tela multi-empresa)."""
        from app.infrastructure.auth.erp_connection import list_companies

        return [CompanyRef(code=code, name=name) for code, name in list_companies(self._db)]

    def _company_from_connection(self) -> CompanyRef | None:
        if not self._conn.codempresa and not self._conn.nomeempresa:
            return None
        return CompanyRef(code=self._conn.codempresa, name=self._conn.nomeempresa)

    def _connection_ref(self) -> ErpConnectionRef:
        return ErpConnectionRef(
            login_id=self._conn.login_id,
            database_type=self._conn.tipo_banco,
            server=self._conn.servidor,
            database=self._conn.banco,
            default_company=self._company_from_connection(),
            last_user=self._conn.ultimo_usuario,
        )
