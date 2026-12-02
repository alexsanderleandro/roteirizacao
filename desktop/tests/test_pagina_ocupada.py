"""Página do assistente enquanto espera uma consulta: o que trava e o que volta.

Primeiro teste com widgets de verdade. Roda com a plataforma ``offscreen`` do Qt,
sem abrir janela — funciona no CI.
"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication, QDateEdit, QPushButton, QTableView  # noqa: E402

from app.presentation.pages.base import PaginaAssistente  # noqa: E402


class _PoolFalso:
    """Anota os workers em vez de rodá-los — o teste controla quando "terminam"."""

    def __init__(self) -> None:
        self.iniciados: list = []

    def start(self, worker) -> None:
        self.iniciados.append(worker)


@pytest.fixture(scope="module")
def app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture
def pagina(app: QApplication) -> PaginaAssistente:
    pagina = PaginaAssistente("Teste")
    pagina.acao = QPushButton("Ação")
    pagina.so_depois = QPushButton("Só depois")
    pagina.so_depois.setEnabled(False)
    pagina.data = QDateEdit()
    pagina.tabela = QTableView()
    for widget in (pagina.acao, pagina.so_depois, pagina.data, pagina.tabela):
        pagina.corpo.addWidget(widget)
    pagina._pool = _PoolFalso()
    return pagina


def test_ocupada_trava_botoes_e_tabelas_mas_nao_campos(pagina: PaginaAssistente) -> None:
    pagina._definir_ocupado(True, "Consultando...")

    assert not pagina.acao.isEnabled()
    assert not pagina.tabela.isEnabled()
    assert not pagina.botao_avancar.isEnabled()
    # Travar o campo de data roubaria o foco a cada tecla digitada.
    assert pagina.data.isEnabled()


def test_ao_terminar_cada_widget_volta_ao_estado_anterior(pagina: PaginaAssistente) -> None:
    pagina._definir_ocupado(True, "Consultando...")
    pagina._definir_ocupado(False, "")

    assert pagina.acao.isEnabled()
    assert pagina.tabela.isEnabled()
    # Estava desligado antes (ex.: "Nova rota" antes de gravar): não pode acender.
    assert not pagina.so_depois.isEnabled()


def test_so_destrava_quando_a_ultima_consulta_termina(pagina: PaginaAssistente) -> None:
    pagina._definir_ocupado(True, "")
    pagina._definir_ocupado(True, "")
    pagina._definir_ocupado(False, "")

    assert not pagina.acao.isEnabled()

    pagina._definir_ocupado(False, "")
    assert pagina.acao.isEnabled()


def test_executar_exclusivo_ignora_pedido_feito_durante_outro(pagina: PaginaAssistente) -> None:
    pagina.executar(lambda: 1, lambda _r: None)
    pagina.executar(lambda: 2, lambda _r: None)  # Enter duplo, clique duplo

    assert len(pagina._pool.iniciados) == 1


def test_executar_nao_exclusivo_roda_mesmo_com_outro_em_andamento(
    pagina: PaginaAssistente,
) -> None:
    pagina.executar(lambda: 1, lambda _r: None)
    pagina.executar(lambda: 2, lambda _r: None, exclusivo=False)  # troca de data

    assert len(pagina._pool.iniciados) == 2


def test_avancar_e_ignorado_enquanto_ocupada(pagina: PaginaAssistente) -> None:
    emitidos: list = []
    pagina.avancou.connect(emitidos.append)

    pagina._definir_ocupado(True, "")
    pagina._ao_avancar()  # duplo clique na tabela chega aqui com o botão travado
    assert emitidos == []

    pagina._definir_ocupado(False, "")
    pagina._ao_avancar()
    assert emitidos == [None]
