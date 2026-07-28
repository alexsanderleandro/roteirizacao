"""Mapa das paradas: Leaflet dentro de um ``QWebEngineView``.

O Leaflet e o ``qwebchannel.js`` ficam **embutidos** em ``web/``, nao vindos de
CDN: o app roda na rede do cliente e nao pode depender de um servidor externo
para desenhar a propria tela. Os *tiles* do OpenStreetMap ainda vem da internet —
isso e inerente a qualquer mapa e esta registrado como limite comercial no
``docs/ARQUITETURA.md``.

A ponte Python<->JS e um ``QWebChannel``: o Python manda desenhar e destacar, e o
JS avisa quando o operador arrasta ou clica num pino.
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QFile, QIODevice, QObject, QUrl, Signal, Slot
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from app.application.paradas import ROTULO_PRECISAO, Parada

_WEB = Path(__file__).resolve().parent / "web"


class _Ponte(QObject):
    """Objeto exposto ao JavaScript. Os slots sao chamados de la."""

    pino_movido = Signal(str, float, float)
    pino_selecionado = Signal(str)
    carregado = Signal()

    @Slot()
    def pronto(self) -> None:
        self.carregado.emit()

    @Slot(str, float, float)
    def pino_arrastado(self, hash_endereco: str, lat: float, lon: float) -> None:
        self.pino_movido.emit(hash_endereco, lat, lon)

    @Slot(str)
    def pino_clicado(self, hash_endereco: str) -> None:
        self.pino_selecionado.emit(hash_endereco)


class MapaParadas(QWidget):
    """Mapa com um pino numerado por parada.

    Cores: vermelho para precisao insuficiente, verde para pino ja ajustado a
    mao, azul para o restante. O operador precisa enxergar de longe o que
    conferir.
    """

    pino_movido = Signal(str, float, float)
    pino_selecionado = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pronto = False
        self._pendente: str | None = None

        self._view = QWebEngineView()
        self._ponte = _Ponte()
        self._ponte.pino_movido.connect(self.pino_movido)
        self._ponte.pino_selecionado.connect(self.pino_selecionado)
        self._ponte.carregado.connect(self._ao_carregar)

        # A pagina vem de file://, e por padrao o QtWebEngine proibe conteudo
        # remoto nesse caso — os tiles do OpenStreetMap simplesmente nao chegam,
        # sem erro no console. Liberar e obrigatorio para o mapa aparecer.
        ajustes = self._view.settings()
        ajustes.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)

        self._injetar_qwebchannel()
        canal = QWebChannel(self._view.page())
        canal.registerObject("ponte", self._ponte)
        self._view.page().setWebChannel(canal)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._view)

        self._view.load(QUrl.fromLocalFile(str(_WEB / "mapa.html")))

    def _injetar_qwebchannel(self) -> None:
        """Injeta a biblioteca do QWebChannel antes do documento rodar.

        Ela nao e distribuida como arquivo: mora num recurso interno do Qt. Ler
        dali e injetar evita depender de CDN e de copiar o arquivo na instalacao.
        """
        arquivo = QFile(":/qtwebchannel/qwebchannel.js")
        if not arquivo.open(QIODevice.OpenModeFlag.ReadOnly):
            raise RuntimeError(
                "qwebchannel.js nao encontrado nos recursos do Qt — o mapa nao "
                "consegue se comunicar com a aplicacao."
            )
        try:
            codigo = bytes(arquivo.readAll()).decode("utf-8")
        finally:
            arquivo.close()

        script = QWebEngineScript()
        script.setName("qwebchannel")
        script.setSourceCode(codigo)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        self._view.page().scripts().insert(script)

    # ---------------------------------------------------------- desenho

    def mostrar(self, paradas: list[Parada]) -> None:
        """Desenha as paradas. Se a pagina ainda carrega, guarda para depois."""
        dados = json.dumps(
            [
                {
                    "ordem": i,
                    "hash_endereco": p.hash_endereco,
                    "titulo": p.cliente_nome,
                    "endereco": p.endereco,
                    "latitude": p.latitude,
                    "longitude": p.longitude,
                    "accuracy": p.accuracy,
                    "rotulo_precisao": ROTULO_PRECISAO.get(p.accuracy, p.accuracy),
                    "imprecisa": p.precisao_insuficiente,
                }
                for i, p in enumerate(paradas, start=1)
            ],
            ensure_ascii=False,
        )
        if self._pronto:
            self._executar(f"desenharParadas({json.dumps(dados)})")
        else:
            self._pendente = dados

    def destacar(self, hash_endereco: str) -> None:
        if self._pronto:
            self._executar(f"destacar({json.dumps(hash_endereco)})")

    # ------------------------------------------------------------- ciclo

    def _ao_carregar(self) -> None:
        self._pronto = True
        if self._pendente is not None:
            self._executar(f"desenharParadas({json.dumps(self._pendente)})")
            self._pendente = None

    def _executar(self, script: str) -> None:
        self._view.page().runJavaScript(script)


__all__ = ["MapaParadas"]
