"""Minimalni prozor tehničkog prototipa (Faza 1).

Svako dugme radi stvarnu operaciju. Pravi glavni prozor (dashboard, B2B/B2C)
pravi se u Fazi 3; ova klasa ne sadrži poslovnu logiku.
"""

from __future__ import annotations

import subprocess
import sys
from datetime import datetime
from pathlib import Path

import wx

from reklamacije import APP_DISPLAY_NAME, __version__
from reklamacije.apps.desktop.bootstrap import AppContext, bootstrap
from reklamacije.infrastructure.backups.sqlite_backup import BackupError, backup_database
from reklamacije.infrastructure.documents.excel_probe import create_probe_xlsx
from reklamacije.infrastructure.documents.pdf_probe import create_probe_pdf
from reklamacije.infrastructure.paths import DataLocationError

NAVY = wx.Colour(31, 58, 95)
SIDEBAR_BG = wx.Colour(24, 33, 46)
CARD_BG = wx.Colour(255, 255, 255)
PAGE_BG = wx.Colour(242, 245, 248)


def open_file(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif sys.platform == "win32":
        import os

        os.startfile(path)  # type: ignore[attr-defined]


class PrototypeFrame(wx.Frame):
    def __init__(self, ctx: AppContext) -> None:
        super().__init__(None, title=f"{APP_DISPLAY_NAME} – tehnički prototip {__version__}",
                         size=wx.Size(980, 620))
        self.ctx = ctx
        self.SetMinSize(wx.Size(820, 520))
        root = wx.Panel(self)
        root.SetBackgroundColour(PAGE_BG)
        outer = wx.BoxSizer(wx.HORIZONTAL)

        sidebar = wx.Panel(root)
        sidebar.SetBackgroundColour(SIDEBAR_BG)
        sb = wx.BoxSizer(wx.VERTICAL)
        logo = wx.StaticText(sidebar, label=APP_DISPLAY_NAME)
        logo.SetForegroundColour(wx.WHITE)
        logo.SetFont(wx.Font(wx.FontInfo(14).Bold()))
        sb.Add(logo, 0, wx.ALL, 18)
        note = wx.StaticText(sidebar, label="Faza 1 – provera platforme")
        note.SetForegroundColour(wx.Colour(160, 174, 192))
        sb.Add(note, 0, wx.LEFT | wx.RIGHT, 18)
        sidebar.SetSizer(sb)
        outer.Add(sidebar, 0, wx.EXPAND)
        sidebar.SetMinSize(wx.Size(220, -1))

        content = wx.BoxSizer(wx.VERTICAL)
        header = wx.StaticText(root, label="Stanje sistema")
        header.SetFont(wx.Font(wx.FontInfo(18).Bold()))
        header.SetForegroundColour(NAVY)
        content.Add(header, 0, wx.ALL, 20)

        status = wx.StaticText(root, label="● Lokalni režim – server još nije podešen")
        status.SetForegroundColour(wx.Colour(46, 125, 50))
        content.Add(status, 0, wx.LEFT | wx.BOTTOM, 20)

        cards = wx.WrapSizer(wx.HORIZONTAL)
        integ = "ispravna" if ctx.integrity == "ok" else f"PROBLEM: {ctx.integrity}"
        space = f"{ctx.disk.free_gb:.1f} GB" + (" – MALO PROSTORA" if ctx.disk.low else "")
        for title, value in [
            ("Baza podataka", integ),
            ("Slobodan prostor", space),
            ("Verzija baze kreirana sa", ctx.meta.get("created_with_version", "?")),
            ("wxPython", wx.version().split(" ")[0]),
        ]:
            cards.Add(self._card(root, title, value), 0, wx.ALL, 8)
        content.Add(cards, 0, wx.LEFT | wx.RIGHT, 12)

        loc = wx.StaticText(root, label=f"Lokacija podataka:\n{ctx.paths.root}")
        content.Add(loc, 0, wx.ALL, 20)

        buttons = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in [
            ("Napravi probni PDF", self.on_pdf),
            ("Napravi probni Excel", self.on_xlsx),
            ("Napravi rezervnu kopiju", self.on_backup),
        ]:
            b = wx.Button(root, label=label)
            b.Bind(wx.EVT_BUTTON, handler)
            buttons.Add(b, 0, wx.RIGHT, 10)
        content.Add(buttons, 0, wx.LEFT, 20)

        outer.Add(content, 1, wx.EXPAND)
        root.SetSizer(outer)
        self.CreateStatusBar()
        self.SetStatusText(f"Spremno – {datetime.now():%d.%m.%Y %H:%M}")
        self.Bind(wx.EVT_CLOSE, self.on_close)

    def _card(self, parent: wx.Window, title: str, value: str) -> wx.Panel:
        p = wx.Panel(parent)
        p.SetBackgroundColour(CARD_BG)
        s = wx.BoxSizer(wx.VERTICAL)
        t = wx.StaticText(p, label=title)
        t.SetForegroundColour(wx.Colour(100, 116, 139))
        v = wx.StaticText(p, label=value)
        v.SetFont(wx.Font(wx.FontInfo(13).Bold()))
        s.Add(t, 0, wx.ALL, 12)
        s.Add(v, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        p.SetSizer(s)
        p.SetMinSize(wx.Size(200, 80))
        return p

    def _stamp(self) -> str:
        return datetime.now().strftime("%Y%m%d-%H%M%S")

    def on_pdf(self, _evt: wx.CommandEvent) -> None:
        self._run(lambda: create_probe_pdf(self.ctx.paths.documents / f"probni-{self._stamp()}.pdf"),
                  "PDF dokument je napravljen.")

    def on_xlsx(self, _evt: wx.CommandEvent) -> None:
        self._run(lambda: create_probe_xlsx(self.ctx.paths.documents / f"probni-{self._stamp()}.xlsx"),
                  "Excel dokument je napravljen.")

    def on_backup(self, _evt: wx.CommandEvent) -> None:
        self._run(lambda: backup_database(self.ctx.paths.database_file, self.ctx.paths.backups),
                  "Rezervna kopija je napravljena i proverena.", open_after=False)

    def _run(self, action, ok_message: str, open_after: bool = True) -> None:  # noqa: ANN001
        try:
            path = action()
        except (OSError, BackupError, FileNotFoundError) as exc:
            wx.MessageBox(f"Operacija nije uspela.\n\n{exc}", "Greška", wx.OK | wx.ICON_ERROR, self)
            return
        self.SetStatusText(f"{ok_message} {path.name}")
        if open_after:
            open_file(path)

    def on_close(self, evt: wx.CloseEvent) -> None:
        self.ctx.engine.dispose()
        evt.Skip()


def run(auto_close_ms: int | None = None) -> int:
    app = wx.App(False)
    try:
        ctx = bootstrap()
    except DataLocationError as exc:
        wx.MessageBox(str(exc), "Podaci nisu dostupni", wx.OK | wx.ICON_ERROR)
        return 2
    frame = PrototypeFrame(ctx)
    frame.Show()
    if auto_close_ms:
        wx.CallLater(auto_close_ms, frame.Close)
    app.MainLoop()
    return 0
