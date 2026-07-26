"""Modelo de tabela genérico para as listagens vindas do ERP.

Transportadores e cargas são listas de DTOs exibidas em colunas. Em vez de um
``QAbstractTableModel`` por tela, uma coluna é descrita por um nome e uma função
que extrai o texto do objeto — o modelo cuida do resto, inclusive da ordenação
por valor real (peso ordena como número, não como texto).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PySide6.QtGui import QFont, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QStyle,
    QStyledItemDelegate,
    QTableView,
)

from app.presentation.tema import cor_destaque_alerta


@dataclass(frozen=True)
class Coluna:
    """Uma coluna: título, como exibir e (opcionalmente) como ordenar."""

    titulo: str
    texto: Callable[[Any], str]
    #: Valor usado na ordenação. Sem ele, ordena pelo texto exibido.
    ordem: Callable[[Any], Any] | None = None
    #: Números alinham à direita (o título junto); textos ficam à esquerda.
    alinhar_direita: bool = False

    def alinhamento(self) -> int:
        horizontal = (
            Qt.AlignmentFlag.AlignRight if self.alinhar_direita else Qt.AlignmentFlag.AlignLeft
        )
        return int(horizontal | Qt.AlignmentFlag.AlignVCenter)


class ModeloTabela(QAbstractTableModel):
    """Lista de objetos + descrição de colunas."""

    def __init__(
        self,
        colunas: list[Coluna],
        itens: list[Any] | None = None,
        *,
        destacar: Callable[[Any], bool] | None = None,
    ) -> None:
        """``destacar`` marca a linha em vermelho — usado para excesso de peso."""
        super().__init__()
        self._colunas = colunas
        self._itens: list[Any] = list(itens or [])
        self._destacar = destacar

    def definir_destaque(self, destacar: Callable[[Any], bool] | None) -> None:
        """Troca o criterio de destaque (o veiculo muda entre as consultas)."""
        self._destacar = destacar

    def definir_itens(self, itens: list[Any]) -> None:
        self.beginResetModel()
        self._itens = list(itens)
        self.endResetModel()

    def item(self, linha: int) -> Any:
        return self._itens[linha]

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._itens)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return len(self._colunas)

    def headerData(self, secao: int, orientacao: Qt.Orientation, papel: int = 0):
        if orientacao != Qt.Orientation.Horizontal:
            return None
        if papel == Qt.ItemDataRole.DisplayRole:
            return self._colunas[secao].titulo
        # O titulo acompanha o alinhamento dos valores: numero a direita, texto a
        # esquerda. Sem isto o Qt centraliza o cabecalho e ele desalinha da coluna.
        if papel == Qt.ItemDataRole.TextAlignmentRole:
            return self._colunas[secao].alinhamento()
        return None

    def data(self, index: QModelIndex, papel: int = 0):
        if not index.isValid():
            return None
        item = self._itens[index.row()]
        coluna = self._colunas[index.column()]

        if papel == Qt.ItemDataRole.DisplayRole:
            return coluna.texto(item)
        if papel == Qt.ItemDataRole.UserRole:
            return item
        # Papel usado pelo proxy para ordenar: devolve o valor bruto, para que
        # peso e quantidade nao sejam ordenados como string.
        if papel == Qt.ItemDataRole.EditRole:
            return coluna.ordem(item) if coluna.ordem else coluna.texto(item)
        if papel == Qt.ItemDataRole.TextAlignmentRole:
            return coluna.alinhamento()
        if self._destacar is not None and self._destacar(item):
            # O fundo do destaque NAO sai daqui: quando o modelo fornece
            # BackgroundRole, o Qt deixa de usar a cor de texto da selecao e o
            # resultado e texto preto sobre o azul. Quem pinta e o
            # DelegateDestaque, que sabe se a linha esta selecionada.
            if papel == Qt.ItemDataRole.FontRole:
                fonte = QFont()
                fonte.setBold(True)
                return fonte
            if papel == Qt.ItemDataRole.DecorationRole and index.column() == 0:
                return _icone_alerta()
        return None

    def precisa_destaque(self, item: Any) -> bool:
        """Consultado pelo delegate na hora de pintar."""
        return self._destacar is not None and self._destacar(item)


class DelegateDestaque(QStyledItemDelegate):
    """Cuida do contraste da linha selecionada e do fundo de alerta.

    Dois problemas resolvidos aqui:

    1. **Texto preto sobre o azul da seleção.** O estilo ``windows11`` desenha o
       retângulo de seleção mas pinta o texto com ``Text`` em vez de
       ``HighlightedText``. Forçamos a cor correta em ``initStyleOption``.
    2. **Fundo de alerta apagando a seleção.** O tom de alerta é pintado apenas em
       linhas **não** selecionadas; na selecionada o aviso continua visível pelo
       ícone e pelo negrito, que sobrevivem, além da mensagem no rodapé.
    """

    def initStyleOption(self, option, index) -> None:
        super().initStyleOption(option, index)
        if option.state & QStyle.StateFlag.State_Selected:
            claro = option.palette.color(
                QPalette.ColorGroup.Active, QPalette.ColorRole.HighlightedText
            )
            for grupo in QPalette.ColorGroup:
                option.palette.setColor(grupo, QPalette.ColorRole.Text, claro)

    def paint(self, painter, option, index) -> None:
        selecionada = bool(option.state & QStyle.StateFlag.State_Selected)
        if not selecionada and self._destacada(index):
            painter.fillRect(option.rect, cor_destaque_alerta())
        super().paint(painter, option, index)

    @staticmethod
    def _destacada(index) -> bool:
        modelo = index.model()
        # Com QSortFilterProxyModel no meio, o modelo real fica atras do proxy.
        while hasattr(modelo, "sourceModel") and modelo.sourceModel() is not None:
            index = modelo.mapToSource(index)
            modelo = modelo.sourceModel()
        item = index.data(Qt.ItemDataRole.UserRole)
        return item is not None and modelo.precisa_destaque(item)


def _icone_alerta() -> QIcon:
    """Ícone de aviso do tema do sistema, criado sob demanda."""
    app = QApplication.instance()
    if app is None:  # sem QApplication (testes) não há estilo para consultar
        return QIcon()
    return app.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)


def preparar_tabela(tabela: QTableView, esticar: int = 0) -> None:
    """Aparência e comportamento padrão das tabelas do assistente."""
    tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabela.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tabela.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabela.setSortingEnabled(True)
    tabela.setAlternatingRowColors(True)
    tabela.verticalHeader().setVisible(False)
    # Sem a grade o estilo windows11 desenha a selecao como um retangulo unico;
    # com ela, a linha selecionada vira varios blocos separados por sulcos.
    tabela.setShowGrid(False)
    # Guardado como atributo para o coletor do Python nao levar o delegate embora
    # (o Qt so mantem um ponteiro).
    tabela._delegate_destaque = DelegateDestaque(tabela)  # noqa: SLF001
    tabela.setItemDelegate(tabela._delegate_destaque)  # noqa: SLF001

    cabecalho = tabela.horizontalHeader()
    cabecalho.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    cabecalho.setSectionResizeMode(esticar, QHeaderView.ResizeMode.Stretch)


def selecionado(tabela: QTableView) -> Any | None:
    """Objeto da linha selecionada, ou ``None``."""
    modelo = tabela.selectionModel()
    if modelo is None:
        return None
    linhas = modelo.selectedRows()
    return linhas[0].data(Qt.ItemDataRole.UserRole) if linhas else None


__all__ = [
    "Coluna",
    "DelegateDestaque",
    "ModeloTabela",
    "preparar_tabela",
    "selecionado",
]
