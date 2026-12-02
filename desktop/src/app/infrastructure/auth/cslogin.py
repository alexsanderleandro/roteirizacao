"""Leitura do cslogin.xml + persistencia de preferencias (conexao/empresa/ultimo login).

Adaptado de ``login.py`` (CSCollectManager). Descobre/abre o cslogin.xml em paths
padrao ou fornecido, retorna as conexoes tipadas e persiste a selecao em JSON.
"""

from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from dataclasses import dataclass

DEFAULT_PATHS = [
    os.path.join(os.getcwd(), "cslogin.xml"),
    os.path.join(os.path.dirname(__file__), "cslogin.xml"),
    r"C:\ceosoftware\cslogin.xml",
]

DEFAULT_PREF_PATH = os.path.join(r"C:\CEOSoftware", "login.json")


@dataclass(frozen=True)
class ConnectionEntry:
    login_id: str = ""
    tipo_banco: str = ""  # ex.: "MSSQL"
    servidor: str = ""
    banco: str = ""
    codempresa: str = ""
    nomeempresa: str = ""
    ultimo_usuario: str = ""

    @staticmethod
    def from_dict(d: dict[str, str]) -> ConnectionEntry:
        return ConnectionEntry(
            login_id=d.get("LoginID", "") or d.get("login_id", ""),
            tipo_banco=d.get("TipoBanco", "") or d.get("tipo_banco", ""),
            servidor=d.get("NomeServidor", "") or d.get("servidor", ""),
            banco=d.get("NomeBanco", "") or d.get("banco", ""),
            codempresa=d.get("CodEmpresa", "") or d.get("codempresa", ""),
            nomeempresa=d.get("NomeEmpresa", "") or d.get("nomeempresa", ""),
            ultimo_usuario=d.get("UltimoUsuario", "") or d.get("ultimo_usuario", ""),
        )


def get_cslogin_path(provided: str | None = None) -> str | None:
    """Retorna o path do cslogin.xml ou None se nao encontrado.

    O caminho fornecido (CSLOGIN_XML_PATH) tem prioridade, mas se nao existir
    ainda tentamos os caminhos padrao — o default do .env e ``./cslogin.xml``,
    que raramente existe na instalacao real (o arquivo fica em C:\\ceosoftware).
    """
    candidates = ([provided] if provided else []) + DEFAULT_PATHS
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return None


def read_cslogin(path: str | None = None) -> list[dict[str, str]]:
    """Le o cslogin.xml e retorna dicts por <Configuracao>. Lista vazia em erro/ausencia."""
    p = get_cslogin_path(path)
    if not p:
        return []
    try:
        root = ET.parse(p).getroot()
    except (ET.ParseError, OSError):
        # XML corrompido ou ilegivel (permissao/arquivo em uso): trata como ausente.
        return []

    out: list[dict[str, str]] = []
    for conf in root.findall(".//Configuracao"):
        entry: dict[str, str] = {"LoginID": conf.attrib.get("LoginID", "")}
        for child in conf:
            entry[(child.tag or "").strip()] = (child.text or "").strip()
        out.append(entry)
    return out


def read_connections(path: str | None = None) -> list[ConnectionEntry]:
    """Versao tipada: retorna lista de ConnectionEntry."""
    return [ConnectionEntry.from_dict(d) for d in read_cslogin(path)]


# ----------------------------- Preferencias -----------------------------


def _load_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_json(path: str, data: dict) -> bool:
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return True
    except OSError:
        return False


def load_default_connection(pref_path: str = DEFAULT_PREF_PATH) -> dict[str, str] | None:
    """Retorna {"tipo","srv","db","codempresa","nomeempresa"} ou None."""
    val = _load_json(pref_path).get("default_connection")
    if isinstance(val, dict):
        return {
            "tipo": val.get("tipo", ""),
            "srv": val.get("srv", ""),
            "db": val.get("db", ""),
            "codempresa": val.get("codempresa", ""),
            "nomeempresa": val.get("nomeempresa", ""),
        }
    return None


def save_default_connection(
    tipo: str,
    srv: str,
    db: str,
    codempresa: str = "",
    nomeempresa: str = "",
    pref_path: str = DEFAULT_PREF_PATH,
) -> bool:
    data = _load_json(pref_path)
    data["default_connection"] = {
        "tipo": tipo,
        "srv": srv,
        "db": db,
        "codempresa": codempresa,
        "nomeempresa": nomeempresa,
    }
    return _save_json(pref_path, data)


