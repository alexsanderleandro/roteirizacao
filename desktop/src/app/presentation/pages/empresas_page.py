"""Etapa 3 — checklist de empresas liberadas para o usuário.

A lista já vem filtrada por ``Usuarios.EmpresasAutorizado``. Quando o usuário não
tem nenhuma empresa liberada, a página mostra a causa — é cadastro no ERP — em vez
de uma lista vazia sem explicação.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QWidget

from app.application.models import CompanyRef
from app.application.selecao import SelecaoState, SelecaoUseCase
from app.presentation.pages.base import INVALIDO, PaginaAssistente


class EmpresasPage(PaginaAssistente):
    """Emite ``avancou`` com a lista de ``CompanyRef`` marcadas."""

    def __init__(
        self,
        use_case: SelecaoUseCase,
        state: SelecaoState,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Empresas", parent=parent)
        self._use_case = use_case
        self._state = state

        botoes = QHBoxLayout()
        self.botao_todas = QPushButton("Marcar todas")
        self.botao_todas.clicked.connect(self._alternar_todas)
        botoes.addWidget(self.botao_todas)
        botoes.addStretch(1)
        self.corpo.addLayout(botoes)

        self.lista = QListWidget()
        self.lista.itemChanged.connect(lambda _i: self._atualizar_rotulo())
        self.corpo.addWidget(self.lista, stretch=1)

    def ao_entrar(self) -> None:
        sessao = self._state.session
        if sessao is None:
            self.erro("Sessão não iniciada.")
            return

        self.definir_subtitulo(
            f"{sessao.connection.server} / {sessao.connection.database} — {sessao.user.name}"
        )
        self.executar(
            lambda: self._use_case.empresas_disponiveis(sessao),
            self._preencher,
            mensagem="Carregando empresas...",
            ao_falhar=self._sem_empresas,
        )

    def _preencher(self, empresas: list[CompanyRef]) -> None:
        marcadas = {e.code for e in self._state.empresas}
        self.lista.blockSignals(True)
        self.lista.clear()
        for empresa in empresas:
            item = QListWidgetItem(f"{empresa.code} — {empresa.name}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            estado = Qt.CheckState.Checked if empresa.code in marcadas else Qt.CheckState.Unchecked
            item.setCheckState(estado)
            item.setData(Qt.ItemDataRole.UserRole, empresa)
            self.lista.addItem(item)
        self.lista.blockSignals(False)

        self.botao_avancar.setEnabled(True)
        self.botao_todas.setEnabled(True)
        self._atualizar_rotulo()

    def _sem_empresas(self, exc: Exception) -> None:
        self.lista.clear()
        self.erro(str(exc))
        self.botao_avancar.setEnabled(False)
        self.botao_todas.setEnabled(False)

    def _itens(self) -> list[QListWidgetItem]:
        return [self.lista.item(i) for i in range(self.lista.count())]

    def _alternar_todas(self) -> None:
        itens = self._itens()
        marcar = not all(i.checkState() == Qt.CheckState.Checked for i in itens)
        estado = Qt.CheckState.Checked if marcar else Qt.CheckState.Unchecked
        self.lista.blockSignals(True)
        for item in itens:
            item.setCheckState(estado)
        self.lista.blockSignals(False)
        self._atualizar_rotulo()

    def _atualizar_rotulo(self) -> None:
        itens = self._itens()
        marcadas = [i for i in itens if i.checkState() == Qt.CheckState.Checked]
        todas = bool(itens) and len(marcadas) == len(itens)
        self.botao_todas.setText("Desmarcar todas" if todas else "Marcar todas")
        if marcadas:
            self.informacao(f"{len(marcadas)} de {len(itens)} empresas marcadas")
        else:
            self.limpar_mensagem()

    def validar(self):
        escolhidas = [
            i.data(Qt.ItemDataRole.UserRole)
            for i in self._itens()
            if i.checkState() == Qt.CheckState.Checked
        ]
        if not escolhidas:
            self.erro("Marque pelo menos uma empresa.")
            return INVALIDO

        # Trocar as empresas invalida o transportador escolhido antes.
        if [e.code for e in escolhidas] != [e.code for e in self._state.empresas]:
            self._state.limpar_a_partir_de_empresas()
        self._state.empresas = escolhidas
        return escolhidas


__all__ = ["EmpresasPage"]
