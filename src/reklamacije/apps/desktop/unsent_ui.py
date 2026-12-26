"""Unos bez veze sa serverom (ADR-045): spisak neposlatih reklamacija i računar prodavnice."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import fmt_datetime, parse_int
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import (
    FormDialog, SimpleList, button, confirm, place_dialog, run_action, show_info,
)
from reklamacije.core.devices import kind_of
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action
from reklamacije.infrastructure.database.models import Store
from reklamacije.infrastructure.remote.outbox import NUMBER_TAKEN, PROBLEM, OutboxRow


class UnsentDialog(wx.Dialog):
    """Reklamacije sačuvane na ovom računaru koje server još nije primio, i šta sa njima."""

    def __init__(self, parent: wx.Window, state: AppState, temp_dir: Path) -> None:
        super().__init__(parent, title=_("Neposlate reklamacije"), size=wx.Size(900, 460),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.state, self.temp_dir = state, temp_dir
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.muted(self, _("Ove reklamacije su sačuvane na ovom računaru, ali ih server još nema. Šalju se same "
                                  "kada se veza vrati.")), 0, wx.ALL, 12)
        self.list = SimpleList(self, [(_("Broj"), 130), (_("Prodavnica"), 180), (_("Uneto"), 130),
                                      (_("Stanje"), 130), (_("Razlog"), 290)])
        self.list.Bind(wx.EVT_LIST_ITEM_SELECTED, lambda _e: self._picked())
        self.list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, lambda _e: self._open())
        s.Add(self.list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        self.help = wx.StaticText(self, label="")
        s.Add(self.help, 0, wx.EXPAND | wx.ALL, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.open_btn = button(self, _("Otvori…"), lambda _e: self._open())
        self.number_btn = button(self, _("Dodeli novi broj…"), lambda _e: self._number())
        self.remove_btn = button(self, _("Ukloni…"), lambda _e: self._remove())
        self.remove_btn.Show(state.can(Action.MANAGE_ORG))
        for b in (button(self, _("Pošalji sada"), lambda _e: self._send()), self.open_btn, self.number_btn,
                  self.remove_btn):
            row.Add(b, 0, wx.RIGHT, 8)
        row.AddStretchSpacer()
        row.Add(wx.Button(self, wx.ID_CANCEL, _("Zatvori")), 0)
        s.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        self.SetSizer(s)
        self.reload()
        place_dialog(self)

    def reload(self) -> None:
        mode = self.state.server
        rows = mode.unsent() if mode is not None else []
        names: dict[uuid.UUID, str] = {}
        with self.state.store.session() as s:
            for r in rows:
                st = s.get(Store, r.store_id)
                names[r.store_id] = st.name if st is not None else "?"
        self.list.set_rows([(r, [r.display, names[r.store_id], fmt_datetime(r.created_at),
                                 _("nije primljena") if r.state == PROBLEM else _("čeka slanje"), r.reason])
                            for r in rows])
        if rows:
            first = next((i for i, r in enumerate(rows) if r.state == PROBLEM), 0)
            self.list.Select(first)
        self._picked()

    def _picked(self) -> None:
        r: OutboxRow | None = self.list.selected()
        self.open_btn.Enable(r is not None)
        self.number_btn.Enable(r is not None and r.problem == NUMBER_TAKEN)
        self.remove_btn.Enable(r is not None and r.state == PROBLEM)
        if r is None:
            text = _("Sve reklamacije sa ovog računara su na serveru.")
        elif r.problem == NUMBER_TAKEN:
            text = _("Broj je u međuvremenu upotrebljen. Kliknite „Dodeli novi broj…“, odštampajte novu potvrdu i "
                     "javite kupcu nov broj.")
        elif r.state == PROBLEM:
            text = _(f"Razlog: {r.reason}\nOtklonite razlog (ili pozovite administratora), pa kliknite „Pošalji sada“.")
        else:
            text = _("Čeka vezu sa serverom – ne treba ništa da radite.")
        self.help.SetLabel(text)
        self.help.Wrap(max(300, self.GetClientSize().width - 24))
        self.Layout()

    def _send(self) -> None:
        mode = self.state.server
        assert mode is not None
        sent = run_action(self, lambda: (mode.send_now(),))
        self.reload()
        if sent is not None:
            left = len(mode.unsent())
            show_info(self, _(f"Poslato: {sent[0]}.") + (_(f" Nije poslato: {left} – razlog je u spisku.") if left else ""))

    def _open(self) -> None:
        from reklamacije.apps.desktop.views.detail import ComplaintDetailDialog

        r: OutboxRow | None = self.list.selected()
        if r is None:
            return
        dlg = ComplaintDetailDialog(self, self.state, r.id, self.temp_dir)
        if dlg.data:
            dlg.ShowModal()
        dlg.Destroy()
        self.reload()

    def _number(self) -> None:
        r, mode = self.list.selected(), self.state.server
        if r is None or mode is None:
            return
        if not confirm(self, _(f"Reklamacija {r.display} dobija nov broj i odmah se šalje na server.\n\nStari broj ostaje "
                               "upisan u napomeni. Posle toga odštampajte novu potvrdu i javite kupcu nov broj.\n\n"
                               "Nastaviti?")):
            return
        result = run_action(self, lambda: (mode.assign_new_number(r.id),))
        self.reload()
        if result is not None:
            show_info(self, _(f"Nov broj reklamacije je {result[0]}. Javite ga kupcu.") if result[0]
                      else _("Reklamacija još nije primljena – razlog je u spisku."))

    def _remove(self) -> None:
        r, mode = self.list.selected(), self.state.server
        if r is None or mode is None:
            return
        dlg = wx.TextEntryDialog(self, _(f"Reklamacija {r.display} postoji samo na ovom računaru. Uklanjanjem se briše "
                                         "zajedno sa prilozima i NE MOŽE se vratiti.\n\nUklonite je samo ako je već "
                                         "uneta na drugi način. Razlog (upisuje se u evidenciju):"),
                                 _("Ukloni reklamaciju"))
        ok, reason = dlg.ShowModal() == wx.ID_OK, dlg.GetValue().strip()
        dlg.Destroy()
        if ok:
            run_action(self, lambda: mode.withdraw(r.id, reason))
            self.reload()


def show_unsent(parent: wx.Window, state: AppState, temp_dir: Path) -> None:
    dlg = UnsentDialog(parent, state, temp_dir)
    dlg.ShowModal()
    dlg.Destroy()


class StoreDeviceDialog(FormDialog):
    """Računar koji unosi nove reklamacije prodavnice, i bez veze."""

    def __init__(self, parent: wx.Window, state: AppState, store: Store, devices: list[dict], next_number: int) -> None:
        super().__init__(parent, _(f"Računar za unos – {store.name}"), cols=1)
        self.state, self.store_id, self.current, self.old_number = state, store.id, store.device_id, next_number
        active = [(uuid.UUID(d["id"]), str(d["naziv"])) for d in devices
                  if d["status"] == "active" and not kind_of(d.get("vrsta"), str(d.get("os"))).is_web]
        choices: list[tuple[uuid.UUID | None, str]] = [(None, _("— svi računari, ali samo uz vezu —")), *active]
        if store.device_id is not None and store.device_id not in dict(active):
            choices.append((store.device_id, _(f"{store.device_name} (opozvan)")))
        self.form.choice("device", _("Računar"), choices, store.device_id)
        self.form.text("next", _("Sledeći broj"), str(next_number), width=120)
        self.finish(_("Sačuvaj"), note=_(
            "Nove reklamacije prodavnice unosi samo izabrani računar – i kada nema veze sa serverom.\n"
            "Ostali računari ih i dalje vide i vode (odgovor, status, dokumenti).\n\n"
            "Kada menjate računar: prvo na starom sačekajte da se sve pošalje. Ako se pokvario, pogledajte\n"
            "poslednju odštampanu potvrdu i kao sledeći upišite broj veći od njenog."))

    def submit(self) -> bool:
        mode = self.state.server
        assert mode is not None
        device = self.form.value("device")
        number = parse_int(self.form.get("next"), _("Sledeći broj"), minimum=1, maximum=999_999_999)
        if number is None:
            raise ValidationError(_("Upišite sledeći broj."))
        if self.current is not None and device != self.current and not confirm(self, _(
                "Da li je stari računar poslao sve reklamacije, ili ste upisali sledeći broj veći od poslednjeg na "
                "papirnim potvrdama?\n\nInače bi dve reklamacije mogle dobiti isti broj.")):
            return False
        mode.connection.assign_store_device(self.store_id, device, number if number != self.old_number else None)
        return True


def choose_store_device(parent: wx.Window, state: AppState, entity_id: uuid.UUID, store: Store,
                        done: Callable[[], None]) -> None:
    mode = state.server
    if mode is None:
        return

    def load() -> tuple[list[dict], int]:
        return mode.connection.devices(), state.org.sequence_of(state.user, "B2C", entity_id, store.id).next_number

    data = run_action(parent, load)
    if data is None:
        return
    dlg = StoreDeviceDialog(parent, state, store, *data)
    if dlg.ShowModal() == wx.ID_OK:
        done()
        run_action(parent, lambda: mode.sync())  # ako je to ovaj računar, odmah zna da unosi i bez veze
    dlg.Destroy()
