"""PDF prikaz dokumenta (``core.documents.model.Document``) – ReportLab i ugrađeni Noto Sans.

Isti izgled na svih 5 platformi: koristi se samo font upakovan uz aplikaciju (ADR-013).
"""

from __future__ import annotations

import io
import threading
from datetime import datetime
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    CondPageBreak, Flowable, Image, KeepTogether, SimpleDocTemplate, Spacer,
)
from reportlab.platypus import Paragraph as RLParagraph
from reportlab.platypus import Table as RLTable
from reportlab.platypus import TableStyle

from reklamacije.core.documents.model import (
    Document, Fields, Heading, Paragraph, Party, Signatures, Table,
)

from .fonts import find_unicode_font
from .logo import logo_size, prepare_logo

NAVY = colors.HexColor("#1F3A5F")
MUTED = colors.HexColor("#475569")
LINE = colors.HexColor("#CBD5E1")
ZEBRA = colors.HexColor("#F1F5F9")
BOX = colors.HexColor("#F8FAFC")
REG, BOLD = "DR-Regular", "DR-Bold"


_font_lock = threading.Lock()
_fonts_ready = False


def _fonts() -> None:
    """Server pravi PDF u više niti: niko ne sme da nastavi dok nije prijavljena i porodica (podebljano)."""
    global _fonts_ready
    with _font_lock:
        if _fonts_ready:
            return
        reg, bold = find_unicode_font()
        pdfmetrics.registerFont(TTFont(REG, str(reg)))
        pdfmetrics.registerFont(TTFont(BOLD, str(bold)))
        pdfmetrics.registerFontFamily(REG, normal=REG, bold=BOLD, italic=REG, boldItalic=BOLD)
        colors.getAllNamedColors()  # ReportLab spisak boja puni pri prvoj upotrebi, a druga nit bi videla nepotpun
        _fonts_ready = True


def _styles(size: float = 9.5, accent: colors.Color = NAVY) -> dict[str, ParagraphStyle]:
    """Stilovi teksta; ``size`` i ``accent`` dolaze iz šablona pravnog lica (ADR-025), ostalo se skalira."""
    k = size / 9.5
    base = ParagraphStyle("base", fontName=REG, fontSize=size, leading=13 * k)
    return {
        "body": ParagraphStyle("body", parent=base, alignment=TA_JUSTIFY, spaceAfter=4),
        "bold": ParagraphStyle("bold", parent=base, fontName=BOLD, spaceAfter=4),
        "small": ParagraphStyle("small", parent=base, fontSize=8 * k, leading=10.5 * k, textColor=MUTED),
        "issuer": ParagraphStyle("issuer", parent=base, fontName=BOLD, fontSize=12.5 * k, leading=15 * k, textColor=accent),
        "party_title": ParagraphStyle("pt", parent=base, fontName=BOLD, fontSize=9 * k, leading=12 * k),
        "title": ParagraphStyle("title", parent=base, fontName=BOLD, fontSize=15 * k, leading=19 * k,
                                alignment=TA_CENTER, textColor=accent, spaceBefore=6),
        "subtitle": ParagraphStyle("sub", parent=base, fontSize=10 * k, alignment=TA_CENTER, textColor=MUTED,
                                   spaceAfter=8),
        "right": ParagraphStyle("right", parent=base, alignment=TA_RIGHT),
        "heading": ParagraphStyle("h", parent=base, fontName=BOLD, fontSize=10.5 * k, leading=14 * k, textColor=accent,
                                  spaceBefore=8, spaceAfter=3),
        "cell": ParagraphStyle("cell", parent=base, fontSize=8.5 * k, leading=11 * k),
        "cell_r": ParagraphStyle("cell_r", parent=base, fontSize=8.5 * k, leading=11 * k, alignment=TA_RIGHT),
        "head": ParagraphStyle("head", parent=base, fontName=BOLD, fontSize=8.5 * k, leading=11 * k, textColor=colors.white),
        "cell_s": ParagraphStyle("cell_s", parent=base, fontSize=7 * k, leading=9 * k),
        "cell_s_r": ParagraphStyle("cell_s_r", parent=base, fontSize=7 * k, leading=9 * k, alignment=TA_RIGHT),
        "head_s": ParagraphStyle("head_s", parent=base, fontName=BOLD, fontSize=7 * k, leading=9 * k, textColor=colors.white),
        "bold_s": ParagraphStyle("bold_s", parent=base, fontName=BOLD, fontSize=7 * k, leading=9 * k),
        "label": ParagraphStyle("label", parent=base, fontName=BOLD, fontSize=9 * k, textColor=MUTED),
    }


def _p(text: str, style: ParagraphStyle) -> RLParagraph:
    return RLParagraph(escape(str(text)).replace("\n", "<br/>"), style)


