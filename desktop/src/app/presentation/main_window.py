"""Janela principal: assistente base → login → empresas → transportador → cargas →
montagem → fechamento.

A janela é a única que conhece a ordem das etapas. Cada página emite ``avancou``
ou ``voltou`` e não sabe quem vem depois — trocar a ordem, ou inserir uma etapa,
mexe só aqui.

As três últimas páginas dependem do ``SelecaoUseCase``, que só existe depois do
login (é ele que traz a conexão autenticada), então são construídas nesse momento.
"""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QHBoxLayout,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTableView,
    QWidget,
)

from app import __version__
from app.application.selecao import SelecaoState, SelecaoUseCase
from app.core.logging import pasta_logs
from app.infrastructure.auth.cslogin import push_recent_connection, save_default_connection
from app.infrastructure.auth.erp_connection import sqlalchemy_url
from app.infrastructure.erp.repository import SQLAlchemyErpRepository
from app.presentation.pages.base_page import BasePage
from app.presentation.pages.cargas_page import CargasPage
from app.presentation.pages.empresas_page import EmpresasPage
from app.presentation.pages.fechamento_page import FechamentoPage
from app.presentation.pages.login_page import LoginPage
from app.presentation.pages.montagem_page import MontagemPage
from app.presentation.pages.transportador_page import TransportadorPage
from app.presentation.tema import Tema, aplicar_tema, carregar_tema
from app.presentation.trilha import Trilha

_ETAPAS = ["Base", "Login", "Empresas", "Transportador", "Cargas", "Montagem", "Fechamento"]
_BASE, _LOGIN, _EMPRESAS, _TRANSPORTADOR, _CARGAS, _MONTAGEM, _FECHAMENTO = range(7)


