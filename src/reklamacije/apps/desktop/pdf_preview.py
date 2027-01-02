"""Pregled PDF-a pre štampe i štampa iz programa (ADR-022).

Strane iscrtava pypdfium2 (PDFium), a štampa ide kroz sistemski dijalog (izbor štampača,
broj kopija, strane). Odštampani dokument je isti kao sačuvani PDF – jedan izvor.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pypdfium2 as pdfium
import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.widgets import place_dialog, run_action, show_error
from reklamacije.core.errors import ValidationError

ZOOMS = (0.75, 1.0, 1.25, 1.5)
PRINT_DPI_MAX = 300  # dovoljno za tekst; veće samo usporava štampu
# shortcut: piksela u pregledu (oko 600 MB; A4 na 100 % ≈ 168 strana); kada zatreba više, crtati samo vidljive strane
MAX_PREVIEW = 150_000_000


def page_bitmap(pdf: pdfium.PdfDocument, index: int, scale: float) -> wx.Bitmap:
    """Strana PDF-a kao wx.Bitmap (RGB, bez providnosti)."""
    bm = pdf[index].render(scale=scale, rev_byteorder=True)  # type: ignore[arg-type]  # prima i float (dokumentacija)
    w, h, stride = bm.width, bm.height, bm.stride
    raw = bytes(bm.buffer)
    if bm.n_channels != 3:
        raise ValueError("Neočekivan format slike strane.")
    if stride != w * 3:  # PDFium može da poravna redove – wx.Image traži zbijene redove
        raw = b"".join(raw[y * stride:y * stride + w * 3] for y in range(h))
    return wx.Image(w, h, raw).ConvertToBitmap()


class PdfPrintout(wx.Printout):
    def __init__(self, data: bytes, title: str) -> None:
        super().__init__(title)
        self.pdf = pdfium.PdfDocument(data)

    def GetPageInfo(self) -> tuple[int, int, int, int]:  # noqa: N802 – wx API
        n = len(self.pdf)
        return 1, n, 1, n

    def HasPage(self, pageNum: int) -> bool:  # noqa: N802, N803
        return 1 <= pageNum <= len(self.pdf)

    def OnPrintPage(self, pageNum: int) -> bool:  # noqa: N802, N803
        dc = self.GetDC()
        ppi_x, _ppi_y = self.GetPPIPrinter()
        scale = min(ppi_x, PRINT_DPI_MAX) / 72.0
        bmp = page_bitmap(self.pdf, pageNum - 1, scale)
        # strana PDF-a je već A4 sa marginama – crta se preko celog papira, srazmerno
        self.FitThisSizeToPaper(wx.Size(bmp.GetWidth(), bmp.GetHeight()))
        dc.DrawBitmap(bmp, 0, 0)
        return True


class PdfPreviewDialog(wx.Dialog):
    """Pregled pre štampe. ``on_issue`` se poziva jednom – pri prvoj štampi ili čuvanju PDF-a."""

    def __init__(self, parent: wx.Window, data: bytes, title: str, filename: str,
                 on_issue: Callable[[], object] | None = None, can_output: bool = True,
                 note: str = "") -> None:
        super().__init__(parent, title=title, size=wx.Size(900, 900),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER | wx.MAXIMIZE_BOX)
        self.data, self.filename, self.on_issue = data, filename, on_issue
        self._issued = False
        self.pdf = pdfium.PdfDocument(data)
        self.zoom = 1.0

        bar = wx.WrapSizer(wx.HORIZONTAL, wx.REMOVE_LEADING_SPACES)  # uzak ekran: dugmad u drugi red
        self.print_btn = wx.Button(self, label=_("Štampaj…"))
        self.save_btn = wx.Button(self, label=_("Sačuvaj kao PDF…"))
        self.zoom_choice = wx.Choice(self, choices=[f"{int(z * 100)} %" for z in ZOOMS])
        self.zoom_choice.SetSelection(ZOOMS.index(1.0))
        self.pages_label = wx.StaticText(self)
        close = wx.Button(self, wx.ID_CLOSE, _("Zatvori"))
        for w in (self.print_btn, self.save_btn):
            bar.Add(w, 0, wx.RIGHT, 6)
            w.Enable(can_output)
        bar.Add(wx.StaticText(self, label=_("Uvećanje")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 12)
        bar.Add(self.zoom_choice, 0, wx.LEFT, 6)
        bar.Add(self.pages_label, 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 12)
        bar.Add(close, 0, wx.LEFT, 12)

        self.scroll = wx.ScrolledWindow(self, style=wx.VSCROLL | wx.HSCROLL)
        self.scroll.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.scroll.SetScrollRate(20, 20)
        self.pages_sizer = wx.BoxSizer(wx.VERTICAL)
        self.scroll.SetSizer(self.pages_sizer)

        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(bar, 0, wx.EXPAND | wx.ALL, 10)
        if note:
            s.Add(theme.muted(self, note), 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 10)
        s.Add(self.scroll, 1, wx.EXPAND)
        self.SetSizer(s)

        self.print_btn.Bind(wx.EVT_BUTTON, self._print)
        self.save_btn.Bind(wx.EVT_BUTTON, self._save)
        close.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_CLOSE))
        self.zoom_choice.Bind(wx.EVT_CHOICE, self._zoom_changed)
        self._show_pages()
        place_dialog(self)

    # ---------------------------------------------------------------- prikaz
    def _show_pages(self) -> None:
        self.scroll.Freeze()
        try:
            self.pages_sizer.Clear(delete_windows=True)
            scale = self.zoom * self.GetContentScaleFactor() * 96 / 72  # 100 % ≈ stvarna veličina na ekranu
            shown = pixels = 0
            for i in range(len(self.pdf)):
                w, h = self.pdf[i].get_size()
                pixels += round(w * scale) * round(h * scale)
                if i and pixels > MAX_PREVIEW:
                    break
                shown += 1
                bmp = page_bitmap(self.pdf, i, scale)
                bmp.SetScaleFactor(self.GetContentScaleFactor())
                page = wx.StaticBitmap(self.scroll, bitmap=wx.BitmapBundle(bmp))
                self.pages_sizer.Add(page, 0, wx.ALIGN_CENTER_HORIZONTAL | wx.ALL, 10)
            self.scroll.FitInside()
        finally:
            self.scroll.Thaw()
        total = len(self.pdf)
        self.pages_label.SetLabel(_(f"Strana: {total}") if shown == total else
                                  _(f"Prikazano prvih {shown} od {total} strana – štampa i PDF sadrže sve"))
        self.Layout()

    def _zoom_changed(self, _evt: wx.CommandEvent) -> None:
        self.zoom = ZOOMS[self.zoom_choice.GetSelection()]
        self._show_pages()

    # ---------------------------------------------------------------- izdavanje
    def _issue_once(self) -> bool:
        if self._issued or self.on_issue is None:
            return True
        ok = run_action(self, lambda: self.on_issue() or True)  # type: ignore[misc]
        self._issued = bool(ok)
        return self._issued

    def _print(self, _evt: wx.CommandEvent) -> None:
        data = wx.PrintDialogData()
        data.SetMinPage(1)
        data.SetMaxPage(len(self.pdf))
        data.SetAllPages(True)
        printer = wx.Printer(data)
        printout = PdfPrintout(self.data, self.GetTitle())
        if printer.Print(self, printout, prompt=True):
            self._issue_once()
        elif wx.Printer.GetLastError() == wx.PRINTER_ERROR:
            show_error(self, _("Štampa nije uspela. Proverite da li je štampač uključen i podešen u sistemu."))
        printout.Destroy()

    def _save(self, _evt: wx.CommandEvent) -> None:
        with wx.FileDialog(self, _("Sačuvaj PDF"), defaultFile=self.filename, wildcard="PDF (*.pdf)|*.pdf",
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            target = Path(dlg.GetPath())
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")

        def write() -> bool:
            try:
                target.write_bytes(self.data)
            except OSError as exc:
                raise ValidationError(_(f"PDF nije sačuvan: {exc.strerror or exc}.")) from exc
            return True

        # prvo izdavanje (kopija uz reklamaciju), pa upis fajla – nikad fajl bez evidencije
        if self._issue_once():
            run_action(self, write)
