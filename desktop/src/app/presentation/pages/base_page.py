"""Etapa 1 — seleção da base (servidor + banco), lida do cslogin.xml.

O arquivo de campo tem 183 conexões. Um modelo com ``QSortFilterProxyModel``
resolve busca e ordenação sem recriar widget nenhum — a tabela só desenha as
linhas visíveis.

Nomes de banco se repetem entre servidores (existe ``ALEX`` em dois), por isso
servidor e banco são colunas separadas e ambos entram na busca.
"""

from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLineEdit,
    QTableView,
    QWidget,
)

from app.core.config import get_settings
from app.infrastructure.auth.cslogin import (
    ConnectionEntry,
    get_cslogin_path,
    load_recent_connections,
    read_connections,
)
from app.presentation.pages.base import INVALIDO, PaginaAssistente

_COLUNAS = ("Banco", "Servidor", "Recente")


class _ModeloBases(QAbstractTableModel):
    """Conexões do cslogin.xml, com as recentes no topo."""

    def __init__(self, conexoes: list[ConnectionEntry]) -> None:
        super().__init__()
        recentes = load_recent_connections()
        posicao = {(r["srv"], r["db"]): i for i, r in enumerate(recentes)}

        def chave(c: ConnectionEntry) -> tuple[int, str, str]:
            pos = posicao.get((c.servidor, c.banco))
            if pos is not None:
                return (pos, "", "")
            return (len(posicao), c.banco.upper(), c.servidor.upper())

        self._conexoes = sorted(conexoes, key=chave)
        self._recentes = set(posicao)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._conexoes)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # noqa: B008
        return len(_COLUNAS)

    def headerData(self, secao: int, orientacao: Qt.Orientation, papel: int = 0):
        if papel == Qt.ItemDataRole.DisplayRole and orientacao == Qt.Orientation.Horizontal:
            return _COLUNAS[secao]
        return None

    def data(self, index: QModelIndex, papel: int = 0):
        if not index.isValid():
            return None
        conexao = self._conexoes[index.row()]
        if papel == Qt.ItemDataRole.DisplayRole:
            if index.column() == 0:
                return conexao.banco
            if index.column() == 1:
                return conexao.servidor
            return "★" if self._e_recente(conexao) else ""
        if papel == Qt.ItemDataRole.UserRole:
            return conexao
        return None

    def _e_recente(self, conexao: ConnectionEntry) -> bool:
        return (conexao.servidor, conexao.banco) in self._recentes


class BasePage(PaginaAssistente):
    """Emite ``avancou`` com a ``ConnectionEntry`` escolhida."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("Selecione a base", mostrar_voltar=False, parent=parent)
        self._settings = get_settings()

        self.busca = QLineEdit()
        self.busca.setPlaceholderText("Buscar por servidor ou banco")
        self.busca.setClearButtonEnabled(True)
        self.corpo.addWidget(self.busca)

        self.tabela = QTableView()
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabela.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.setSortingEnabled(True)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.setAlternatingRowColors(True)
        self.corpo.addWidget(self.tabela, stretch=1)

        # Duplo clique numa base avança direto, como em qualquer lista do Windows.
        self.tabela.doubleClicked.connect(lambda _i: self._ao_avancar())
        self.busca.returnPressed.connect(self.tabela.setFocus)

        self._carregar()

    def _carregar(self) -> None:
        caminho = get_cslogin_path(self._settings.cslogin_xml_path)
        conexoes = read_connections(self._settings.cslogin_xml_path)

        if not conexoes:
            self.definir_subtitulo("Nenhuma base disponível")
            self.erro(
                "cslogin.xml não encontrado ou vazio (procurado em "
                f"{caminho or self._settings.cslogin_xml_path})."
            )
            self.botao_avancar.setEnabled(False)
            return

        self._modelo = _ModeloBases(conexoes)
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._modelo)
        self._proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        # -1: o filtro casa contra qualquer coluna (banco ou servidor).
        self._proxy.setFilterKeyColumn(-1)
        self.tabela.setModel(self._proxy)
        self.busca.textChanged.connect(self._proxy.setFilterFixedString)

        cabecalho = self.tabela.horizontalHeader()
        cabecalho.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        cabecalho.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        cabecalho.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

        self.definir_subtitulo(f"{len(conexoes)} bases em {caminho}")
        if self._proxy.rowCount():
            self.tabela.selectRow(0)

    def validar(self):
        indices = self.tabela.selectionModel().selectedRows() if self.tabela.model() else []
        if not indices:
            self.erro("Escolha uma base para continuar.")
            return INVALIDO
        return indices[0].data(Qt.ItemDataRole.UserRole)


__all__ = ["BasePage"]
