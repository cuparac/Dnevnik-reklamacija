"""PDF uputstava po radnom mestu iz docs/uputstva/*.md → uputstva-pdf/.

Pokretanje:  uv run python docs/uputstva/alat/pdf.py
Podržan je samo deo Markdown-a koji uputstva koriste: naslovi, pasusi, liste (dva nivoa), tabele i slike.
"""

from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    CondPageBreak, Flowable, Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

ROOT = Path(__file__).resolve().parents[3]
SRC, OUT = ROOT / "docs" / "uputstva", ROOT / "uputstva-pdf"
FONTS = ROOT / "src" / "reklamacije" / "assets" / "fonts"
NAVY, GREY = colors.HexColor("#1f3a5f"), colors.HexColor("#56657a")
WIDTH = A4[0] - 36 * mm
PX = 0.3  # tačaka po pikselu slike (slike su u dvostrukoj rezoluciji)
MAX_H = 112 * mm

BODY = ParagraphStyle("b", fontName="Noto", fontSize=10, leading=14.5, spaceAfter=5)
H1 = ParagraphStyle("h1", BODY, fontName="NotoB", fontSize=17, leading=22, textColor=NAVY, spaceAfter=8, keepWithNext=1)
H2 = ParagraphStyle("h2", BODY, fontName="NotoB", fontSize=13, leading=17, textColor=NAVY, spaceBefore=10, spaceAfter=5, keepWithNext=1)
LEAD = ParagraphStyle("lead", BODY, keepWithNext=1)  # kratak uvod ostaje uz svoju sliku
CAPTION = ParagraphStyle("c", BODY, fontSize=8.5, leading=11, textColor=GREY, alignment=1, spaceBefore=3, spaceAfter=10)
CELL = ParagraphStyle("t", BODY, fontSize=9, leading=12, spaceAfter=0)
LISTS = [ParagraphStyle(f"l{n}", BODY, leftIndent=14 + 14 * n, bulletIndent=2 + 14 * n, spaceAfter=3) for n in (0, 1)]


def inline(text: str) -> str:
    out = escape(" ".join(text.split())).replace("✅", "da").replace("→", "›")
    out = re.sub(r"\*\*(.+?)\*\*", r'<font name="NotoB">\1</font>', out)
    return re.sub(r"`(.+?)`", r'<font color="#8a1c2b">\1</font>', out)


def picture(caption: str, path: Path) -> Flowable:
    w, h = ImageReader(str(path)).getSize()
    k = min(PX, WIDTH / w, MAX_H / h)
    img = Image(str(path), w * k, h * k)
    frame = Table([[img]], colWidths=[w * k], style=TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#b8c2cf")), *[(f"{s}PADDING", (0, 0), (-1, -1), 0)
                                                                   for s in ("LEFT", "RIGHT", "TOP", "BOTTOM")]]))
    return KeepTogether([Spacer(1, 4), frame, Paragraph(inline(caption), CAPTION)])


def table(lines: list[str]) -> Table:
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    rows = [rows[0], *rows[2:]]
    n = len(rows[0])
    first = 0.5 if n > 2 else 0.3
    widths = [WIDTH * first] + [WIDTH * (1 - first) / (n - 1)] * (n - 1)
    cells = [[Paragraph(f'<font name="NotoB">{inline(c)}</font>' if not i else inline(c), CELL) for c in r]
             for i, r in enumerate(rows)]
    return Table(cells, colWidths=widths, repeatRows=1, spaceBefore=4, spaceAfter=8, style=TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8edf4")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c3ccd8"))]))


def parse(md: str) -> list[Flowable]:
    story: list[Flowable] = []
    block: list[str] = []
    style, bullet = BODY, ""

    def flush() -> None:
        nonlocal block, style, bullet
        if block:
            story.append(Paragraph(inline(" ".join(block)), style, bulletText=bullet or None))
        block, style, bullet = [], BODY, ""

    lines = md.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        item = re.match(r"( *)(-|\d+\.) +(.*)", ln)
        image = re.match(r"!\[(.*)\]\((.*)\)", ln)
        if not ln.strip():
            if not bullet and i + 1 < len(lines) and lines[i + 1].startswith("![") and len(" ".join(block)) < 160:
                style = LEAD
            flush()
        elif ln.startswith("#"):
            flush()
            if ln.startswith("## "):
                story.append(CondPageBreak(35 * mm))
            story.append(Paragraph(inline(ln.lstrip("# ")), H1 if ln.startswith("# ") else H2))
        elif image:
            flush()
            story.append(picture(image[1], SRC / image[2]))
        elif ln.startswith("|"):
            flush()
            end = next((j for j in range(i, len(lines)) if not lines[j].startswith("|")), len(lines))
            story.append(table(lines[i:end]))
            i = end
            continue
        elif item:
            flush()
            style, bullet = LISTS[1 if item[1] else 0], "•" if item[2] == "-" else item[2]
            block = [item[3]]
        else:
            block.append(ln.strip())
        i += 1
    flush()
    return glue(story)


def glue(story: list[Flowable]) -> list[Flowable]:
    """Naslov i kratak uvod idu na istu stranu sa slikom (reportlab to ne radi za KeepTogether)."""
    out: list[Flowable] = []
    for f in story:
        if isinstance(f, KeepTogether):
            head: list[Flowable] = []
            while out and isinstance(out[-1], Paragraph) and out[-1].style in (H2, LEAD):
                head.insert(0, out.pop())
            f = KeepTogether([*head, *f._content])
        out.append(f)
    return out


def main() -> None:
    pdfmetrics.registerFont(TTFont("Noto", str(FONTS / "NotoSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("NotoB", str(FONTS / "NotoSans-Bold.ttf")))
    OUT.mkdir(exist_ok=True)

    def footer(canvas, doc) -> None:  # noqa: ANN001
        canvas.setFont("Noto", 8)
        canvas.setFillColor(GREY)
        canvas.drawString(18 * mm, 10 * mm, "Dnevnik reklamacija – uputstvo")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"strana {doc.page}")

    for src in sorted(SRC.glob("[0-9]-*.md")):
        md = src.read_text(encoding="utf-8")
        doc = SimpleDocTemplate(str(OUT / f"{src.stem}.pdf"), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                                topMargin=16 * mm, bottomMargin=18 * mm, title=md.splitlines()[0].lstrip("# "),
                                author="Dnevnik reklamacija")
        doc.build(parse(md), onFirstPage=footer, onLaterPages=footer)
        print(f"{src.stem}.pdf: {doc.page} str.")


if __name__ == "__main__":
    main()
