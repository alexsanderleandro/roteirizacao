"""Sentry no desktop: desligado sem DSN e o hook de excecao encadeando o anterior."""

from __future__ import annotations

import pytest

from app import __version__
from app.core import observabilidade
from app.main import _fazer_excepthook


def test_sem_dsn_nao_liga(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list = []
    monkeypatch.setattr(observabilidade.sentry_sdk, "init", lambda **kw: chamadas.append(kw))

    assert observabilidade.configurar_sentry("", "producao") is False
    assert chamadas == []


def test_com_dsn_liga_sem_dados_pessoais(monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas: list = []
    monkeypatch.setattr(observabilidade.sentry_sdk, "init", lambda **kw: chamadas.append(kw))

    assert observabilidade.configurar_sentry("https://chave@o0.ingest.sentry.io/1", "homologacao")

    (kw,) = chamadas
    assert kw["environment"] == "homologacao"
    assert kw["release"] == f"roteirizacao-desktop@{__version__}"
    assert kw["send_default_pii"] is False


class _LogFalso:
    def __init__(self) -> None:
        self.erros: list[str] = []

    def error(self, evento: str, **_kw: object) -> None:
        self.erros.append(evento)


def test_excepthook_loga_e_repassa_ao_hook_anterior() -> None:
    """O anterior e o do Sentry; pular direto para sys.__excepthook__ o descartaria."""
    log = _LogFalso()
    repassadas: list[type[BaseException]] = []

    hook = _fazer_excepthook(log, anterior=lambda tipo, _valor, _tb: repassadas.append(tipo))
    hook(ValueError, ValueError("x"), None)

    assert log.erros == ["app.excecao_nao_tratada"]
    assert repassadas == [ValueError]
