"""Conexao e autenticacao no ERP SQL Server (pyodbc) — padrao CEOSoftware.

Adaptado de ``authentication.py`` (CSCollectManager): conexao centralizada,
selecao dinamica de servidor/banco, listagem de bancos/empresas e ``verify_user``
via stored procedure ``csspValidaSenha`` + tabela ``Usuarios``.

Mantida a logica comprovada; modernizados os type hints e isolada a config global
para nao vazar estado entre tenants (cada login monta seu proprio DBConfig).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote_plus

import pyodbc

from app.core.config import get_settings


@dataclass(frozen=True)
class DBConfig:
    """Configuracao imutavel de conexao com o SQL Server do ERP."""

    server: str
    database: str
    auth: str = "trusted"  # "trusted" (Windows Auth) | "sql" (SQL Login)
    username: str | None = None
    password: str | None = None
    # Lidos do Settings na criacao (e nao com os.getenv no import): assim valem
    # tambem quando estao no .env, que o pydantic-settings nao exporta para o
    # ambiente do processo.
    driver: str = field(default_factory=lambda: get_settings().mssql_odbc_driver)
    encrypt: str = field(default_factory=lambda: get_settings().mssql_encrypt)
    trust_server_certificate: str = field(
        default_factory=lambda: get_settings().mssql_trust_server_certificate
    )
    timeout_seconds: int = 10


def build_conn_str(cfg: DBConfig) -> str:
    base = [
        f"DRIVER={{{cfg.driver}}}",
        f"SERVER={cfg.server}",
        f"DATABASE={cfg.database}",
        f"Encrypt={cfg.encrypt}",
        f"TrustServerCertificate={cfg.trust_server_certificate}",
        f"Connection Timeout={cfg.timeout_seconds}",
    ]
    auth = cfg.auth.lower()
    if auth == "trusted":
        base.append("Trusted_Connection=yes")
    elif auth == "sql":
        if not cfg.username or not cfg.password:
            raise ValueError("DBConfig.auth='sql' exige username e password.")
        base.append(f"UID={cfg.username}")
        base.append(f"PWD={cfg.password}")
    else:
        raise ValueError("DBConfig.auth deve ser 'trusted' ou 'sql'.")
    return ";".join(base) + ";"


def sqlalchemy_url(cfg: DBConfig) -> str:
    """``DBConfig`` -> URL SQLAlchemy, reusando a mesma string ODBC do pyodbc.

    Mantem um unico lugar decidindo driver, criptografia e modo de autenticacao:
    o ``SQLAlchemyErpRepository`` conecta exatamente como o login conectou.
    """
    return "mssql+pyodbc:///?odbc_connect=" + quote_plus(build_conn_str(cfg))


@contextmanager
def get_connection(cfg: DBConfig, autocommit: bool = False) -> Iterator[pyodbc.Connection]:
    """Context manager de conexao pyodbc."""
    conn: pyodbc.Connection | None = None
    try:
        conn = pyodbc.connect(build_conn_str(cfg), autocommit=autocommit)
        yield conn
    finally:
        if conn is not None:
            with suppress(pyodbc.Error):
                conn.close()


def test_connection(cfg: DBConfig) -> tuple[bool, str]:
    """Testa a conexao e retorna (ok, mensagem)."""
    try:
        with get_connection(cfg) as conn:
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
        return True, "Conexao OK"
    except pyodbc.Error as exc:
        return False, str(exc)


def list_databases(cfg: DBConfig, include_system: bool = False) -> list[str]:
    """Lista bancos do servidor via sys.databases (filtra os de sistema por padrao)."""
    use_cfg = DBConfig(
        server=cfg.server,
        database="master",
        auth=cfg.auth,
        username=cfg.username,
        password=cfg.password,
        driver=cfg.driver,
        encrypt=cfg.encrypt,
        trust_server_certificate=cfg.trust_server_certificate,
        timeout_seconds=cfg.timeout_seconds,
    )
    system = {"master", "model", "msdb", "tempdb"}
    out: list[str] = []
    with get_connection(use_cfg) as conn:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sys.databases ORDER BY name")
        for (name,) in cur.fetchall():
            if not include_system and str(name).lower() in system:
                continue
            out.append(str(name))
    return out


def list_companies(
    cfg: DBConfig,
    table: str = "dbo.Empresas",
    cod_field: str = "CodEmpresa",
    name_field: str = "NomeEmpresa",
) -> list[tuple[str, str]]:
    """Lista empresas (CodEmpresa, NomeEmpresa) do banco selecionado, ordenadas por nome.

    A tabela ``Empresas`` do ERP nao tem coluna de inativo (conferido no schema
    real), por isso nao ha filtro de ativas — o antigo parametro ``only_active``
    montava um ``WHERE ISNULL(inativosn, 0) = 0`` que quebrava com "Invalid column
    name". O recorte por usuario e feito por ``Usuarios.EmpresasAutorizado``.
    """
    sql = (
        f"SELECT {cod_field} AS CodEmpresa, {name_field} AS NomeEmpresa "
        f"FROM {table} WITH (NOLOCK) ORDER BY {name_field}"
    )
    out: list[tuple[str, str]] = []
    with get_connection(cfg) as conn:
        cur = conn.cursor()
        cur.execute(sql)
        for row in cur.fetchall():
            cod = "" if row[0] is None else str(row[0]).strip()
            nome = "" if row[1] is None else str(row[1]).strip()
            if cod or nome:
                out.append((cod, nome))
    return out


def verify_user(
    username: str,
    password: str,
    cfg: DBConfig,
    require_active: bool = True,
    require_manager: bool = False,
    sp_validate_password: str = "dbo.csspValidaSenha",
    user_table: str = "Usuarios",
    username_field: str = "NomeUsuario",
) -> dict[str, Any] | None:
    """Valida credenciais via csspValidaSenha + flags da tabela Usuarios.

    Retorna o dict do usuario (CodUsuario, NomeUsuario, InativoSN, PDVGerenteSN)
    em caso de sucesso, ou ``None`` em falha. Senha nunca e logada.

    ``InativoSN``/``PDVGerenteSN`` sao colunas ``bit`` (1 = inativo / 1 = gerente),
    confirmadas contra o schema real do ERP. O legado authentication.py usa
    ``InativosN``, com 's' no meio, que NAO existe na tabela.
    """
    if not username:
        return None

    with get_connection(cfg) as conn:
        cur = conn.cursor()

        # 1) Validacao de senha via SP (parametrizado).
        try:
            cur.execute(f"EXEC {sp_validate_password} ?, ?", (username, password))
            res = cur.fetchone()
            ok = bool(res and (res[0] == 1 or res[0] is True))
        except pyodbc.Error:
            ok = False
        if not ok:
            return None

        # 2) Flags / dados do usuario.
        try:
            cur.execute(
                f"SELECT CodUsuario, {username_field} AS NomeUsuario, "
                f"InativoSN, PDVGerenteSN, EmpresasAutorizado "
                f"FROM {user_table} WITH (NOLOCK) WHERE {username_field} = ?",
                (username,),
            )
            row = cur.fetchone()
        except pyodbc.Error:
            row = None

        # Sem linha em Usuarios nao ha como avaliar InativosN/PDVGerenteSN. Antes o
        # codigo devolvia um usuario generico aqui, o que liberava o login de contas
        # inativas sempre que a SP aprovasse a senha mas o SELECT falhasse.
        if not row:
            return None

        cod = int(row[0]) if row[0] is not None else 0
        nome_usuario = str(row[1]) if row[1] is not None else ""
        # Na duvida (NULL), trata como inativo e nao-gerente: nega o acesso.
        inativo = int(row[2]) if row[2] is not None else 1
        gerente = int(row[3]) if row[3] is not None else 0
        empresas_autorizado = str(row[4]) if row[4] is not None else ""

        if require_active and inativo != 0:
            return None
        if require_manager and gerente != 1:
            return None

        return {
            "CodUsuario": cod,
            "NomeUsuario": nome_usuario,
            "InativoSN": inativo,
            "PDVGerenteSN": gerente,
            "EmpresasAutorizado": empresas_autorizado,
        }
