"""Mejl iz programa (ADR-036): Podešavanja → Mejl i slanje poruke (kod za novi računar)."""

from __future__ import annotations

import logging
from pathlib import Path

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import Form, button, confirm, run_action, show_info
from reklamacije.core.security.permissions import Action
from reklamacije.infrastructure import mail
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.security.keystore import KeyStore

log = logging.getLogger(__name__)


def can_mail(state: AppState) -> bool:
    return state.ctx is not None and state.can(Action.MANAGE_USERS)


def mail_place(state: AppState) -> tuple[Path, KeyStore]:
    """Podešavanje mejla pripada računaru (ne korisniku ni kopiji podataka sa servera)."""
    if state.server is not None:
        replica = state.server.replica
        return AppPaths(replica.paths.root.parent.parent).config, replica.keystore  # <podaci>/ServerKopija/<k>
    return state.store.paths.config, state.store.keystore


def send_and_note(state: AppState, to: str, subject: str, body: str, kind: str) -> bool:
    """Šalje poruku i beleži u evidenciju vrstu poruke (bez primaoca i sadržaja)."""
    config, keystore = mail_place(state)
    settings = mail.load(config)
    if settings is None:
        raise mail.MailError(_("Mejl nije podešen na ovom računaru (Podešavanja → Mejl)."))
    mail.send(settings, keystore, to, subject, body)
    try:
        state.audit.note_mail_sent(state.user, kind)
    except Exception:  # noqa: BLE001 – poruka je već poslata; izostanak zapisa ide u dnevnik programa
        log.warning("Slanje mejla nije upisano u evidenciju (vrsta: %s)", kind)
    return True


class MailPanel(wx.Panel):
    """Podešavanja → Mejl: server za slanje, port, adresa i lozinka za aplikacije (u Keychain/DPAPI)."""

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent)
        self.state = state
        self.config, self.keystore = mail_place(state)
        current = mail.load(self.config)
        has_password = self.keystore.get(mail.PASSWORD_KEY) is not None if current else False
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.muted(self, _(
            "Program šalje mejl samo kada vi to pokrenete (npr. kod za novi računar).\n"
            "Podešavanje važi za ovaj računar; lozinka se čuva u zaštićenom skladištu sistema,\n"
            "ne u bazi i ne na serveru.")), 0, wx.ALL, 16)
        self.form = Form(self, cols=1)
        f = self.form
        self.address = f.text("adresa", _("Mejl adresa za slanje"), current.address if current else "", required=True,
                              width=300, hint="ime@gmail.com")
        self.address.Bind(wx.EVT_KILL_FOCUS, self._suggest)
        f.text("server", _("Server za slanje"), current.host if current else "", required=True, width=300,
               hint="smtp.gmail.com")
        f.text("port", _("Port"), str(current.port) if current else "587", required=True, width=80)
        f.text("lozinka", _("Lozinka za aplikacije"), password=True, width=300,
               hint=_("sačuvana – ostavite prazno da ostane") if has_password else "")
        f.text("ime", _("Ime pošiljaoca"), current.sender_name if current else _("Dnevnik reklamacija"), width=300)
        s.Add(f.grid, 0, wx.LEFT | wx.RIGHT, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(button(self, _("Sačuvaj"), lambda _e: self._save_and_tell(), primary=True), 0, wx.RIGHT, 8)
        row.Add(button(self, _("Pošalji probni mejl…"), self._test), 0, wx.RIGHT, 8)
        row.Add(button(self, _("Ukloni podešavanje"), self._remove), 0)
        s.Add(row, 0, wx.ALL, 16)
        s.Add(theme.muted(self, _(
            "Gmail: server smtp.gmail.com, port 587. Umesto lozinke naloga upišite lozinku za aplikacije:\n"
            "Google nalog → Bezbednost → Prijava u dva koraka (uključiti) → Lozinke za aplikacije.\n"
            "Lozinka za aplikacije se može opozvati u Google nalogu bilo kada.")), 0, wx.LEFT | wx.RIGHT, 16)
        self.SetSizer(s)

    def _suggest(self, evt: wx.FocusEvent) -> None:
        evt.Skip()
        known = mail.suggest_server(self.form.get("adresa"))
        server = self.form.fields["server"]
        if known and isinstance(server, wx.TextCtrl) and not server.GetValue().strip():
            server.ChangeValue(known[0])
            port = self.form.fields["port"]
            assert isinstance(port, wx.TextCtrl)
            port.ChangeValue(str(known[1]))

    def _read(self) -> mail.MailSettings:
        try:
            port = int(self.form.get("port"))
        except ValueError:
            raise mail.MailError(_("Port mejl servera je broj (za Gmail: 587).")) from None
        return mail.MailSettings(self.form.get("server"), port, self.form.get("adresa"), self.form.get("ime"))

    def _save_and_tell(self) -> None:
        if self._save():
            show_info(self, _("Podešavanje mejla je sačuvano. Proverite ga probnim mejlom."))

    def _save(self) -> bool:
        password = self.form.get("lozinka") or None

        def save() -> bool:
            mail.save(self.config, self._read(), self.keystore, password)
            return True

        if run_action(self, save):
            pw = self.form.fields["lozinka"]
            assert isinstance(pw, wx.TextCtrl)
            pw.ChangeValue("")
            pw.SetHint(_("sačuvana – ostavite prazno da ostane"))
            return True
        return False

    def _test(self, _evt: wx.CommandEvent) -> None:
        if not self._save():
            return
        with wx.TextEntryDialog(self, _("Kome da se pošalje probni mejl?"), _("Probni mejl"),
                                self.form.get("adresa")) as dlg:
            if dlg.ShowModal() != wx.ID_OK:
                return
            to = dlg.GetValue()
        body = _("Ovo je probna poruka iz programa Dnevnik reklamacija – slanje mejla je ispravno podešeno.")
        if run_action(self, lambda: send_and_note(self.state, to, _("Dnevnik reklamacija – probni mejl"), body,
                                                  "probni_mejl")):
            show_info(self, _("Probni mejl je poslat. Proverite prijem (i folder neželjene pošte)."))

    def _remove(self, _evt: wx.CommandEvent) -> None:
        if not confirm(self, _("Ukloniti podešavanje mejla i sačuvanu lozinku sa ovog računara?")):
            return
        if run_action(self, lambda: mail.remove(self.config, self.keystore) or True):
            for key in ("adresa", "server", "lozinka"):
                ctrl = self.form.fields[key]
                assert isinstance(ctrl, wx.TextCtrl)
                ctrl.ChangeValue("")
                ctrl.SetHint("")
            show_info(self, _("Podešavanje mejla je uklonjeno."))
