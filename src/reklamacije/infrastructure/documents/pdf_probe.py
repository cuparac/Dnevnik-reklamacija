"""Probni PDF (Faza 1): provera ReportLab-a, Unicode fonta, latinice i ćirilice."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .fonts import find_unicode_font

SAMPLE_LATIN = "Šđčćž ŠĐČĆŽ – Potvrda o prijemu reklamacije"
SAMPLE_CYRILLIC = "Шђчћж ШЂЧЋЖ – Потврда о пријему рекламације"


def _register_fonts() -> tuple[str, str]:
    reg, bold = find_unicode_font()
    if "DR-Regular" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DR-Regular", str(reg)))
        pdfmetrics.registerFont(TTFont("DR-Bold", str(bold)))
    return "DR-Regular", "DR-Bold"


def create_probe_pdf(target: Path) -> Path:
    regular, bold = _register_fonts()
    title = ParagraphStyle("t", fontName=bold, fontSize=16, leading=20)
    body = ParagraphStyle("b", fontName=regular, fontSize=10.5, leading=14)
    doc = SimpleDocTemplate(
        str(target), pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
        title="Probni dokument – Dnevnik reklamacija", author="Dnevnik reklamacija",
    )
    data = [
        ["Polje", "Vrednost"],
        ["Datum", datetime.now().strftime("%d.%m.%Y")],
        ["Iznos", "12.345,67 RSD"],
        ["Latinica", SAMPLE_LATIN],
        ["Ćirilica", SAMPLE_CYRILLIC],
    ]
    table = Table(data, colWidths=[35 * mm, 135 * mm])
    table.setStyle(TableStyle([
        ("FONTNAME", (0, 0), (-1, -1), regular),
        ("FONTNAME", (0, 0), (-1, 0), bold),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#B8C2CC")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    doc.build([
        Paragraph("Dnevnik reklamacija – probni PDF", title),
        Spacer(1, 6 * mm),
        Paragraph(SAMPLE_LATIN, body),
        Paragraph(SAMPLE_CYRILLIC, body),
        Spacer(1, 6 * mm),
        table,
    ])
    return target
