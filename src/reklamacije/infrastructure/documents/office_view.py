"""Word (.docx) i Excel (.xlsx) kao jednostavan HTML za pregled priloga u programu (ADR-055).

Prikazuje se sadržaj, ne tačan izgled. Prilog je tuđ fajl: ništa se ne učitava sa interneta ni sa diska,
makroi i formule se ne izvršavaju, a preveliki fajl se odbija pre raspakivanja.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal
from html import escape
from typing import Any

MAX_XML = 30_000_000  # bajtova raspakovanog XML-a; više bi dugo zamrzlo prozor
MAX_PARTS = 5_000
MAX_ROWS, MAX_COLS, MAX_SHEETS = 300, 30, 20


class TooLarge(ValueError):
    pass


def office_kind(data: bytes) -> str | None:
    """``"word"``, ``"excel"`` ili ``None`` – po sadržaju arhive."""
    if not data.startswith(b"PK\x03\x04"):
        return None
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = set(z.namelist())
    except zipfile.BadZipFile:
        return None
    if "word/document.xml" in names:
        return "word"
    return "excel" if "xl/workbook.xml" in names else None


def _check_size(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts = z.infolist()
    if len(parts) > MAX_PARTS or sum(p.file_size for p in parts if p.filename.endswith((".xml", ".rels"))) > MAX_XML:
        raise TooLarge


def word_html(data: bytes, image: Callable[[bytes], str | None]) -> str:
    """``image`` dobija sadržaj slike i vraća adresu za prikaz, ili ``None`` ako slika ne može da se prikaže."""
    import mammoth

    _check_size(data)

    def picture(item: Any) -> dict[str, str]:
        try:
            with item.open() as f:
                src = image(f.read())
        except (ValueError, OSError, KeyError):  # slika van dokumenta (veza) se ne učitava
            src = None
        return {"src": src or ""}

    html: str = mammoth.convert_to_html(
        io.BytesIO(data), convert_image=mammoth.images.img_element(picture), include_embedded_style_map=False,
        external_file_access=False).value
    for a, b in (('<img src="" />', "<i>[slika]</i>"), ("<td><p>", "<td>"), ("</p></td>", "</td>")):  # bez praznog reda u ćeliji
        html = html.replace(a, b)
    return html.replace("<table>", '<table border="1" cellspacing="0" cellpadding="4">') or "<p><i>Dokument je prazan.</i></p>"


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Da" if value else "Ne"
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y" if value.time() == time() else "%d.%m.%Y %H:%M")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, (float, Decimal)):
        return f"{value:.10g}".replace(".", ",") if abs(value) < 1e10 else f"{value:.2f}".replace(".", ",")
    return escape(str(value)).replace("\n", "<br>")


def excel_html(data: bytes) -> list[tuple[str, str]]:
    """(naziv lista, HTML tabela) za svaki vidljiv list; formule kao poslednja izračunata vrednost."""
    from openpyxl import load_workbook

    _check_size(data)
    out: list[tuple[str, str]] = []
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible" or len(out) == MAX_SHEETS:
                continue
            ws.reset_dimensions()  # neki programi upišu pogrešnu veličinu lista
            rows, more = [], False
            for n, row in enumerate(ws.iter_rows(values_only=True)):
                if n == MAX_ROWS:
                    more = True
                    break
                more = more or any(v is not None for v in row[MAX_COLS:])
                rows.append([_cell(v) for v in row[:MAX_COLS]])
            while rows and not any(rows[-1]):
                rows.pop()
            width = max((n + 1 for r in rows for n, v in enumerate(r) if v), default=0)
            body = "".join("<tr>" + "".join(f"<td nowrap>{v or '&nbsp;'}</td>" for v in (r + [""] * width)[:width]) + "</tr>"
                           for r in rows)
            html = (f'<table border="1" cellspacing="0" cellpadding="4">{body}</table>' if body
                    else "<p><i>List je prazan.</i></p>")
            if more:
                html = (f"<p><i>Prikazano je prvih {MAX_ROWS} redova i {MAX_COLS} kolona. Ceo fajl otvorite u drugom "
                        f"programu.</i></p>{html}")
            out.append((ws.title, html))
    finally:
        wb.close()
    return out
