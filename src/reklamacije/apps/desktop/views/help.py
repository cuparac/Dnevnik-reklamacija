"""Pomoć: uputstva po radnom mestu i spisak izmena programa (ADR-043). Radi i bez interneta i servera."""

from __future__ import annotations

import wx
import wx.html

from reklamacije import __revision__, __version__
from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import button, run_action
from reklamacije.infrastructure import manuals
from reklamacije.infrastructure.documents import manual_pdf


class HelpView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Pomoć")), 0, wx.ALL, 18)

        s.Add(theme.heading(self, _("Uputstva"), 13), 0, wx.LEFT | wx.RIGHT, 18)
        self.mine = button(self, "", lambda _e: self.open(self._my_manual()), primary=True)
        s.Add(self.mine, 0, wx.LEFT | wx.TOP, 18)
        self.others_label = theme.muted(self, _("Ostala uputstva:"))
        s.Add(self.others_label, 0, wx.LEFT | wx.TOP, 18)
        self.others = wx.WrapSizer(wx.HORIZONTAL, wx.REMOVE_LEADING_SPACES)
        self.buttons: dict[str, wx.Button] = {}
        for m in manuals.MANUALS:
            b = button(self, _(m.title), lambda _e, m=m: self.open(m))
            self.buttons[m.file] = b
            self.others.Add(b, 0, wx.RIGHT | wx.TOP, 6)
        s.Add(self.others, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)

        s.Add(theme.heading(self, _("Novosti u programu"), 13), 0, wx.LEFT | wx.RIGHT | wx.TOP, 18)
        s.Add(theme.muted(self, _(f"Na ovom računaru je verzija {__version__}, izmena {__revision__}.")), 0,
              wx.LEFT | wx.TOP, 18)
        self.news = wx.html.HtmlWindow(self, style=wx.html.HW_SCROLLBAR_AUTO | wx.BORDER_NONE)
        self.news.SetStandardFonts(theme.font().GetPointSize())
        self.news.SetBorders(14)
        s.Add(self.news, 1, wx.EXPAND | wx.ALL, 18)
        self.SetSizer(s)
        self.refresh_all()
        run_action(self, self._load_news)

    def _load_news(self) -> None:
        text = (manuals.folder() / manuals.NEWS).read_text(encoding="utf-8")
        self.news.SetPage(f'<html><body bgcolor="{theme.CARD_BG}" text="{theme.TEXT}">'
                          f"{manuals.news_html(text)}</body></html>")

    def _my_manual(self) -> manuals.Manual:
        return manuals.for_role(self.state.user.role)

    def refresh_all(self) -> None:
        """Uputstvo za radno mesto prijavljenog korisnika; ostala vidi samo administrator firme."""
        mine = self._my_manual()
        self.mine.SetLabel(_(f"Uputstvo za vaše radno mesto: {mine.title}"))
        self.mine.SetInitialSize()
        others = {m.file for m in manuals.visible_for(self.state.user.role)} - {mine.file}
        self.others_label.Show(bool(others))
        for file, b in self.buttons.items():
            b.Show(file in others)
        self.Layout()

    def open(self, manual: manuals.Manual) -> None:
        data = run_action(self, lambda: manual_pdf.render(manuals.folder() / manual.file))
        if data is None:
            return
        dlg = PdfPreviewDialog(self, data, _(f"Uputstvo – {manual.title}"), f"Uputstvo {manual.file[2:-3].lower()}.pdf")
        dlg.ShowModal()
        dlg.Destroy()