#: Quantas bases ficam no topo da tela de selecao.
MAX_RECENTES = 5


def load_recent_connections(pref_path: str = DEFAULT_PREF_PATH) -> list[dict[str, str]]:
    """Bases usadas recentemente, da mais recente para a mais antiga.

    O cslogin.xml de campo tem ~180 conexoes; sem este atalho o operador precisa
    caçar a base dele na lista toda todo dia.
    """
    val = _load_json(pref_path).get("recent_connections")
    if not isinstance(val, list):
        return []
    recentes: list[dict[str, str]] = []
    for item in val:
        if isinstance(item, dict) and item.get("srv") and item.get("db"):
            recentes.append({"srv": str(item["srv"]), "db": str(item["db"])})
    return recentes[:MAX_RECENTES]


def push_recent_connection(
    srv: str, db: str, pref_path: str = DEFAULT_PREF_PATH
) -> list[dict[str, str]]:
    """Move (srv, db) para o topo dos recentes e devolve a lista resultante.

    Acrescenta a chave ``recent_connections`` ao mesmo login.json ja usado pelas
    outras preferencias — instalacao antiga continua valida, so nao tem a chave.
    """
    if not srv or not db:
        return load_recent_connections(pref_path)

    atual = load_recent_connections(pref_path)
    restantes = [c for c in atual if not (c["srv"] == srv and c["db"] == db)]
    nova = [{"srv": srv, "db": db}, *restantes][:MAX_RECENTES]

    data = _load_json(pref_path)
    data["recent_connections"] = nova
    _save_json(pref_path, data)
    return nova


def load_last_login(pref_path: str = DEFAULT_PREF_PATH) -> dict[str, str] | None:
    """Retorna {"user","srv","db","codempresa","nomeempresa"} ou None."""
    data = _load_json(pref_path)
    val = data.get("last_login")
    if isinstance(val, dict):
        return {
            "user": val.get("user", ""),
            "srv": val.get("srv", ""),
            "db": val.get("db", ""),
            "codempresa": val.get("codempresa", ""),
            "nomeempresa": val.get("nomeempresa", ""),
        }
    return None


def save_last_login(
    user: str,
    srv: str = "",
    db: str = "",
    codempresa: str = "",
    nomeempresa: str = "",
    pref_path: str = DEFAULT_PREF_PATH,
) -> bool:
    """Salva last_login e, por compatibilidade, atualiza default_connection."""
    data = _load_json(pref_path)
    data["last_login"] = {
        "user": user,
        "srv": srv,
        "db": db,
        "codempresa": codempresa,
        "nomeempresa": nomeempresa,
    }
    dc = data.get("default_connection")
    if not isinstance(dc, dict):
        dc = {}
    if srv:
        dc["srv"] = srv
    if db:
        dc["db"] = db
    if codempresa:
        dc["codempresa"] = codempresa
    if nomeempresa:
        dc["nomeempresa"] = nomeempresa
    dc["user"] = user
    data["default_connection"] = dc
    return _save_json(pref_path, data)


# ----------------------------- Helpers de UI -----------------------------


def choose_initial_connection(
    cslogin_path: str | None = None,
    pref_path: str = DEFAULT_PREF_PATH,
) -> tuple[ConnectionEntry | None, list[ConnectionEntry]]:
    """Retorna (selecionada, todas): casa com default_connection ou usa a primeira."""
    conns = read_connections(cslogin_path)
    if not conns:
        return None, []

    dc = load_default_connection(pref_path=pref_path)
    if dc:
        for c in conns:
            if (
                c.tipo_banco.strip() == (dc.get("tipo", "") or "").strip()
                and c.servidor.strip() == (dc.get("srv", "") or "").strip()
                and c.banco.strip() == (dc.get("db", "") or "").strip()
            ):
                return c, conns
    return conns[0], conns


def choose_initial_company(
    companies: list[tuple[str, str]],
    pref_path: str = DEFAULT_PREF_PATH,
    fallback_first: bool = True,
) -> tuple[str, str] | None:
    """Escolhe a empresa inicial: codempresa salvo em login.json, senao a primeira."""
    if not companies:
        return None
    dc = load_default_connection(pref_path=pref_path)
    if dc:
        cod_pref = (dc.get("codempresa") or "").strip()
        if cod_pref:
            for cod, nome in companies:
                if str(cod).strip() == cod_pref:
                    return (str(cod).strip(), str(nome).strip())
    return companies[0] if fallback_first else None
