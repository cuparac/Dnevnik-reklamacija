"""Rad sa serverom u programu (ADR-028, 7.4): izbor načina rada, povezivanje računara, prijava,
pozadinsko osvežavanje lokalne kopije i deo „Server“ u Podešavanjima."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import wx

from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import fmt_datetime
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import FormDialog, SimpleList, run_action, show_error
from reklamacije.core.errors import AuthenticationError, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote.config import ServerConfig
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost, HttpTransport
from reklamacije.infrastructure.remote.mode import ServerMode, Status
from reklamacije.infrastructure.remote.replica import Replica
from reklamacije.infrastructure.remote.services import SERVICES
from reklamacije.infrastructure.security.keystore import KeyStore

log = logging.getLogger("reklamacije.gui")
SYNC_EVERY_MS = 60_000
RECONNECT_EVERY_MS = 30_000


# ---------------------------------------------------------------------- prvo pokretanje
def ask_mode(parent: wx.Window | None = None) -> str | None:
    """Prvo pokretanje: „lokalno“ (kao do sada) ili „server“. None = odustao."""
    dlg = wx.MessageDialog(parent, _(
        "Kako će ovaj računar raditi?\n\n"
        "• Samo na ovom računaru – podaci su ovde (jedan računar, bez servera).\n"
        "• Sa serverom firme – više računara radi na istim podacima; potrebna je adresa servera i kod\n"
        "  koji daje administrator firme (ili poziv vlasnika platforme za prvi računar firme)."),
        _("Dnevnik reklamacija – prvo pokretanje"), wx.YES_NO | wx.CANCEL | wx.ICON_QUESTION)
    dlg.SetYesNoCancelLabels(_("Samo na ovom računaru"), _("Sa serverom firme…"), _("Izlaz"))
    try:
        answer = dlg.ShowModal()
    finally:
        dlg.Destroy()
    if answer == wx.ID_YES:
        return "lokalno"
    return "server" if answer == wx.ID_NO else None


class ServerSetupDialog(FormDialog):
    """Povezivanje računara sa serverom: kod računara (od administratora) ili poziv (prvi administrator)."""

    def __init__(self, paths: AppPaths, keystore: KeyStore) -> None:
        super().__init__(None, _("Povezivanje sa serverom firme"), cols=1)
        self.paths, self.keystore = paths, keystore
        self.config: ServerConfig | None = None
        f = self.form
        f.text("url", _("Adresa servera"), required=True, width=320, hint="https://server.firma.rs")
        f.text("name", _("Naziv ovog računara"), required=True, hint=_("npr. Prodavnica Centar – kasa"))
        kind = f.choice("kind", _("Imam"), [("device", _("kod računara (od administratora firme)")),
                                             ("invite", _("poziv za prvog administratora firme"))])
        f.text("code", _("Kod"), required=True, hint="XXXX-XXXX-XXXX")
        f.text("username", _("Korisničko ime (poziv)"))
        f.text("display", _("Ime i prezime (poziv)"))
        f.text("password", _("Lozinka (poziv)"), password=True)
        f.text("password2", _("Ponovite lozinku (poziv)"), password=True)
        kind.Bind(wx.EVT_CHOICE, lambda _e: self._kind_changed())
        self.finish(_("Poveži"), note=_(
            "Kod računara izdaje administrator firme (Podešavanja → Server → Kod za novi računar).\n"
            "Prvi računar nove firme koristi poziv koji izdaje vlasnik platforme – tada se pravi i nalog\n"
            "administratora firme. Lozinka se ne čuva na ovom računaru."))
        self._kind_changed()

    def _kind_changed(self) -> None:
        invite = self.form.value("kind") == "invite"
        for key in ("username", "display", "password", "password2"):
            self.form.fields[key].Enable(invite)

    def submit(self) -> bool:
        f = self.form
        conn = ServerConnection(HttpTransport(f.get("url")))
        try:
            conn.health()
        except ConnectionLost as exc:
            raise ValidationError(_("Server nije dostupan na toj adresi. ") + str(exc)) from exc
        if f.value("kind") == "invite":
            if f.get("password") != f.get("password2"):
                raise ValidationError(_("Lozinke se ne poklapaju."))
            if not f.get("username"):
                raise ValidationError(_("Unesite korisničko ime administratora."))
            reg = conn.accept_invite(f.get("code"), f.get("username"), f.get("display"), f.get("password"),
                                     f.get("name"))
        else:
            reg = conn.register_device(f.get("code"), f.get("name"))
        cfg = ServerConfig(url=conn.transport.base_url, device_id=reg.device_id, tenant_id=reg.tenant_id,
                           device_name=f.get("name"))
        remote_config.save(self.paths, cfg, self.keystore, reg.device_token)
        self.config = cfg
        return True


# ---------------------------------------------------------------------- prijava
@dataclass
class ServerSignIn:
    username: str
    ctx: AuthContext
    replica: Replica
    online: bool
    connection: ServerConnection
    device_token: str


class ServerLoginDialog(FormDialog):
    def __init__(self, paths: AppPaths, keystore: KeyStore, cfg: ServerConfig, username: str = "") -> None:
        super().__init__(None, _("Prijava"), cols=1)
        self.paths, self.keystore, self.cfg = paths, keystore, cfg
        self.result: ServerSignIn | None = None
        f = self.form
        user = f.text("username", _("Korisničko ime"), username, required=True, on_enter=self._to_password)
        self._pwd = f.text("password", _("Lozinka"), required=True, password=True)
        self.finish(_("Prijavi se"), note=_(f"Server: {cfg.url}\nBez veze sa serverom moguć je samo pregled "
                                            "podataka sa poslednje sinhronizacije."))
        (self._pwd if username else user).SetFocus()

    def _to_password(self) -> None:
        self._pwd.SetFocus()
        self._pwd.SelectAll()

    def submit(self) -> bool:
        username, password = self.form.get("username").lower(), self.form.get("password")
        token = self.cfg.device_token(self.keystore)
        if not token:
            raise AuthenticationError(_("Ovaj računar nije povezan sa serverom (nedostaje token računara)."))
        conn = ServerConnection(HttpTransport(self.cfg.url))
        try:
            ctx = conn.login(username, password, token)
        except ConnectionLost:
            self.result = self._offline(conn, username, password, token)
            return True
        replica = Replica(self.cfg.replica_paths(self.paths, ctx.user_id), self.keystore)
        replica.open()
        replica.remember_login(password, ctx)
        if self.cfg.users.get(username) != ctx.user_id.hex:
            self.cfg.users[username] = ctx.user_id.hex
            remote_config.save(self.paths, self.cfg)
        self.result = ServerSignIn(username, ctx, replica, True, conn, token)
        return True

    def _offline(self, conn: ServerConnection, username: str, password: str, token: str) -> ServerSignIn:
        uid = self.cfg.users.get(username)
        if uid is None:
            raise AuthenticationError(_("Server nije dostupan, a ovaj korisnik se na ovom računaru još nije prijavio "
                                        "uz vezu – pregled bez veze nije moguć."))
        replica = Replica(self.cfg.replica_paths(self.paths, uuid.UUID(uid)), self.keystore)
        replica.open()
        ctx = replica.offline_context(password)
        if ctx is None:
            replica.close()
            raise AuthenticationError(_("Pogrešno korisničko ime ili lozinka."))
        return ServerSignIn(username, ctx, replica, False, conn, token)


def server_sign_in(state: AppState | None, paths: AppPaths, keystore: KeyStore, cfg: ServerConfig,
                   username: str = "") -> ServerSignIn | None:
    dlg = ServerLoginDialog(paths, keystore, cfg, username)
    try:
        return dlg.result if dlg.ShowModal() == wx.ID_OK else None
    finally:
        dlg.Destroy()


def build_state(sign: ServerSignIn, state: AppState | None = None) -> AppState:
    """Stanje programa za prijavljenog korisnika; postojeće stanje (ponovna prijava) se preusmerava na
    njegovu lokalnu kopiju, pa ekrani koji ga drže rade dalje."""
    if state is None:
        state = AppState(sign.replica.store)
    else:
        state.use_store(sign.replica.store)
    local = {name: getattr(state, name) for name in SERVICES}
    mode = ServerMode(sign.connection, sign.replica, local, sign.ctx, online=sign.online)
    state.enter_server_mode(mode, sign.username, sign.device_token)
    return state


def first_sync(parent: wx.Window | None, state: AppState) -> None:
    """Prva prijava na ovom računaru: kopija se pravi odmah (posle toga osvežavanje ide u pozadini)."""
    mode = state.server
    if mode is None or not mode.online or mode.last_sync is not None:
        return
    with wx.BusyInfo(_("Preuzimanje podataka sa servera…")):
        run_action(parent, mode.sync)


# ---------------------------------------------------------------------- pozadinsko osvežavanje
class BackgroundSync:
    """Osvežava lokalnu kopiju u pozadini (na vezi) i proverava da li se veza vratila (bez veze)."""

    def __init__(self, frame: wx.Window, state: AppState, on_change) -> None:  # noqa: ANN001
        self.state, self.on_change = state, on_change
        self.timer = wx.Timer(frame)
        frame.Bind(wx.EVT_TIMER, self._tick, self.timer)
        self._busy = False
        assert state.server is not None
        state.server.listeners.append(lambda: wx.CallAfter(self.on_change))

    def start(self) -> None:
        self.timer.Start(SYNC_EVERY_MS if self.state.server and self.state.server.online else RECONNECT_EVERY_MS)
        self.run_now()

    def stop(self) -> None:
        self.timer.Stop()

    def _tick(self, _evt: wx.TimerEvent) -> None:
        self.run_now()

    def run_now(self) -> None:
        mode = self.state.server
        if mode is None or self._busy:
            return
        self._busy = True

        def work() -> None:
            try:
                if not mode.online:
                    mode.try_reconnect()
                if mode.online:
                    mode.sync()
            except Exception:  # noqa: BLE001 – stanje se vidi u statusnoj traci, detalji u dnevniku
                log.exception("Osvežavanje lokalne kopije nije uspelo")
            finally:
                self._busy = False
                wx.CallAfter(self._reschedule)

        threading.Thread(target=work, name="sinhronizacija", daemon=True).start()

    def _reschedule(self) -> None:
        mode = self.state.server
        if mode is not None and self.timer.IsRunning():
            self.timer.Start(SYNC_EVERY_MS if mode.online else RECONNECT_EVERY_MS)


def status_text(state: AppState) -> str:
    mode = state.server
    if mode is None:
        return ""
    last = mode.last_sync
    when = fmt_datetime(last) if last else _("još nije")
    return f"●  {_(mode.status.value)} – " + _(f"poslednja sinhronizacija: {when}")


# ---------------------------------------------------------------------- Podešavanja → Server
class ServerPanel(wx.Panel):
    def __init__(self, parent: wx.Window, state: AppState, cfg: ServerConfig | None) -> None:
        super().__init__(parent)
        self.state, self.cfg = state, cfg
        s = wx.BoxSizer(wx.VERTICAL)
        self.info = wx.StaticText(self, label="")
        s.Add(self.info, 0, wx.BOTTOM, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        sync = wx.Button(self, label=_("Sinhronizuj sada"))
        sync.Bind(wx.EVT_BUTTON, lambda _e: self._sync())
        row.Add(sync, 0, wx.RIGHT, 8)
        if state.can(Action.MANAGE_USERS):
            code = wx.Button(self, label=_("Kod za novi računar…"))
            code.Bind(wx.EVT_BUTTON, lambda _e: self._code())
            devices = wx.Button(self, label=_("Računari firme…"))
            devices.Bind(wx.EVT_BUTTON, lambda _e: DevicesDialog(self, state).ShowAndDestroy())
            row.Add(code, 0, wx.RIGHT, 8)
            row.Add(devices, 0)
        s.Add(row, 0)
        self.SetSizer(s)
        self.refresh()

    def refresh(self) -> None:
        mode = self.state.server
        if mode is None or self.cfg is None:
            return
        self.info.SetLabel(_(f"Server: {self.cfg.url}\nOvaj računar: {self.cfg.device_name}\n") + status_text(self.state))

    def _sync(self) -> None:
        mode = self.state.server
        if mode is None:
            return
        if not mode.online and not run_action(self, mode.try_reconnect):
            show_error(self, _("Server nije dostupan – lokalna kopija se ne može osvežiti."))
            return
        run_action(self, mode.sync)
        self.refresh()

    def _code(self) -> None:
        mode = self.state.server
        assert mode is not None
        code = run_action(self, mode.connection.create_device_code)
        if code:
            wx.MessageBox(_(f"Kod za novi računar: {code}\n\nKod važi 24 sata i može se iskoristiti jednom.\n"
                            "Na novom računaru: prvo pokretanje → „Sa serverom firme…“ → kod računara."),
                          _("Kod za novi računar"), wx.OK | wx.ICON_INFORMATION, self)


class DevicesDialog(wx.Dialog):
    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, title=_("Računari firme"), size=wx.Size(760, 420),
                         style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        self.state = state
        s = wx.BoxSizer(wx.VERTICAL)
        self.list = SimpleList(self, [(_("Naziv"), 220), (_("Sistem"), 170), (_("Verzija"), 70), (_("Stanje"), 90),
                                      (_("Poslednji put"), 150)])
        s.Add(self.list, 1, wx.EXPAND | wx.ALL, 12)
        revoke = wx.Button(self, label=_("Opozovi izabrani računar"))
        revoke.Bind(wx.EVT_BUTTON, lambda _e: self._revoke())
        close = wx.Button(self, wx.ID_CANCEL, _("Zatvori"))
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(revoke, 0, wx.RIGHT, 8)
        row.AddStretchSpacer()
        row.Add(close, 0)
        s.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 12)
        self.SetSizer(s)
        self._load()

    def ShowAndDestroy(self) -> None:  # noqa: N802 – kao wx metode
        self.ShowModal()
        self.Destroy()

    def _load(self) -> None:
        from datetime import datetime

        mode = self.state.server
        assert mode is not None
        devices = run_action(self, mode.connection.devices) or []
        status = {"active": _("aktivan"), "revoked": _("opozvan")}
        rows: list[tuple[Any, Sequence[str]]] = []
        for d in devices:
            last = d.get("poslednji_put")
            rows.append((d, [str(d["naziv"]), str(d["os"]), str(d["verzija"]),
                             status.get(str(d["status"]), str(d["status"])),
                             fmt_datetime(datetime.fromisoformat(last)) if last else ""]))
        self.list.set_rows(rows)

    def _revoke(self) -> None:
        d = self.list.selected()
        mode = self.state.server
        if d is None or mode is None:
            return
        if wx.MessageBox(_(f"Opozvati računar „{d['naziv']}“?\n\nNa njemu se više niko neće moći prijaviti na "
                           "server. Lokalna kopija na tom računaru se ne briše odmah (vidi uputstvo)."),
                         _("Opoziv računara"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        run_action(self, lambda: mode.connection.revoke_device(uuid.UUID(d["id"])))
        self._load()
