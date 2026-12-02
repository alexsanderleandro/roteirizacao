"""CLI de licenciados e chaves de estacao (``python -m app.cli``), sem banco."""

from __future__ import annotations

import contextlib
import uuid
from types import SimpleNamespace

import pytest

from app import cli
from app.infrastructure.db import repositories as repo
from app.infrastructure.security import hash_chave

PEDREIRA = SimpleNamespace(id=uuid.uuid4(), nome="Pedreira Exemplo", ativo=True)


def _sessao():
    return contextlib.nullcontext(object())


def _rodar(*argv: str, segredo: str = "") -> tuple[int, list[str]]:
    linhas: list[str] = []
    codigo = cli.main(
        list(argv), sessao=_sessao, ler_segredo=lambda _p: segredo, saida=linhas.append
    )
    return codigo, linhas


@pytest.fixture
def gravadas(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Repositorio falso: so a Pedreira existe; anota as chaves criadas."""
    criadas: list[dict] = []
    monkeypatch.setattr(
        repo,
        "obter_licenciado_por_nome",
        lambda _s, nome: PEDREIRA if nome == PEDREIRA.nome else None,
    )
    monkeypatch.setattr(repo, "chave_cadastrada", lambda _s, _h: False)
    monkeypatch.setattr(
        repo,
        "criar_chave",
        lambda _s, lic, descricao, chave_hash, prefixo: criadas.append(
            {"licenciado": lic, "descricao": descricao, "hash": chave_hash, "prefixo": prefixo}
        ),
    )
    return criadas


def test_criar_chave_mostra_a_chave_uma_vez_e_guarda_so_o_hash(gravadas: list[dict]) -> None:
    codigo, linhas = _rodar(
        "chave", "criar", "--licenciado", "Pedreira Exemplo", "--descricao", "PDV-01"
    )

    assert codigo == 0
    (linha_chave,) = [linha for linha in linhas if "APP_API_KEY=" in linha]
    chave = linha_chave.split("APP_API_KEY=", 1)[1]
    assert chave.startswith("rtz_")
    (gravada,) = gravadas
    assert gravada["hash"] == hash_chave(chave)
    assert chave not in str(gravada)  # a chave em si nunca chega ao banco
    assert gravada["prefixo"] == chave[:12]
    assert gravada["licenciado"] is PEDREIRA


def test_importar_chave_existente_das_estacoes(gravadas: list[dict]) -> None:
    """A chave que ja esta no .env das estacoes passa a valer sem trocar nada nelas."""
    codigo, linhas = _rodar(
        "chave",
        "importar",
        "--licenciado",
        "Pedreira Exemplo",
        "--descricao",
        "chave atual",
        segredo="  chave-antiga-do-env  ",
    )

    assert codigo == 0
    assert gravadas[0]["hash"] == hash_chave("chave-antiga-do-env")
    assert not any("chave-antiga-do-env" in linha for linha in linhas)


def test_chave_ja_cadastrada_nao_duplica(
    gravadas: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(repo, "chave_cadastrada", lambda _s, _h: True)

    codigo, _ = _rodar(
        "chave", "importar", "--licenciado", "Pedreira Exemplo", "--descricao", "x", segredo="abc"
    )

    assert codigo == 1
    assert gravadas == []


def test_licenciado_inexistente_e_erro(gravadas: list[dict]) -> None:
    codigo, linhas = _rodar("chave", "criar", "--licenciado", "Outro", "--descricao", "x")

    assert codigo == 1
    assert "nao encontrado" in linhas[0]
    assert gravadas == []


def test_revogar_pelo_prefixo(monkeypatch: pytest.MonkeyPatch) -> None:
    revogados: list[str] = []
    monkeypatch.setattr(repo, "revogar_chaves", lambda _s, p: revogados.append(p) or 1)

    codigo, linhas = _rodar("chave", "revogar", "rtz_AbCdEfGh")

    assert codigo == 0
    assert revogados == ["rtz_AbCdEfGh"]
    assert "1 chave(s) revogada(s)" in linhas[0]


def test_renomear_o_licenciado_inicial(
    gravadas: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A migracao 0005 cria "Cliente inicial"; o nome real entra pela CLI."""
    inicial = SimpleNamespace(id=uuid.uuid4(), nome="Cliente inicial")
    renomeados: list[str] = []
    monkeypatch.setattr(repo, "obter_licenciado_por_nome", lambda _s, nome: inicial)
    monkeypatch.setattr(repo, "renomear_licenciado", lambda _s, _l, novo: renomeados.append(novo))

    codigo, _ = _rodar("licenciado", "renomear", "Cliente inicial", "Pedreira Exemplo")

    assert codigo == 0
    assert renomeados == ["Pedreira Exemplo"]
