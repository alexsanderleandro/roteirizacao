"""Ponto de entrada do Desktop (Kivy/KivyMD).

Fase 0: app minimo que sobe e mostra um placeholder. As telas reais (login
multi-banco/empresa, painel, mapa) entram a partir da Fase 2. O import do Kivy
fica dentro de ``main()`` para manter o modulo importavel em ambiente sem GUI/CI.
"""

from __future__ import annotations

from app import __version__
from app.core.config import get_settings


def main() -> None:
    from kivymd.app import MDApp
    from kivymd.uix.label import MDLabel
    from kivymd.uix.screen import MDScreen

    settings = get_settings()

    class RoteirizacaoApp(MDApp):
        def build(self) -> MDScreen:
            self.title = f"Roteirizacao Desktop v{__version__}"
            screen = MDScreen()
            screen.add_widget(
                MDLabel(
                    text=f"Roteirizacao Desktop\nAPI: {settings.api_base_url}",
                    halign="center",
                )
            )
            return screen

    RoteirizacaoApp().run()


if __name__ == "__main__":
    main()
