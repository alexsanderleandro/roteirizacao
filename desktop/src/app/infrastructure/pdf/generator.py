"""Gera o manifesto de carga em PDF.

Recebe o ``ResumoRota`` que a tela de montagem já produziu — os mesmos dados que
o operador viu na tela, sem recalcular nada.

Duas correções em relação à versão anterior: papel **A4** (não ``letter``, que é
o padrão americano) e o nome do cliente **completo**. A versão anterior cortava
em 25 caracteres com um comentário "mascaramento LGPD" — mas cortar a exibição
não mascara nada, e o documento fica em posse do próprio motorista, que precisa
do nome completo para confirmar que chegou no lugar certo.
"""

from __future__ import annotations

from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.application.models import TransportadorRef
from app.application.paradas import Parada, ResumoRota

#: Mesmo azul do cabeçalho no app mobile e no realce da UI — identidade única.
_COR_CABECALHO = colors.HexColor("#1A365D")
_COR_LINHA_ALTERNADA = colors.HexColor("#F7FAFC")

# ``Paragraph`` interpreta marcacao (<b>, <i>, &amp;). Todo texto vindo do ERP
# passa por ``escape``: um "<" ou "&" num nome de cliente quebraria a geracao do
# manifesto — ou viraria marcacao no documento do motorista.


class ManifestoPdfGenerator:
    """Gera o documento PDF de manifesto de carga para o motorista."""

    @staticmethod
    def gerar_manifesto(
        caminho_arquivo: str,
        codigo_rota: int,
        resumo: ResumoRota,
        transportador: TransportadorRef,
        data_abertura: date,
    ) -> None:
        doc = SimpleDocTemplate(
            caminho_arquivo,
            pagesize=A4,
            rightMargin=30,
            leftMargin=30,
            topMargin=30,
            bottomMargin=30,
        )
        estilos = getSampleStyleSheet()
        historia = []

        estilo_titulo = ParagraphStyle(
            "TitleStyle",
            parent=estilos["Heading1"],
            fontSize=18,
            textColor=_COR_CABECALHO,
            spaceAfter=12,
        )
        estilo_meta = ParagraphStyle(
            "MetaStyle", parent=estilos["Normal"], fontSize=11, spaceAfter=4
        )
        estilo_aviso = ParagraphStyle(
            "AvisoStyle",
            parent=estilos["Normal"],
            fontSize=10,
            textColor=colors.HexColor("#8C1414"),
            spaceAfter=16,
        )

        historia.append(Paragraph(f"Manifesto de Carga — Rota {codigo_rota}", estilo_titulo))
        historia.append(
            Paragraph(
                f"<b>Placa:</b> {escape(transportador.placa)} — {escape(transportador.nome)} | "
                f"<b>Data:</b> {data_abertura.strftime('%d/%m/%Y')} | "
                f"<b>Paradas:</b> {len(resumo.liberadas)} | "
                f"<b>Peso total:</b> {resumo.peso_rota:,.0f} kg".replace(",", "."),
                estilo_meta,
            )
        )
        if resumo.capacidade.avaliavel:
            historia.append(
                Paragraph(
                    "<b>Capacidade do veículo:</b> "
                    f"{resumo.capacidade.capacidade_kg:,.0f} kg".replace(",", "."),
                    estilo_meta,
                )
            )
        historia.append(Spacer(1, 10))

        historia.append(_tabela_paradas(resumo.liberadas, estilos))

        if resumo.bloqueadas:
            historia.append(Spacer(1, 18))
            historia.append(
                Paragraph(
                    f"{len(resumo.bloqueadas)} parada(s) NÃO incluída(s) nesta rota "
                    "— NFe pendente de autorização no ERP:",
                    estilo_aviso,
                )
            )
            historia.append(_tabela_paradas(resumo.bloqueadas, estilos, mostrar_motivo=True))

        doc.build(historia)


def _tabela_paradas(paradas: tuple[Parada, ...], estilos, *, mostrar_motivo: bool = False) -> Table:
    estilo_cabecalho = ParagraphStyle(
        "TableHeader",
        parent=estilos["Normal"],
        fontSize=10,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )
    estilo_celula = ParagraphStyle("TableCell", parent=estilos["Normal"], fontSize=9)

    titulos = ["Seq", "Cliente", "Endereço", "Notas", "Peso (kg)"]
    larguras = [30, 130, 220, 45, 70]
    if mostrar_motivo:
        titulos.append("Motivo")
        larguras = [30, 110, 170, 40, 60, 100]

    linhas = [[Paragraph(t, estilo_cabecalho) for t in titulos]]
    for i, parada in enumerate(paradas, start=1):
        quantidade = str(parada.qtd_entregas) if parada.qtd_entregas > 1 else "1"
        linha = [
            Paragraph(str(i), estilo_celula),
            # Nome completo: o documento fica com o motorista, que precisa
            # reconhecer o cliente para confirmar a entrega no lugar certo.
            Paragraph(escape(parada.cliente_nome), estilo_celula),
            Paragraph(escape(parada.endereco), estilo_celula),
            Paragraph(quantidade, estilo_celula),
            Paragraph(f"{parada.peso_bruto:.2f}", estilo_celula),
        ]
        if mostrar_motivo:
            linha.append(Paragraph(escape(parada.motivo_bloqueio), estilo_celula))
        linhas.append(linha)

    tabela = Table(linhas, colWidths=larguras, repeatRows=1)
    tabela.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _COR_CABECALHO),
                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _COR_LINHA_ALTERNADA]),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return tabela


__all__ = ["ManifestoPdfGenerator"]
