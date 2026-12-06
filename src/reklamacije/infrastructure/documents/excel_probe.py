"""Probni Excel (Faza 1): formati datuma DD.MM.YYYY i iznosa u RSD."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

DATE_FMT = "DD.MM.YYYY"
RSD_FMT = '#,##0.00 "RSD"'


def create_probe_xlsx(target: Path) -> Path:
    wb = Workbook()
    ws = wb.worksheets[0]  # "active" je u tipovima Optional
    ws.title = "Reklamacije"
    headers = ["Broj", "Datum prijema", "Kupac", "Artikal", "Iznos"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F3A5F")
    rows = [
        ("LES-2026-0001", date(2026, 12, 1), "Petar Petrović", "Usisivač", 12345.67),
        ("NIS-2026-0001", date(2026, 12, 2), "Ђорђе Ђурђевић", "Фрижидер", 54999.00),
    ]
    for r in rows:
        ws.append(list(r))
    for row in ws.iter_rows(min_row=2):
        row[1].number_format = DATE_FMT
        row[4].number_format = RSD_FMT
    for col, width in zip("ABCDE", (16, 14, 22, 18, 16)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "A2"
    wb.save(target)
    return target
