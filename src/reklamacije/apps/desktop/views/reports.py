"""Izveštaji i evidencija reklamacija: izbor izveštaja i perioda, pregled, PDF/štampa i Excel."""

from __future__ import annotations

from pathlib import Path

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
from reklamacije.apps.desktop.presenters import PERIOD_PRESETS, fmt_date, parse_date, period_preset
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import DateInput, SimpleList, button, run_action, show_info
from reklamacije.core.complaints.enums import Module
from reklamacije.core.errors import ValidationError
from reklamacije.core.reports.model import KIND_DATE, KIND_DEC, KIND_INT, KIND_PCT, Report, cell_text
from reklamacije.core.services.reports import ReportFilter

PREVIEW_ROWS = 500  # ekran prikazuje najviše ovoliko redova; PDF i Excel sadrže sve


class ReportsView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        self.report: Report | None = None
        self.filter: ReportFilter | None = None
        self.kind_keys: list[str] = []

        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Izveštaji i evidencija")), 0, wx.ALL, 18)
        bar = wx.BoxSizer(wx.HORIZONTAL)
        self.kind = wx.Choice(self, size=wx.Size(300, -1))
        self.preset_keys = list(PERIOD_PRESETS)
        self.preset = wx.Choice(self, choices=[_(v) for v in PERIOD_PRESETS.values()])
        self.date_from = DateInput(self)
        self.date_to = DateInput(self)
        bar.Add(wx.StaticText(self, label=_("Izveštaj:")), 0, wx.ALIGN_CENTER_VERTICAL)
        bar.Add(self.kind, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(self, label=_("Period:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 18)
        bar.Add(self.preset, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(self, label=_("od")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 12)
        bar.Add(self.date_from, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(self, label=_("do")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        bar.Add(self.date_to, 0, wx.LEFT, 6)
        bar.Add(button(self, _("Prikaži"), lambda _e: self.show(), primary=True), 0, wx.LEFT, 18)
        s.Add(bar, 0, wx.LEFT | wx.RIGHT, 18)
        self.scope = theme.muted(self, "")
        s.Add(self.scope, 0, wx.LEFT | wx.RIGHT | wx.TOP, 18)
        self.title = wx.StaticText(self, label="")
        self.title.SetFont(theme.font(12, bold=True))
        s.Add(self.title, 0, wx.LEFT | wx.RIGHT | wx.TOP, 18)
        self.subtitle = theme.muted(self, "")
        s.Add(self.subtitle, 0, wx.LEFT | wx.RIGHT, 18)
        self.list_holder = wx.BoxSizer(wx.VERTICAL)
        self.list = SimpleList(self, [])
        self.list_holder.Add(self.list, 1, wx.EXPAND)
        s.Add(self.list_holder, 1, wx.EXPAND | wx.ALL, 18)
        self.notes = theme.muted(self, "")
        s.Add(self.notes, 0, wx.LEFT | wx.RIGHT, 18)
        out = wx.BoxSizer(wx.HORIZONTAL)
        self.pdf_btn = button(self, _("Pregled i štampa (PDF)…"), lambda _e: self.pdf())
        self.xlsx_btn = button(self, _("Sačuvaj kao Excel…"), lambda _e: self.excel())
        out.Add(self.pdf_btn, 0, wx.RIGHT, 6)
        out.Add(self.xlsx_btn, 0)
        self.notice_btn = button(self, _("Obaveštenje za prodavnicu…"), lambda _e: self.store_notice())
        self.notice_btn.SetToolTip(_("Obaveštenje o prijemu reklamacija koje se ističe u prodavnici"))
        out.Add(self.notice_btn, 0, wx.LEFT, 24)
        s.Add(out, 0, wx.ALL, 18)
        self.SetSizer(s)

        self.preset.SetSelection(0)
        self._apply_preset()
        self.preset.Bind(wx.EVT_CHOICE, lambda _e: self._apply_preset())
        for t in (self.date_from, self.date_to):
            t.Bind(wx.EVT_TEXT, lambda _e: self._dates_typed())
        self._enable_output(False)

    # ---------------------------------------------------------------- izbor
    def refresh_all(self) -> None:
        """Poziva se pri prikazu stranice i promeni pravnog lica / modula / prodavnice."""
        sel = self.state.selection
        kinds = self.state.reports.kinds(sel.module)
        current = self.kind_keys[self.kind.GetSelection()] if self.kind_keys and self.kind.GetSelection() >= 0 else None
        self.kind_keys = list(kinds)
        self.kind.Set([_(v) for v in kinds.values()])
        self.kind.SetSelection(self.kind_keys.index(current) if current in self.kind_keys else 0)
        self.scope.SetLabel(_("Pravno lice, B2B/B2C i prodavnica biraju se u gornjoj traci."))
        self.notice_btn.Show(sel.module is Module.B2C)
        self._clear()
        self.Layout()

    def _apply_preset(self) -> None:
        rng = period_preset(self.preset_keys[self.preset.GetSelection()], self.state.clock().astimezone().date())
        if rng is None:
            return
        self.date_from.ChangeValue(fmt_date(rng[0]))
        self.date_to.ChangeValue(fmt_date(rng[1]))

    def _dates_typed(self) -> None:
        self.preset.SetSelection(self.preset_keys.index("proizvoljno"))

    def _clear(self) -> None:
        self.report = None
        self.title.SetLabel("")
        self.subtitle.SetLabel("")
        self.notes.SetLabel("")
        self.list.ClearAll()
        self._enable_output(False)

    def _enable_output(self, on: bool) -> None:
        self.pdf_btn.Enable(on)
        self.xlsx_btn.Enable(on)

    def _make_filter(self) -> ReportFilter:
        sel = self.state.selection
        if sel.business_entity_id is None:
            raise ValidationError("Prvo dodajte ili izaberite pravno lice.")
        d_from = parse_date(self.date_from.GetValue(), _("Period od"))
        d_to = parse_date(self.date_to.GetValue(), _("Period do"))
        assert d_from is not None and d_to is not None
        return ReportFilter(business_entity_id=sel.business_entity_id, module=sel.module, date_from=d_from,
                            date_to=d_to, store_id=sel.store_id)

    # ---------------------------------------------------------------- prikaz
    def show(self) -> None:
        kind = self.kind_keys[self.kind.GetSelection()]

        def build() -> tuple[ReportFilter, Report]:
            f = self._make_filter()
            return f, self.state.reports.build(self.state.user, kind, f)

        result = run_action(self, build)
        if result is None:
            return
        self.filter, rep = result
        self.report = rep
        self.title.SetLabel(_(rep.title))
        summary = " · ".join(f"{_(k)}: {v}" for k, v in rep.summary)
        self.subtitle.SetLabel(_(rep.subtitle) + (f"   |   {summary}" if summary else ""))
        self.notes.SetLabel("\n".join(_(n) for n in rep.notes))
        self._fill(rep)
        self._enable_output(True)
        self.Layout()

    def _fill(self, rep: Report) -> None:
        self.list.ClearAll()
        total_w = sum(c.width for c in rep.columns) or 1
        avail = max(self.list.GetClientSize().width - 30, 700)
        for i, c in enumerate(rep.columns):
            fmt = wx.LIST_FORMAT_RIGHT if c.kind in (KIND_INT, KIND_DEC, KIND_PCT) else wx.LIST_FORMAT_LEFT
            minimum = 92 if c.kind == KIND_DATE else 70  # datum DD.MM.GGGG ceo
            self.list.InsertColumn(i, _(c.title), fmt, width=max(minimum, int(avail * c.width / total_w)))
        rows = list(rep.rows[:PREVIEW_ROWS])
        if rep.totals:
            rows.append(rep.totals)
        self.list.set_rows([(None, [cell_text(v, c.kind) for v, c in zip(r, rep.columns, strict=True)])
                            for r in rows])
        if rep.totals:
            last = self.list.GetItemCount() - 1
            font = self.list.GetFont().Bold()
            self.list.SetItemFont(last, font)
        if len(rep.rows) > PREVIEW_ROWS:
            self.notes.SetLabel(self.notes.GetLabel() + "\n" + _(
                f"Na ekranu je prvih {PREVIEW_ROWS} od {len(rep.rows)} redova – PDF i Excel sadrže sve."))
        if not rep.rows:
            self.notes.SetLabel(_("Za izabrani period i opseg nema podataka.") + "\n" + self.notes.GetLabel())

    # ---------------------------------------------------------------- izlaz
    def pdf(self) -> None:
        rep, f, st = self.report, self.filter, self.state
        if rep is None or f is None:
            return

        def build() -> bytes:
            return st.documents.render(st.reports.document(st.user, rep, f))

        with wx.BusyCursor():  # evidencija od 10.000 redova ≈ 7 s
            data = run_action(self, build)
        if data is None:
            return
        dlg = PdfPreviewDialog(self, data, _(rep.title), rep.filename + ".pdf",
                               on_issue=lambda: st.reports.record_export(st.user, rep, f, "pdf"),
                               note=_("Štampa i čuvanje PDF-a beleže se u dnevniku aktivnosti (audit)."))
        dlg.ShowModal()
        dlg.Destroy()

    def store_notice(self) -> None:
        st = self.state

        def build() -> tuple[bytes, str]:
            if st.selection.store_id is None:
                raise ValidationError(_("U gornjoj traci izaberite prodavnicu za koju pravite obaveštenje."))
            doc = st.documents.store_notice(st.user, st.selection.store_id)
            return st.documents.render(doc), doc.filename

        result = run_action(self, build)
        if result is None:
            return
        dlg = PdfPreviewDialog(self, result[0], _("Obaveštenje za prodavnicu"), result[1])
        dlg.ShowModal()
        dlg.Destroy()

    def excel(self) -> None:
        rep, f, st = self.report, self.filter, self.state
        if rep is None or f is None:
            return
        with wx.FileDialog(self, _("Sačuvaj Excel"), defaultFile=rep.filename + ".xlsx",
                           wildcard="Excel (*.xlsx)|*.xlsx", style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            target = Path(dlg.GetPath())
        if target.suffix.lower() != ".xlsx":
            target = target.with_suffix(".xlsx")

        def save() -> bool:
            from reklamacije.infrastructure.documents.excel import render_xlsx

            xrep, issuer = st.reports.excel_report(st.user, rep, f)
            data = render_xlsx(xrep, issuer)
            st.reports.record_export(st.user, rep, f, "xlsx")
            try:
                target.write_bytes(data)
            except OSError as exc:
                raise ValidationError(_(f"Fajl nije sačuvan: {exc.strerror or exc}.")) from exc
            return True

        with wx.BusyCursor():
            ok = run_action(self, save)
        if ok:
            show_info(self, _(f"Izveštaj je sačuvan: {target.name}"))
