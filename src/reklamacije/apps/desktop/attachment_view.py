"""Pregled priloga u programu: slike, PDF, Word i Excel (ADR-055). Ostali fajlovi se otvaraju u drugom programu.

Vrsta se određuje po sadržaju, ne po nazivu fajla. Ništa se ne upisuje na disk.
"""

from __future__ import annotations

import io
import itertools
import logging
import struct
from pathlib import PurePath

import pypdfium2 as pdfium
import wx
import wx.html

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.pdf_preview import page_bitmap
from reklamacije.apps.desktop.photos import _upright, jpeg_orientation
from reklamacije.apps.desktop.widgets import button, place_dialog
from reklamacije.infrastructure.documents.office_view import TooLarge, excel_html, office_kind, word_html

log = logging.getLogger(__name__)

EXTENSIONS = {".jpg", ".jpeg", ".jfif", ".png", ".gif", ".bmp", ".pdf", ".docx", ".docm", ".xlsx", ".xlsm"}
MAX_SOURCE = 60_000_000   # piksela; veća slika bi na 32-bitnom računaru potrošila memoriju
MAX_SHOWN = 24_000_000    # piksela na ekranu pri najvećem uvećanju
DECODE_PX = 4000          # veća fotografija se učitava umanjena
WORD_IMAGE_PX = 640       # slika u Word dokumentu
FONTS = (12, 14, 17, 21, 26, 32)  # veličina slova Word/Excel prikaza, uz ZOOMS
ZOOMS = (1.0, 1.5, 2.0, 3.0, 4.0, 6.0)  # 1.0 = cela slika staje u prostor

NOT_SHOWN = "Ovaj fajl ne može da se prikaže u programu. Kliknite „Otvori u drugom programu“."
VIDEO_NOTE = "Video snimak. Kliknite „Otvori u drugom programu“ da ga pustite."
BROKEN = "Prilog ne može da se prikaže (oštećen ili zaštićen lozinkom). Probajte „Otvori u drugom programu“."
TOO_BIG = "Prilog je prevelik za prikaz u programu. Kliknite „Otvori u drugom programu“."


def previewable(filename: str) -> bool:
    """Po nazivu – da se fajl koji ne može da se prikaže ne preuzima sa servera bez potrebe."""
    return PurePath(filename).suffix.lower() in EXTENSIONS


def kind_of(data: bytes) -> str | None:
    """``"pdf"``, ``"slika"``, ``"word"``, ``"excel"`` ili ``None`` – po sadržaju."""
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"BM")):
        return "slika"
    return office_kind(data)


def source_pixels(data: bytes) -> int:
    """Broj piksela iz zaglavlja PNG/GIF/BMP, pre učitavanja (JPEG se učitava umanjen, pa vraća 0)."""
    try:
        if data.startswith(b"\x89PNG"):
            w, h = struct.unpack(">II", data[16:24])
        elif data.startswith(b"GIF8"):
            w, h = struct.unpack("<HH", data[6:10])
        elif data.startswith(b"BM"):
            w, h = struct.unpack("<ii", data[18:26])
        else:
            return 0
    except struct.error:
        return 0
    return abs(w * h)


def load_image(data: bytes) -> wx.Image | None:
    """Uspravna slika ili ``None`` ako nije ispravna."""
    img = wx.Image()
    img.SetOption(wx.IMAGE_OPTION_MAX_WIDTH, DECODE_PX)
    img.SetOption(wx.IMAGE_OPTION_MAX_HEIGHT, DECODE_PX)
    with wx.LogNull():
        if not img.LoadFile(io.BytesIO(data)) or not img.IsOk():  # pyright: ignore[reportCallIssue,reportArgumentType]
            return None
    return _upright(img, jpeg_orientation(data))


class _Page(wx.html.HtmlWindow):
    """Sadržaj tuđeg dokumenta: veze se ne otvaraju."""

    def OnLinkClicked(self, link: wx.html.HtmlLinkInfo) -> None:  # noqa: N802 – wx API
        pass


class _Memory:
    """Slike iz Word dokumenta za HtmlWindow – samo u memoriji, dok je dokument prikazan."""

    _ready = False
    _numbers = itertools.count(1)

    def __init__(self) -> None:
        if not _Memory._ready:
            wx.FileSystem.AddHandler(wx.MemoryFSHandler())
            _Memory._ready = True
        self.names: list[str] = []

    def add(self, data: bytes) -> str | None:
        if kind_of(data) != "slika" or source_pixels(data) > MAX_SOURCE:
            return None
        img = load_image(data)
        if img is None:
            return None
        scale = WORD_IMAGE_PX / max(img.GetWidth(), img.GetHeight())
        if scale < 1:
            img = img.Scale(max(1, round(img.GetWidth() * scale)), max(1, round(img.GetHeight() * scale)),
                            wx.IMAGE_QUALITY_HIGH)
        name = f"prilog-{next(self._numbers)}.png"
        wx.MemoryFSHandler.AddFile(name, img, wx.BITMAP_TYPE_PNG)
        self.names.append(name)
        return f"memory:{name}"

    def clear(self) -> None:
        for name in self.names:
            wx.MemoryFSHandler.RemoveFile(name)
        self.names = []


