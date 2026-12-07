"""Izbor dokumenta reklamacije, pregled pre štampe i izdavanje (spec §13, ADR-022)."""

from __future__ import annotations

import wx

from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
from reklamacije.apps.desktop.presenters import parse_date
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import Form, run_action
from reklamacije.core.documents.model import Document
from reklamacije.core.security.permissions import Action
from reklamacije.infrastructure.database.models import Complaint

# Interni list se ne izdaje stranci – ne čuva se kao izdat dokument.
NOT_ISSUED = {"interni"}
HINTS = {
    "potvrda_prijema": "Izdavanjem se u evidenciju upisuje datum izdavanja potvrde o prijemu.",
    "odgovor": "Koristi odluku, obrazloženje i predlog iz „Odgovor…“.",
    "produzenje": "Koristi podatke iz „Produži rok…“.",
    "dodatna_dokumentacija": "Navedite šta potrošač treba da dostavi.",
    "realizacija": "Koristi podatke iz „Rešeno…“.",
    "interni": "Za internu upotrebu – sa istorijom statusa i rokovima.",
}


class DocumentChooserDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, state: AppState, c: Complaint) -> None:
        super().__init__(parent, title=_(f"Dokumenti – reklamacija {c.number_display}"),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.state, self.c = state, c
        self.kinds = list(state.documents.kinds().items())
        s = wx.BoxSizer(wx.VERTICAL)
        self.radio = wx.RadioBox(self, label=_("Vrsta dokumenta"), choices=[_(t) for _k, t in self.kinds],
                                 majorDimension=1, style=wx.RA_SPECIFY_COLS)
        s.Add(self.radio, 0, wx.EXPAND | wx.ALL, 12)
        self.hint = wx.StaticText(self, label="")
        s.Add(self.hint, 0, wx.LEFT | wx.RIGHT, 12)
        self.extra = wx.Panel(self)
        self.form = Form(self.extra, cols=1)
        self.form.text("text", _("Potrebna dokumentacija"), multiline=True, width=360, required=True)
        self.form.text("due", _("Dostaviti do (DD.MM.GGGG)"))
        self.extra.SetSizer(self.form.grid)
        s.Add(self.extra, 0, wx.EXPAND | wx.ALL, 12)
        btns = wx.StdDialogButtonSizer()
        show = wx.Button(self, wx.ID_OK, _("Prikaži dokument"))
        show.SetDefault()
        btns.AddButton(show)
        btns.AddButton(wx.Button(self, wx.ID_CANCEL, _("Zatvori")))
        btns.Realize()
        s.Add(btns, 0, wx.EXPAND | wx.ALL, 12)
        self.SetSizerAndFit(s)
        self.radio.Bind(wx.EVT_RADIOBOX, lambda _e: self._kind_changed())
        show.Bind(wx.EVT_BUTTON, self._show)
        self._kind_changed()
        self.CentreOnParent()

    @property
    def kind(self) -> str:
        return self.kinds[self.radio.GetSelection()][0]

    def _kind_changed(self) -> None:
        self.hint.SetLabel(_(HINTS.get(self.kind, "")))
        self.extra.Show(self.kind == "dodatna_dokumentacija")
        self.Layout()
        self.Fit()

    def _show(self, _evt: wx.CommandEvent) -> None:
        kind, c, st = self.kind, self.c, self.state

        def build() -> tuple[Document, bytes]:
            due = parse_date(self.form.get("due"), _("Dostaviti do"), required=False) if kind == "dodatna_dokumentacija" else None
            doc = st.documents.prepare(st.user, c.id, kind, extra_text=self.form.get("text"), extra_due=due)
            return doc, st.documents.render(doc)

        result = run_action(self, build)
        if result is None:
            return
        doc, pdf = result
        issued = kind not in NOT_ISSUED
        kw = {"business_entity_id": c.business_entity_id, "store_id": c.store_id, "module": c.module}
        can_issue = st.can(Action.EDIT, **kw)
        note = ""
        if issued and can_issue:
            note = _("Štampom ili čuvanjem PDF-a dokument se smatra izdatim: kopija se čuva uz reklamaciju.")
        elif issued:
            note = _("Možete samo da pregledate dokument – izdavanje traži pravo izmene reklamacije.")
        dlg = PdfPreviewDialog(
            self, pdf, _(self.kinds[self.radio.GetSelection()][1]), doc.filename,
            on_issue=(lambda: st.documents.issue(st.user, c.id, doc, pdf)) if issued else None,
            can_output=can_issue or not issued, note=note)
        dlg.ShowModal()
        dlg.Destroy()
        if issued:
            self.EndModal(wx.ID_OK)  # detalj osvežava priloge i evidenciju
