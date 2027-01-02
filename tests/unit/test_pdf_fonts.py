"""Dva korisnika istovremeno prave prvi PDF posle pokretanja servera: font mora biti spreman za oba."""

from __future__ import annotations

import subprocess
import sys

COLORS = """
from reportlab.lib import colors
from reklamacije.infrastructure.documents import pdf
pdf._fonts()
assert colors._namedColors and "black" in colors._namedColors
"""
CODE = """
import threading, time
from reportlab.lib.fonts import ps2tt
from reklamacije.infrastructure.documents import pdf
real, halfway = pdf.pdfmetrics.registerFont, threading.Event()
def slow(font):
    real(font)
    halfway.set()  # običan font je prijavljen, podebljan još nije
    time.sleep(0.2)
pdf.pdfmetrics.registerFont = slow
first = threading.Thread(target=pdf._fonts)
first.start()
halfway.wait(5)
pdf._fonts()
ps2tt(pdf.BOLD)
first.join()
"""


def test_first_pdf_from_several_threads():
    r = subprocess.run([sys.executable, "-c", CODE], capture_output=True, text=True, timeout=60)  # nov proces: font još nije učitan
    assert r.returncode == 0, r.stderr[-800:]


def test_color_list_is_ready_before_the_first_pdf():
    r = subprocess.run([sys.executable, "-c", COLORS], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-800:]


def test_very_long_field_continues_on_next_page():
    from reklamacije.core.documents.model import Document, Fields
    from reklamacije.infrastructure.documents.pdf import render_pdf

    doc = Document(kind="proba", title="Proba", blocks=(Fields((("Napomena", "duga napomena " * 1500),)),))  # 21.000 znakova
    assert render_pdf(doc).startswith(b"%PDF")


def test_many_short_lines_continue_on_next_page():
    from reklamacije.core.documents.model import Document, Fields, Table
    from reklamacije.infrastructure.documents.pdf import render_pdf

    text = "\n".join(["1234"] * 70)  # samo 349 znakova, a više od strane
    for block in (Fields((("Opis", text),)), Table(("Artikal", "Opis"), (("x", text),))):
        assert render_pdf(Document(kind="proba", title="Proba", blocks=(block,))).startswith(b"%PDF")