class _NumberedCanvas(Canvas):
    """Podnožje „Strana X od Y“ – broj strana je poznat tek na kraju."""

    def __init__(self, *args, doc_info: tuple[Document, str], **kwargs) -> None:  # noqa: ANN002, ANN003
        super().__init__(*args, **kwargs)
        self._pages: list[dict] = []  # type: ignore[type-arg]
        self._dr_doc, self._stamp = doc_info

    def showPage(self) -> None:  # noqa: N802 – ReportLab API
        self._pages.append(dict(self.__dict__))
        getattr(self, "_startPage")()  # standardni ReportLab recept za „Strana X od Y“

    def save(self) -> None:
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total: int) -> None:
        w, _h = getattr(self, "_pagesize")
        page, of, made = self._dr_doc.page_labels
        issuer = self._dr_doc.issuer.title if self._dr_doc.issuer else ""
        self.setStrokeColor(LINE)
        self.line(15 * mm, 12 * mm, w - 15 * mm, 12 * mm)
        self.setFont(REG, 7.5)
        self.setFillColor(MUTED)
        left = " · ".join(x for x in (issuer, self._dr_doc.footer) if x)
        self.drawString(15 * mm, 8 * mm, left[:120])
        self.drawCentredString(w / 2, 4.5 * mm, f"{made}: {self._stamp}")
        self.drawRightString(w - 15 * mm, 8 * mm, f"{page} {self.getPageNumber()} {of} {total}")


def _party(party: Party, st: dict[str, ParagraphStyle], title_style: str = "party_title") -> list[Flowable]:
    out: list[Flowable] = [_p(party.title, st[title_style])]
    out += [_p(line, st["small"]) for line in party.lines]
    return out


def _header(doc: Document, st: dict[str, ParagraphStyle], width: float) -> list[Flowable]:
    left: list[Flowable] = []
    if doc.issuer:
        left = _party(doc.issuer, st, "issuer")
    right = _party(doc.store, st) if doc.store else []
    logo: Image | None = None
    logo_w = 0.0
    if doc.logo and doc.logo_position != "bez":
        try:
            data, iw, ih = prepare_logo(doc.logo)
            w_mm, h_mm = logo_size(iw, ih, doc.logo_height_mm)
            logo_w = w_mm * mm
            logo = Image(io.BytesIO(data), width=logo_w, height=h_mm * mm)
        except Exception:  # noqa: BLE001 – neispravna slika ne sme da spreči dokument
            logo = None
    rest = width - (logo_w + 4 * mm if logo else 0)
    cells: list[object] = [left, right]
    widths: list[float] = [rest * 0.58, rest * 0.42]
    if logo is not None and doc.logo_position == "desno":
        cells, widths = [*cells, logo], [*widths, logo_w + 4 * mm]
    elif logo is not None:
        cells, widths = [logo, *cells], [logo_w + 4 * mm, *widths]
    t = RLTable([cells], colWidths=widths)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
             ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.HexColor(doc.accent)),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]
    if logo is not None:
        col = -1 if doc.logo_position == "desno" else 0
        style += [("VALIGN", (col, 0), (col, 0), "MIDDLE"), ("ALIGN", (col, 0), (col, 0), "RIGHT" if col else "LEFT")]
    t.setStyle(TableStyle(style))
    out: list[Flowable] = [t]
    if doc.header_note:
        out.append(_p(doc.header_note, st["small"]))
    return [*out, Spacer(1, 4 * mm)]


def _long(*values: object) -> bool:
    """Red koji može da bude duži od strane (dug tekst ili mnogo kratkih redova, npr. 100 serijskih brojeva) nastavlja se na
    sledećoj; kratki ostaju celi."""
    return any(len(s) + 50 * s.count("\n") > 500 for s in map(str, values))


def _fields(block: Fields, st: dict[str, ParagraphStyle], width: float) -> Flowable | None:
    rows = [[_p(k, st["label"]), _p(v, st["cell"])] for k, v in block.visible()]
    if not rows:
        return None
    t = RLTable(rows, colWidths=[width * 0.32, width * 0.68], splitInRow=int(_long(*(v for _k, v in block.visible()))))
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                           ("LEFTPADDING", (0, 0), (-1, -1), 2)]))
    return t


CELL_PAD = 12.5  # levi + desni razmak ćelije (ReportLab podrazumevano po 6 pt) + zaokruživanje
CELL_PAD_S = 5.0  # široke tabele: po 2,25 pt sa svake strane


def _column_widths(block: Table, width: float, cell: ParagraphStyle, head: ParagraphStyle,
                   pad: float = CELL_PAD) -> list[float]:
    """Relativne širine, ali nijedna reč (datum, broj, „Prihvaćena“) ne sme da se prelomi."""
    rel = block.widths or tuple(1.0 for _ in block.columns)
    widths = [width * r / sum(rel) for r in rel]
    need = []
    for i, title in enumerate(block.columns):
        words = [(w, head) for w in title.split()]
        for row in (*block.rows, *([block.totals] if block.totals else [])):
            words += [(w, cell) for w in str(row[i]).split()]
        need.append(max((pdfmetrics.stringWidth(w, stl.fontName, stl.fontSize) for w, stl in words), default=0)
                    + pad)
    if sum(need) >= width:  # ne može sve da stane – zadržava srazmerne širine
        return widths
    for _ in range(len(widths)):
        short = [i for i, w in enumerate(widths) if w < need[i] - 0.01]
        if not short:
            break
        extra = sum(need[i] - widths[i] for i in short)
        for i in short:
            widths[i] = need[i]
        donors = [i for i in range(len(widths)) if i not in short and widths[i] > need[i]]
        spare = sum(widths[i] - need[i] for i in donors)
        if spare <= 0:
            break
        for i in donors:
            widths[i] -= extra * (widths[i] - need[i]) / spare
    return widths


