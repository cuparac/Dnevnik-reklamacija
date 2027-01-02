"""Kontrolna tabla i pregled reklamacija: kartice, filteri, tabela sa sortiranjem i stranicama."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import (
    deadline_state, fmt_datetime, fmt_deadline, other_years_text, parse_date, status_label, year_choices,
)
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import Column, DateInput, StatCard, VirtualTable, button, on_search, run_action
from reklamacije.core.complaints.enums import Module
from reklamacije.core.complaints.status import Status
from reklamacije.core.security.permissions import Action
from reklamacije.core.services.complaints import ComplaintRow, SearchFilter

PAGE_SIZE = 100
SOON_DAYS = 3

CARD_DEFS = [  # boja = ime boje iz aktivne palete (theme)
    ("ukupno", "Ukupno", "CARD_TOTAL", {}),
    ("nove", "Nove", "CARD_NEW", {"statuses": [Status.PRIMLJENA]}),
    ("u_obradi", "U obradi", "CARD_IN_PROGRESS", {"statuses": [Status.CEKA_PREGLED, Status.U_OBRADI, Status.CEKA_DOKUMENTACIJU,
                                                      Status.CEKA_IZJASNJENJE, Status.CEKA_REALIZACIJU]}),
    ("prihvacene", "Prihvaćene", "CARD_ACCEPTED", {"statuses": [Status.PRIHVACENA, Status.DELIMICNO_PRIHVACENA]}),
    ("odbijene", "Odbijene", "CARD_REJECTED", {"statuses": [Status.ODBIJENA]}),
    ("istekao_rok", "Istekao rok", "CARD_OVERDUE", {"overdue_only": True}),
    ("rok_uskoro", "Rok uskoro ističe", "CARD_SOON", {"due_within_days": SOON_DAYS}),
    ("zavrsene", "Završene", "CARD_DONE", {"statuses": [Status.REALIZOVANA, Status.ZATVORENA]}),
]


class ComplaintsView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, open_detail: Callable[[ComplaintRow], None],
                 new_complaint: Callable[[], None]) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state = state
        self._open_detail = open_detail
        self.filter = SearchFilter(page_size=PAGE_SIZE)
        self._preset: dict = {}  # filter sa kartice

        s = wx.BoxSizer(wx.VERTICAL)
        top = wx.BoxSizer(wx.HORIZONTAL)
        self.title = theme.heading(self, _("Kontrolna tabla"))
        top.Add(self.title, 1, wx.ALIGN_CENTER_VERTICAL)
        self.new_btn = button(self, _("+  Nova reklamacija"), lambda _e: new_complaint(), primary=True)
        top.Add(self.new_btn, 0)
        s.Add(top, 0, wx.EXPAND | wx.ALL, 18)

        cards = wx.GridSizer(cols=4, vgap=10, hgap=10)
        self.cards: dict[str, StatCard] = {}
        for key, title, color, preset in CARD_DEFS:
            card = StatCard(self, _(title), getattr(theme, color), on_click=lambda p=preset, k=key: self._apply_card(k, p))
            self.cards[key] = card
            cards.Add(card, 0, wx.EXPAND)
        s.Add(cards, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)

        bar = wx.WrapSizer(wx.HORIZONTAL, 0)  # filteri prelaze u novi red na užem prozoru
        # Godina broja reklamacije: numeracija kreće od 1 svake godine. U izboru su samo godine u kojima
        # ima reklamacija; dok korisnik sam ne izabere drugu, prikazuje se najnovija (prati nove godine).
        self.year = wx.Choice(self)
        self._years: list[int | None] = []
        self._year_auto = True
        self.filter.year = None
        self.year.Bind(wx.EVT_CHOICE, lambda _e: self._year_changed())
        bar.Add(wx.StaticText(self, label=_("Godina")), 0, wx.RIGHT | wx.BOTTOM | wx.ALIGN_CENTER_VERTICAL, 6)
        bar.Add(self.year, 0, wx.RIGHT | wx.BOTTOM | wx.ALIGN_CENTER_VERTICAL, 12)
        self.search = wx.SearchCtrl(self, size=wx.Size(300, -1), style=wx.TE_PROCESS_ENTER)
        self.search.SetDescriptiveText(_("Broj, kupac, artikal, šifra, serijski broj…"))
        self.search.ShowCancelButton(True)
        on_search(self.search, self.apply_filters)
        self.search.Bind(wx.EVT_SEARCH_CANCEL, lambda _e: (self.search.SetValue(""), self.apply_filters()))
        self.status = wx.Choice(self, choices=[_("Svi statusi")] + [status_label(st) for st in Status])
        self.status.SetSelection(0)
        self.date_from = DateInput(self, width=95, hint=_("prijem od"))
        self.date_to = DateInput(self, width=95, hint=_("prijem do"))
        self.purchase_from = DateInput(self, width=95, hint=_("kupovina od"))
        self.purchase_to = DateInput(self, width=95, hint=_("kupovina do"))
        self.overdue = wx.CheckBox(self, label=_("Samo istekli rokovi"))
        for w in (self.search, self.status, self.date_from, self.date_to, self.purchase_from, self.purchase_to,
                  self.overdue):
            bar.Add(w, 0, wx.RIGHT | wx.BOTTOM | wx.ALIGN_CENTER_VERTICAL, 6)
        bar.Add(button(self, _("Primeni"), lambda _e: self.apply_filters()), 0, wx.RIGHT | wx.BOTTOM, 6)
        bar.Add(button(self, _("Poništi"), lambda _e: self.reset_filters()), 0, wx.BOTTOM, 6)
        s.Add(bar, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.TOP, 18)
        self.preset_label = theme.muted(self, "")
        s.Add(self.preset_label, 0, wx.LEFT | wx.BOTTOM, 4)
        self.other_years = wx.StaticText(self, label="")
        self.other_years.SetForegroundColour(theme.colour(theme.ROW_OVERDUE_FG))
        s.Add(self.other_years, 0, wx.LEFT | wx.BOTTOM, 18)

        self.table = VirtualTable(self, self._columns(Module.B2C), row_attr=self._row_attr, on_sort=self._sort)
        self.table.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._activate())
        s.Add(self.table, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)

        pager = wx.BoxSizer(wx.HORIZONTAL)
        self.count = theme.muted(self, "")
        pager.Add(self.count, 1, wx.ALIGN_CENTER_VERTICAL)
        self.prev = button(self, _("‹ Prethodna"), lambda _e: self._page(-1))
        self.next = button(self, _("Sledeća ›"), lambda _e: self._page(1))
        pager.Add(self.prev, 0, wx.RIGHT, 6)
        pager.Add(self.next, 0)
        s.Add(pager, 0, wx.EXPAND | wx.ALL, 18)
        self.SetSizer(s)
        self._attrs: dict[str, wx.ItemAttr] = {}
        self._module = Module.B2C
        self._scope: tuple[object, ...] = ()

    # ---------------------------------------------------------------- kolone i izgled
    def _columns(self, module: Module) -> list[Column]:
        wide = 0 if module is Module.B2C else 40  # B2B nema kolonu prodavnice
        cols = [Column(_("Broj"), 90, lambda r: r.number, "number"),
                Column(_("Prijem"), 120, lambda r: fmt_datetime(r.received_at), "received"),
                Column(_("Kupac") if module is Module.B2C else _("Partner"), 150 + wide, lambda r: r.customer)]
        if module is Module.B2C:
            cols.append(Column(_("Prodavnica"), 130, lambda r: r.store))
        cols += [Column(_("Artikal"), 140 + wide, lambda r: r.first_item),
                 Column(_("Status"), 135 + wide, lambda r: status_label(r.status), "status"),
                 Column(_("Rok za odgovor"), 140, lambda r: fmt_deadline(r.response_due, r.response_done, self._today())),
                 Column(_("Rok za rešavanje"), 140,
                        lambda r: fmt_deadline(r.resolution_due, r.resolution_done, self._today()))]
        return cols

    def _today(self) -> date:
        return self.state.clock().astimezone().date()

    def _row_attr(self, r: ComplaintRow) -> wx.ItemAttr | None:
        today = self._today()
        if r.status not in (Status.ZATVORENA, Status.STORNIRANA, Status.REALIZOVANA):
            states = {deadline_state(r.response_due, r.response_done, today),
                      deadline_state(r.resolution_due, r.resolution_done, today)}
            if "istekao" in states:
                return self._attr("istekao", theme.ROW_OVERDUE_BG, theme.ROW_OVERDUE_FG)
            if "danas" in states or "uskoro" in states:
                return self._attr("uskoro", theme.ROW_SOON_BG, theme.ROW_SOON_FG)
        bg, fg = theme.status_colours(r.status)
        return self._attr(r.status, bg.GetAsString(wx.C2S_HTML_SYNTAX), fg.GetAsString(wx.C2S_HTML_SYNTAX))

    def _attr(self, key: str, bg: str, fg: str) -> wx.ItemAttr:
        if key not in self._attrs:
            a = wx.ItemAttr()
            a.SetBackgroundColour(theme.colour(bg))
            a.SetTextColour(theme.colour(fg))
            self._attrs[key] = a
        return self._attrs[key]

    # ---------------------------------------------------------------- filteri
    def _apply_card(self, key: str, preset: dict) -> None:
        self._preset = preset
        title = next(t for k, t, _c, _p in CARD_DEFS if k == key)
        self.preset_label.SetLabel(_(f"Prikaz: {title}") if preset else "")
        self.filter.page = 1
        self.refresh_table()

    def reset_filters(self) -> None:
        for w in (self.search, self.date_from, self.date_to, self.purchase_from, self.purchase_to):
            w.SetValue("")
        self.status.SetSelection(0)
        self.overdue.SetValue(False)
        self._year_auto = True
        self._fill_years()
        self._preset = {}
        self.preset_label.SetLabel("")
        self.apply_filters()  # i filter u memoriji (ne samo polja) – odmah se prikazuju sve reklamacije

    def apply_filters(self) -> None:
        def build() -> bool:
            self.filter.text = self.search.GetValue()
            st = self.status.GetSelection()
            self.filter.statuses = [list(Status)[st - 1]] if st > 0 else []
            self.filter.received_from = parse_date(self.date_from.GetValue(), _("Prijem od"), required=False)
            self.filter.received_to = parse_date(self.date_to.GetValue(), _("Prijem do"), required=False)
            self.filter.purchase_from = parse_date(self.purchase_from.GetValue(), _("Kupovina od"), required=False)
            self.filter.purchase_to = parse_date(self.purchase_to.GetValue(), _("Kupovina do"), required=False)
            self.filter.overdue_only = self.overdue.GetValue()
            self.filter.page = 1
            return True

        if run_action(self, build):
            self.refresh_table()

    def _year_changed(self) -> None:
        i = self.year.GetSelection()
        self.filter.year = self._years[i] if 0 <= i < len(self._years) else None
        self._year_auto = i == 0 and self.filter.year is not None  # najnovija – prati i sledeće godine
        self.filter.page = 1
        self.refresh_cards()
        self.refresh_table()

    def _fill_years(self) -> None:
        """Godine u kojima ima reklamacija (od najnovije) i „Sve godine“. Najnovija je izabrana sama, dok
        korisnik ne izabere drugu; izabrana ostaje dok u njoj ima reklamacija."""
        sel = self.state.selection
        found: list[int] = []
        if sel.business_entity_id is not None:
            found = run_action(self, lambda: self.state.complaints.years(
                self.state.user, sel.business_entity_id, sel.module)) or []  # type: ignore[arg-type]
        years = year_choices(found)
        if self._year_auto or self.filter.year not in years:
            self.filter.year = years[0]
            self._year_auto = True
        self._years = years
        self.year.Set([_("Sve godine") if y is None else str(y) for y in years])
        self.year.SetSelection(years.index(self.filter.year))

    def _sort(self, key: str) -> None:
        self.filter.sort = key
        self.filter.page = 1
        self.refresh_table()

    def _page(self, delta: int) -> None:
        self.filter.page = max(1, self.filter.page + delta)
        self.refresh_table()

    def _activate(self) -> None:
        row = self.table.selected()
        if row is not None:
            self._open_detail(row)

    # ---------------------------------------------------------------- osvežavanje
    def _effective_filter(self) -> SearchFilter:
        sel = self.state.selection
        f = SearchFilter(**{**self.filter.__dict__})
        f.business_entity_id, f.module, f.store_id = sel.business_entity_id, sel.module, sel.store_id
        for k, v in self._preset.items():
            setattr(f, k, v)
        if self.filter.statuses:  # izbor iz filtera ima prednost nad karticom
            f.statuses = self.filter.statuses
        if self.filter.overdue_only:
            f.overdue_only = True
        return f

    def refresh_all(self) -> None:
        sel = self.state.selection
        scope = (sel.business_entity_id, sel.module, sel.store_id)
        if scope != self._scope:  # druga prodavnica ili firma – spisak od prve strane
            self._scope, self.filter.page = scope, 1
        if sel.module is not self._module:
            self._module = sel.module
            self.table.ClearAll()
            self.table.columns = self._columns(sel.module)
            for i, c in enumerate(self.table.columns):
                self.table.InsertColumn(i, c.title, width=c.width)
            b2c = sel.module is Module.B2C  # datum kupovine postoji samo kod potrošača
            for w in (self.purchase_from, self.purchase_to):
                w.Show(b2c)
                if not b2c:
                    w.SetValue("")
            self.filter.purchase_from = self.filter.purchase_to = None
            self.Layout()
        self.title.SetLabel(_("Kontrolna tabla – B2C maloprodaja") if sel.module is Module.B2C
                            else _("Kontrolna tabla – B2B veleprodaja"))
        can_create = sel.business_entity_id is not None and self.state.can(
            Action.CREATE, business_entity_id=sel.business_entity_id, store_id=sel.store_id, module=sel.module)
        self.new_btn.Enable(can_create)
        self._fill_years()
        self.refresh_cards()
        self.refresh_table()
        self.Layout()

    def refresh_cards(self) -> None:
        sel = self.state.selection
        if sel.business_entity_id is None:
            for c in self.cards.values():
                c.set(0)
            return
        year = self.filter.year
        counts = run_action(self, lambda: self.state.complaints.dashboard(
            self.state.user, sel.business_entity_id, sel.module, sel.store_id, soon_days=SOON_DAYS,  # type: ignore[arg-type]
            year=year))
        for k, v in (counts or {}).items():
            if k in self.cards:
                self.cards[k].set(v)
        other = 0
        if year is not None:
            other = run_action(self, lambda: self.state.complaints.open_in_other_years(
                self.state.user, sel.business_entity_id, sel.module, sel.store_id, year)) or 0  # type: ignore[arg-type]
        self.other_years.SetLabel(other_years_text(other))
        self.other_years.Show(bool(other))
        self.Layout()

    def refresh_table(self) -> None:
        if self.state.selection.business_entity_id is None:
            self.table.set_rows([])
            self.count.SetLabel(_("Dodajte pravno lice u delu „Organizacija“ da biste evidentirali reklamacije."))
            self.prev.Disable()
            self.next.Disable()
            return
        f = self._effective_filter()
        result = run_action(self, lambda: self.state.complaints.rows(self.state.user, f))
        if result is None:
            return
        rows, total = result
        if not rows and self.filter.page > 1:  # strana je u međuvremenu ostala prazna
            self.filter.page = 1
            self.refresh_table()
            return
        self.table.set_rows(rows)
        first = (f.page - 1) * f.page_size + 1 if total else 0
        last = min(f.page * f.page_size, total)
        self.count.SetLabel(_(f"Prikazano {first}–{last} od {total}"))
        self.prev.Enable(f.page > 1)
        self.next.Enable(last < total)
