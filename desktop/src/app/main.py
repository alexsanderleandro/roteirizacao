"""Ponto de entrada do Desktop (PySide6).

Fase 2: assistente de seleção — base → login → empresas → transportador → cargas.
A montagem da rota (mapa, drag-and-drop) entra na Fase 3.

O import do Qt fica dentro de ``main()`` para o módulo continuar importável em
ambiente sem interface gráfica — é assim que o CI coleta os testes.
"""

from __future__ import annotations

import sys


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from app.presentation.main_window import JanelaPrincipal
    from app.presentation.tema import aplicar_tema, carregar_tema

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