class AttachmentView(wx.Panel):
    """Slika ili strana PDF-a, sa uvećanjem; bez sadržaja – poruka."""

    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent)
        self.image: wx.Image | None = None
        self.pdf: pdfium.PdfDocument | None = None
        self.sheets: list[tuple[str, str]] = []  # Word: jedan deo; Excel: (naziv lista, tabela)
        self.memory = _Memory()
        self.page, self.zoom = 0, 0
        self.text = ""
        self._timer: wx.CallLater | None = None

        self.bar = wx.Panel(self)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.minus = button(self.bar, "−", lambda _e: self._zoom(-1))
        self.plus = button(self.bar, "+", lambda _e: self._zoom(1))
        self.fit = button(self.bar, _("Cela slika"), lambda _e: self._zoom(-len(ZOOMS)))
        self.prev = button(self.bar, "‹", lambda _e: self._turn(-1))
        self.pages = wx.StaticText(self.bar, label="")
        self.next = button(self.bar, "›", lambda _e: self._turn(1))
        for b, tip in ((self.minus, _("Umanji")), (self.plus, _("Uvećaj")), (self.prev, _("Prethodna strana")),
                       (self.next, _("Sledeća strana"))):
            b.SetMinSize(self.FromDIP(wx.Size(38, -1)))
            b.SetToolTip(tip)
        for w, gap in ((self.minus, 4), (self.plus, 4), (self.fit, 14), (self.prev, 6), (self.pages, 6), (self.next, 0)):
            row.Add(w, 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, gap)
        self.bar.SetSizer(row)

        self.message = theme.muted(self, "")
        self.scroll = wx.ScrolledWindow(self, style=wx.VSCROLL | wx.HSCROLL)
        self.scroll.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.scroll.SetScrollRate(20, 20)
        self.picture = wx.StaticBitmap(self.scroll)
        inner = wx.BoxSizer(wx.VERTICAL)
        inner.AddStretchSpacer()
        inner.Add(self.picture, 0, wx.ALIGN_CENTER_HORIZONTAL)
        inner.AddStretchSpacer()
        self.scroll.SetSizer(inner)
        self.html = _Page(self, style=wx.html.HW_SCROLLBAR_AUTO | wx.BORDER_NONE)
        self.html.SetBorders(14)

        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.bar, 0, wx.EXPAND | wx.ALL, 6)
        s.Add(self.message, 1, wx.EXPAND | wx.ALL, 12)  # sav prostor kada nema slike – poruka se ne odseca
        s.Add(self.scroll, 1, wx.EXPAND)
        s.Add(self.html, 1, wx.EXPAND)
        self.SetSizer(s)
        self.Bind(wx.EVT_SIZE, self._resized)
        self.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        self.clear()

    # ---------------------------------------------------------------- sadržaj
    def clear(self, message: str = "") -> None:
        if self.pdf is not None:
            self.pdf.close()
        self.image, self.pdf, self.page, self.zoom = None, None, 0, 0
        self.sheets = []
        self.html.SetPage("")
        self.memory.clear()
        self.picture.SetBitmap(wx.BitmapBundle())
        self.text = message
        self._arrange()
        self._wrap()

    def _destroyed(self, evt: wx.WindowDestroyEvent) -> None:
        evt.Skip()
        if evt.GetEventObject() is self:
            self.memory.clear()
            if self.pdf is not None:
                self.pdf.close()
                self.pdf = None

    def _wrap(self) -> None:
        """Poruka u više redova, po širini prostora."""
        self.message.SetLabel(self.text)
        self.message.Wrap(max(160, self.GetClientSize().width - 32))
        self.Layout()

    def show(self, data: bytes) -> bool:
        """Prikazuje prilog; ``False`` – ne može, a razlog piše umesto slike."""
        self.clear()
        kind = kind_of(data)
        try:
            if kind == "pdf":
                self.pdf = pdfium.PdfDocument(data)
                if len(self.pdf) == 0:
                    raise ValueError("PDF nema strana")
            elif kind == "slika":
                if source_pixels(data) > MAX_SOURCE:
                    self.clear(_(TOO_BIG))
                    return False
                self.image = load_image(data)
            elif kind == "word":
                self.sheets = [("", word_html(data, self.memory.add))]
            elif kind == "excel":
                self.sheets = excel_html(data)
            if not self.loaded:
                self.clear(_(BROKEN if kind else NOT_SHOWN))
                return False
            self._arrange()
            self._draw()
        except TooLarge:
            self.clear(_(TOO_BIG))
            return False
        except Exception as exc:  # noqa: BLE001 – tuđ fajl može biti neispravan na bilo koji način
            log.warning("Prilog nije prikazan: %s", type(exc).__name__)
            self.clear(_(BROKEN))
            return False
        return True

    @property
    def loaded(self) -> bool:
        return self.image is not None or self.pdf is not None or bool(self.sheets)

    @property
    def count(self) -> int:
        return len(self.pdf) if self.pdf is not None else len(self.sheets)

    def _arrange(self) -> None:
        self.bar.Show(self.loaded)
        self.scroll.Show(self.loaded and not self.sheets)
        self.html.Show(bool(self.sheets))
        self.message.Show(not self.loaded)
        many = self.count > 1
        for w in (self.prev, self.pages, self.next):
            w.Show(many)
        self.fit.SetLabel("100 %" if self.sheets else _("Cela strana") if self.pdf is not None else _("Cela slika"))
        self.fit.InvalidateBestSize()
        self._update_bar()
        self.Layout()

    def _update_bar(self) -> None:
        self.minus.Enable(self.zoom > 0)
        self.fit.Enable(self.zoom > 0)
        self.plus.Enable(self.zoom < len(ZOOMS) - 1)
        if self.count:
            name = self.sheets[self.page][0] if self.sheets else ""
            self.pages.SetLabel(_(f"List {self.page + 1} od {self.count}: {name[:24]}") if name else
                                _(f"Strana {self.page + 1} od {self.count}"))
            self.prev.Enable(self.page > 0)
            self.next.Enable(self.page < self.count - 1)
        self.bar.Layout()

    # ---------------------------------------------------------------- prikaz
    def _draw(self) -> None:
        if self.sheets:  # beo „papir“ i u tamnom izgledu
            self.html.SetStandardFonts(FONTS[self.zoom])
            self.html.SetPage(f'<html><body bgcolor="#ffffff" text="#1a1a1a">{self.sheets[self.page][1]}</body></html>')
            return
        if self.pdf is not None:
            w, h = self.pdf[self.page].get_size()
        elif self.image is not None:
            w, h = self.image.GetWidth(), self.image.GetHeight()
        else:
            return
        dpr = self.GetContentScaleFactor()
        area = self.scroll.GetSize()
        fit = max(0.01, min((area.width - 4) * dpr / w, (area.height - 4) * dpr / h))
        if self.image is not None:
            fit = min(fit, dpr)  # mala slika se ne razvlači preko prirodne veličine
        scale = min(fit * ZOOMS[self.zoom], (MAX_SHOWN / (w * h)) ** 0.5)
        if self.pdf is not None:
            bmp = page_bitmap(self.pdf, self.page, scale)
        else:
            assert self.image is not None
            bmp = self.image.Scale(max(1, round(w * scale)), max(1, round(h * scale)),
                                   wx.IMAGE_QUALITY_HIGH).ConvertToBitmap()
        bmp.SetScaleFactor(dpr)
        self.scroll.Freeze()
        try:
            self.picture.SetBitmap(wx.BitmapBundle(bmp))
            size = wx.Size(round(bmp.GetWidth() / dpr), round(bmp.GetHeight() / dpr))
            self.picture.SetMinSize(size)
            self.picture.SetSize(size)  # i pri umanjenju, kada raspored ostane isti
            self.scroll.FitInside()
            self.scroll.Layout()
        finally:
            self.scroll.Thaw()

    def _zoom(self, step: int) -> None:
        self.zoom = max(0, min(len(ZOOMS) - 1, self.zoom + step))
        self._update_bar()
        self._draw()

    def _turn(self, step: int) -> None:
        if 0 <= self.page + step < self.count:
            self.page += step
            self.scroll.Scroll(0, 0)
            self._update_bar()
            self._draw()

    def _resized(self, evt: wx.SizeEvent) -> None:
        evt.Skip()
        if self._timer is not None:  # tek kada se veličina smiri
            self._timer.Stop()
        self._timer = wx.CallLater(80, self._redraw)

    def _redraw(self) -> None:
        if self:  # prozor je možda zatvoren
            if not self.loaded:
                self._wrap()
            elif not self.sheets:  # HTML se sam prelama
                self._draw()


class AttachmentDialog(wx.Dialog):
    """Isti pregled na većem prostoru."""

    def __init__(self, parent: wx.Window, filename: str, data: bytes) -> None:
        super().__init__(parent, title=filename, size=wx.Size(1100, 900),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.view = AttachmentView(self)
        close = wx.Button(self, wx.ID_CANCEL, _("Zatvori"))  # i Esc zatvara
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(self.view, 1, wx.EXPAND)
        s.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 10)
        self.SetSizer(s)
        place_dialog(self)
        self.Layout()
        self.view.show(data)


def show_larger(parent: wx.Window, filename: str, data: bytes) -> None:
    dlg = AttachmentDialog(parent, filename, data)
    dlg.ShowModal()
    dlg.Destroy()
