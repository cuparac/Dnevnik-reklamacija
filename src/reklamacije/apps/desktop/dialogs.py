"""Dijalozi pokretanja: ključ za oporavak, prvo podešavanje, prijava, izbor firme, zaključavanje, lozinka."""

from __future__ import annotations

import uuid

import wx

from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.icons import apply_icon
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import FormDialog, _win
from reklamacije.core.errors import DomainError, ValidationError


class RecoveryKeyDialog(wx.Dialog):
    """Ključ se prikazuje jednom; korisnik mora potvrditi da ga je sačuvao."""

    def __init__(self, parent: wx.Window | None, key_text: str) -> None:
        super().__init__(parent, title=_("Ključ za oporavak podataka"))
        if parent is None:
            apply_icon(self)
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Sačuvajte ključ za oporavak"), 15), 0, wx.ALL, 16)
        s.Add(wx.StaticText(self, label=_(
            "Podaci su šifrovani. Ključ je sačuvan u zaštićenom skladištu ovog računara.\n"
            "Ključ za oporavak je potreban za vraćanje podataka na drugom računaru, posle\n"
            "reinstalacije sistema ili iz rezervne kopije. Bez njega se podaci NE MOGU povratiti.\n"
            "Zapišite ga ili odštampajte i čuvajte odvojeno od računara.")), 0, wx.LEFT | wx.RIGHT, 16)
        txt = wx.TextCtrl(self, value=key_text, style=wx.TE_READONLY | wx.TE_MULTILINE | wx.TE_CENTRE,
                          size=wx.Size(600, 56))
        txt.SetFont(wx.Font(wx.FontInfo(13).Family(wx.FONTFAMILY_TELETYPE)))
        s.Add(txt, 0, wx.EXPAND | wx.ALL, 16)
        copy = wx.Button(self, label=_("Kopiraj u privremenu memoriju"))
        copy.Bind(wx.EVT_BUTTON, lambda _e: self._copy(key_text))
        self.saved = wx.CheckBox(self, label=_("Sačuvao/la sam ključ za oporavak na sigurnom mestu"))
        s.Add(copy, 0, wx.LEFT, 16)
        s.Add(self.saved, 0, wx.ALL, 16)
        self.ok = wx.Button(self, wx.ID_OK, _("Nastavi"))
        self.ok.Disable()
        self.saved.Bind(wx.EVT_CHECKBOX, lambda _e: self.ok.Enable(self.saved.GetValue()))
        s.Add(self.ok, 0, wx.ALL | wx.ALIGN_RIGHT, 16)
        self.SetSizerAndFit(s)
        self.CentreOnScreen()
        self.Bind(wx.EVT_CLOSE, lambda e: e.Veto() if not self.saved.GetValue() else e.Skip())

    def _copy(self, text: str) -> None:
        if wx.TheClipboard.Open():
            wx.TheClipboard.SetData(wx.TextDataObject(text))
            wx.TheClipboard.Close()


class FirstRunDialog(FormDialog):
    """Prvo pokretanje (ADR-018): firma i njen administrator. Bez podrazumevanih lozinki."""

    def __init__(self, state: AppState) -> None:
        super().__init__(None, _("Prvo pokretanje – podešavanje programa"), cols=1)
        self.state = state
        self.result: tuple[uuid.UUID, uuid.UUID, str] | None = None
        self.imported = False
        f = self.form
        f.text("company", _("Naziv firme"), required=True, width=320)
        f.text("display", _("Ime i prezime administratora"), required=True)
        f.text("username", _("Korisničko ime"), required=True, hint="npr. admin")
        f.text("password", _("Lozinka"), required=True, password=True)
        f.text("password2", _("Ponovite lozinku"), required=True, password=True)
        imp = wx.Button(self.body, label=_("Uvezi postojeće podatke iz izvoza…"))
        imp.Bind(wx.EVT_BUTTON, self._import)
        self.extra.Add(imp, 0, wx.TOP, 4)
        self.finish(_("Napravi"), note=_(
            "Lozinka: bilo koja (strože pravilo administrator može da uključi u Podešavanjima).\n"
            "Administrator firme kasnije dodaje pravna lica, prodavnice i korisnike.\n"
            "Prelazite sa drugog računara? Izaberite „Uvezi postojeće podatke iz izvoza…“."))

    def _import(self, _evt: wx.CommandEvent) -> None:
        from reklamacije.apps.desktop.transfer_ui import import_first_run

        if import_first_run(self, self.state):
            self.imported = True
            self.EndModal(wx.ID_OK)

    def submit(self) -> bool:
        f = self.form
        if f.get("password") != f.get("password2"):
            raise ValidationError(_("Lozinke se ne poklapaju."))
        tid, uid = self.state.setup.create_local_installation(f.get("company"), f.get("username"),
                                                              f.get("display"), f.get("password"))
        self.result = (tid, uid, f.get("username").lower())
        return True


