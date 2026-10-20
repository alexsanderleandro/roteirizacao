"""Página base do assistente: o que toda etapa compartilha.

Cada etapa é um ``QWidget`` com título, subtítulo de contexto, corpo e uma barra
de ações. A navegação acontece por sinais — a janela principal escuta ``avancou``
e ``voltou`` e decide para onde ir; as páginas não se conhecem entre si.

Consultas ao ERP passam por :meth:`executar`, que as tira da thread da interface.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.presentation.worker import Worker

#: O que trava enquanto a pagina espera uma consulta: o que dispara acao (botoes),
#: o que muda a selecao ou a ordem (tabelas e listas) e o mapa (arrastar pino).
#: Campos de texto e data ficam livres — trava-los no meio da digitacao roubaria
#: o foco a cada tecla.
_TIPOS_TRAVADOS = (QAbstractButton, QAbstractItemView)


class PaginaAssistente(QWidget):
    """Esqueleto de uma etapa: cabeçalho, corpo, mensagem e botões."""

    #: Etapa concluída; carrega o objeto escolhido (ou ``None`` quando não há).
    avancou = Signal(object)
    #: Pedido de voltar para a etapa anterior.
    voltou = Signal()
    #: Texto para a barra de status da janela ("" limpa).
    ocupado = Signal(str)

    def __init__(
        self,
        titulo: str,
        *,
        texto_avancar: str = "Continuar",
        mostrar_voltar: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._pool = QThreadPool.globalInstance()
        # Workers em andamento. Sem esta referencia o Python coleta o objeto e o
        # resultado nunca chega (ver o comentario em worker.py).
        self._ativos: set[Worker] = set()
        # Quantas execucoes estao em andamento e quais widgets a primeira travou
        # (para devolver cada um ao estado em que estava, nao a "habilitado").
        self._ocupacoes = 0
        self._travados: list[QWidget] = []

        raiz = QVBoxLayout(self)
        raiz.setContentsMargins(24, 20, 24, 16)
        raiz.setSpacing(12)

        self.rotulo_titulo = QLabel(titulo)
        fonte = self.rotulo_titulo.font()
        fonte.setPointSize(fonte.pointSize() + 6)
        fonte.setWeight(QFont.Weight.DemiBold)
        self.rotulo_titulo.setFont(fonte)

        self.rotulo_subtitulo = QLabel("")
        self.rotulo_subtitulo.setEnabled(False)  # cinza discreto, tema nativo

        raiz.addWidget(self.rotulo_titulo)
        raiz.addWidget(self.rotulo_subtitulo)

        self.corpo = QVBoxLayout()
        self.corpo.setSpacing(8)
        raiz.addLayout(self.corpo, stretch=1)

        self.rotulo_mensagem = QLabel("")
        self.rotulo_mensagem.setWordWrap(True)
        raiz.addWidget(self.rotulo_mensagem)

        acoes = QHBoxLayout()
        self.botao_voltar = QPushButton("Voltar")
        self.botao_voltar.clicked.connect(self.voltou.emit)
        self.botao_voltar.setVisible(mostrar_voltar)
        acoes.addWidget(self.botao_voltar)
        acoes.addStretch(1)

        self.botao_avancar = QPushButton(texto_avancar)
        self.botao_avancar.setDefault(True)
        self.botao_avancar.clicked.connect(self._ao_avancar)
        acoes.addWidget(self.botao_avancar)
        raiz.addLayout(acoes)

    # ------------------------------------------------------------- ciclo de vida

    def ao_entrar(self) -> None:
        """Chamado pela janela sempre que a página vira a atual."""

    # -------------------------------------------------------------- mensagens

    def definir_subtitulo(self, texto: str) -> None:
        self.rotulo_subtitulo.setText(texto)

    def erro(self, mensagem: str) -> None:
        self.rotulo_mensagem.setStyleSheet("color: palette(link-visited);")
        self.rotulo_mensagem.setText(mensagem)

    def informacao(self, mensagem: str) -> None:
        self.rotulo_mensagem.setStyleSheet("")
        self.rotulo_mensagem.setText(mensagem)

    def limpar_mensagem(self) -> None:
        self.rotulo_mensagem.setText("")

    # ------------------------------------------------------ trabalho em thread

    def executar(
        self,
        funcao: Callable[[], Any],
        ao_concluir: Callable[[Any], None],
        *,
        mensagem: str = "Consultando o ERP...",
        ao_falhar: Callable[[Exception], None] | None = None,
        exclusivo: bool = True,
    ) -> None:
        """Roda ``funcao`` fora da UI e entrega o resultado a ``ao_concluir``.

        Durante a espera a janela continua respondendo, o cursor vira ampulheta e
        botões, tabelas e mapa ficam travados para não disparar duas consultas.

        ``exclusivo`` (padrão): um pedido feito enquanto outro está em andamento é
        ignorado — cobre o Enter duplo no login e o clique duplo em "gravar".
        Quem precisa refazer a consulta com parâmetro novo (troca de data) passa
        ``False`` e descarta por conta própria o resultado que chegar atrasado.
        """
        if exclusivo and self._ocupacoes:
            return
        self.limpar_mensagem()
        self._definir_ocupado(True, mensagem)

        worker = Worker(funcao)
        self._ativos.add(worker)
        worker.sinais.concluido.connect(lambda r: self._concluir(worker, r, ao_concluir))
        worker.sinais.falhou.connect(lambda e: self._falhar(worker, e, ao_falhar))
        self._pool.start(worker)

    def _concluir(self, worker: Worker, resultado: Any, ao_concluir: Callable[[Any], None]) -> None:
        self._ativos.discard(worker)
        self._definir_ocupado(False, "")
        ao_concluir(resultado)

    def _falhar(
        self,
        worker: Worker,
        exc: Exception,
        ao_falhar: Callable[[Exception], None] | None,
    ) -> None:
        self._ativos.discard(worker)
        self._definir_ocupado(False, "")
        if ao_falhar is not None:
            ao_falhar(exc)
        else:
            self.erro(str(exc))

    @property
    def esta_ocupada(self) -> bool:
        return self._ocupacoes > 0

    def _definir_ocupado(self, ocupado: bool, mensagem: str) -> None:
        if ocupado:
            self._ocupacoes += 1
            if self._ocupacoes == 1:
                self.setCursor(Qt.CursorShape.WaitCursor)
                self._travados = [w for w in self._controles() if w.isEnabled()]
                for widget in self._travados:
                    widget.setEnabled(False)
        else:
            self._ocupacoes = max(0, self._ocupacoes - 1)
            if self._ocupacoes == 0:
                self.setCursor(Qt.CursorShape.ArrowCursor)
                # Devolve so o que estava habilitado antes: um "Nova rota" que so
                # libera apos gravar nao pode acender porque uma consulta falhou.
                for widget in self._travados:
                    widget.setEnabled(True)
                self._travados = []
        self.ocupado.emit(mensagem)

    def _controles(self) -> list[QWidget]:
        return [
            w
            for w in self.findChildren(QWidget)
            # Por nome, para a base nao depender do QtWebEngine.
            if isinstance(w, _TIPOS_TRAVADOS) or w.inherits("QWebEngineView")
        ]

    # ---------------------------------------------------------------- avançar

    def _ao_avancar(self) -> None:
        # Duplo clique na tabela e Enter chegam aqui mesmo com o botão travado.
        if self.esta_ocupada:
            return
        escolha = self.validar()
        if escolha is _INVALIDO:
            return
        self.avancou.emit(escolha)

    def validar(self) -> Any:
        """Devolve o objeto escolhido, ou ``INVALIDO`` para barrar o avanço.

        A página deve exibir o motivo com :meth:`erro` antes de barrar.
        """
        return None


class _Invalido:
    """Sentinela: ``None`` é resultado legítimo em algumas etapas."""

    __slots__ = ()


_INVALIDO = _Invalido()
INVALIDO = _INVALIDO

__all__ = ["INVALIDO", "PaginaAssistente"]
