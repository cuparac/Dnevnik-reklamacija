from datetime import datetime

from openpyxl import load_workbook

from reklamacije.infrastructure.documents.excel_probe import DATE_FMT, RSD_FMT, create_probe_xlsx
from reklamacije.infrastructure.documents.pdf_probe import create_probe_pdf


def test_pdf_with_embedded_unicode_font(tmp_path):
    pdf = create_probe_pdf(tmp_path / "p.pdf").read_bytes()
    assert pdf.startswith(b"%PDF")
    assert b"/FontFile2" in pdf  # TTF je ugrađen -> š,đ,č,ć,ž i ćirilica se prikazuju


def test_excel_formats_and_cyrillic(tmp_path):
    wb = load_workbook(create_probe_xlsx(tmp_path / "p.xlsx"))
    ws = wb["Reklamacije"]
    assert ws["B2"].number_format == DATE_FMT
    assert isinstance(ws["B2"].value, datetime)
    assert ws["E2"].number_format == RSD_FMT
    assert ws["C3"].value == "Ђорђе Ђурђевић"
