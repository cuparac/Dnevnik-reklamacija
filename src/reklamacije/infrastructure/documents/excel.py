"""Excel izvoz izveštaja (openpyxl): brojevi i datumi ostaju brojevi i datumi, ne tekst."""

from __future__ import annotations

import io
from datetime import date, datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from reklamacije.core.reports.model import KIND_DATE, KIND_DEC, KIND_INT, KIND_PCT, Report

DATE_FMT = "DD.MM.YYYY"
NAVY = "1F3A5F"
THIN = Side(style="thin", color="CBD5E1")


def render_xlsx(report: Report, issuer: str = "", now: datetime | None = None) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = report.title[:31] or "Izveštaj"
    ncols = max(len(report.columns), 1)
    ws.append([issuer])
    ws["A1"].font = Font(bold=True, size=12, color=NAVY)
    ws.append([report.title])
    ws["A2"].font = Font(bold=True, size=14, color=NAVY)
    ws.append([report.subtitle])
    ws["A3"].font = Font(italic=True, color="475569")
    for k, v in report.summary:
        ws.append([f"{k}: {v}"])
    head_row = ws.max_row + 2  # prazan red iznad zaglavlja tabele
    for i, col in enumerate(report.columns, start=1):
        cell = ws.cell(head_row, i, col.title)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
    data = list(report.rows) + ([report.totals] if report.totals else [])
    for r_i, row in enumerate(data, start=head_row + 1):
        for c_i, (value, col) in enumerate(zip(row, report.columns, strict=True), start=1):
            v: object = value
            if isinstance(v, datetime):
                v = v.date()
            if col.kind == KIND_PCT and isinstance(v, (int, float)):
                v = v / 100.0
            cell = ws.cell(r_i, c_i, str(v) if isinstance(v, str) else v)  # Raw → običan str
            cell.border = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            if col.kind == KIND_DATE and isinstance(v, date):
                cell.number_format = DATE_FMT
            elif col.kind == KIND_INT:
                cell.number_format = "#,##0"
            elif col.kind == KIND_DEC:
                cell.number_format = "#,##0.0"
            elif col.kind == KIND_PCT:
                cell.number_format = "0.0%"
    if report.totals:
        for c_i in range(1, ncols + 1):
            ws.cell(head_row + len(data), c_i).font = Font(bold=True)
    total_w = sum(c.width for c in report.columns) or 1
    for i, col in enumerate(report.columns, start=1):
        ws.column_dimensions[get_column_letter(i)].width = max(9, min(60, 110 * col.width / total_w))
    ws.freeze_panes = f"A{head_row + 1}"
    ws.auto_filter.ref = f"A{head_row}:{get_column_letter(ncols)}{head_row + len(report.rows)}"
    note_row = ws.max_row + 2
    for n in report.notes:
        ws.cell(note_row, 1, n).font = Font(italic=True, color="475569")
        note_row += 1
    ws.cell(note_row, 1, f"Izrađeno: {(now or datetime.now()):%d.%m.%Y %H:%M}").font = Font(size=8, color="475569")
    ws.page_setup.orientation = "landscape" if report.landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
