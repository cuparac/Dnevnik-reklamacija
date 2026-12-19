"""Izbor kolona pri uvozu iz Excel-a (ADR-026).

Fajl u formatu programa (primer fajla) uvozi se bez ovog koraka. Za fajl iz drugog programa korisnik
vidi predlog programa (koja kolona je koje polje) i prvih nekoliko redova, i po potrebi ga ispravlja.
"""

from __future__ import annotations

from collections.abc import Callable

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.widgets import place_dialog, run_action, show_error
from reklamacije.infrastructure.documents.excel_table import FieldSpec, TableLayout

NONE_LABEL = "— nema —"

Detector = Callable[[bytes, str | None], TableLayout]


def choose_layout(parent: wx.Window, data: bytes, fields: tuple[FieldSpec, ...], detect: Detector,
                  what: str) -> TableLayout | None:
    """Raspored kolona za uvoz: odmah za sopstveni format, inače posle potvrde korisnika."""
    layout = run_action(parent, lambda: detect(data, None))
    if layout is None:
        return None
    if layout.own_format and not layout.missing(fields):
        return layout
    dlg = ColumnMappingDialog(parent, data, fields, detect, layout, what)
    try:
        return dlg.layout if dlg.ShowModal() == wx.ID_OK else None
    finally:
        dlg.Destroy()


class ColumnMappingDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, data: bytes, fields: tuple[FieldSpec, ...], detect: Detector,
                 layout: TableLayout, what: str) -> None:
        super().__init__(parent, title=_(f"Uvoz – {what}: izbor kolona"),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.data, self.fields, self.detect, self.layout = data, fields, detect, layout
        s = wx.BoxSizer(wx.VERTICAL)
        intro = wx.StaticText(self, label=_(
            "Fajl nije u formatu programa (primer fajla). Program je pregledao fajl i predložio koja kolona "
            "sadrži koji podatak. Proverite predlog i po potrebi izaberite drugu kolonu. Polja sa * su obavezna."))
        intro.Wrap(640)
        s.Add(intro, 0, wx.ALL, 16)
        self.problem = wx.StaticText(self, label="")
        self.problem.SetForegroundColour(theme.colour(theme.DANGER))
        self.problem.SetFont(theme.font(bold=True))
        s.Add(self.problem, 0, wx.LEFT | wx.RIGHT, 16)

        grid = wx.FlexGridSizer(cols=3, vgap=6, hgap=10)
        if len(layout.sheets) > 1:
            grid.Add(wx.StaticText(self, label=_("List u fajlu")), 0, wx.ALIGN_CENTER_VERTICAL)
            self.sheet = wx.Choice(self, choices=layout.sheets)
            self.sheet.SetStringSelection(layout.sheet)
            self.sheet.Bind(wx.EVT_CHOICE, lambda _e: self._change_sheet())
            grid.Add(self.sheet, 0, wx.EXPAND)
            grid.AddSpacer(0)
        self.choices: dict[str, wx.Choice] = {}
        self.hints: dict[str, wx.StaticText] = {}
        for f in fields:
            grid.Add(wx.StaticText(self, label=f.label + (" *" if f.required else "")), 0, wx.ALIGN_CENTER_VERTICAL)
            ch = wx.Choice(self, size=wx.Size(280, -1))
            ch.Bind(wx.EVT_CHOICE, lambda _e: self._update_preview())
            self.choices[f.key] = ch
            grid.Add(ch, 0, wx.EXPAND)
            hint = theme.muted(self, "")
            self.hints[f.key] = hint
            grid.Add(hint, 0, wx.ALIGN_CENTER_VERTICAL)
        s.Add(grid, 0, wx.ALL, 16)

        s.Add(wx.StaticText(self, label=_("Prvi redovi iz fajla (izabrane kolone):")), 0, wx.LEFT | wx.RIGHT, 16)
        self.preview = wx.ListCtrl(self, style=wx.LC_REPORT | wx.LC_SINGLE_SEL, size=wx.Size(700, 190))
        s.Add(self.preview, 1, wx.EXPAND | wx.ALL, 16)
        buttons = self.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL)
        for wid, label in ((wx.ID_OK, _("Nastavi")), (wx.ID_CANCEL, _("Otkaži"))):
            b = self.FindWindowById(wid, self)
            if b is not None:
                b.SetLabel(label)
        self.Bind(wx.EVT_BUTTON, self._on_ok, id=wx.ID_OK)
        s.Add(buttons, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        self.SetSizerAndFit(s)
        self._fill()
        place_dialog(self)

    def _fill(self) -> None:
        lay = self.layout
        labels = [NONE_LABEL] + [lay.column_label(i) for i in range(len(lay.headers))]
        for f in self.fields:
            ch = self.choices[f.key]
            ch.Set(labels)
            col = lay.mapping.get(f.key)
            ch.SetSelection(0 if col is None else col + 1)
            self.hints[f.key].SetLabel(_("prepoznato po sadržaju") if f.key in lay.guessed_by_content else "")
        self._update_preview()

    def _change_sheet(self) -> None:
        name = self.sheet.GetStringSelection()
        lay = run_action(self, lambda: self.detect(self.data, name))
        if lay is not None:
            self.layout = lay
            self._fill()

    def _selected(self) -> dict[str, int | None]:
        return {k: (ch.GetSelection() - 1 if ch.GetSelection() > 0 else None) for k, ch in self.choices.items()}

    def _problems(self) -> list[str]:
        sel = self._selected()
        out = [_(f"Izaberite kolonu za „{f.label}“.") for f in self.fields if f.required and sel[f.key] is None]
        used: dict[int, str] = {}
        for f in self.fields:
            col = sel[f.key]
            if col is None:
                continue
            if col in used:
                out.append(_(f"Kolona {self.layout.column_label(col)} je izabrana i za „{used[col]}“ i za "
                             f"„{f.label}“."))
            used[col] = f.label
        return out

    def _update_preview(self) -> None:
        sel, lay = self._selected(), self.layout
        shown = [f for f in self.fields if sel[f.key] is not None]
        self.preview.ClearAll()
        for i, f in enumerate(shown):
            self.preview.InsertColumn(i, f.label, width=170 if f.key in ("name", "address", "email") else 110)
        for r, row in enumerate(lay.preview):
            for i, f in enumerate(shown):
                col = sel[f.key]
                assert col is not None
                text = row[col] if col < len(row) else ""
                if i == 0:
                    self.preview.InsertItem(r, text)
                else:
                    self.preview.SetItem(r, i, text)
        problems = self._problems()
        self.problem.SetLabel("\n".join(problems))
        self.problem.Wrap(640)
        self.Layout()

    def _on_ok(self, _evt: wx.CommandEvent) -> None:
        problems = self._problems()
        if problems:
            show_error(self, "\n".join(problems))
            return
        self.layout.mapping = self._selected()
        self.EndModal(wx.ID_OK)
