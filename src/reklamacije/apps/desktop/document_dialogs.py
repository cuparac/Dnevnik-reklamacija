"""Izbor dokumenta reklamacije, pregled pre štampe i izdavanje (spec §13, ADR-022)."""

from __future__ import annotations

import uuid
from pathlib import Path

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
from reklamacije.apps.desktop.presenters import parse_date
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import Form, confirm, place_dialog, run_action, show_info
from reklamacije.core.documents.model import Document
from reklamacije.core.documents.style import EXAMPLE, DocumentStyle, parse_style, style_to_json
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
        self.form.date("due", _("Dostaviti do"))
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
        place_dialog(self)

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


class DocumentStyleDialog(wx.Dialog):
    """Šablon izgleda dokumenata pravnog lica: uvoz JSON fajla, izvoz, primer, pregled (ADR-025)."""

    WILDCARD = "Šablon dokumenata (*.json)|*.json"

    def __init__(self, parent: wx.Window, state: AppState, entity_id: uuid.UUID, entity_name: str) -> None:
        super().__init__(parent, title=_(f"Šablon dokumenata – {entity_name}"))
        self.state, self.entity_id = state, entity_id
        s = wx.BoxSizer(wx.VERTICAL)
        self.current = wx.StaticText(self, label="")
        self.current.SetFont(theme.font(11, bold=True))
        s.Add(self.current, 0, wx.ALL, 16)
        s.Add(theme.muted(self, _("Šablon menja boju, veličinu slova, položaj logotipa, prikaz PIB-a i kontakta u "
                                  "zaglavlju,\nnaslove i dodatne tekstove dokumenata. Zakonski sadržaj (rokovi, "
                                  "osnov, izjašnjenje)\nostaje uvek isti. Format fajla je opisan u uputstvu.")),
              0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        grid = wx.GridSizer(cols=2, vgap=8, hgap=8)
        for label, handler in ((_("Pregled trenutnog šablona"), self._preview_current),
                               (_("Uvezi šablon…"), self._import),
                               (_("Izvezi trenutni šablon…"), self._export),
                               (_("Sačuvaj primer šablona…"), self._example),
                               (_("Vrati podrazumevani izgled"), self._reset)):
            b = wx.Button(self, label=label)
            b.Bind(wx.EVT_BUTTON, lambda _e, h=handler: h())
            grid.Add(b, 0, wx.EXPAND)
        s.Add(grid, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 16)
        close = wx.Button(self, wx.ID_CLOSE, _("Zatvori"))
        close.Bind(wx.EVT_BUTTON, lambda _e: self.EndModal(wx.ID_OK))
        s.Add(close, 0, wx.ALIGN_RIGHT | wx.ALL, 16)
        self.SetSizerAndFit(s)
        self._show_current()
        place_dialog(self)

    def _style(self) -> DocumentStyle | None:
        return run_action(self, lambda: self.state.org.document_style(self.state.user, self.entity_id))

    def _show_current(self) -> None:
        st = self._style()
        name = _("podrazumevani izgled") if st is None or st.is_default else (st.name or _("uvezeni šablon"))
        self.current.SetLabel(_(f"Trenutni šablon: {name}"))
        self.Layout()

    def _preview(self, style: DocumentStyle, title: str) -> None:
        st = self.state
        pdf = run_action(self, lambda: st.documents.render(st.documents.preview_style(st.user, self.entity_id, style)))
        if pdf is not None:
            dlg = PdfPreviewDialog(self, pdf, title, "primer-sablona.pdf", can_output=True,
                                   note=_("Primer dokumenta sa izmišljenim kupcem – samo za proveru izgleda."))
            dlg.ShowModal()
            dlg.Destroy()

    def _preview_current(self) -> None:
        st = self._style()
        if st is not None:
            self._preview(st, _("Pregled šablona"))

    def _import(self) -> None:
        with wx.FileDialog(self, _("Izaberite šablon dokumenata"), wildcard=self.WILDCARD,
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = Path(dlg.GetPath())
        text = run_action(self, lambda: path.read_bytes().decode("utf-8-sig", errors="strict"))
        if text is None:
            return
        style = run_action(self, lambda: parse_style(text))
        if style is None:
            return
        self._preview(style, _("Pregled uvezenog šablona"))
        if confirm(self, _(f"Primeniti šablon „{style.name or path.name}“ na sve nove dokumente ovog pravnog "
                           "lica?\n\nVeć izdati dokumenti se ne menjaju.")):
            if run_action(self, lambda: self.state.org.set_document_style(self.state.user, self.entity_id, text)):
                self._show_current()
                show_info(self, _(f"Šablon „{style.name or path.name}“ je primenjen. Novi dokumenti ovog pravnog "
                                  "lica imaće ovaj izgled."))

    def _save(self, default: str, content: str) -> None:
        with wx.FileDialog(self, _("Sačuvaj šablon"), defaultFile=default, wildcard=self.WILDCARD,
                           style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            target = Path(dlg.GetPath())
        if target.suffix.lower() != ".json":
            target = target.with_suffix(".json")
        if run_action(self, lambda: target.write_text(content, encoding="utf-8")) is not None:
            show_info(self, _(f"Šablon je sačuvan:\n{target}"))

    def _export(self) -> None:
        st = self._style()
        if st is not None:
            self._save("sablon-dokumenata.json", style_to_json(st, all_kinds=True))

    def _example(self) -> None:
        self._save("primer-sablona-dokumenata.json", style_to_json(EXAMPLE, all_kinds=True))

    def _reset(self) -> None:
        if confirm(self, _("Vratiti podrazumevani izgled dokumenata za ovo pravno lice?")):
            if run_action(self, lambda: self.state.org.set_document_style(self.state.user, self.entity_id, None)):
                self._show_current()
                show_info(self, _("Vraćen je podrazumevani izgled dokumenata. Novi dokumenti ovog pravnog lica "
                                  "imaće standardni izgled; već izdati dokumenti se ne menjaju."))
