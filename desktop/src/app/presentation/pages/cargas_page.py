"""Etapa 5 — cargas do transportador na data escolhida.

Termina com a carga selecionada, que segue para a montagem da rota.

O seletor de data mora aqui, mas a data é compartilhada com a etapa do
transportador. Trocá-la pode esvaziar a lista, e nesse caso a página orienta a
voltar e escolher outro transportador.
"""

from __future__ import annotations

from PySide6.QtCore import QDate, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableView,
    QWidget,
)

from app.application.capacidade import AvaliacaoCapacidade, avaliar_capacidade
from app.application.models import CargaRef
from app.application.selecao import SelecaoState, SelecaoUseCase
from app.presentation.pages.base import INVALIDO, PaginaAssistente
from app.presentation.pages.tabela import Coluna, ModeloTabela, preparar_tabela, selecionado


def _peso(c: CargaRef) -> str:
    return f"{c.peso_bruto:,.0f} kg".replace(",", ".")


def _valor(c: CargaRef) -> str:
    return f"R$ {c.total_valor:,.2f}".replace(",", "@").replace(".", ",").replace("@", ".")


def _situacao(c: CargaRef) -> str:
    # Carga sem nota existe no ERP e geraria rota vazia: avisar na propria linha.
    if c.total_notas == 0:
        return "SEM NOTAS"
    return c.situacao.strip() or "—"


def _colunas(avaliar) -> list[Coluna]:
    """Colunas da tabela. ``avaliar`` compara a carga com o veiculo escolhido."""
    return [
        Coluna("Carga", lambda c: str(c.cod_carga), ordem=lambda c: c.cod_carga),
        Coluna("Empresa", lambda c: str(c.cod_empresa), ordem=lambda c: c.cod_empresa),
        Coluna("Motorista", lambda c: c.motorista or "—"),
        Coluna(
            "Notas",
            lambda c: str(c.total_notas),
            ordem=lambda c: c.total_notas,
            alinhar_direita=True,
        ),
        Coluna("Peso", _peso, ordem=lambda c: c.peso_bruto, alinhar_direita=True),
        Coluna("Valor", _valor, ordem=lambda c: c.total_valor, alinhar_direita=True),
        # Ordena pelo excesso, para as cargas problematicas subirem juntas.
        Coluna(
            "Capacidade",
            lambda c: avaliar(c).resumo(),
            ordem=lambda c: avaliar(c).excesso_kg,
            alinhar_direita=True,
        ),
        Coluna("Situação", _situacao),
    ]


#: Espera a digitacao da data parar antes de consultar: cada tecla num QDateEdit
#: ja e uma data valida nova, e sem isso "15/10/2026" viraria varias consultas.
_ESPERA_DIGITACAO_MS = 400


