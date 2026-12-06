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
from reklamacije.infrastructure.backups.service import BackupService
from reklamacije.infrastructure.backups.sqlite_backup import BackupError
from reklamacije.infrastructure.database import migrate
from reklamacije.infrastructure.database.datastore import DataState, DataStoreError
from reklamacije.infrastructure.database.migrate import MigrationError
from reklamacije.infrastructure.documents.excel_probe import create_probe_xlsx
from reklamacije.infrastructure.documents.pdf_probe import create_probe_pdf
from reklamacije.infrastructure.paths import DataLocationError
from reklamacije.infrastructure.security.keystore import KeyStoreError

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
        note = wx.StaticText(sidebar, label="Tehnički prototip – pravi ekrani u Fazi 3")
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
        assert ctx.store.engine is not None
        rev = migrate.current_revision(ctx.store.engine) or "?"
        space = f"{ctx.disk.free_gb:.1f} GB" + (" – MALO PROSTORA" if ctx.disk.low else "")
        for title, value in [
            ("Baza podataka", "šifrovana, ispravna"),
            ("Slobodan prostor", space),
            ("Revizija šeme", rev),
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
        self._run(lambda: BackupService(self.ctx.store).create("rucno").folder,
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
        self.ctx.store.close()
        evt.Skip()


def show_recovery_key(key_text: str) -> None:
    dlg = wx.Dialog(None, title="Ključ za oporavak podataka")
    sz = wx.BoxSizer(wx.VERTICAL)
    sz.Add(wx.StaticText(dlg, label=(
        "Podaci su šifrovani. Ključ je sačuvan u zaštićenom skladištu ovog računara.\n"
        "Zapišite ključ za oporavak i čuvajte ga na sigurnom mestu – potreban je za vraćanje\n"
        "podataka na drugom računaru ili posle reinstalacije sistema. Bez njega se podaci\n"
        "ne mogu povratiti.")), 0, wx.ALL, 16)
    txt = wx.TextCtrl(dlg, value=key_text, style=wx.TE_READONLY | wx.TE_MULTILINE, size=wx.Size(560, 60))
    sz.Add(txt, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 16)
    sz.Add(dlg.CreateButtonSizer(wx.OK), 0, wx.ALL | wx.ALIGN_RIGHT, 16)
    dlg.SetSizerAndFit(sz)
    dlg.ShowModal()
    dlg.Destroy()


def open_data(ctx: AppContext) -> bool:
    """Otvara bazu prema stanju; prvo pokretanje prikazuje ključ za oporavak."""
    try:
        if ctx.state is DataState.NEW:
            show_recovery_key(ctx.store.create_new())
        elif ctx.state is DataState.KEY_MISSING:
            dlg = wx.TextEntryDialog(None, "Ključ baze nije pronađen na ovom računaru.\n"
                                     "Unesite ključ za oporavak:", "Ključ za oporavak")
            ok = dlg.ShowModal() == wx.ID_OK
            text = dlg.GetValue()
            dlg.Destroy()
            if not ok:
                return False
            ctx.store.open_with_recovery_key(text)
        else:
            ctx.store.open()
    except (DataStoreError, MigrationError, KeyStoreError, BackupError) as exc:
        wx.MessageBox(str(exc), "Podaci nisu dostupni", wx.OK | wx.ICON_ERROR)
        return False
    return True


def run(auto_close_ms: int | None = None) -> int:
    app = wx.App(False)
    if auto_close_ms:  # provera GUI-ja: privremeni podaci, bez dijaloga i bez sistemskog skladišta ključeva
        import tempfile

        from reklamacije.infrastructure.paths import AppPaths
        from reklamacije.infrastructure.security.keystore import MemoryKeyStore

        tmp = tempfile.TemporaryDirectory()
        ctx = bootstrap(AppPaths(Path(tmp.name)), MemoryKeyStore())
        ctx.store.create_new()
        frame = PrototypeFrame(ctx)
        frame.Show()
        wx.CallLater(auto_close_ms, frame.Close)
        app.MainLoop()
        tmp.cleanup()
        return 0
    try:
        ctx = bootstrap()
    except (DataLocationError, KeyStoreError) as exc:
        wx.MessageBox(str(exc), "Podaci nisu dostupni", wx.OK | wx.ICON_ERROR)
        return 2
    if not open_data(ctx):
        return 2
    frame = PrototypeFrame(ctx)
    frame.Show()
    app.MainLoop()
    return 0
