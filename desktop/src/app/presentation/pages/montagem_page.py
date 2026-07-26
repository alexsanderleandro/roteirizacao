"""Etapa 6 — montagem da rota: um card por parada.

Le as notas da carga escolhida e agrupa por endereco. Varias notas do mesmo
cliente no mesmo lugar viram **um card**, porque sao uma parada so — medido na
base, isso acontece em 58% das cargas.

Parada com NFe pendente fica bloqueada e nao entra na rota; a rota sai com as
liberadas, avisando quantas ficaram de fora.

Usa ``QListWidget`` com widget proprio por item de proposito: e o widget que na
rodada seguinte ganha reordenacao por arraste com ``InternalMove``.
"""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.capacidade import AvaliacaoCapacidade
from app.application.models import CargaRef
from app.application.paradas import Parada, ResumoRota, resumir_rota
from app.application.selecao import SelecaoState
from app.presentation.pages.base import INVALIDO, PaginaAssistente
from app.presentation.tema import cor_destaque_alerta


def _kg(valor: float) -> str:
    return f"{valor:,.0f} kg".replace(",", ".")


def _plural(quantidade: int, singular: str, plural: str) -> str:
    return f"{quantidade} {singular if quantidade == 1 else plural}"


class CardParada(QFrame):
    """Um endereco da rota. Mostra o motivo quando esta bloqueado."""

    def __init__(self, ordem: int, parada: Parada, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.parada = parada
        self.setFrameShape(QFrame.Shape.StyledPanel)

        if parada.bloqueada:
            cor = cor_destaque_alerta()
            self.setStyleSheet(f"QFrame {{ background-color: {cor.name()}; }}")

        raiz = QHBoxLayout(self)
        raiz.setContentsMargins(10, 8, 10, 8)
        raiz.setSpacing(12)

        self.rotulo_ordem = QLabel(f"{ordem}")
        fonte_ordem = QFont(self.font())
        fonte_ordem.setPointSize(fonte_ordem.pointSize() + 4)
        fonte_ordem.setBold(True)
        self.rotulo_ordem.setFont(fonte_ordem)
        self.rotulo_ordem.setFixedWidth(28)
        self.rotulo_ordem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        raiz.addWidget(self.rotulo_ordem)

        texto = QVBoxLayout()
        texto.setSpacing(2)

        titulo = QLabel(parada.cliente_nome)
        fonte_titulo = QFont(self.font())
        fonte_titulo.setBold(True)
        titulo.setFont(fonte_titulo)
        titulo.setWordWrap(True)
        texto.addWidget(titulo)

        endereco = QLabel(parada.endereco)
        endereco.setEnabled(False)
        endereco.setWordWrap(True)
        texto.addWidget(endereco)

        texto.addWidget(QLabel(self._linha_detalhe(parada)))
        raiz.addLayout(texto, stretch=1)

        self.botao_atualizar = QPushButton("Atualizar")
        self.botao_atualizar.setToolTip(
            "Rele esta parada no ERP — util quando a NFe acabou de ser autorizada"
        )
        raiz.addWidget(self.botao_atualizar, alignment=Qt.AlignmentFlag.AlignTop)

    @staticmethod
    def _linha_detalhe(parada: Parada) -> str:
        partes = [_kg(parada.peso_bruto)]
        if parada.qtd_entregas > 1:
            partes.append(_plural(parada.qtd_entregas, "entrega", "entregas"))
        if parada.sem_numero:
            partes.append("endereço sem número")
        if parada.bloqueada:
            partes.append(parada.motivo_bloqueio)
        else:
            partes.append("NFe autorizada")
        return "  ·  ".join(partes)


class MontagemPage(PaginaAssistente):
    """Emite ``avancou`` com o ``ResumoRota`` da rota montada."""

    def __init__(self, use_case, state: SelecaoState, parent: QWidget | None = None) -> None:
        super().__init__("Montagem da rota", texto_avancar="Gerar rota", parent=parent)
        self._use_case = use_case
        self._state = state
        self._carga: CargaRef | None = None
        self._resumo: ResumoRota | None = None

        barra = QHBoxLayout()
        self.botao_recarregar = QPushButton("Recarregar do ERP")
        self.botao_recarregar.clicked.connect(self._recarregar)
        barra.addWidget(self.botao_recarregar)
        barra.addStretch(1)
        self.rotulo_totais = QLabel("")
        barra.addWidget(self.rotulo_totais)
        self.corpo.addLayout(barra)

        self.lista = QListWidget()
        self.lista.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.lista.setSpacing(3)
        self.corpo.addWidget(self.lista, stretch=1)

    # ------------------------------------------------------------- dados

    def definir_carga(self, carga: CargaRef) -> None:
        self._carga = carga

    def ao_entrar(self) -> None:
        carga = self._carga
        if carga is None:
            self.erro("Nenhuma carga selecionada.")
            return
        transportador = self._state.transportador
        self.definir_subtitulo(
            f"Carga {carga.cod_carga} · empresa {carga.cod_empresa}"
            + (f" · {transportador.rotulo}" if transportador else "")
        )
        self._recarregar()

    def _recarregar(self) -> None:
        carga = self._carga
        if carga is None:
            return
        self.executar(
            lambda: self._use_case.paradas_da_carga(carga),
            self._preencher,
            mensagem="Lendo as notas da carga...",
        )

    def _preencher(self, paradas: list[Parada]) -> None:
        self._resumo = resumir_rota(paradas, self._state.transportador)
        self.lista.clear()

        if not paradas:
            self.rotulo_totais.setText("")
            self.informacao(
                "A carga não tem notas faturadas. Volte e escolha outra, ou "
                "verifique o faturamento no ERP."
            )
            self.botao_avancar.setEnabled(False)
            return

        for ordem, parada in enumerate(paradas, start=1):
            card = CardParada(ordem, parada)
            card.botao_atualizar.clicked.connect(self._recarregar)
            item = QListWidgetItem(self.lista)
            item.setSizeHint(QSize(0, card.sizeHint().height()))
            item.setData(Qt.ItemDataRole.UserRole, parada)
            self.lista.addItem(item)
            self.lista.setItemWidget(item, card)

        self._atualizar_totais()

    # -------------------------------------------------------------- UI

    def _atualizar_totais(self) -> None:
        resumo = self._resumo
        if resumo is None:
            return

        partes = [_plural(len(resumo.liberadas), "parada", "paradas"), _kg(resumo.peso_rota)]
        if resumo.bloqueadas:
            partes.append(_plural(len(resumo.bloqueadas), "bloqueada", "bloqueadas"))
        self.rotulo_totais.setText("   ·   ".join(partes))

        self.botao_avancar.setEnabled(resumo.pode_gerar)
        self._mensagem_do_resumo(resumo)

    def _mensagem_do_resumo(self, resumo: ResumoRota) -> None:
        """Excesso de peso tem prioridade; depois bloqueio; depois imprecisao."""
        if resumo.capacidade.excedeu:
            self.erro(f"Rota acima da capacidade. {resumo.capacidade.detalhe()}")
            return
        if not resumo.pode_gerar:
            self.erro(
                "Todas as paradas estão bloqueadas por NFe pendente. "
                "Autorize as notas no ERP e use Recarregar."
            )
            return

        avisos = []
        if resumo.bloqueadas:
            n = len(resumo.bloqueadas)
            avisos.append(
                f"{_plural(n, 'parada ficará', 'paradas ficarão')} de fora por NFe pendente"
            )
        if resumo.sem_numero:
            n = len(resumo.sem_numero)
            avisos.append(
                f"{_plural(n, 'parada está', 'paradas estão')} sem número no endereço "
                "e vão exigir ajuste do pino no mapa"
            )
        if avisos:
            self.informacao(". ".join(avisos) + ".")
        else:
            self.informacao(_resumo_ok(resumo.capacidade))

    def validar(self):
        resumo = self._resumo
        if resumo is None or not resumo.pode_gerar:
            self.erro("Não há parada liberada para gerar a rota.")
            return INVALIDO
        return resumo


def _resumo_ok(capacidade: AvaliacaoCapacidade) -> str:
    if capacidade.avaliavel:
        return f"Todas as paradas liberadas. Folga de {_kg(capacidade.folga_kg)} no veículo."
    return "Todas as paradas liberadas."


__all__ = ["CardParada", "MontagemPage"]
