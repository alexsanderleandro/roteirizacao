"""Administracao de licenciados e chaves de estacao (linha de comando).

Roda de qualquer maquina com acesso ao banco central (``DATABASE_URL`` no
``api/.env``)::

    uv run python -m app.cli licenciado listar
    uv run python -m app.cli licenciado criar "Pedreira Exemplo"
    uv run python -m app.cli licenciado renomear "Cliente inicial" "Pedreira Exemplo"
    uv run python -m app.cli chave criar --licenciado "Pedreira Exemplo" --descricao "PDV-01"
    uv run python -m app.cli chave importar --licenciado "Pedreira Exemplo" --descricao "atual"
    uv run python -m app.cli chave listar
    uv run python -m app.cli chave revogar rtz_AbCdEfGh

A chave aparece uma unica vez, na criacao; o banco guarda so o hash. Perdeu,
gera outra e revoga a antiga.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable, Sequence
from typing import Any

from sqlalchemy.orm import Session

from app.infrastructure.db import repositories as repo
from app.infrastructure.security import gerar_chave_estacao, hash_chave, prefixo_da_chave

#: Fabrica de sessao — trocada nos testes.
FabricaSessao = Callable[[], Session]


def _parser() -> argparse.ArgumentParser:
    raiz = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.splitlines()[0])
    grupos = raiz.add_subparsers(dest="grupo", required=True)

    lic = grupos.add_parser("licenciado", help="quem tem a licenca do produto")
    lic_cmd = lic.add_subparsers(dest="comando", required=True)
    lic_cmd.add_parser("listar")
    criar = lic_cmd.add_parser("criar")
    criar.add_argument("nome")
    renomear = lic_cmd.add_parser("renomear")
    renomear.add_argument("atual")
    renomear.add_argument("novo")

    chave = grupos.add_parser("chave", help="chaves de estacao do Desktop")
    chave_cmd = chave.add_subparsers(dest="comando", required=True)
    for nome in ("criar", "importar"):
        sub = chave_cmd.add_parser(nome)
        sub.add_argument("--licenciado", required=True)
        sub.add_argument("--descricao", required=True, help='ex.: "PDV-01 Matriz"')
    listar = chave_cmd.add_parser("listar")
    listar.add_argument("--licenciado")
    revogar = chave_cmd.add_parser("revogar")
    revogar.add_argument("prefixo", help="os 12 primeiros caracteres, como em `chave listar`")
    return raiz


def main(
    argv: Sequence[str] | None = None,
    *,
    sessao: FabricaSessao | None = None,
    ler_segredo: Callable[[str], str] = getpass.getpass,
    saida: Callable[[str], Any] = print,
) -> int:
    args = _parser().parse_args(argv)
    if sessao is None:
        from app.infrastructure.db.base import SessionLocal

        sessao = SessionLocal

    with sessao() as session:
        if args.grupo == "licenciado":
            return _licenciado(session, args, saida)
        return _chave(session, args, ler_segredo, saida)


def _licenciado(session: Session, args: argparse.Namespace, saida: Callable[[str], Any]) -> int:
    if args.comando == "listar":
        for lic in repo.listar_licenciados(session):
            saida(f"{lic.nome}\t{'ativo' if lic.ativo else 'INATIVO'}\t{lic.id}")
        return 0
    if args.comando == "criar":
        if repo.obter_licenciado_por_nome(session, args.nome) is not None:
            saida(f"Ja existe um licenciado chamado {args.nome!r}.")
            return 1
        lic = repo.criar_licenciado(session, args.nome)
        saida(f"Licenciado criado: {lic.nome} ({lic.id})")
        return 0
    # renomear
    alvo = repo.obter_licenciado_por_nome(session, args.atual)
    if alvo is None:
        saida(f"Licenciado {args.atual!r} nao encontrado.")
        return 1
    repo.renomear_licenciado(session, alvo, args.novo)
    saida(f"Licenciado renomeado para {args.novo!r}.")
    return 0


def _chave(
    session: Session,
    args: argparse.Namespace,
    ler_segredo: Callable[[str], str],
    saida: Callable[[str], Any],
) -> int:
    if args.comando == "revogar":
        n = repo.revogar_chaves(session, args.prefixo)
        saida(f"{n} chave(s) revogada(s)." if n else "Nenhuma chave ativa com esse prefixo.")
        return 0 if n else 1

    licenciado = None
    if getattr(args, "licenciado", None):
        licenciado = repo.obter_licenciado_por_nome(session, args.licenciado)
        if licenciado is None:
            saida(f"Licenciado {args.licenciado!r} nao encontrado (veja `licenciado listar`).")
            return 1

    if args.comando == "listar":
        for ch in repo.listar_chaves(session, licenciado):
            uso = ch.ultimo_uso_em.isoformat(timespec="minutes") if ch.ultimo_uso_em else "nunca"
            estado = "ativa" if ch.ativa else "REVOGADA"
            saida(
                f"{ch.prefixo}\t{estado}\t{ch.licenciado.nome}\t{ch.descricao}\tultimo uso: {uso}"
            )
        return 0

    assert licenciado is not None  # --licenciado e obrigatorio em criar/importar
    if args.comando == "criar":
        chave = gerar_chave_estacao()
    else:  # importar: chave que ja esta no .env das estacoes (APP_API_KEY)
        chave = ler_segredo("Cole a chave atual (APP_API_KEY do desktop/.env): ").strip()
        if not chave:
            saida("Nenhuma chave informada.")
            return 1

    # Inclui as revogadas: chave revogada nao volta a valer por reimportacao.
    if repo.chave_cadastrada(session, hash_chave(chave)):
        saida("Essa chave ja esta cadastrada (ativa ou revogada).")
        return 1
    repo.criar_chave(
        session, licenciado, args.descricao, hash_chave(chave), prefixo_da_chave(chave)
    )

    if args.comando == "criar":
        saida("Chave criada. Copie AGORA — ela nao sera mostrada de novo:")
        saida("")
        saida(f"    APP_API_KEY={chave}")
        saida("")
        saida("Coloque essa linha no .env da estacao, em")
        saida("    %PROGRAMDATA%\\CEOSoftware\\Roteirizacao\\.env")
    else:
        saida(f"Chave importada para {licenciado.nome} (prefixo {prefixo_da_chave(chave)}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
