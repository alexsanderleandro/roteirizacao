"""Ponto de entrada do Desktop (PySide6).

Assistente de sete etapas — base → login → empresas → transportador → cargas →
montagem → fechamento — que fecha com a rota gravada no banco central e o
manifesto em PDF.

O import do Qt fica dentro de ``main()`` para o módulo continuar importável em
ambiente sem interface gráfica — é assim que o CI coleta os testes.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

_Excepthook = Callable[[type[BaseException], BaseException, Any], None]


def _fazer_excepthook(log: Any, anterior: _Excepthook = sys.__excepthook__) -> _Excepthook:
    """Loga qualquer excecao nao tratada e repassa ao hook ``anterior``.

    Sem isso, um bug fora de um ``try`` na thread da interface fecha o app em
    silencio (ou so imprime no console, que ninguem esta olhando em campo) — o
    chamado de suporte vira "travou, não sei o que fiz".
    """

    def _excepthook(tipo: type[BaseException], valor: BaseException, tb: Any) -> None:
        log.error("app.excecao_nao_tratada", exc_info=(tipo, valor, tb))
        # O anterior e o do Sentry, quando ligado — que por sua vez chama o padrao.
        anterior(tipo, valor, tb)

    return _excepthook


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from app.core.config import get_settings
    from app.core.logging import configure_logging, get_logger
    from app.core.observabilidade import configurar_sentry
    from app.presentation.main_window import JanelaPrincipal
    from app.presentation.tema import aplicar_tema, carregar_tema

    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger(__name__)
    log.info("app.startup")
    configurar_sentry(settings.sentry_dsn, settings.sentry_ambiente)
    sys.excepthook = _fazer_excepthook(log, anterior=sys.excepthook)

    app = QApplication(sys.argv)
    # Nome e organizacao antes de qualquer QSettings: sao eles que definem onde a
    # preferencia de tema e gravada (HKCU\Software\CEOSoftware\Roteirizacao).
    app.setApplicationName("Roteirizacao")
    app.setOrganizationName("CEOSoftware")

    # Aplica antes de criar a janela, para nao haver troca de cor na abertura.
    aplicar_tema(carregar_tema(), persistir=False)

    janela = JanelaPrincipal()
    janela.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
