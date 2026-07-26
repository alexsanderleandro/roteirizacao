from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.domain.entities import EntregaERP


class ManifestoPdfGenerator:
    """Gera o documento PDF de manifesto de carga para o motorista (Fase 5)."""

    @staticmethod
    def gerar_manifesto(caminho_arquivo: str, placa: str, entregas: list[EntregaERP]):
        doc = SimpleDocTemplate(
            caminho_arquivo,
            pagesize=letter,
            rightMargin=30,
            leftMargin=30,
            topMargin=30,
            bottomMargin=30,
        )
        story = []
        styles = getSampleStyleSheet()

        # Estilos Customizados
        title_style = ParagraphStyle(
            "TitleStyle",
            parent=styles["Heading1"],
            fontSize=18,
            textColor=colors.HexColor("#1A365D"),
            spaceAfter=12,
        )
        meta_style = ParagraphStyle(
            "MetaStyle", parent=styles["Normal"], fontSize=11, spaceAfter=20
        )
        table_header_style = ParagraphStyle(
            "TableHeader",
            parent=styles["Normal"],
            fontSize=10,
            textColor=colors.white,
            fontName="Helvetica-Bold",
        )
        table_cell_style = ParagraphStyle("TableCell", parent=styles["Normal"], fontSize=9)

        # Cabeçalho do Manifesto
        story.append(Paragraph("Manifesto de Carga - Roteiro de Entregas", title_style))
        story.append(
            Paragraph(
                f"<b>Placa do Veículo:</b> {placa} | <b>Total de Paradas:</b> {len(entregas)}",
                meta_style,
            )
        )
        story.append(Spacer(1, 10))

        # Tabela de Entregas
        dados_tabela = [
            [
                Paragraph("Seq", table_header_style),
                Paragraph("Nota", table_header_style),
                Paragraph("Cliente", table_header_style),
                Paragraph("Endereço", table_header_style),
                Paragraph("Peso (kg)", table_header_style),
            ]
        ]

        for e in entregas:
            dados_tabela.append(
                [
                    Paragraph(str(e.sequencia), table_cell_style),
                    Paragraph(e.numero_nota, table_cell_style),
                    Paragraph(
                        e.cliente_nome[:25], table_cell_style
                    ),  # Mascaramento simples / limite de tamanho LGPD
                    Paragraph(f"{e.endereco}, {e.numero_end} - {e.bairro}", table_cell_style),
                    Paragraph(f"{e.peso_bruto:.2f}", table_cell_style),
                ]
            )

        col_widths = [30, 50, 130, 260, 60]
        tabela = Table(dados_tabela, colWidths=col_widths, repeatRows=1)
        tabela.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1A365D")),
                    ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                    ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#F7FAFC")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )

        story.append(tabela)
        doc.build(story)
