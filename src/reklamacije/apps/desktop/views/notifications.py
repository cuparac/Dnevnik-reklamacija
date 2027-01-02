"""Obaveštenja: dospeli podsetnici o rokovima reklamacija."""

from __future__ import annotations

import uuid
from collections.abc import Callable

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import fmt_date
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import SimpleList, button, run_action, show_info
from reklamacije.infrastructure.database.models import Notification

KIND_PRIORITY = {"istekao": 0, "danas": 1, "uskoro": 2, "prijem": 3}


def _priority(n: Notification) -> str:
    for key in KIND_PRIORITY:
        if n.kind.endswith(key):
            return key
    return "prijem"


class NotificationsView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, open_complaint: Callable[[uuid.UUID], None],
                 on_count: Callable[[int], None]) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state, self.open_complaint, self.on_count = state, open_complaint, on_count
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Obaveštenja i podsetnici")), 0, wx.ALL, 18)
        self.list = SimpleList(self, [(_("Rok"), 110), (_("Podsetnik"), 480), (_("Važnost"), 140)])
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._open(None))
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 18)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(self, _("Otvori reklamaciju"), self._open), 0, wx.RIGHT, 6)
        row.Add(button(self, _("Označi kao pročitano"), self._mark), 0, wx.RIGHT, 6)
        row.Add(button(self, _("Označi sve kao pročitano"), self._mark_all), 0)
        s.Add(row, 0, wx.ALL, 18)
        s.Add(theme.muted(self, _("Podsetnici se prikazuju na dan prijema, pre isteka roka, na dan isteka i posle "
                                  "isteka.\nBroj dana unapred podešava se u Podešavanjima.")), 0, wx.LEFT | wx.BOTTOM, 18)
        self.SetSizer(s)

    def load(self) -> list[Notification]:
        today = self.state.clock().astimezone().date()
        items = self.state.settings.notifications(self.state.user, today)
        return sorted(items, key=lambda n: (KIND_PRIORITY[_priority(n)], n.due_date))

    def refresh_all(self) -> None:
        items = run_action(self, self.load) or []
        labels = {"istekao": "ISTEKAO ROK", "danas": "ističe danas", "uskoro": "uskoro ističe", "prijem": "novo"}
        self.list.set_rows([(n, [fmt_date(n.due_date), n.message, labels[_priority(n)]]) for n in items])
        for i, n in enumerate(items):
            p = _priority(n)
            if p == "istekao":
                self.list.SetItemTextColour(i, theme.colour(theme.DANGER))
            elif p in ("danas", "uskoro"):
                self.list.SetItemTextColour(i, theme.colour(theme.WARNING))
        self.on_count(len(items))

    def _sel(self) -> Notification | None:
        n = self.list.selected()
        if n is None:
            show_info(self, _("Izaberite obaveštenje."))
        return n

    def _open(self, _evt: wx.CommandEvent | None) -> None:
        n = self._sel()
        if n is not None:
            self.open_complaint(n.complaint_id)
            self.refresh_all()

    def _mark(self, _evt: wx.CommandEvent) -> None:
        n = self._sel()
        if n is not None:
            run_action(self, lambda: self.state.settings.mark_read(self.state.user, n.id))
            self.refresh_all()

    def _mark_all(self, _evt: wx.CommandEvent) -> None:
        for n in list(self.list.data):
            if not run_action(self, lambda n=n: self.state.settings.mark_read(self.state.user, n.id) or True):
                break  # npr. nema veze – jedna poruka, a ne po jedna za svako obaveštenje
        self.refresh_all()