class CargasPage(PaginaAssistente):
    """Emite ``avancou`` com a ``CargaRef`` escolhida."""

    def __init__(
        self,
        use_case: SelecaoUseCase,
        state: SelecaoState,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__("Cargas", texto_avancar="Montar rota", parent=parent)
        self._use_case = use_case
        self._state = state
        # Numera as consultas: so a resposta da mais recente preenche a tabela.
        self._consulta_atual = 0
        self._espera_data = QTimer(self)
        self._espera_data.setSingleShot(True)
        self._espera_data.setInterval(_ESPERA_DIGITACAO_MS)
        self._espera_data.timeout.connect(self._recarregar)

        seletor = QHBoxLayout()
        rotulo_data = QLabel("&Data de abertura:")
        self.campo_data = QDateEdit()
        self.campo_data.setCalendarPopup(True)
        self.campo_data.setDisplayFormat("dd/MM/yyyy")
        self.campo_data.dateChanged.connect(self._data_alterada)
        # Sem buddy o Qt exibe o "&" literalmente em vez de sublinhar o atalho.
        rotulo_data.setBuddy(self.campo_data)
        seletor.addWidget(rotulo_data)
        seletor.addWidget(self.campo_data)

        self.botao_hoje = QPushButton("Hoje")
        self.botao_hoje.clicked.connect(lambda: self.campo_data.setDate(QDate.currentDate()))
        seletor.addWidget(self.botao_hoje)
        seletor.addStretch(1)
        self.corpo.addLayout(seletor)

        self._modelo = ModeloTabela(
            _colunas(self._avaliar),
            destacar=lambda c: self._avaliar(c).excedeu,
        )
        self._proxy = QSortFilterProxyModel(self)
        self._proxy.setSourceModel(self._modelo)
        self._proxy.setSortRole(Qt.ItemDataRole.EditRole)

        self.tabela = QTableView()
        self.tabela.setModel(self._proxy)
        preparar_tabela(self.tabela, esticar=2)  # Motorista estica
        self.tabela.doubleClicked.connect(lambda _i: self._ao_avancar())
        self.tabela.selectionModel().selectionChanged.connect(lambda *_: self._descrever_selecao())
        self.corpo.addWidget(self.tabela, stretch=1)

    def ao_entrar(self) -> None:
        transportador = self._state.transportador
        self.definir_subtitulo(
            transportador.rotulo if transportador else "Nenhum transportador selecionado"
        )
        # Sincroniza o widget com o estado sem disparar nova consulta.
        self.campo_data.blockSignals(True)
        self.campo_data.setDate(QDate(self._state.data))
        self.campo_data.blockSignals(False)
        self._recarregar()

    def _data_alterada(self, data: QDate) -> None:
        self._state.data = data.toPython()
        self._espera_data.start()  # reinicia a cada tecla

    def _recarregar(self) -> None:
        self._espera_data.stop()
        self._consulta_atual += 1
        consulta = self._consulta_atual
        self.executar(
            lambda: self._use_case.cargas_disponiveis(self._state),
            lambda cargas: self._preencher_se_atual(consulta, cargas),
            mensagem="Buscando cargas...",
            ao_falhar=lambda exc: self._erro_se_atual(consulta, exc),
            # Trocar a data com uma consulta em andamento tem que valer: a nova
            # roda, e a resposta da antiga e descartada ao chegar.
            exclusivo=False,
        )

    def _preencher_se_atual(self, consulta: int, cargas: list[CargaRef]) -> None:
        if consulta == self._consulta_atual:
            self._preencher(cargas)

    def _erro_se_atual(self, consulta: int, exc: Exception) -> None:
        if consulta == self._consulta_atual:
            self.erro(str(exc))

    def _preencher(self, cargas: list[CargaRef]) -> None:
        self._modelo.definir_itens(cargas)

        if not cargas:
            transportador = self._state.transportador
            placa = transportador.placa if transportador else ""
            self.informacao(
                f"Nenhuma carga para {placa} em "
                f"{self._state.data.strftime('%d/%m/%Y')}. Troque a data acima ou "
                "volte para escolher outro transportador."
            )
            self.botao_avancar.setEnabled(False)
            return

        self.botao_avancar.setEnabled(True)
        self.tabela.selectRow(0)
        self.tabela.setFocus()

    def _avaliar(self, carga: CargaRef) -> AvaliacaoCapacidade:
        """Compara o peso da carga com a carga util do veículo escolhido."""
        return avaliar_capacidade(self._state.transportador, carga.peso_bruto)

    def _descrever_selecao(self) -> None:
        """Mensagem do rodapé: excesso de peso tem prioridade sobre 'sem notas'."""
        carga = selecionado(self.tabela)
        if carga is None:
            self.limpar_mensagem()
            return

        avaliacao = self._avaliar(carga)
        if avaliacao.excedeu:
            self.erro(f"Carga {carga.cod_carga}: {avaliacao.detalhe()}")
        elif carga.total_notas == 0:
            self.informacao(f"A carga {carga.cod_carga} não tem notas — a rota sairia vazia.")
        else:
            self.informacao(avaliacao.detalhe())

    def _confirmar_excesso(self, carga: CargaRef, avaliacao: AvaliacaoCapacidade) -> bool:
        """Excesso não bloqueia, mas exige uma confirmação explícita."""
        caixa = QMessageBox(self)
        caixa.setIcon(QMessageBox.Icon.Warning)
        caixa.setWindowTitle("Excesso de peso")
        caixa.setText(
            f"A carga <b>{carga.cod_carga}</b> excede a capacidade do veículo "
            f"<b>{self._state.transportador.placa}</b>."
        )
        caixa.setInformativeText(avaliacao.detalhe())
        prosseguir = caixa.addButton("Continuar mesmo assim", QMessageBox.ButtonRole.AcceptRole)
        caixa.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
        caixa.setDefaultButton(caixa.buttons()[-1])  # o seguro e o padrao
        caixa.exec()
        return caixa.clickedButton() is prosseguir

    def validar(self):
        carga = selecionado(self.tabela)
        if carga is None:
            self.erro("Escolha uma carga para continuar.")
            return INVALIDO

        avaliacao = self._avaliar(carga)
        if avaliacao.excedeu and not self._confirmar_excesso(carga, avaliacao):
            return INVALIDO
        return carga


__all__ = ["CargasPage"]