def _table(block: Table, st: dict[str, ParagraphStyle], width: float, accent: colors.Color = NAVY) -> Flowable:
    sfx = "_s" if len(block.columns) > 9 else ""  # široke tabele (evidencija) – sitniji font
    cell, cell_r, head, bold = st["cell" + sfx], st["cell_r" if not sfx else "cell_s_r"], st["head" + sfx], st["bold" + sfx]
    widths = _column_widths(block, width, cell, head, CELL_PAD_S if sfx else CELL_PAD)
    data = [[_p(c, head) for c in block.columns]]
    for row in block.rows:
        data.append([_p(v, cell_r if i in block.right else cell) for i, v in enumerate(row)])
    if block.totals:
        data.append([_p(v, cell_r if i in block.right else bold) for i, v in enumerate(block.totals)])
    if len(data) == 1:
        data.append([_p("–", st["cell"])] + [_p("", st["cell"]) for _ in block.columns[1:]])
    t = RLTable(data, colWidths=widths, repeatRows=1, splitInRow=int(_long(*(v for row in block.rows for v in row))))
    style = [("BACKGROUND", (0, 0), (-1, 0), accent), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("GRID", (0, 0), (-1, -1), 0.4, LINE), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5)]
    if sfx:
        style += [("LEFTPADDING", (0, 0), (-1, -1), 2.25), ("RIGHTPADDING", (0, 0), (-1, -1), 2.25)]
    for i in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    if block.totals:
        style.append(("LINEABOVE", (0, -1), (-1, -1), 1, accent))
    t.setStyle(TableStyle(style))
    return t


def _signatures(block: Signatures, st: dict[str, ParagraphStyle], width: float) -> Flowable:
    n = len(block.labels)
    cells = [[_p("", st["cell"]) for _ in block.labels], [_p(lbl, st["small"]) for lbl in block.labels]]
    t = RLTable(cells, colWidths=[width / n] * n, rowHeights=[16 * mm, None])
    t.setStyle(TableStyle([("LINEABOVE", (0, 1), (-1, 1), 0.6, colors.black),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8)]))
    return KeepTogether([Spacer(1, 8 * mm), t])


def render_pdf(doc: Document, now: datetime | None = None) -> bytes:
    """Vraća PDF kao bajtove (bez upisa na disk – kopija se čuva šifrovana)."""
    _fonts()
    accent = colors.HexColor(doc.accent)
    st = _styles(doc.font_size, accent)
    pagesize = landscape(A4) if doc.landscape else A4
    buf = io.BytesIO()
    margin = 15 * mm
    tpl = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin,
                            topMargin=13 * mm, bottomMargin=18 * mm, title=doc.title,
                            author=doc.issuer.title if doc.issuer else "", creator="Dnevnik reklamacija")
    width = pagesize[0] - 2 * margin
    story: list[Flowable] = _header(doc, st, width)
    if doc.place_date:
        story.append(_p(doc.place_date, st["right"]))
    story.append(_p(doc.title, st["title"]))
    if doc.subtitle:
        story.append(_p(doc.subtitle, st["subtitle"]))
    if doc.recipient:
        box = RLTable([[_party(doc.recipient, st)]], colWidths=[width * 0.55])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), BOX), ("BOX", (0, 0), (-1, -1), 0.5, LINE),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 4),
                                 ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
        box.hAlign = "LEFT"
        story += [box, Spacer(1, 4 * mm)]
    for block in doc.blocks:
        if isinstance(block, Heading):
            story += [CondPageBreak(25 * mm), _p(block.text, st["heading"])]
        elif isinstance(block, Paragraph):
            story.append(_p(block.text, st["small" if block.small else "bold" if block.bold else "body"]))
        elif isinstance(block, Fields):
            f = _fields(block, st, width)
            if f is not None:
                story += [f, Spacer(1, 2 * mm)]
        elif isinstance(block, Table):
            story += [_table(block, st, width, accent), Spacer(1, 2 * mm)]
        elif isinstance(block, Signatures):
            story.append(_signatures(block, st, width))
    stamp = (now or datetime.now()).strftime("%d.%m.%Y %H:%M")
    tpl.build(story, canvasmaker=lambda *a, **k: _NumberedCanvas(*a, doc_info=(doc, stamp), **k))
    return buf.getvalue()
