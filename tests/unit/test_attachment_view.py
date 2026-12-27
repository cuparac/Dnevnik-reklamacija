"""Pregled priloga u programu (ADR-055)."""

import io
import struct

import pytest

wx = pytest.importorskip("wx")

from reklamacije.apps.desktop import attachment_view as av  # noqa: E402
from reklamacije.apps.desktop.attachment_view import AttachmentView, kind_of, previewable, source_pixels  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return wx.App.Get() or wx.App()


@pytest.fixture
def view(app):
    frame = wx.Frame(None, size=wx.Size(600, 500))
    v = AttachmentView(frame)
    v.SetSize(600, 460)
    yield v
    frame.Destroy()


def image(kind: int, w: int = 300, h: int = 200) -> bytes:
    buf = io.BytesIO()
    wx.Image(w, h).SaveFile(buf, kind)
    return buf.getvalue()


def pdf(pages: int) -> bytes:
    from reportlab.pdfgen.canvas import Canvas

    buf = io.BytesIO()
    c = Canvas(buf)
    for i in range(pages):
        c.drawString(100, 700, f"Strana {i + 1}")
        c.showPage()
    c.save()
    return buf.getvalue()


def test_images_and_pdf_are_shown(view):
    for kind in (wx.BITMAP_TYPE_JPEG, wx.BITMAP_TYPE_PNG, wx.BITMAP_TYPE_BMP):
        assert view.show(image(kind)) and view.scroll.IsShown() and not view.pages.IsShown()
    assert view.show(pdf(3)) and view.pages.IsShown() and "1" in view.pages.GetLabel()
    view._turn(1)
    view._turn(1)
    view._turn(1)  # posle poslednje strane ostaje na njoj
    assert view.page == 2 and not view.next.IsEnabled()
    assert view.show(pdf(1)) and view.page == 0 and not view.pages.IsShown()


def test_zoom_stays_in_limits(view):
    assert view.show(image(wx.BITMAP_TYPE_JPEG, 3000, 2000))
    whole = view.picture.GetSize().width
    assert whole <= 600 and not view.minus.IsEnabled()
    for _ in range(10):
        view._zoom(1)
    assert view.picture.GetSize().width > whole and not view.plus.IsEnabled()
    view._zoom(-10)
    assert view.zoom == 0 and view.picture.GetSize().width == whole


@pytest.mark.parametrize("data", [b"", b"obican tekst", b"PK\x03\x04 docx", b"\xff\xd8\xff osteceno", b"%PDF-1.4 osteceno",
                                  b"\x89PNG\r\n\x1a\n"])
def test_unreadable_file_shows_message_not_error(view, data):
    assert view.show(image(wx.BITMAP_TYPE_PNG))
    assert not view.show(data)
    assert view.message.IsShown() and view.message.GetLabel() and not view.scroll.IsShown()


def test_huge_picture_is_refused_before_loading(view, monkeypatch):
    big = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 30000, 30000) + b"\x08\x02\0\0\0"
    assert source_pixels(big) == 900_000_000
    monkeypatch.setattr(av, "load_image", lambda _d: pytest.fail("ne sme da se učita"))
    assert not view.show(big)


def test_kind_by_content_and_name():
    assert kind_of(b"%PDF-1.7") == "pdf" and kind_of(b"MZ\x90") is None
    assert previewable("Slika.JPG") and previewable("racun.pdf")
    assert previewable("nalaz.docx") and previewable("cene.xlsx") and not previewable("stari.doc") and not previewable("slika.heic") and not previewable("bez-nastavka")


def docx(body: str, extra: dict[str, bytes] | None = None, rels: str = "") -> bytes:
    import zipfile

    buf = io.BytesIO()
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
          'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
          'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
    pkg = "http://schemas.openxmlformats.org/package/2006"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'<Types xmlns="{pkg}/content-types"><Default Extension="png" ContentType="image/png"/></Types>')
        z.writestr("word/document.xml", f"<w:document {ns}><w:body>{body}</w:body></w:document>")
        z.writestr("word/_rels/document.xml.rels", f'<Relationships xmlns="{pkg}/relationships">{rels}</Relationships>')
        for name, content in (extra or {}).items():
            z.writestr(name, content)
    return buf.getvalue()


def par(text: str) -> str:
    return f"<w:p><w:r><w:t>{text}</w:t></w:r></w:p>"


def pic(attr: str) -> str:
    return (f"<w:p><w:r><w:drawing><wp:inline><a:graphic><a:graphicData><pic:pic><pic:blipFill><a:blip {attr}/></pic:blipFill>"
            "</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>")


def rel(target: str, mode: str = "") -> str:
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
    return f'<Relationship Id="r1" Type="{kind}" Target="{target}"{mode}/>'


def test_word_shows_text_table_and_picture(view):
    table = f"<w:tbl><w:tr><w:tc>{par('Grejač')}</w:tc><w:tc>{par('neispravan')}</w:tc></w:tr></w:tbl>"
    data = docx(par("Nalaz servisa: čćžšđ &lt;b&gt;") + table + pic('r:embed="r1"'),
                {"word/media/s.png": image(wx.BITMAP_TYPE_PNG, 1200, 300)}, rel("media/s.png"))
    assert view.show(data) and view.html.IsShown() and not view.scroll.IsShown() and not view.pages.IsShown()
    text = view.html.ToText()
    assert "Nalaz servisa: čćžšđ <b>" in text and "Grejač" in text and "neispravan" in text
    assert len(view.memory.names) == 1
    view._zoom(2)
    assert "Grejač" in view.html.ToText()
    view.clear()
    assert view.memory.names == []


def test_word_never_reaches_outside_the_document(view, monkeypatch):
    import urllib.request

    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: pytest.fail("ne sme na internet"))
    for target in ("http://primer.invalid/s.png", "file:///etc/hosts", "/etc/hosts"):
        data = docx(par("Tekst") + pic('r:link="r1"'), rels=rel(target, ' TargetMode="External"'))
        assert view.show(data) and "Tekst" in view.html.ToText() and view.memory.names == []


def test_excel_shows_every_visible_sheet(view):
    from datetime import date

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.create_sheet("Cene", 0)
    wb.remove(wb["Sheet"])
    ws.append(["Artikal <x>", "Cena", "Datum", None])
    ws.append(["Čajnik", 1234.5, date(2026, 12, 27), None])
    wb.create_sheet("Sakriven").sheet_state = "hidden"
    big = wb.create_sheet("Dugačak")
    for i in range(400):
        big.append([i])
    buf = io.BytesIO()
    wb.save(buf)
    assert view.show(buf.getvalue()) and view.count == 2 and "Cene" in view.pages.GetLabel()
    text = view.html.ToText()
    assert "Artikal <x>" in text and "1234,5" in text and "27.12.2026" in text
    view._turn(1)
    assert "Dugačak" in view.pages.GetLabel() and "prvih 300" in view.html.ToText()


def test_oversized_archive_is_refused(view, monkeypatch):
    import reklamacije.infrastructure.documents.office_view as office

    monkeypatch.setattr(office, "MAX_XML", 1000)
    assert not view.show(docx(par("x" * 5000))) and "prevelik" in view.message.GetLabel()
