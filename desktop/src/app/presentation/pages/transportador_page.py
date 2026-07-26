"""Etapa 4 — seleção obrigatória do transportador.

Lista apenas quem tem carga aberta nas empresas marcadas, na data corrente do
assistente. Assim a etapa seguinte nunca abre vazia, e o operador não rola
centenas de placas ociosas.
"""

from __future__ import annotations

from PySide6.QtCore import QSortFilterProxyModel, Qt
from PySide6.QtWidgets import QTableView, QWidget

from app.application.models import TransportadorRef
from app.application.selecao import SelecaoState, SelecaoUseCase
from app.presentation.pages.base import INVALIDO, PaginaAssistente
from app.presentation.pages.tabela import Coluna, ModeloTabela, preparar_tabela, selecionado


def _kg(valor: float) -> str:
    """Cadastro ausente vale zero no ERP; exibir '—' e mais honesto que '0 kg'."""
    return f"{valor:,.0f} kg".replace(",", ".") if valor else "—"


_COLUNAS = [
    Coluna("Transportador", lambda t: t.nome or "—"),
    Coluna("Placa", lambda t: t.placa),
    Coluna("Motorista", lambda t: t.motorista or "—"),
    Coluna("Tara", lambda t: _kg(t.tara), ordem=lambda t: t.tara, alinhar_direita=True),
    Coluna(
        "Capacidade",
        lambda t: _kg(t.capacidade_kg),
        ordem=lambda t: t.capacidade_kg,
        alinhar_direita=True,
    ),
]


class TransportadorPage(PaginaAssistente):
    """Emite ``avancou`` com o ``TransportadorRef`` escolhido."""

    def __init__(
        self,
        use_case: SelecaoUseCase,
        state: SelecaoState,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Transportador", parent=parent)
        self._use_case = use_case
        self._state = state

        self._modelo = ModeloTabela(_COLUNAS)
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._modelo)
        self._proxy.setSortRole(Qt.ItemDataRole.EditRole)

        self.tabela = QTableView()
        self.tabela.setModel(self._proxy)
        preparar_tabela(self.tabela)
        self.tabela.doubleClicked.connect(lambda _i: self._ao_avancar())
        self.corpo.addWidget(self.tabela, stretch=1)

    def ao_entrar(self) -> None:
        data = self._state.data.strftime("%d/%m/%Y")
        nomes = ", ".join(e.name for e in self._state.empresas)
        self.definir_subtitulo(f"Com carga em {data} — {nomes}")

        self.executar(
            lambda: self._use_case.transportadores_disponiveis(self._state),
            self._preencher,
            mensagem="Buscando transportadores com carga...",
        )

    def _preencher(self, transportadores: list[TransportadorRef]) -> None:
        self._modelo.definir_itens(transportadores)

        if not transportadores:
            data = self._state.data.strftime("%d/%m/%Y")
            self.informacao(
                f"Nenhum transportador com carga aberta em {data} para as empresas "
                "marcadas. Volte e ajuste a seleção."
            )
            self.botao_avancar.setEnabled(False)
            return

        self.botao_avancar.setEnabled(True)
        self.limpar_mensagem()
        self._restaurar_selecao(transportadores)

    def _restaurar_selecao(self, transportadores: list[TransportadorRef]) -> None:
        """Mantém a escolha anterior ao voltar para a etapa."""
        atual = self._state.transportador
        alvo = 0
        if atual is not None:
            for i, t in enumerate(transportadores):
                if t.placa == atual.placa:
                    alvo = i
                    break
        self.tabela.selectRow(alvo)
        self.tabela.setFocus()

        # Só 4,8% dos transportadores do ERP têm capacidade cadastrada; avisar que
        # a checagem de peso não vai acontecer é melhor do que silêncio.
        sem_cadastro = sum(1 for t in transportadores if not t.capacidade_kg)
        if sem_cadastro:
            self.informacao(
                f"{sem_cadastro} de {len(transportadores)} sem capacidade cadastrada no ERP — "
                "para esses o excesso de peso não será verificado."
            )

    def validar(self):
        escolhido = selecionado(self.tabela)
        if escolhido is None:
            self.erro("A seleção do transportador é obrigatória.")
            return INVALIDO
        self._state.transportador = escolhido
        return escolhido


__all__ = ["TransportadorPage"]
