"""Pagina do mapa: textos do ERP nunca viram HTML.

Nao ha motor JS nos testes; o que da para garantir e que o tooltip e montado com
nos de texto e que nenhum campo da parada e interpolado como marcacao.
"""

from __future__ import annotations

import re
from pathlib import Path

MAPA_HTML = (
    Path(__file__).resolve().parents[1] / "src" / "app" / "presentation" / "web" / "mapa.html"
).read_text(encoding="utf-8")


def test_tooltip_e_montado_com_nos_de_texto() -> None:
    assert "m.bindTooltip(tooltipDa(p))" in MAPA_HTML
    assert "innerHTML" not in MAPA_HTML


def test_nenhum_campo_de_texto_da_parada_entra_em_template_html() -> None:
    """``ordem`` e numero e pode; titulo, endereco e rotulo nao."""
    campo_de_texto = re.compile(r"\$\{p(arada)?\.(titulo|endereco|rotulo_precisao)")
    for template in re.findall(r"`[^`]*<[^`]*`", MAPA_HTML):
        assert not campo_de_texto.search(template), template