class LoginDialog(FormDialog):
    def __init__(self, state: AppState, title: str = "Prijava", username: str = "",
                 locked_user: bool = False) -> None:
        super().__init__(None, _(title), cols=1)
        self.state = state
        self.user_id: uuid.UUID | None = None
        f = self.form
        # Enter u korisničkom imenu prelazi na lozinku; prijava tek Enter-om u polju „Lozinka“
        user = f.text("username", _("Korisničko ime"), username, required=True, readonly=locked_user,
                      on_enter=self._to_password)
        pwd = f.text("password", _("Lozinka"), required=True, password=True)
        self.finish(_("Prijavi se"), note=_("Lokalni režim – podaci su na ovom računaru."))
        (pwd if username else user).SetFocus()
        self._user, self._pwd = user, pwd

    def _to_password(self) -> None:
        self._pwd.SetFocus()
        self._pwd.SelectAll()

    def submit(self) -> bool:
        self.user_id = self.state.auth.login(self.form.get("username"), self.form.get("password"))
        return True

    @property
    def username(self) -> str:
        return self.form.get("username").lower()


def choose_tenant(state: AppState, user_id: uuid.UUID) -> uuid.UUID | None:
    tenants = state.auth.tenants_for(user_id)
    if not tenants:
        wx.MessageBox(_("Vaš nalog nije povezan ni sa jednom aktivnom firmom."), _("Prijava"),
                      wx.OK | wx.ICON_WARNING)
        return None
    if len(tenants) == 1:
        return tenants[0][0]
    dlg = wx.SingleChoiceDialog(None, _("Izaberite firmu (klijenta):"), _("Izbor firme"),
                                [name for _id, name in tenants])
    try:
        return tenants[dlg.GetSelection()][0] if dlg.ShowModal() == wx.ID_OK else None
    finally:
        dlg.Destroy()


def unlock(parent: wx.Window | None, state: AppState) -> bool:
    """Zaključan ekran: otključava samo prijavljeni korisnik svojom lozinkom."""
    assert state.session is not None
    while True:
        dlg = wx.PasswordEntryDialog(parent, _(
            f"Program je zaključan (ručno ili zbog neaktivnosti).\nKorisnik: {state.username}\n\nUnesite lozinku:"),
            _("Program je zaključan"))
        ok = dlg.ShowModal() == wx.ID_OK
        pwd = dlg.GetValue().strip()  # kao pri prijavi
        dlg.Destroy()
        if not ok:
            return False
        try:
            state.session.unlock(state.authenticator, state.username, pwd, state.clock())
            return True
        except (DomainError, RuntimeError) as exc:  # i greška servera: inače bi program ostao sakriven
            wx.MessageBox(str(exc), _("Otključavanje"), wx.OK | wx.ICON_ERROR, _win(parent))


class ChangePasswordDialog(FormDialog):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Promena lozinke"), cols=1)
        self.state = state
        f = self.form
        f.text("old", _("Trenutna lozinka"), required=True, password=True)
        f.text("new", _("Nova lozinka"), required=True, password=True)
        f.text("new2", _("Ponovite novu lozinku"), required=True, password=True)
        self.finish()

    def submit(self) -> bool:
        if self.form.get("new") != self.form.get("new2"):
            raise ValidationError(_("Nove lozinke se ne poklapaju."))
        self.state.users.change_own_password(self.state.user, self.form.get("old"), self.form.get("new"))
        return True