class JanelaPrincipal(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"Roteirização — Desktop v{__version__}")
        self.resize(1040, 700)
        self.setMinimumSize(860, 560)

        self.state = SelecaoState()
        self.use_case: SelecaoUseCase | None = None

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.trilha = Trilha(_ETAPAS)
        self.trilha.etapa_clicada.connect(self._ir_para)
        layout.addWidget(self.trilha)

        self.paginas = QStackedWidget()
        layout.addWidget(self.paginas, stretch=1)
        self.setCentralWidget(central)

        self._montar_menu()
        self.statusBar().showMessage("Pronto")

        self.pagina_base = BasePage()
        self.pagina_base.avancou.connect(self._base_escolhida)
        self._registrar(self.pagina_base)

        self.pagina_login = LoginPage()
        self.pagina_login.avancou.connect(self._login_ok)
        self.pagina_login.voltou.connect(lambda: self._ir_para(_BASE))
        self._registrar(self.pagina_login)

        self.pagina_empresas: EmpresasPage | None = None
        self.pagina_transportador: TransportadorPage | None = None
        self.pagina_cargas: CargasPage | None = None
        self.pagina_montagem: MontagemPage | None = None
        self.pagina_fechamento: FechamentoPage | None = None

        self._ir_para(_BASE)

    # ------------------------------------------------------------------ menu

    def _montar_menu(self) -> None:
        arquivo = self.menuBar().addMenu("&Arquivo")

        self.acao_trocar_base = QAction("&Trocar de base", self)
        self.acao_trocar_base.setShortcut(QKeySequence("Ctrl+B"))
        self.acao_trocar_base.triggered.connect(self._trocar_base)
        arquivo.addAction(self.acao_trocar_base)

        arquivo.addSeparator()
        sair = QAction("Sai&r", self)
        sair.setShortcut(QKeySequence.StandardKey.Quit)
        sair.triggered.connect(self.close)
        arquivo.addAction(sair)

        self._montar_menu_tema()

        ajuda = self.menuBar().addMenu("A&juda")

        abrir_logs = QAction("Abrir &pasta de logs", self)
        abrir_logs.triggered.connect(self._abrir_pasta_logs)
        ajuda.addAction(abrir_logs)

        ajuda.addSeparator()
        sobre = QAction("&Sobre", self)
        sobre.triggered.connect(self._sobre)
        ajuda.addAction(sobre)

    def _abrir_pasta_logs(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(pasta_logs())))

    def _montar_menu_tema(self) -> None:
        """Exibir → Tema, com a opção em vigor marcada."""
        exibir = self.menuBar().addMenu("&Exibir")
        tema_menu = exibir.addMenu("&Tema")

        atual = carregar_tema()
        self._grupo_tema = QActionGroup(self)
        self._grupo_tema.setExclusive(True)

        for tema in Tema:
            acao = QAction(tema.rotulo, self, checkable=True)
            acao.setChecked(tema is atual)
            acao.triggered.connect(lambda _c, t=tema: self._trocar_tema(t))
            self._grupo_tema.addAction(acao)
            tema_menu.addAction(acao)

    def _trocar_tema(self, tema: Tema) -> None:
        aplicar_tema(tema)
        # As tabelas repintam o destaque de alerta com a cor do novo tema.
        for tabela in self.findChildren(QTableView):
            tabela.viewport().update()
        self.statusBar().showMessage(f"Tema: {tema.rotulo}", 3000)

    def _sobre(self) -> None:
        QMessageBox.about(
            self,
            "Sobre",
            f"<b>Roteirização — Desktop</b><br>Versão {__version__}<br><br>"
            "Monta rotas de entrega a partir das cargas do ERP.",
        )

    def _trocar_base(self) -> None:
        """Volta ao início: a sessão atual deixa de valer."""
        self.state = SelecaoState()
        self.use_case = None
        self.trilha.reiniciar()
        self._ir_para(_BASE)

    # ------------------------------------------------------------- navegação

    def _registrar(self, pagina) -> None:
        pagina.ocupado.connect(self._mostrar_status)
        self.paginas.addWidget(pagina)

    def _mostrar_status(self, mensagem: str) -> None:
        self.statusBar().showMessage(mensagem or self._contexto())

    def _contexto(self) -> str:
        """Rodapé com o que já foi escolhido — some junto com a sessão."""
        sessao = self.state.session
        if sessao is None:
            return "Pronto"
        partes = [f"{sessao.connection.database} · {sessao.user.name}"]
        if self.state.empresas:
            partes.append(f"{len(self.state.empresas)} empresa(s)")
        if self.state.transportador:
            partes.append(self.state.transportador.placa)
        return "   |   ".join(partes)

    def _ir_para(self, indice: int) -> None:
        self.paginas.setCurrentIndex(indice)
        self.trilha.definir_atual(indice)
        self.statusBar().showMessage(self._contexto())
        self.paginas.currentWidget().ao_entrar()

    # --------------------------------------------------------------- fluxo

    def _base_escolhida(self, conexao) -> None:
        self.pagina_login.definir_conexao(conexao)
        self._ir_para(_LOGIN)

    def _login_ok(self, session) -> None:
        self.state.session = session
        self.state.empresas = []
        self.state.limpar_a_partir_de_empresas()

        # A base entrou: vira padrão e sobe para o topo dos recentes.
        save_default_connection(
            tipo=session.connection.database_type,
            srv=session.connection.server,
            db=session.connection.database,
        )
        push_recent_connection(session.connection.server, session.connection.database)

        provider = self.pagina_login.auth_provider
        repo = SQLAlchemyErpRepository(sqlalchemy_url(provider.db_config))
        self.use_case = SelecaoUseCase(provider, repo)

        self._montar_paginas_pos_login()
        self._ir_para(_EMPRESAS)

    def _montar_paginas_pos_login(self) -> None:
        """(Re)cria as páginas que dependem do use case — uma vez por sessão."""
        for pagina in (
            self.pagina_empresas,
            self.pagina_transportador,
            self.pagina_cargas,
            self.pagina_montagem,
            self.pagina_fechamento,
        ):
            if pagina is not None:
                self.paginas.removeWidget(pagina)
                pagina.deleteLater()

        self.pagina_empresas = EmpresasPage(self.use_case, self.state)
        self.pagina_empresas.avancou.connect(lambda _e: self._ir_para(_TRANSPORTADOR))
        self.pagina_empresas.voltou.connect(lambda: self._ir_para(_LOGIN))
        self._registrar(self.pagina_empresas)

        self.pagina_transportador = TransportadorPage(self.use_case, self.state)
        self.pagina_transportador.avancou.connect(lambda _t: self._ir_para(_CARGAS))
        self.pagina_transportador.voltou.connect(lambda: self._ir_para(_EMPRESAS))
        self._registrar(self.pagina_transportador)

        self.pagina_cargas = CargasPage(self.use_case, self.state)
        self.pagina_cargas.avancou.connect(self._carga_escolhida)
        self.pagina_cargas.voltou.connect(lambda: self._ir_para(_TRANSPORTADOR))
        self._registrar(self.pagina_cargas)

        self.pagina_montagem = MontagemPage(self.use_case, self.state)
        self.pagina_montagem.avancou.connect(self._rota_montada)
        self.pagina_montagem.voltou.connect(lambda: self._voltar_para_cargas())
        self._registrar(self.pagina_montagem)

        self.pagina_fechamento = FechamentoPage(self.state)
        self.pagina_fechamento.avancou.connect(self._nova_rota)
        self.pagina_fechamento.voltou.connect(lambda: self._ir_para(_MONTAGEM))
        self._registrar(self.pagina_fechamento)

    def _voltar_para_cargas(self) -> None:
        self.pagina_cargas.ao_entrar()
        self._ir_para(_CARGAS)

    def _carga_escolhida(self, carga) -> None:
        self.state.carga = carga
        self.pagina_montagem.definir_carga(carga)
        self._ir_para(_MONTAGEM)

    def _rota_montada(self, resumo) -> None:
        self.pagina_fechamento.definir_resumo(resumo)
        self._ir_para(_FECHAMENTO)

    def _nova_rota(self, _resultado) -> None:
        """A rota foi gravada; volta para a tela de cargas para montar a próxima."""
        self._voltar_para_cargas()


__all__ = ["JanelaPrincipal"]
