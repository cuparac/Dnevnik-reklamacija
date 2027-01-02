"""Podešavanja: opšte, praznici, zakonska pravila (pregled), rezervne kopije, bezbednost."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import wx

from reklamacije.apps.desktop import preferences, theme, update_ui
from reklamacije.apps.desktop.admin_dialogs import HolidayDialog
from reklamacije.apps.desktop.dialogs import ChangePasswordDialog
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.mail_ui import MailPanel, can_mail
from reklamacije.apps.desktop.server_ui import ServerPanel
from reklamacije.apps.desktop.presenters import (
    BACKUP_LABELS, DAY_TYPE_LABELS, DEADLINE_LABELS, PERIOD_PRESETS, access_row, audit_action, audit_detail, audit_period, audit_who,
    fmt_date, fmt_datetime, fmt_timestamp, parse_date, period_preset,
)
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.transfer_ui import export_data, import_merge
from reklamacije.apps.desktop.widgets import DateInput, SimpleList, button, confirm, run_action, show_error, show_info
from reklamacije.apps.desktop.video_ui import server_takes_videos
from reklamacije.core.complaints.video import HEIGHTS
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action, Role
from reklamacije.core.services.audit import AccessEntry, AuditEntry, AuditFilter
from reklamacije.core.services.settings import AUTO_BACKUP_KEEP_KEY, SESSION_TIMEOUT_KEY, SETTINGS
from reklamacije.core.text import natural_key
from reklamacije.infrastructure.backups.service import BackupInfo
from reklamacije.infrastructure.backups.sqlite_backup import BackupError
from reklamacije.infrastructure.remote.config import ServerConfig



class SettingsView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, on_restored: Callable[[], None],
                 lock_now: Callable[[], None], server_cfg: ServerConfig | None = None,
                 open_complaint: Callable[[uuid.UUID], None] | None = None) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state, self.on_restored, self.open_complaint = state, on_restored, open_complaint
        # Rad sa serverom (ADR-028): rezervne kopije, izvoz/uvoz i reset su stvar servera, ne računara
        self.server = state.server is not None
        self.server_panel: ServerPanel | None = None
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Podešavanja")), 0, wx.ALL, 18)
        self.nb = wx.Notebook(self)
        if self.server:
            self.server_panel = ServerPanel(self.nb, state, server_cfg)
            self.nb.AddPage(self.server_panel, _("Server"))
        self.nb.AddPage(self._general(), _("Opšte"))
        self.nb.AddPage(self._holidays(), _("Praznici"))
        self.nb.AddPage(self._rules(), _("Zakonska pravila"))
        if not self.server:
            self.nb.AddPage(self._backups(), _("Rezervne kopije"))
        self.nb.AddPage(self._security(lock_now), _("Bezbednost"))
        if can_mail(state):
            self.nb.AddPage(MailPanel(self.nb, state), _("Mejl"))
        self.nb.AddPage(self._program(), _("Program"))
        s.Add(self.nb, 1, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 18)
        self.SetSizer(s)

    @property
    def admin(self) -> bool:
        return self.state.can(Action.MANAGE_ORG)

    # ---------------------------------------------------------------- opšte
    def _general(self) -> wx.Panel:
        p = wx.Panel(self.nb)
        grid = wx.FlexGridSizer(cols=2, vgap=10, hgap=12)
        self.spins: dict[str, wx.SpinCtrl] = {}
        self.choices: dict[str, tuple[wx.Choice, list[int]]] = {}
        for key, d in SETTINGS.items():
            if key == SESSION_TIMEOUT_KEY:  # na kartici „Bezbednost“
                continue
            if d.choices:  # rezolucija snimaka – ima smisla samo uz server koji ih smanjuje (ADR-061)
                if server_takes_videos(self.state):
                    grid.Add(wx.StaticText(p, label=_(d.label)), 0, wx.ALIGN_CENTER_VERTICAL)
                    pick = wx.Choice(p, choices=[_(HEIGHTS[v]) for v in d.choices])
                    self.choices[key] = pick, list(d.choices)
                    grid.Add(pick)
                continue
            grid.Add(wx.StaticText(p, label=_(d.label)), 0, wx.ALIGN_CENTER_VERTICAL)
            sp = wx.SpinCtrl(p, min=d.minimum, max=d.maximum, initial=d.default)
            self.spins[key] = sp
            grid.Add(sp)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(grid, 0, wx.ALL, 16)
        self.save_general = button(p, _("Sačuvaj podešavanja"), self._save_general)
        s.Add(self.save_general, 0, wx.LEFT, 16)
        s.Add(theme.muted(p, _("Promena broja dana za podsetnik preračunava\n"
                               "podsetnike svih otvorenih reklamacija.")), 0, wx.ALL, 16)

        # Izgled: podešavanje ovog računara (ne firme) – može ga menjati svaki korisnik (ADR-021).
        s.Add(theme.heading(p, _("Izgled programa"), 13), 0, wx.LEFT | wx.TOP, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self._appearance_keys = list(preferences.APPEARANCES)
        self.appearance = wx.Choice(p, choices=[_(v) for v in preferences.APPEARANCES.values()])
        current = preferences.load_appearance(self.state.store.paths.config)
        self.appearance.SetSelection(self._appearance_keys.index(current))
        self.appearance.Bind(wx.EVT_CHOICE, self._appearance_changed)
        row.Add(wx.StaticText(p, label=_("Izgled")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 12)
        row.Add(self.appearance, 0)
        s.Add(row, 0, wx.ALL, 16)
        s.Add(theme.muted(p, _("Važi za ovaj računar i primenjuje se posle ponovnog pokretanja programa.\n"
                               "Tamni izgled na Windows-u je eksperimentalan (podrška biblioteke wxPython).")),
              0, wx.LEFT | wx.BOTTOM, 16)
        p.SetSizer(s)
        return p

    def _appearance_changed(self, _evt: wx.CommandEvent) -> None:
        value = self._appearance_keys[self.appearance.GetSelection()]

        def save() -> bool:
            try:
                preferences.save_appearance(self.state.store.paths.config, value)
            except OSError as exc:
                raise ValidationError(_("Izgled nije sačuvan: fajl podešavanja nije upisiv.")) from exc
            return True

        if run_action(self, save):
            show_info(self, _("Izgled je sačuvan. Primeniće se kada ponovo pokrenete program."))

    def _save_general(self, _evt: wx.CommandEvent) -> None:
        def save() -> bool:
            for key, sp in self.spins.items():
                if sp.GetValue() != self.state.settings.get_int(key):
                    self.state.settings.set_int(self.state.user, key, sp.GetValue())
            for key, (pick, values) in self.choices.items():
                n = pick.GetSelection()
                value = values[n] if n != wx.NOT_FOUND else None
                if value is not None and value != self.state.settings.get_int(key):
                    self.state.settings.set_int(self.state.user, key, value)
            return True

        if run_action(self, save):
            show_info(self, _("Podešavanja su sačuvana."))

    # ---------------------------------------------------------------- praznici
    def _holidays(self) -> wx.Panel:
        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        self.holiday_list = SimpleList(p, [(_("Datum"), 120), (_("Naziv"), 560)])
        self.holiday_note = wx.StaticText(p, label=_(
            "Praznici još nisu stigli: na serveru je starije izdanje koje ih ne upisuje samo.\n"
            "Nadogradite server, pa kliknite Podešavanja → Server → Sinhronizuj sada."))
        self.holiday_note.SetFont(theme.font(10, bold=True))
        s.Add(self.holiday_note, 0, wx.LEFT | wx.TOP, 12)
        s.Add(self.holiday_list, 1, wx.EXPAND | wx.ALL, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.add_holiday_btn = button(p, _("Dodaj…"), self._add_holiday)
        self.remove_holiday_btn = button(p, _("Ukloni"), self._remove_holiday)
        row.Add(self.add_holiday_btn, 0, wx.RIGHT, 6)
        row.Add(self.remove_holiday_btn)
        s.Add(row, 0, wx.LEFT | wx.BOTTOM, 12)
        who = (_("Na serveru su praznici zajednički za sve firme.") if self.server
               else _("Ostale neradne dane dodaje firma."))
        s.Add(theme.muted(p, _("Državni praznici i pravoslavni Božić i Vaskrs, za tekuću i sledeću godinu, dodaju se sami. ") + who + "\n" +
                          _("Rok za potrošača koji ističe na praznik ili u nedelju pomera se na prvi naredni radni dan. Praznici\n"
                            "utiču i na rokove u radnim danima (npr. ugovoreni B2B rokovi).")),
              0, wx.LEFT | wx.BOTTOM, 12)
        p.SetSizer(s)
        return p

    def _load_holidays(self) -> None:
        self.holiday_list.set_rows([(h, [fmt_date(h.day), h.name]) for h in self.state.settings.list_holidays()])
        mode = self.state.server
        self.holiday_note.Show(mode is not None and not mode.info.state_holidays)
        self.holiday_note.GetParent().Layout()

    def _add_holiday(self, _evt: wx.CommandEvent) -> None:
        dlg = HolidayDialog(self, self.state)
        if dlg.ShowModal() == wx.ID_OK:
            self._load_holidays()
        dlg.Destroy()

    def _remove_holiday(self, _evt: wx.CommandEvent) -> None:
        h = self.holiday_list.selected()
        if h is not None and confirm(self, _(f"Ukloniti praznik {fmt_date(h.day)} – {h.name}?")):
            run_action(self, lambda: self.state.settings.remove_holiday(self.state.user, h.day))
            self._load_holidays()

    # ---------------------------------------------------------------- zakonska pravila (samo pregled, ADR-019)
    def _rules(self) -> wx.Panel:
        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        self.rules = SimpleList(p, [(_("Pravilo"), 250), (_("Rok"), 160), (_("Dana"), 140), (_("Kategorija"), 100),
                                    (_("Osnov"), 230), (_("Važi od"), 90), (_("Važi do"), 90), (_("Provera"), 140)])
        s.Add(self.rules, 1, wx.EXPAND | wx.ALL, 12)
        s.Add(theme.muted(p, _("Zakonska pravila se ne menjaju u programu: nova pravila stižu nadogradnjom programa\n"
                               "(vidi dokument ZAKONSKI-ROKOVI.md). „Čeka pravnu proveru“ znači da tumačenje treba da\n"
                               "potvrdi pravnik. Rok koji ističe u nedelju ili na unet praznik pomera se na prvi radni dan.")), 0, wx.LEFT | wx.BOTTOM, 12)
        p.SetSizer(s)
        return p

    def _load_rules(self) -> None:
        cats = {None: "sve", "tehnicka_roba": "tehnička roba", "namestaj": "nameštaj"}
        self.rules.set_rows([(r, [r.name, DEADLINE_LABELS.get(r.kind, r.kind),
                                  f"{r.days} {DAY_TYPE_LABELS.get(r.day_type, r.day_type)}",
                                  cats.get(r.category, r.category or ""), f"{r.legal_basis}, {r.article}",
                                  fmt_date(r.valid_from), fmt_date(r.valid_to),
                                  "čeka pravnu proveru" if r.requires_legal_review else ""])
                             for r in self.state.settings.legal_rules()])

    # ---------------------------------------------------------------- rezervne kopije
    def _backups(self) -> wx.Panel:
        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        self.backup_list = SimpleList(p, [(_("Napravljena"), 150), (_("Vrsta"), 130), (_("Veličina"), 100),
                                          (_("Verzija programa"), 120), (_("Folder"), 300)])
        s.Add(self.backup_list, 1, wx.EXPAND | wx.ALL, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.backup_buttons = [
            button(p, _("Napravi kopiju sada"), self._create_backup),
            button(p, _("Proveri izabranu"), self._verify_backup),
            button(p, _("Izvezi na spoljni disk…"), self._export_backup),
            button(p, _("Vrati iz izabrane…"), self._restore_selected),
            button(p, _("Vrati iz foldera…"), self._restore_folder),
        ]
        for b in self.backup_buttons:
            row.Add(b, 0, wx.RIGHT, 6)
        s.Add(row, 0, wx.LEFT | wx.BOTTOM, 12)
        self.backup_note = theme.muted(p, "")
        s.Add(self.backup_note, 0, wx.LEFT | wx.BOTTOM, 12)
        self.transfer_box = wx.StaticBoxSizer(wx.VERTICAL, p, _("Podaci firme – izvoz i uvoz"))
        box = self.transfer_box.GetStaticBox()
        trow = wx.BoxSizer(wx.HORIZONTAL)
        trow.Add(button(box, _("Izvezi sve podatke firme…"), lambda _e: export_data(self, self.state)), 0, wx.RIGHT, 6)
        trow.Add(button(box, _("Uvezi podatke…"), self._import_data), 0, wx.RIGHT, 6)
        trow.Add(button(box, _("Prebaci firmu na server…"), self._move_to_server), 0)
        self.transfer_box.Add(trow, 0, wx.ALL, 8)
        self.transfer_box.Add(theme.muted(box, _(
            "Izvoz je ZIP fajl u dokumentovanom formatu (za prelazak na drugi računar ili arhivu). Uvoz u istu firmu "
            "dodaje samo zapise kojih nema – postojeći se ne menjaju.")), 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        s.Add(self.transfer_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        p.SetSizer(s)
        return p

    def _move_to_server(self, _evt: wx.CommandEvent) -> None:
        """Prelazak sa lokalnog rada na server (ADR-028, 7.5); posle toga program se pokreće sa serverom."""
        from reklamacije.apps.desktop.server_ui import MigrateDialog
        from reklamacije.infrastructure import update

        dlg = MigrateDialog(self, self.state)
        done = dlg.ShowModal() == wx.ID_OK and dlg.config is not None
        dlg.Destroy()
        if not done:
            return
        current = update.current_package()
        show_info(self, _("Firma je prebačena na server. Program se zatvara i pri sledećem pokretanju radi sa "
                          "serverom (prijava istim korisničkim imenom i lozinkom). Lokalna baza ostaje kao arhiva."))

        def after() -> None:
            if current is not None:
                update.launch(current[0] / current[1].exe, [])

        self._close_then(after)

    def _import_data(self, _evt: wx.CommandEvent) -> None:
        if import_merge(self, self.state):
            self._load_backups()

    def _load_backups(self) -> None:
        items = self.state.backups.list()
        self.backup_list.set_rows([(b, [fmt_datetime(b.created_at), BACKUP_LABELS.get(b.label, b.label),
                                        f"{b.size / 1024 / 1024:.1f} MB", b.app_version, b.folder.name])
                                   for b in items])
        self.backup_note.SetLabel(_(
            f"Kopije su u: {self.state.backups.root}\nKopije su šifrovane; za vraćanje na drugom računaru potreban je "
            "ključ za oporavak.\nRučne kopije se ne brišu automatski; čuva se poslednjih "
            f"{self.state.settings.get_int(AUTO_BACKUP_KEEP_KEY)} automatskih (Podešavanja → Opšte)."))
        self.backup_note.GetParent().Layout()

    def _selected_backup(self) -> BackupInfo | None:
        b = self.backup_list.selected()
        if b is None:
            show_info(self, _("Izaberite rezervnu kopiju."))
        return b

    def _create_backup(self, _evt: wx.CommandEvent) -> None:
        info = run_action(self, lambda: self.state.backups.create("rucno"))
        if info is not None:
            self._load_backups()
            show_info(self, _("Rezervna kopija je napravljena i proverena."))

    def _verify_backup(self, _evt: wx.CommandEvent) -> None:
        b = self._selected_backup()
        if b is None:
            return
        problems = run_action(self, lambda: self.state.backups.verify(b.folder))
        if problems is None:
            return
        if problems:
            show_error(self, _("Kopija NIJE ispravna:\n• ") + "\n• ".join(problems))
        else:
            show_info(self, _("Kopija je ispravna (kontrolni zbirovi i provera integriteta)."))

    def _export_backup(self, _evt: wx.CommandEvent) -> None:
        b = self._selected_backup()
        if b is None:
            return
        with wx.DirDialog(self, _("Izaberite spoljni disk ili folder")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            dest = Path(dlg.GetPath())
        target = run_action(self, lambda: self.state.backups.export_to(b.folder, dest))
        if target is not None:
            show_info(self, _(f"Kopija je izvezena i proverena:\n{target}"))

    def _restore(self, folder: Path) -> None:
        if not self.admin:
            show_error(self, _("Vraćanje podataka može da izvrši samo administrator firme."))
            return
        if not confirm(self, _("Vratiti podatke iz izabrane kopije?\n\nTrenutni podaci će biti premešteni u poseban "
                               "folder (ne brišu se), a program će zatim tražiti ponovnu prijavu.")):
            return
        aside = run_action(self, lambda: self.state.backups.restore(folder, actor=self.state.user.user_id))
        if aside is not None:
            show_info(self, _(f"Podaci su vraćeni iz kopije.\nPrethodni podaci su sačuvani u:\n{aside}"))
            self.on_restored()

    def _restore_selected(self, _evt: wx.CommandEvent) -> None:
        b = self._selected_backup()
        if b is not None:
            self._restore(b.folder)

    def _restore_folder(self, _evt: wx.CommandEvent) -> None:
        with wx.DirDialog(self, _("Izaberite folder rezervne kopije (sa fajlom manifest.json)")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            folder = Path(dlg.GetPath())
        if not (folder / "manifest.json").exists():
            show_error(self, _("Izabrani folder nije rezervna kopija ovog programa (nema manifest.json)."))
            return
        self._restore(folder)

    # ---------------------------------------------------------------- bezbednost
    def _security(self, lock_now: Callable[[], None]) -> wx.Panel:
        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(p, _("Promeni lozinku…"), self._change_password), 0, wx.RIGHT, 6)
        row.Add(button(p, _("Zaključaj program sada"), lambda _e: lock_now()), 0, wx.RIGHT, 6)
        self.audit_btn = button(p, _("Proveri evidenciju aktivnosti"), self._verify_audit)
        row.Add(self.audit_btn, 0)
        s.Add(row, 0, wx.ALL, 12)
        limits = SETTINGS[SESSION_TIMEOUT_KEY]
        s.Add(theme.heading(p, _("Automatsko zaključavanje"), 12), 0, wx.LEFT, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(wx.StaticText(p, label=_("Zaključaj program i traži lozinku posle")), 0, wx.ALIGN_CENTER_VERTICAL)
        self.lock_minutes = wx.SpinCtrl(p, min=limits.minimum, max=limits.maximum, initial=limits.default)
        row.Add(self.lock_minutes, 0, wx.LEFT | wx.RIGHT, 8)
        row.Add(wx.StaticText(p, label=_("minuta bez rada")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 16)
        self.save_lock = button(p, _("Sačuvaj"), self._save_lock)
        row.Add(self.save_lock)
        s.Add(row, 0, wx.LEFT | wx.RIGHT | wx.TOP, 12)
        s.Add(theme.muted(p, _(f"Od {limits.minimum} do {limits.maximum} minuta, za sve računare firme. Menja samo administrator. U pregledaču je uvek 10 minuta.")),
              0, wx.ALL, 12)
        s.Add(theme.heading(p, _("Evidencija aktivnosti"), 12), 0, wx.LEFT, 12)
        bar = wx.WrapSizer(wx.HORIZONTAL)  # na užem ekranu dugme prelazi u novi red
        self.audit_preset_keys = list(PERIOD_PRESETS)
        self.audit_preset = wx.Choice(p, choices=[_(v) for v in PERIOD_PRESETS.values()])
        self.audit_from = DateInput(p)
        self.audit_to = DateInput(p)
        self.audit_user = wx.Choice(p, size=wx.Size(220, -1))
        self.audit_user_ids: list[uuid.UUID | None] = []
        self.audit_view = wx.Choice(p, choices=[_("Sve aktivnosti"), _("Prijave i pokušaji")])
        self.audit_view.SetSelection(0)
        self.audit_view.Bind(wx.EVT_CHOICE, lambda _e: self._load_audit())
        bar.Add(self.audit_view, 0, wx.RIGHT, 16)
        bar.Add(wx.StaticText(p, label=_("Period:")), 0, wx.ALIGN_CENTER_VERTICAL)
        bar.Add(self.audit_preset, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(p, label=_("od")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 10)
        bar.Add(self.audit_from, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(p, label=_("do")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 8)
        bar.Add(self.audit_to, 0, wx.LEFT, 6)
        bar.Add(wx.StaticText(p, label=_("Korisnik:")), 0, wx.ALIGN_CENTER_VERTICAL | wx.LEFT, 16)
        bar.Add(self.audit_user, 0, wx.LEFT, 6)
        self.audit_show = button(p, _("Prikaži"), lambda _e: self._load_audit(), primary=True)
        bar.Add(self.audit_show, 0, wx.LEFT, 16)
        s.Add(bar, 0, wx.EXPAND | wx.ALL, 12)
        self.audit_list = SimpleList(p, [(_("Vreme"), 130), (_("Korisnik"), 250), (_("Aktivnost"), 240),
                                         (_("Reklamacija"), 110), (_("Detalji"), 260)])
        self.audit_list.Bind(wx.EVT_LIST_ITEM_ACTIVATED, self._open_audit_row)
        s.Add(self.audit_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        self.access_list = SimpleList(p, [(_("Vreme"), 130), (_("Korisnik"), 180), (_("Šta se desilo"), 370),
                                          (_("IP adresa"), 210), (_("Uređaj"), 200)])
        self.access_list.Hide()
        s.Add(self.access_list, 1, wx.EXPAND | wx.LEFT | wx.RIGHT, 12)
        self.audit_note = theme.muted(p, "")
        s.Add(self.audit_note, 0, wx.ALL, 12)
        p.SetSizer(s)
        self.audit_preset.SetSelection(self.audit_preset_keys.index("ovaj_mesec"))
        self._audit_apply_preset()
        self.audit_preset.Bind(wx.EVT_CHOICE, lambda _e: self._audit_apply_preset())
        for t in (self.audit_from, self.audit_to):
            t.Bind(wx.EVT_TEXT, lambda _e: self.audit_preset.SetSelection(self.audit_preset_keys.index("proizvoljno")))
        return p

    def _save_lock(self, _evt: wx.CommandEvent) -> None:
        minutes = self.lock_minutes.GetValue()

        def save() -> bool:
            self.state.settings.set_int(self.state.user, SESSION_TIMEOUT_KEY, minutes)
            return True

        if run_action(self, save):
            self.state.refresh_lock_timeout(minutes)
            show_info(self, _(f"Sačuvano. Program se zaključava posle {minutes} min bez rada.") + (
                "\n" + _("Na ostalim računarima važi posle njihove sledeće sinhronizacije.") if self.server else ""))

    def _audit_apply_preset(self) -> None:
        rng = period_preset(self.audit_preset_keys[self.audit_preset.GetSelection()],
                            self.state.clock().astimezone().date())
        if rng is not None:
            self.audit_from.ChangeValue(fmt_date(rng[0]))
            self.audit_to.ChangeValue(fmt_date(rng[1]))

    def _load_audit_users(self) -> None:
        ctx = self.state.user
        rows = run_action(self, lambda: self.state.users.list_users(ctx)) or []
        current = self.audit_user_ids[self.audit_user.GetSelection()] if self.audit_user.GetSelection() > 0 else None
        rows = sorted(rows, key=lambda r: natural_key(r.display_name or r.username))
        self.audit_user_ids = [None] + [r.user_id for r in rows]
        self.audit_user.Set([_("Svi korisnici")] + [r.display_name or r.username for r in rows])
        self.audit_user.SetSelection(self.audit_user_ids.index(current) if current in self.audit_user_ids else 0)

    def _open_audit_row(self, _evt: wx.ListEvent) -> None:
        e = self.audit_list.selected()
        if not isinstance(e, AuditEntry) or e.complaint_id is None or self.open_complaint is None:
            return
        cid = e.complaint_id
        if e.complaint_number is None:
            show_info(self, _("Ova reklamacija više nije dostupna (npr. neposlata reklamacija koja je uklonjena)."))
            return
        self.open_complaint(cid)

    def _change_password(self, _evt: wx.CommandEvent) -> None:
        dlg = ChangePasswordDialog(self, self.state)
        if dlg.ShowModal() == wx.ID_OK:
            show_info(self, _("Lozinka je promenjena."))
        dlg.Destroy()

    def _verify_audit(self, _evt: wx.CommandEvent) -> None:
        problems = run_action(self, lambda: self.state.audit.verify(self.state.user))
        if problems is None:
            return
        if problems:
            show_error(self, _("Evidencija aktivnosti je IZMENJENA van programa:\n• ") + "\n• ".join(problems[:20]))
        else:
            show_info(self, _("Evidencija aktivnosti je neizmenjena (lanac kontrolnih zbirova je ispravan)."))

    def _load_audit(self) -> None:
        allowed = self.state.can(Action.MANAGE_USERS)
        online = self.state.server is None or self.state.server.online
        for w in (self.audit_preset, self.audit_from, self.audit_to, self.audit_user, self.audit_show):
            w.Enable(allowed and online)
        self.audit_btn.Enable(allowed and online and self.state.supports("audit", "verify"))
        access = self.state.server is not None and self.state.supports("audit", "access_log")
        self.audit_view.Show(access)
        self.audit_view.Enable(allowed and online)
        if not access:
            self.audit_view.SetSelection(0)
        show_access = self.audit_view.GetSelection() == 1
        self.audit_list.Show(not show_access)
        self.access_list.Show(show_access)
        self.audit_list.GetParent().Layout()
        if not allowed or not online:
            self.audit_list.set_rows([])
            self.access_list.set_rows([])
            self.audit_note.SetLabel(_("Evidenciju vidi samo administrator firme.") if not allowed else
                                     _("Evidencija aktivnosti je na serveru – vidi se kada je računar povezan."))
            return
        ctx = self.state.user
        tid = ctx.tenant_id
        assert tid is not None
        if not self.state.supports("audit", "entries"):  # stariji server: samo osnovni zapisi
            for w in (self.audit_preset, self.audit_from, self.audit_to, self.audit_user, self.audit_show):
                w.Enable(False)
            logs = run_action(self, lambda: self.state.audit.list_for_tenant(ctx, tid)) or []
            self.audit_list.set_rows([(a, [fmt_timestamp(a.occurred_at), "", audit_action(a.action), "",
                                           audit_detail(a.action, a.details or {})]) for a in logs])
            self.audit_note.SetLabel(_("Poslednjih 200 zapisa. Korisnik, broj reklamacije i izbor perioda "
                                       "prikazuju se kada se server nadogradi."))
            return
        try:
            since, until = audit_period(parse_date(self.audit_from.GetValue(), _("Period od")),  # type: ignore[arg-type]
                                        parse_date(self.audit_to.GetValue(), _("Period do")))  # type: ignore[arg-type]
        except ValidationError as exc:
            show_error(self, str(exc))
            return
        if not self.audit_user_ids:
            self._load_audit_users()
        sel = self.audit_user.GetSelection()
        f = AuditFilter(since=since, until=until, user_id=self.audit_user_ids[sel] if sel > 0 else None)
        if show_access:
            self._load_access(f)
            return
        entries = run_action(self, lambda: self.state.audit.entries(ctx, tid, f))
        if entries is None:
            return
        self.audit_list.set_rows([(e, [fmt_timestamp(e.occurred_at), audit_who(e.user_name, e.seller),
                                       audit_action(e.action), e.complaint_number or "",
                                       audit_detail(e.action, e.details)]) for e in entries])
        more = len(entries) >= f.limit
        self.audit_note.SetLabel(
            (_(f"Prikazano je prvih {f.limit} zapisa – suzite period ili izaberite korisnika. ") if more else
             _(f"Zapisa: {len(entries)}. ")) + _("Dvoklik na red sa brojem reklamacije otvara reklamaciju."))

    def _load_access(self, f: AuditFilter) -> None:
        """Prijave i pokušaji prijave sa IP adresom (ADR-053)."""
        ctx = self.state.user
        assert ctx.tenant_id is not None
        tid = ctx.tenant_id
        rows: list[AccessEntry] | None = run_action(self, lambda: self.state.audit.access_log(ctx, tid, f))
        if rows is None:
            return
        self.access_list.set_rows([(e, access_row(e)) for e in rows])
        self.audit_note.SetLabel(_(f"Zapisa: {len(rows)}. Beleži se od izmene 17 i čuva 90 dana. „Internet“ znači da je "
                                   "pokušaj stigao spolja."))

    # ---------------------------------------------------------------- program: nadogradnja i reset (ADR-027)
    def _program(self) -> wx.Panel:
        from reklamacije import __version__
        from reklamacije.infrastructure import update

        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        current = update.current_package()
        version = current[1].label() if current else f"{__version__} ({_('razvojna verzija')})"
        s.Add(wx.StaticText(p, label=_(f"Verzija programa: {version}")), 0, wx.ALL, 16)
        s.Add(wx.StaticText(p, label=_(f"Folder programa: {current[0] if current else '—'}")), 0, wx.LEFT, 16)
        s.Add(wx.StaticText(p, label=_(f"Folder podataka: {self.state.store.paths.root}")), 0, wx.LEFT | wx.TOP, 16)

        s.Add(theme.heading(p, _("Zauzeće prostora na ovom računaru"), 13), 0, wx.LEFT | wx.TOP, 16)
        self.usage_text = wx.StaticText(p, label="")
        s.Add(self.usage_text, 0, wx.LEFT | wx.TOP, 16)
        urow = wx.BoxSizer(wx.HORIZONTAL)
        urow.Add(button(p, _("Osveži"), lambda _e: self._load_usage()), 0)
        s.Add(urow, 0, wx.LEFT | wx.TOP, 16)
        self._load_usage()

        s.Add(theme.heading(p, _("Nadogradnja"), 13), 0, wx.LEFT | wx.TOP, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.online_btn = button(p, _("Proveri nadogradnju…"), self._check_online)
        self.update_btn = button(p, _("Nadogradi iz ZIP fajla…"), self._update_from_zip)
        row.Add(self.online_btn, 0, wx.RIGHT, 8)
        row.Add(self.update_btn, 0)
        s.Add(row, 0, wx.ALL, 16)
        enabled, _last = preferences.load_update_check(self.state.store.paths.config)
        self.daily_check = wx.CheckBox(p, label=_("Proveravaj nadogradnju jednom dnevno (samo obaveštenje)"))
        self.daily_check.SetValue(enabled)
        self.daily_check.Enable(self.admin)
        self.daily_check.Bind(wx.EVT_CHECKBOX, self._daily_changed)
        s.Add(self.daily_check, 0, wx.LEFT | wx.BOTTOM, 16)
        s.Add(theme.muted(p, _(
            "„Proveri nadogradnju“ pita GitHub za poslednje izdanje programa (šalje se samo zahtev – GitHub vidi\n"
            "adresu računara, ne podatke firme). Prihvata se samo izdanje sa potpisom vlasnika programa.\n"
            "Nadogradnja: program napravi rezervnu kopiju podataka, zatvori se, zameni svoje fajlove i ponovo se\n"
            "pokrene. Podaci (baza, prilozi, kopije) se ne diraju. Bez interneta: preuzeti ZIP → „Nadogradi iz ZIP fajla“.")),
            0, wx.LEFT | wx.RIGHT, 16)

        # reset vidi samo administrator (refresh_all); uz server – samo dok ga server dozvoljava (ADR-058)
        self.reset_box = wx.BoxSizer(wx.VERTICAL)
        self.reset_box.Add(theme.heading(p, _("Reset za probu"), 13), 0, wx.LEFT | wx.TOP, 16)
        if self.server:
            label, action = _("Obriši sve probne reklamacije…"), self._reset_server
            note = _("Privremeno, do početka zvaničnog rada: briše sve reklamacije firme na serveru, sa slikama, dokumentima i\n"
                     "podacima potrošača, a brojevi kreću iznova. Firma, prodavnice, korisnici, artikli, partneri, uređaji i\n"
                     "podešavanja ostaju. Server pre brisanja pravi rezervnu kopiju.")
        else:
            label, action = _("Resetuj program (briše sve podatke)…"), self._reset_program
            note = _("Privremeno, samo za probu programa: briše firmu, korisnike, reklamacije, priloge i podešavanja;\n"
                     "program se ponovo pokreće kao prvi put. Pre brisanja se pravi rezervna kopija „pre reseta“ –\n"
                     "rezervne kopije se ne brišu i podaci se iz njih mogu vratiti.")
        self.reset_box.Add(button(p, label, action), 0, wx.ALL, 16)
        self.reset_box.Add(theme.muted(p, note), 0, wx.LEFT | wx.RIGHT, 16)
        s.Add(self.reset_box, 0, wx.TOP, 8)
        self.reset_box.ShowItems(False)
        p.SetSizer(s)
        self.reset_page = p
        return p

    def _load_usage(self) -> None:
        from reklamacije.apps.desktop.presenters import fmt_size, fmt_time_left
        from reklamacije.infrastructure.diagnostics import days_until_full, local_growth, storage_usage

        with wx.BusyCursor():
            u = storage_usage(self.state.store.paths)
            growth = local_growth(self.state.store, u)
        lines = [_(f"Baza (reklamacije, šifarnici): {fmt_size(u.database)}"),
                 _(f"Prilozi (fotografije, dokumenti): {fmt_size(u.attachments)}")]
        if u.documents:
            lines.append(_(f"Privremeni dokumenti: {fmt_size(u.documents)}"))
        if self.server:
            lines.append(_("Rezervne kopije pravi server (dnevnik-server zauzece prikazuje zauzeće na serveru)."))
        else:
            lines.append(_(f"Rezervne kopije: {fmt_size(u.backups)}"))
        lines.append(_(f"Ukupno: {fmt_size(u.total)} – slobodno na disku: {fmt_size(u.free)}"))
        if growth is not None:
            lines.append(_(f"Rast (poslednja 3 meseca, sa kopijama): oko {fmt_size(int(growth * 30.4))} mesečno"))
        lines.append(_("Disk bi se napunio za: ") + _(fmt_time_left(days_until_full(u.free, growth))) +
                     (_(" (procena)") if growth is not None else ""))
        self.usage_text.SetLabel("\n".join(lines))
        self.usage_text.GetParent().Layout()

    def _close_then(self, action: Callable[[], None]) -> None:
        app = wx.GetApp()
        app.after_exit = action  # type: ignore[attr-defined]
        self.GetTopLevelParent().Close()

    def _update_from_zip(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.infrastructure import update

        if not self.admin:
            show_error(self, _("Nadogradnju programa može da uradi samo administrator firme."))
            return
        current = update.current_package()
        if current is None:
            show_info(self, _("Nadogradnja iz programa radi u Portable verziji (folder sa fajlom PAKET.json).\n"
                              "Ovu verziju zamenite ručno – korisničko uputstvo, odeljak 9."))
            return
        install_root, info = current
        with wx.FileDialog(self, _("Izaberite ZIP sa novom verzijom programa"), wildcard="ZIP (*.zip)|*.zip",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            path = Path(dlg.GetPath())
        cand = run_action(self, lambda: update.inspect_zip(path, info))
        if cand is None:
            return
        update_ui.install(self, cand, info, install_root, self._prepare_update, self._close_then)

    def _prepare_update(self, old: Any, new: Any) -> None:
        self.state.maintenance.authorize_update(self.state.user, old.label(), new.label())
        if not self.server:  # u radu sa serverom podaci su na serveru (kopije pravi server)
            self.state.backups.create("pre-nadogradnje")

    def _daily_changed(self, _evt: wx.CommandEvent) -> None:
        preferences.save_update_check(self.state.store.paths.config, self.daily_check.GetValue())

    def _check_online(self, _evt: wx.CommandEvent) -> None:
        if not self.admin:
            show_error(self, _("Nadogradnju programa može da uradi samo administrator firme."))
            return
        paths = self.state.store.paths
        update_ui.check_online(self, paths.config, paths.data / "privremeno", self._prepare_update, self._close_then)

    def _reset_allowed(self) -> bool:
        from reklamacije.core.services.maintenance import TEST_RESET_ENABLED

        mode, ctx = self.state.server, self.state.ctx
        if mode is None:
            return TEST_RESET_ENABLED and self.admin
        return ctx is not None and ctx.is_full_admin and mode.online and mode.info.trial_reset

    def _reset_server(self, _evt: wx.CommandEvent) -> None:
        """Brisanje probnih reklamacija na serveru, pa nova lokalna kopija (ADR-058)."""
        from reklamacije.apps.desktop.server_ui import TrialResetDialog, wait_for

        mode = self.state.server
        if mode is None:
            return
        if mode.unsent():
            show_error(self, _("Na ovom računaru ima reklamacija koje još nisu poslate na server. Prvo ih pošaljite."))
            return
        with TrialResetDialog(self) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            word, password = dlg.form.get("word"), dlg.form.value("password")
        done = wait_for(self, _("Brisanje probnih reklamacija"), _("Server pravi rezervnu kopiju i briše reklamacije…"),
                        lambda: mode.connection.clear_trial_data(word, password))
        if done is None:
            return
        wait_for(self, _("Sinhronizacija"), _("Osvežavanje podataka na ovom računaru…"), mode.sync)
        self.refresh_all()
        show_info(self, _(f"Obrisano reklamacija: {done[0]}.\nRezervna kopija na serveru: {done[1]}\n\n"
                          "Ostali računari osvežavaju se sami, pri sledećoj sinhronizaciji."))

    def _reset_program(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.core.services.maintenance import RESET_CONFIRMATION
        from reklamacije.infrastructure import update
        from reklamacije.infrastructure.data_reset import reset_local_data

        if not self.admin:
            show_error(self, _("Reset programa može da uradi samo administrator firme."))
            return
        with wx.TextEntryDialog(self, _(
                "Reset briše SVE podatke programa na ovom računaru: firmu, korisnike, reklamacije, priloge i "
                "podešavanja. Program se zatim pokreće kao prvi put.\n\nRezervne kopije ostaju, a pre brisanja se "
                f"pravi kopija „pre reseta“ iz koje se podaci mogu vratiti.\n\nZa potvrdu upišite {RESET_CONFIRMATION}:"),
                _("Reset programa za probu")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            word = dlg.GetValue()

        def prepare() -> bool:
            self.state.maintenance.authorize_reset(self.state.user, word)
            self.state.backups.create("pre-reseta")
            return True

        if not run_action(self, prepare):
            return
        paths = self.state.store.paths
        current = update.current_package()

        def after() -> None:
            reset_local_data(paths)
            if current is not None:
                update.launch(current[0] / current[1].exe, [])
            else:
                wx.MessageBox(_("Podaci su obrisani. Pokrenite program ponovo."), _("Reset programa"))

        self._close_then(after)

    # ---------------------------------------------------------------- osvežavanje
    def refresh_all(self) -> None:
        admin = self.admin
        for key, sp in self.spins.items():
            sp.SetValue(self.state.settings.get_int(key))
            sp.Enable(admin)
        for key, (pick, values) in self.choices.items():
            value = self.state.settings.get_int(key)  # noviji server može da ima vrednost koju ovaj program ne zna
            pick.SetSelection(values.index(value) if value in values else wx.NOT_FOUND)
            pick.Enable(admin)
        self.save_general.Enable(admin)
        self.lock_minutes.SetValue(self.state.lock_minutes())
        self._audit_apply_preset()  # program može danima da bude otvoren
        self.lock_minutes.Enable(admin)
        self.save_lock.Enable(admin)
        self.add_holiday_btn.Enable(admin and not self.server)
        self.remove_holiday_btn.Enable(admin and not self.server)
        self.audit_btn.Enable(admin)
        self.update_btn.Enable(admin)
        self.reset_box.ShowItems(self._reset_allowed())
        self.reset_page.Layout()
        if not self.server:
            for b in self.backup_buttons[3:]:
                b.Enable(admin)
            ctx = self.state.ctx
            full_admin = ctx is not None and ctx.is_full_admin
            self.transfer_box.GetStaticBox().Show(full_admin)
            self.transfer_box.ShowItems(full_admin)
        if self.server_panel is not None:
            self.server_panel.refresh()
            self.server_panel.load_devices()
        try:
            self._load_holidays()
            self._load_rules()
            if not self.server:
                self._load_backups()
            self.audit_user_ids = []  # spisak korisnika se ponovo čita (dodat ili preimenovan korisnik)
            self._load_audit()
        except BackupError as exc:
            show_error(self, str(exc))
