"""Tema claro/escuro, persistido por usuário na estação.

Usa o mecanismo nativo do Qt (``QStyleHints.setColorScheme``, Qt 6.8+): o estilo
do Windows repinta todos os widgets sozinho, sem folha de estilo própria. A
preferência fica no ``QSettings``, que no Windows grava em
``HKEY_CURRENT_USER\\Software\\CEOSoftware\\Roteirizacao`` — por usuário e por
máquina, como pedido.

O padrão é **acompanhar o sistema**: quem já usa o Windows em modo escuro recebe o
app escuro sem configurar nada.
"""

from __future__ import annotations

from enum import StrEnum

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QGuiApplication

_CHAVE = "aparencia/tema"


class Tema(StrEnum):
    """Opções oferecidas no menu. StrEnum para o valor ir direto ao QSettings."""

    SISTEMA = "sistema"
    CLARO = "claro"
    ESCURO = "escuro"

    @property
    def rotulo(self) -> str:
        return {
            Tema.SISTEMA: "Acompanhar o sistema",
            Tema.CLARO: "Claro",
            Tema.ESCURO: "Escuro",
        }[self]


_ESQUEMAS = {
    Tema.SISTEMA: Qt.ColorScheme.Unknown,  # Unknown = deixa o Qt seguir o SO
    Tema.CLARO: Qt.ColorScheme.Light,
    Tema.ESCURO: Qt.ColorScheme.Dark,
}


def carregar_tema() -> Tema:
    """Preferência salva, ou SISTEMA quando não há nada gravado."""
    valor = QSettings().value(_CHAVE, Tema.SISTEMA.value)
    try:
        return Tema(str(valor))
    except ValueError:
        # Registro adulterado ou versão antiga: volta ao padrão em vez de quebrar.
        return Tema.SISTEMA


def aplicar_tema(tema: Tema, *, persistir: bool = True) -> None:
    """Aplica o tema à aplicação inteira e, por padrão, salva a escolha."""
    QGuiApplication.styleHints().setColorScheme(_ESQUEMAS[tema])
    if persistir:
        QSettings().setValue(_CHAVE, tema.value)


def esta_escuro() -> bool:
    """O tema em vigor agora é escuro? Consulta o Qt, não a preferência.

    Importa para SISTEMA, em que a resposta depende do Windows.
    """
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def cor_destaque_alerta() -> QColor:
    """Fundo de linha em alerta, legível no tema em vigor.

    Um rosa claro some no tema escuro; um vinho escuro fica ilegível no claro.
    """
    return QColor(90, 30, 34) if esta_escuro() else QColor(255, 226, 226)


__all__ = ["Tema", "aplicar_tema", "carregar_tema", "cor_destaque_alerta", "esta_escuro"]
