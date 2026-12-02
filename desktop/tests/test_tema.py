"""Preferência de tema: leitura, gravação e comportamento em dado inválido.

Não abre janela: só exercita ``QSettings`` e o enum. O ``QSettings`` é apontado
para um arquivo temporário, para o teste não escrever no registro da máquina.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings

from app.presentation.tema import Tema, carregar_tema


@pytest.fixture(autouse=True)
def settings_isolado(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Redireciona o QSettings para um .ini temporário."""
    destino = tmp_path / "prefs.ini"
    monkeypatch.setattr(
        "app.presentation.tema.QSettings",
        lambda: QSettings(str(destino), QSettings.Format.IniFormat),
    )
    return destino


def _gravar(destino: Path, valor: str) -> None:
    s = QSettings(str(destino), QSettings.Format.IniFormat)
    s.setValue("aparencia/tema", valor)
    s.sync()


def test_padrao_e_acompanhar_o_sistema(settings_isolado: Path) -> None:
    """Sem preferência salva, quem usa Windows escuro já recebe o app escuro."""
    assert carregar_tema() is Tema.SISTEMA


@pytest.mark.parametrize("tema", list(Tema))
def test_le_de_volta_o_que_foi_gravado(settings_isolado: Path, tema: Tema) -> None:
    _gravar(settings_isolado, tema.value)

    assert carregar_tema() is tema


def test_valor_invalido_cai_no_padrao(settings_isolado: Path) -> None:
    """Registro adulterado ou de versão antiga não pode derrubar o boot."""
    _gravar(settings_isolado, "azul-turquesa")

    assert carregar_tema() is Tema.SISTEMA


def test_rotulos_sao_legiveis() -> None:
    assert Tema.SISTEMA.rotulo == "Acompanhar o sistema"
    assert Tema.CLARO.rotulo == "Claro"
    assert Tema.ESCURO.rotulo == "Escuro"
