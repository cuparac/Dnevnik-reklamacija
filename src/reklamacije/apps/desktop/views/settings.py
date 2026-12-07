"""Podešavanja: opšte, praznici, zakonska pravila (pregled), rezervne kopije, bezbednost."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import wx

from reklamacije.apps.desktop import preferences, theme
from reklamacije.apps.desktop.admin_dialogs import HolidayDialog
from reklamacije.apps.desktop.dialogs import ChangePasswordDialog
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import DAY_TYPE_LABELS, DEADLINE_LABELS, fmt_date, fmt_datetime, fmt_timestamp
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.transfer_ui import export_data, import_merge
from reklamacije.apps.desktop.widgets import SimpleList, button, confirm, run_action, show_error, show_info
from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action, Role
from reklamacije.core.services.settings import SETTINGS
from reklamacije.infrastructure.backups.service import BackupInfo
from reklamacije.infrastructure.backups.sqlite_backup import BackupError

LABEL_NAMES = {"rucno": "ručna", "auto": "automatska", "pre-nadogradnje": "pre nadogradnje", "pre-uvoza": "pre uvoza"}


class SettingsView(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, on_restored: Callable[[], None],
                 lock_now: Callable[[], None]) -> None:
        super().__init__(parent)
        self.SetBackgroundColour(theme.colour(theme.PAGE_BG))
        self.state, self.on_restored = state, on_restored
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Podešavanja")), 0, wx.ALL, 18)
        self.nb = wx.Notebook(self)
        self.nb.AddPage(self._general(), _("Opšte"))
        self.nb.AddPage(self._holidays(), _("Praznici"))
        self.nb.AddPage(self._rules(), _("Zakonska pravila"))
        self.nb.AddPage(self._backups(), _("Rezervne kopije"))
        self.nb.AddPage(self._security(lock_now), _("Bezbednost"))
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
        for key, d in SETTINGS.items():
            grid.Add(wx.StaticText(p, label=_(d.label)), 0, wx.ALIGN_CENTER_VERTICAL)
            sp = wx.SpinCtrl(p, min=d.minimum, max=d.maximum, initial=d.default)
            self.spins[key] = sp
            grid.Add(sp)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(grid, 0, wx.ALL, 16)
        self.save_general = button(p, _("Sačuvaj podešavanja"), self._save_general)
        s.Add(self.save_general, 0, wx.LEFT, 16)
        s.Add(theme.muted(p, _("Zaključavanje važi od sledeće prijave. Promena broja dana za podsetnik preračunava\n"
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
            return True

        if run_action(self, save):
            show_info(self, _("Podešavanja su sačuvana."))

    # ---------------------------------------------------------------- praznici
    def _holidays(self) -> wx.Panel:
        p = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        self.holiday_list = SimpleList(p, [(_("Datum"), 120), (_("Naziv"), 320)])
        s.Add(self.holiday_list, 1, wx.EXPAND | wx.ALL, 12)
        row = wx.BoxSizer(wx.HORIZONTAL)
        self.add_holiday_btn = button(p, _("Dodaj…"), self._add_holiday)
        self.remove_holiday_btn = button(p, _("Ukloni"), self._remove_holiday)
        row.Add(self.add_holiday_btn, 0, wx.RIGHT, 6)
        row.Add(self.remove_holiday_btn)
        s.Add(row, 0, wx.LEFT | wx.BOTTOM, 12)
        s.Add(theme.muted(p, _("Praznike unosi firma. Zakonski rokovi za potrošače računaju se u kalendarskim danima;\n"
                               "praznici utiču na rokove u radnim danima (npr. ugovoreni B2B rokovi).")),
              0, wx.LEFT | wx.BOTTOM, 12)
        p.SetSizer(s)
        return p

    def _load_holidays(self) -> None:
        self.holiday_list.set_rows([(h, [fmt_date(h.day), h.name]) for h in self.state.settings.list_holidays()])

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
                               "potvrdi pravnik.")), 0, wx.LEFT | wx.BOTTOM, 12)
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
        trow.Add(button(box, _("Uvezi podatke…"), self._import_data), 0)
        self.transfer_box.Add(trow, 0, wx.ALL, 8)
        self.transfer_box.Add(theme.muted(box, _(
            "Izvoz je ZIP fajl u dokumentovanom formatu (za prelazak na drugi računar ili arhivu). Uvoz u istu firmu "
            "dodaje samo zapise kojih nema – postojeći se ne menjaju.")), 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        s.Add(self.transfer_box, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        p.SetSizer(s)
        return p

    def _import_data(self, _evt: wx.CommandEvent) -> None:
        if import_merge(self, self.state):
            self._load_backups()

    def _load_backups(self) -> None:
        items = self.state.backups.list()
        self.backup_list.set_rows([(b, [fmt_datetime(b.created_at), LABEL_NAMES.get(b.label, b.label),
                                        f"{b.size / 1024 / 1024:.1f} MB", b.app_version, b.folder.name])
                                   for b in items])
        self.backup_note.SetLabel(_(
            f"Kopije su u: {self.state.backups.root}\nKopije su šifrovane; za vraćanje na drugom računaru potreban je "
            "ključ za oporavak.\nRučne kopije se ne brišu automatski; čuva se poslednjih 10 automatskih."))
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
        s.Add(theme.heading(p, _("Evidencija aktivnosti (poslednjih 200)"), 12), 0, wx.LEFT, 12)
        self.audit_list = SimpleList(p, [(_("Vreme"), 140), (_("Aktivnost"), 260), (_("Objekat"), 160)])
        s.Add(self.audit_list, 1, wx.EXPAND | wx.ALL, 12)
        p.SetSizer(s)
        return p

    def _change_password(self, _evt: wx.CommandEvent) -> None:
        dlg = ChangePasswordDialog(self, self.state)
        if dlg.ShowModal() == wx.ID_OK:
            show_info(self, _("Lozinka je promenjena."))
        dlg.Destroy()

    def _verify_audit(self, _evt: wx.CommandEvent) -> None:
        problems = run_action(self, self.state.audit.verify_chain)
        if problems is None:
            return
        if problems:
            show_error(self, _("Evidencija aktivnosti je IZMENJENA van programa:\n• ") + "\n• ".join(problems[:20]))
        else:
            show_info(self, _("Evidencija aktivnosti je neizmenjena (lanac kontrolnih zbirova je ispravan)."))

    def _load_audit(self) -> None:
        if not self.admin:
            self.audit_list.set_rows([])
            return
        ctx = self.state.user
        assert ctx.tenant_id is not None
        logs = run_action(self, lambda: self.state.audit.list_for_tenant(ctx, ctx.tenant_id)) or []  # type: ignore[arg-type]
        self.audit_list.set_rows([(a, [fmt_timestamp(a.occurred_at), a.action, a.object_type]) for a in logs])

    # ---------------------------------------------------------------- osvežavanje
    def refresh_all(self) -> None:
        admin = self.admin
        for key, sp in self.spins.items():
            sp.SetValue(self.state.settings.get_int(key))
            sp.Enable(admin)
        self.save_general.Enable(admin)
        self.add_holiday_btn.Enable(admin)
        self.remove_holiday_btn.Enable(admin)
        self.audit_btn.Enable(admin)
        for b in self.backup_buttons[3:]:
            b.Enable(admin)
        ctx = self.state.ctx
        full_admin = ctx is not None and ctx.role is Role.TENANT_ADMIN and not ctx.scopes
        self.transfer_box.GetStaticBox().Show(full_admin)
        self.transfer_box.ShowItems(full_admin)
        try:
            self._load_holidays()
            self._load_rules()
            self._load_backups()
            self._load_audit()
        except BackupError as exc:
            show_error(self, str(exc))
