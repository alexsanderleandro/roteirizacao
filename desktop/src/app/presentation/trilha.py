"""Trilha de etapas na lateral da janela.

Mostra onde o operador está no assistente e o que já ficou para trás. Etapas
concluídas são clicáveis — voltar é uma operação comum (trocar empresa, trocar
data) e obrigar a apertar "Voltar" várias vezes seria irritante.
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget


class Trilha(QListWidget):
    """Lista das etapas. Emite ``etapa_clicada`` para as já concluídas."""

    etapa_clicada = Signal(int)

    def __init__(self, etapas: list[str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._etapas = etapas
        self._atual = 0
        self._maxima_alcancada = 0

        self.setFixedWidth(190)
        self.setFocusPolicy(self.focusPolicy().NoFocus)
        for nome in etapas:
            self.addItem(QListWidgetItem(nome))
        self.itemClicked.connect(self._clicou)
        self.definir_atual(0)

    def definir_atual(self, indice: int) -> None:
        self._atual = indice
        self._maxima_alcancada = max(self._maxima_alcancada, indice)
        self._pintar()

    def reiniciar(self) -> None:
        """Volta ao começo — usado quando o operador troca de base."""
        self._maxima_alcancada = 0
        self.definir_atual(0)

    def _pintar(self) -> None:
        for i in range(self.count()):
            item = self.item(i)
            concluida = i < self._atual
            alcancavel = i <= self._maxima_alcancada

            marca = "✓ " if concluida else "  "
            item.setText(f"{marca}{self._etapas[i]}")

            fonte = QFont(self.font())
            fonte.setBold(i == self._atual)
            item.setFont(fonte)
            # Etapa ainda não alcançada fica esmaecida e não clicável.
            item.setFlags(
                item.flags() | self._flag_habilitada()
                if alcancavel
                else item.flags() & ~self._flag_habilitada()
            )
        self.setCurrentRow(self._atual)

    @staticmethod
    def _flag_habilitada():
        from PySide6.QtCore import Qt

        return Qt.ItemFlag.ItemIsEnabled

    def _clicou(self, item: QListWidgetItem) -> None:
        indice = self.row(item)
        # Só faz sentido pular para trás: avançar exige validar a etapa atual.
        if indice < self._atual:
            self.etapa_clicada.emit(indice)
        else:
            self.setCurrentRow(self._atual)


__all__ = ["Trilha"]
