"""Rad sa serverom u programu (ADR-028, 7.4): izbor načina rada, povezivanje računara, prijava,
pozadinsko osvežavanje lokalne kopije i deo „Server“ u Podešavanjima."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import wx
from sqlalchemy.exc import SQLAlchemyError

from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import fmt_datetime, fmt_size
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import FormDialog, SimpleList, place_dialog, run_action, show_error
from reklamacije.core.devices import DeviceKind, display_name, kind_of
from reklamacije.core.errors import AuthenticationError, DeviceRevoked, DomainError, UpdateRequired, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services.maintenance import RESET_CONFIRMATION
from reklamacije.infrastructure.diagnostics import server_disk_warning
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote.config import ServerConfig
from reklamacije.infrastructure.remote.connection import Registered, ServerConnection
from reklamacije.infrastructure.remote.http import (
    DEFAULT_PORT,
    ConnectionLost,
    HttpTransport,
    UntrustedCertificate,
    fetch_ca,
    server_url,
    split_url,
)
from reklamacije.infrastructure.remote.mode import REVOKED_MESSAGE, ServerMode, Status
from reklamacije.infrastructure.remote.outbox import PROBLEM, OutboxError, open_outbox
from reklamacije.infrastructure.remote.replica import Replica, SyncProgress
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


def connect(parent: wx.Window | None, url: str) -> ServerConnection:
    """Veza sa serverom pri povezivanju računara. Ako server ima sertifikat firme (ADR-030), administrator
    potvrđuje otisak koji je ispisala komanda ``dnevnik-server sertifikat`` – posle toga program veruje
    samo tom sertifikatu."""
    conn = ServerConnection(HttpTransport(url))
    try:
        conn.health()
        return conn
    except UntrustedCertificate:
        pem, fp = fetch_ca(url)
    except ConnectionLost as exc:
        raise ValidationError(_("Server nije dostupan na toj adresi. ") + str(exc)) from exc
    question = _("Server koristi sertifikat firme. Otisak sertifikata:\n\n") + _split_fp(fp) + _(
        "\n\nUporedite ga sa otiskom koji je ispisala komanda „dnevnik-server sertifikat“ na serveru (ili koji "
        "vam je dao administrator). Ako se NE poklapa, ne povezujte se – neko se možda predstavlja kao server.\n\n"
        "Da li se otisak poklapa?")
    dlg = wx.MessageDialog(parent, question, _("Sertifikat servera"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING)
    dlg.SetYesNoLabels(_("Poklapa se"), _("Ne poklapa se"))
    answer = dlg.ShowModal()
    dlg.Destroy()
    if answer != wx.ID_YES:
        raise ValidationError(_("Povezivanje je otkazano – otisak sertifikata nije potvrđen."))
    conn = ServerConnection(HttpTransport(url, ca_pem=pem))
    try:
        conn.health()
    except ConnectionLost as exc:
        raise ValidationError(_("Server nije dostupan sa potvrđenim sertifikatom. ") + str(exc)) from exc
    return conn


ADDRESS_HINT = "192.168.1.50 ili server.firma.rs"
ADDRESS_NOTE = ("Adresa: IP adresa ili ime servera (može i link https://…); port je poseban (podrazumevano 8443).\n"
                "Rezervne adrese – npr. javna adresa za rad van firme (program bira onu koja radi).")


def address_fields(form: Any, url: str = "") -> None:
    """Adresa servera, port i rezervne adrese – posebna polja (ADR-035)."""
    host, port = split_url(url) if url else ("", DEFAULT_PORT)
    form.text("url", _("Adresa servera"), host, required=True, width=320, hint=ADDRESS_HINT)
    form.text("port", _("Port"), port, width=80, hint=DEFAULT_PORT)
    form.text("alternates", _("Rezervne adrese (opciono, jedna po redu)"), multiline=True, width=320)


def read_address(form: Any) -> tuple[str, list[str]]:
    url = server_url(form.get("url"), form.get("port"))
    return url, remote_config.parse_alternates(url, form.get("alternates"), form.get("port"))


def _split_fp(fp: str) -> str:
    """Otisak u dva reda (lakše poređenje)."""
    half = len(fp) // 2 + 1
    return fp[:half - 1] + "\n" + fp[half:]


PHONE_REVISION = 14  # od ove izmene server izdaje posebne kodove za veb (ADR-050)


class ServerSetupDialog(FormDialog):
    """Povezivanje računara sa serverom: kod računara (od administratora) ili poziv (prvi administrator)."""

    def __init__(self, paths: AppPaths, keystore: KeyStore, url: str = "") -> None:
        super().__init__(None, _("Povezivanje sa serverom firme"), cols=1)
        self.paths, self.keystore = paths, keystore
        self.config: ServerConfig | None = None
        f = self.form
        address_fields(f, url)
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
            "Kod računara izdaje administrator firme (Podešavanja → Server → Računari).\n"
            "Prvi računar nove firme koristi poziv koji izdaje vlasnik platforme – tada se pravi i nalog\n"
            "administratora firme. Lozinka se ne čuva na ovom računaru.\n") + _(ADDRESS_NOTE))
        self._kind_changed()

    def _kind_changed(self) -> None:
        invite = self.form.value("kind") == "invite"
        for key in ("username", "display", "password", "password2"):
            self.form.fields[key].Enable(invite)

    def submit(self) -> bool:
        f = self.form
        url, alternates = read_address(f)
        conn = connect(self, url)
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
                           device_name=reg.name or f.get("name"), ca_pem=conn.transport.ca_pem, alternates=alternates)
        remote_config.save(self.paths, cfg, self.keystore, reg.device_token)
        self.config = cfg
        return True


# ---------------------------------------------------------------------- prelazak firme na server (7.5)
class MigrateDialog(FormDialog):
    """Lokalni režim → server: izvoz firme se šalje serveru, ovaj računar postaje prvi računar firme.

    Lokalna baza se ne briše: ostaje kao arhiva (pre prelaska se pravi i rezervna kopija), ali se posle
    prelaska više ne koristi za rad."""

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        super().__init__(parent, _("Prebacivanje firme na server"), cols=1)
        self.state = state
        self.config: ServerConfig | None = None
        f = self.form
        address_fields(f)
        f.text("code", _("Kod za prelazak (od vlasnika platforme)"), required=True, hint="XXXX-XXXX-XXXX")
        f.text("name", _("Naziv ovog računara"), required=True, hint=_("npr. Kancelarija – PC1"))
        f.text("password", _(f"Vaša lozinka ({state.username})"), required=True, password=True)
        self.finish(_("Prebaci na server"), note=_(
            "Svi podaci firme (reklamacije, prilozi, šifarnici, korisnici sa svojim lozinkama) prenose se na\n"
            "server; brojevi reklamacija se nastavljaju. Pre slanja se pravi rezervna kopija. Lokalna baza ostaje\n"
            "na ovom računaru kao arhiva, ali se posle prelaska ne koristi – program radi sa serverom.\n"
            "Drugi računari firme se zatim povezuju kodom računara (Podešavanja → Server).\n") + _(ADDRESS_NOTE))

    def submit(self) -> bool:
        f, st = self.form, self.state
        ctx = st.user
        # ista provera kao otključavanje (brojač pogrešnih pokušaja); server proverava ponovo prema izvozu
        if st.auth.login(st.username, f.get("password")) != ctx.user_id:
            raise AuthenticationError(_("Lozinka nije ispravna."))
        url, alternates = read_address(f)
        conn = connect(self, url)
        temp = st.store.paths.data / "privremeno"
        temp.mkdir(parents=True, exist_ok=True)
        export = temp / f"prelazak-{uuid.uuid4().hex}.zip"
        try:
            with wx.BusyInfo(_("Rezervna kopija i izvoz podataka firme…")):
                st.backups.create("pre-prelaska")
                st.transfer.export_tenant(ctx, export)
            reg = self._send(conn, export)
        finally:
            export.unlink(missing_ok=True)  # izvoz nije šifrovan – ne ostaje na disku
        assert reg.user_id is not None
        cfg = ServerConfig(url=conn.transport.base_url, device_id=reg.device_id, tenant_id=reg.tenant_id,
                           device_name=f.get("name"), users={st.username: reg.user_id.hex},
                           ca_pem=conn.transport.ca_pem, alternates=alternates)
        remote_config.save(st.store.paths, cfg, st.store.keystore, reg.device_token)
        st.transfer.record_moved_to_server(ctx, cfg.url)
        self.config = cfg
        return True

    def _send(self, conn: ServerConnection, export: Path) -> Registered:
        size = max(export.stat().st_size, 1)
        progress = wx.ProgressDialog(_("Prebacivanje na server"), _("Slanje podataka firme…"), maximum=1000,
                                     parent=self, style=wx.PD_APP_MODAL | wx.PD_AUTO_HIDE | wx.PD_ELAPSED_TIME)

        def step(sent: int, total: int) -> None:
            progress.Update(min(999, sent * 1000 // max(total, size)),
                            _(f"Poslato {sent / 1048576:.1f} od {total / 1048576:.1f} MB"))

        try:
            reg = conn.migrate(export, self.form.get("code"), self.state.username, self.form.get("password"),
                               self.form.get("name"), progress=step)
            progress.Update(999, _("Server je upisao podatke."))
            return reg
        finally:
            progress.Destroy()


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
        self.revoked = False
        self.update_required = ""  # poruka servera: ova verzija programa je prestara (ADR-031)
        f = self.form
        user = f.text("username", _("Korisničko ime"), username, required=True, on_enter=self._to_password)
        self._pwd = f.text("password", _("Lozinka"), required=True, password=True)
        self.finish(_("Prijavi se"), note=_(f"Server: {cfg.url}\nBez veze sa serverom moguć je pregled podataka sa "
                                            "poslednje sinhronizacije,\na na računaru prodavnice i unos novih "
                                            "reklamacija."))
        (self._pwd if username else user).SetFocus()

    def _to_password(self) -> None:
        self._pwd.SetFocus()
        self._pwd.SelectAll()

    def submit(self) -> bool:
        username, password = self.form.get("username").lower(), self.form.get("password")
        token = self.cfg.device_token(self.keystore)
        if not token:
            raise AuthenticationError(_("Ovaj računar više nije povezan sa serverom. Zatvorite program i pokrenite ga "
                                        "ponovo, pa ga povežite novim kodom."))
        conn = ServerConnection(self.cfg.transport(on_switch=self._address_switched))
        try:
            ctx = conn.login(username, password, token)
        except ConnectionLost:
            self.result = self._offline(conn, username, password, token)
            return True
        except DeviceRevoked:
            self.revoked = True  # obrada posle zatvaranja dijaloga (brisanje kopije)
            return True
        except UpdateRequired as exc:
            self.update_required = str(exc)  # ponuda nadogradnje posle zatvaranja dijaloga
            return True
        replica = Replica(self.cfg.replica_paths(self.paths, ctx.user_id), self.keystore)
        replica.open()
        replica.remember_login(password, ctx)
        if self.cfg.users.get(username) != ctx.user_id.hex:
            self.cfg.users[username] = ctx.user_id.hex
            remote_config.save(self.paths, self.cfg)
        self.result = ServerSignIn(username, ctx, replica, True, conn, token)
        return True

    def _address_switched(self, url: str) -> None:
        """Proradila je druga adresa servera (ADR-035) – sledeći put se ona proba prva."""
        self.cfg.last_url = url
        try:
            remote_config.save(self.paths, self.cfg)
        except OSError:
            pass  # samo redosled probanja; adresa se ponovo nađe

    def _offline(self, conn: ServerConnection, username: str, password: str, token: str) -> ServerSignIn:
        uid = self.cfg.users.get(username)
        if uid is None:
            raise AuthenticationError(_("Server nije dostupan, a ovaj korisnik se na ovom računaru još nije prijavio "
                                        "uz vezu – pregled bez veze nije moguć."))
        replica = Replica(self.cfg.replica_paths(self.paths, uuid.UUID(uid)), self.keystore)
        replica.open()
        try:
            ctx = replica.offline_context(password)  # posle roka bez veze – greška (pregled zaključan)
        except AuthenticationError:
            replica.close()
            raise
        if ctx is None:
            replica.close()
            raise AuthenticationError(_("Pogrešno korisničko ime ili lozinka."))
        return ServerSignIn(username, ctx, replica, False, conn, token)


def server_sign_in(state: AppState | None, paths: AppPaths, keystore: KeyStore, cfg: ServerConfig,
                   username: str = "", before_wipe: Callable[[], None] | None = None) -> ServerSignIn | None:
    """Prijava; ako je server opozvao računar – brisanje lokalnih kopija i ``None`` (program se zatvara).
    ``before_wipe`` – zatvaranje kopije koja je još otvorena (ponovna prijava)."""
    dlg = ServerLoginDialog(paths, keystore, cfg, username)
    try:
        ok = dlg.ShowModal() == wx.ID_OK
        revoked, result, required = dlg.revoked, dlg.result, dlg.update_required
    finally:
        dlg.Destroy()
    if required:
        from reklamacije.apps.desktop import update_ui

        # zamena programa počinje kada se ovaj program zatvori (pomoćni proces čeka njegov kraj)
        if update_ui.required_by_server(required, paths.config, paths.data / "privremeno"):
            # ponovna prijava iz otvorenog programa: zatvoriti sve prozore, da bi zamena mogla da počne
            wx.CallAfter(_close_all_windows)
        return None
    if revoked:
        if before_wipe is not None:
            before_wipe()
        forget_device_files(None, paths, keystore, cfg)
        return None
    return result if ok else None


def _close_all_windows() -> None:
    for window in list(wx.GetTopLevelWindows()):  # pyright: ignore[reportCallIssue] – greška u wx stub-u
        window.Close(True)


def forget_device_files(parent: wx.Window | None, paths: AppPaths, keystore: KeyStore,
                        cfg: ServerConfig | None) -> None:
    try:
        remote_config.forget_device(paths, keystore, cfg)
        msg = REVOKED_MESSAGE.replace("se briše", "je obrisana")
    except OSError:
        log.exception("Brisanje lokalne kopije posle opoziva nije uspelo")
        msg = _("Pristup ovog računara serveru je opozvan. Lokalnu kopiju nije bilo moguće obrisati u celosti – "
                "javite administratoru.")
    if parent is None:
        wx.MessageBox(_(msg), _("Pristup opozvan"), wx.OK | wx.ICON_WARNING)
    else:
        wx.MessageBox(_(msg), _("Pristup opozvan"), wx.OK | wx.ICON_WARNING, parent)


def forget_this_device(parent: wx.Window | None, replica: Replica, cfg: ServerConfig | None) -> None:
    """Opoziv tokom rada: kopija se zatvara pa briše (sa ključem), zajedno sa tokenom i podešavanjem."""
    replica.close()
    forget_device_files(parent, AppPaths(replica.paths.root.parent.parent), replica.keystore, cfg)


def build_state(sign: ServerSignIn, state: AppState | None = None, cfg: ServerConfig | None = None) -> AppState:
    """Stanje programa za prijavljenog korisnika; postojeće stanje (ponovna prijava) se preusmerava na
    njegovu lokalnu kopiju, pa ekrani koji ga drže rade dalje."""
    if state is None:
        state = AppState(sign.replica.store)
    else:
        state.close_server()
        state.use_store(sign.replica.store)
    local = {name: getattr(state, name) for name in SERVICES}
    outbox = None
    if cfg is not None:
        try:
            root = sign.replica.paths.root.parent.parent  # <podaci>/ServerKopija/<korisnik>
            outbox = open_outbox(AppPaths(root), sign.replica.keystore, cfg.tenant_id)
        except (OutboxError, OSError, SQLAlchemyError):
            log.exception("Neposlate reklamacije nisu otvorene")
            show_error(None, _("Reklamacije sačuvane bez veze sa serverom ne mogu da se otvore na ovom računaru. "
                               "Unos bez veze sada nije moguć. Javite administratoru; fajl nije obrisan."))
    mode = ServerMode(sign.connection, sign.replica, local, sign.ctx, online=sign.online, outbox=outbox,
                      device_id=cfg.device_id if cfg is not None else None)
    state.enter_server_mode(mode, sign.username, sign.device_token)
    mode.restore_unsent()
    return state


def waits_for_first_sync(mode: ServerMode, cfg: ServerConfig | None) -> bool:
    """Da li se na prvu kopiju korisnika čeka. Uz vezu se sve čita sa servera, pa svaki sledeći korisnik istog
    računara radi odmah, a kopija se pravi u pozadini (napredak je u statusnoj traci). Čeka se samo:
    prvi korisnik računara i računar za unos prodavnice – tamo se brojevi dodeljuju iz kopije (ADR-045).
    Administrator ne čeka ni tamo; do kraja preuzimanja ne može samo da unese reklamaciju (``copy_pending``)."""
    if not mode.online or mode.last_sync is not None:
        return False
    if cfg is None or len(cfg.users) < 2:
        return True
    return mode.enters_offline and mode.ctx.role is not Role.TENANT_ADMIN


def first_sync(parent: wx.Window | None, state: AppState, cfg: ServerConfig | None = None) -> None:
    """Prva kopija uz prozor sa napretkom, kada na nju mora da se čeka; inače je pravi ``BackgroundSync``."""
    mode = state.server
    if mode is None:
        return
    if not waits_for_first_sync(mode, cfg):
        mode.copy_pending = mode.online and mode.last_sync is None
        return
    box: dict[str, object] = {}

    def work() -> None:
        try:
            mode.sync()
        except Exception as exc:  # noqa: BLE001 – prikazuje se posle, u glavnoj niti
            box["greska"] = exc

    dlg = wx.ProgressDialog(_("Prva sinhronizacija"), _("Preuzimanje podataka sa servera…"), 100, parent,
                            wx.PD_APP_MODAL | wx.PD_AUTO_HIDE)
    worker = threading.Thread(target=work, name="prva-sinhronizacija", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            msg, pct = first_sync_progress(mode.progress)
            if pct is None:
                dlg.Pulse(msg)
            else:
                dlg.Update(min(pct, 99), msg)
            worker.join(0.1)
    finally:
        dlg.Destroy()
    error = box.get("greska")
    if isinstance(error, Exception):
        def fail() -> None:
            raise error

        run_action(parent, fail)  # ista poruka kao i ranije


def wait_for[T](parent: wx.Window, title: str, message: str, work: Callable[[], T]) -> T | None:
    """Duža radnja na serveru uz prozor koji pokazuje da program radi; greška se prikazuje kao u ``run_action``."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["ishod"] = work()
        except Exception as exc:  # noqa: BLE001 – prikazuje se posle, u glavnoj niti
            box["greska"] = exc

    dlg = wx.ProgressDialog(title, message, 100, parent, wx.PD_APP_MODAL | wx.PD_AUTO_HIDE)
    worker = threading.Thread(target=run, name="radnja-na-serveru", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            dlg.Pulse()
            worker.join(0.1)
    finally:
        dlg.Destroy()

    def outcome() -> T | None:
        if "greska" in box:
            raise box["greska"]
        return box.get("ishod")

    return run_action(parent, outcome)


class TrialResetDialog(FormDialog):
    """Potvrda brisanja probnih reklamacija (ADR-058): upisana reč i lozinka administratora."""

    def __init__(self, parent: wx.Window) -> None:
        super().__init__(parent, _("Brisanje probnih reklamacija"), cols=1)
        self.form.text("word", _(f"Za potvrdu upišite {RESET_CONFIRMATION}"), required=True)
        self.form.text("password", _("Vaša lozinka"), required=True, password=True)
        self.finish(ok_label="Obriši sve reklamacije", note=_(
            "Brišu se SVE reklamacije firme na serveru: B2C i B2B, u svim prodavnicama, sa prilozima.\n"
            "Pre brisanja nadogradite sve računare i proverite da su poslali sve što je uneto.\n"
            "Računar sa programom starijim od verzije 0.9.0 prikazivaće stare podatke dok se ne nadogradi."))

    def submit(self) -> bool:
        if self.form.get("word") != RESET_CONFIRMATION:
            raise ValidationError(_(f"Za potvrdu upišite reč {RESET_CONFIRMATION} (velikim slovima)."))
        return True


def first_sync_progress(p: SyncProgress | None) -> tuple[str, int | None]:
    """Tekst i procenat (None – neodređeno) za prozor prve sinhronizacije."""
    if p is None:
        return _("Povezivanje sa serverom…"), None
    if p.phase == "prilozi":
        if not p.total:
            return _("Korak 2 od 2 – preuzimanje priloga…"), None
        return _(f"Korak 2 od 2 – prilozi: {p.done} od {p.total}"), p.percent
    if p.percent is None:
        return _("Korak 1 od 2 – preuzimanje podataka…"), None
    return _(f"Korak 1 od 2 – podaci: {p.percent} %"), p.percent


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
    progress = mode.progress if mode.syncing else None
    transport = mode.connection.transport
    where = f" ({urlsplit(transport.base_url).netloc})" if len(transport.urls) > 1 and mode.online else ""
    if progress is not None:
        return f"●  {_(mode.status.value)}{where} – " + _(progress.text)
    last = mode.last_sync
    when = fmt_datetime(last) if last else _("još nije")
    unsent = mode.unsent()
    text = mode.status.value
    if mode.status is Status.OFFLINE and mode.enters_offline:
        text = "Bez veze – nove reklamacije se čuvaju na ovom računaru"
    waiting = ""
    if unsent:
        waiting = _(f"NEPOSLATO: {len(unsent)}") + (_(" (ima problema)") if any(r.state == PROBLEM for r in unsent) else "")
        waiting += " – "
    return f"●  {_(text)}{where} – {waiting}" + _(f"poslednja sinhronizacija: {when}")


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
        self.unsent_btn = wx.Button(self, label=_("Neposlate reklamacije…"))
        self.unsent_btn.Bind(wx.EVT_BUTTON, lambda _e: self._unsent())
        row.Add(self.unsent_btn, 0, wx.RIGHT, 8)
        if state.can(Action.MANAGE_USERS):
            addresses = wx.Button(self, label=_("Adrese servera…"))
            addresses.Bind(wx.EVT_BUTTON, lambda _e: self._addresses())
            row.Add(addresses, 0)
        s.Add(row, 0)
        self.devices: DevicesPanel | None = None
        if state.can(Action.MANAGE_USERS):
            self.devices = DevicesPanel(self, state)
            s.Add(self.devices, 1, wx.EXPAND | wx.TOP, 16)
        frame = wx.BoxSizer(wx.VERTICAL)
        frame.Add(s, 1, wx.EXPAND | wx.ALL, 16)
        self.SetSizer(frame)
        self.refresh()

    def refresh(self) -> None:
        mode = self.state.server
        if mode is None or self.cfg is None:
            return
        self.unsent_btn.Show(mode.enters_offline or bool(mode.unsent()))
        current = mode.connection.transport.base_url
        server = self.cfg.url if current == self.cfg.url else _(f"{current} (glavna adresa: {self.cfg.url})")
        others = len(self.cfg.alternates)
        extra = _(f"\nRezervnih adresa: {others}") if others else ""
        old = _("\nServer je starije izdanje od ovog programa – nadogradite server.") if mode.info.older_server else ""
        free = mode.info.free_space
        disk = "" if free is None else _(f"\nSlobodno na disku servera: {fmt_size(free)}") + (_(" – MALO PROSTORA!") if server_disk_warning(free) else "")
        copies = f"\n{_(mode.info.backup_warning)}" if mode.info.backup_warning else ""
        self.info.SetLabel(_(f"Server: {server}{extra}{old}{disk}{copies}\nOvaj računar: {self.cfg.device_name}\n")
                           + status_text(self.state))
        self.Layout()

    def load_devices(self) -> None:
        """Pri otvaranju podešavanja; ne posle svake sinhronizacije, da se izabrani red ne gubi."""
        if self.devices is not None:
            self.devices.load()

    def _unsent(self) -> None:
        from reklamacije.apps.desktop.unsent_ui import show_unsent

        show_unsent(self, self.state, self.state.store.paths.data / "privremeno")
        self.refresh()

    def _addresses(self) -> None:
        if self.cfg is None:
            return
        dlg = ServerAddressesDialog(self, self.state, self.cfg)
        dlg.ShowModal()
        dlg.Destroy()
        self.refresh()

    def _sync(self) -> None:
        mode = self.state.server
        if mode is None:
            return
        if not mode.online and not run_action(self, mode.try_reconnect):
            show_error(self, _("Server nije dostupan – lokalna kopija se ne može osvežiti."))
            return
        run_action(self, mode.sync)
        self.refresh()


class DeviceCodeDialog(wx.Dialog):
    """Kod za novi računar ili za veb: kopiranje i slanje mejlom preko mejl programa korisnika (bez prepisivanja)."""

    def __init__(self, parent: wx.Window, code: str, urls: list[str], state: AppState | None = None,
                 phone: bool = False, address: str = "", app: bool = False) -> None:
        from reklamacije.apps.desktop import theme
        from reklamacije.apps.desktop.mail_ui import can_mail, mail_place
        from reklamacije.apps.desktop.presenters import device_code_message, phone_code_message
        from reklamacije.infrastructure import mail

        super().__init__(parent, title=_("Kod za aplikaciju") if app else _("Kod za veb") if phone else _("Kod za novi računar"))
        self.code, self.state = code, state
        self.to: wx.TextCtrl | None = None
        self.subject, self.body = phone_code_message(code, address, app) if phone else device_code_message(code, urls)
        s = wx.BoxSizer(wx.VERTICAL)
        big = wx.StaticText(self, label=code)
        font = big.GetFont()
        font.SetPointSize(font.GetPointSize() + 8)
        font.SetWeight(wx.FONTWEIGHT_BOLD)
        big.SetFont(font)
        s.Add(big, 0, wx.ALL | wx.ALIGN_CENTER_HORIZONTAL, 16)
        computer = _("Na novom računaru: prvo pokretanje → „Sa serverom firme…“ → kod računara.\nOtisak sertifikata ne "
                     "šaljite uz kod – neka ga primalac proveri sa vama telefonom.")
        place = address or _("adresu za veb")
        s.Add(theme.muted(self, _("Kod važi 24 sata i može se iskoristiti jednom.") + "\n" + (
            _(f"U aplikaciji na Android telefonu upišite adresu servera ({place.removesuffix('/telefon/')}), naziv uređaja i kod.") if app else
            _(f"U pregledaču na telefonu ili računaru otvorite {place} i upišite naziv uređaja i kod.") if phone else computer)),
              0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        row = wx.BoxSizer(wx.HORIZONTAL)
        copy = wx.Button(self, label=_("Kopiraj kod"))
        copy.Bind(wx.EVT_BUTTON, lambda _e: self._copy(self.code, _("Kod je kopiran – nalepite ga (Ctrl+V).")))
        copy_all = wx.Button(self, label=_("Kopiraj poruku"))
        copy_all.Bind(wx.EVT_BUTTON, lambda _e: self._copy(self.body, _("Poruka sa kodom i adresom je kopirana.")))
        mail_app = wx.Button(self, label=_("Otvori u mejl programu…"))
        mail_app.Bind(wx.EVT_BUTTON, lambda _e: self._mail())
        close = wx.Button(self, wx.ID_OK, _("Zatvori"))
        for b in (copy, copy_all, mail_app):
            row.Add(b, 0, wx.RIGHT, 8)
        row.AddStretchSpacer()
        row.Add(close, 0)
        s.Add(row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        # slanje iz programa (ADR-036) – kad je mejl podešen na ovom računaru
        if state is not None and can_mail(state) and mail.load(mail_place(state)[0]) is not None:
            send_row = wx.BoxSizer(wx.HORIZONTAL)
            send_row.Add(wx.StaticText(self, label=_("Kome")), 0, wx.ALIGN_CENTER_VERTICAL | wx.RIGHT, 8)
            self.to = wx.TextCtrl(self, size=wx.Size(280, -1), style=wx.TE_PROCESS_ENTER)
            self.to.SetHint("kolega@firma.rs")
            self.to.Bind(wx.EVT_TEXT_ENTER, lambda _e: self._send())
            send_row.Add(self.to, 1, wx.RIGHT, 8)
            send = wx.Button(self, label=_("Pošalji"))
            send.Bind(wx.EVT_BUTTON, lambda _e: self._send())
            send_row.Add(send, 0)
            s.Add(send_row, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        self.status = wx.StaticText(self, label="")
        s.Add(self.status, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 16)
        self.SetSizerAndFit(s)
        place_dialog(self)

    def _copy(self, text: str, done: str) -> None:
        if wx.TheClipboard.Open():
            try:
                wx.TheClipboard.SetData(wx.TextDataObject(text))
            finally:
                wx.TheClipboard.Close()
            self.status.SetLabel(done)
        else:
            self.status.SetLabel(_("Kopiranje nije uspelo – kod prepišite."))
        self.Layout()

    def _send(self) -> None:
        from reklamacije.apps.desktop.mail_ui import send_and_note

        assert self.to is not None and self.state is not None
        to, state = self.to.GetValue(), self.state
        if run_action(self, lambda: send_and_note(state, to, self.subject, self.body, "kod_racunara")):
            self.status.SetLabel(_(f"Kod je poslat na {to.strip()}."))
            self.to.ChangeValue("")
            self.Layout()
            self.Fit()

    def _mail(self) -> None:
        import webbrowser

        from reklamacije.apps.desktop.presenters import mailto_link

        if webbrowser.open(mailto_link(self.subject, self.body)):
            self.status.SetLabel(_("Otvoren je vaš mejl program sa porukom – upišite primaoca i pošaljite."))
        else:
            self.status.SetLabel(_("Mejl program nije podešen na ovom računaru – koristite „Kopiraj poruku“."))
        self.Layout()


class ServerAddressesDialog(FormDialog):
    """Glavna adresa (ADR-060) i rezervne adrese servera na ovom računaru (ADR-035), npr. javna adresa za rad van firme."""

    def __init__(self, parent: wx.Window, state: AppState, cfg: ServerConfig) -> None:
        super().__init__(parent, _("Adrese servera"), cols=1)
        self.state, self.cfg = state, cfg
        f = self.form
        host, port = split_url(cfg.url)
        port = port or "443"
        f.text("primary", _("Glavna adresa"), host, required=True, width=360, hint="192.168.1.50")
        f.text("primary_port", _("Port glavne adrese"), port, required=True, width=80)
        f.text("alternates", _("Rezervne adrese (jedna po redu)"), remote_config.alternates_text(cfg, port),
               multiline=True, width=360, hint="moj-server.duckdns.org")
        f.text("port", _("Port rezervnih adresa"), port, width=80, hint=DEFAULT_PORT)
        self.finish(_("Sačuvaj"), note=_(
            "Kada server dobije novu IP adresu, upišite je kao glavnu. Dosadašnja ostaje kao rezervna. Izmena važi samo\n"
            "za ovaj računar, pa je ponovite na svakom.\n"
            "Program koristi adresu koja je poslednja radila; ako server na njoj ne odgovara, proba ostale.\n"
            "Upišite samo IP adresu ili ime (npr. moj-server.duckdns.org) – port je u posebnom polju; adresa\n"
            "sa svojim portom (ime:9000) koristi taj port. Svaka adresa mora biti u sertifikatu servera\n"
            "(dnevnik-server sertifikat --ime …)."))

    def submit(self) -> bool:
        primary = server_url(self.form.get("primary"), self.form.get("primary_port"))
        alternates = remote_config.parse_alternates(primary, self.form.get("alternates"), self.form.get("port"))
        mode = self.state.server
        if mode is None:
            return False
        known = (self.cfg.url, *self.cfg.alternates)
        problems = []
        for url in [u for u in (primary, *alternates) if u not in known]:
            try:
                conn = ServerConnection(HttpTransport(url, ca_pem=self.cfg.ca_pem, timeout=8))
                conn.health(timeout=8)
                if url == primary and mode.connection.token is not None:  # da li je to zaista server ove firme
                    conn.token = mode.connection.token
                    conn.server_info()
            except DeviceRevoked as exc:
                raise ValidationError(_(f"Server na adresi {url} ne poznaje ovaj računar. Adresa nije promenjena.")) from exc
            except (DomainError, RuntimeError):
                problems.append(_(f"{url} – server odgovara, ali ne prihvata vašu prijavu; proverite da li je to server vaše firme"))
            except UntrustedCertificate:
                problems.append(_(f"{url} – adresa nije u sertifikatu servera; dodajte je na serveru "
                                  "(dnevnik-server sertifikat --ime …), inače neće raditi"))
            except ConnectionLost:
                problems.append(_(f"{url} – sada ne odgovara" + (" (to je očekivano za javnu adresu iz firme)" if url != primary else "")))
        if problems and wx.MessageBox(
                _("Provera novih adresa:\n\n") + "\n".join(problems) + _("\n\nSačuvati ipak?"),
                _("Adrese servera"), wx.YES_NO | wx.ICON_QUESTION, self) != wx.YES:
            return False
        moved = primary != self.cfg.url
        remote_config.change_addresses(AppPaths(mode.replica.paths.root.parent.parent), mode.replica.keystore,  # <podaci>/ServerKopija/<k>
                                       self.cfg, primary, alternates)
        mode.connection.transport.set_addresses(primary, self.cfg.alternates, primary if moved else None)
        return True


class DevicesPanel(wx.Panel):
    """Uređaji firme u Podešavanja → Server (samo administrator), po grupama: računari, veb, mobilna aplikacija (ADR-050)."""

    TABS = ((DeviceKind.RACUNAR, "Računari"), (DeviceKind.VEB, "Veb"), (DeviceKind.APLIKACIJA, "Mobilna aplikacija"))

    def __init__(self, parent: wx.Window, state: AppState) -> None:
        from reklamacije.apps.desktop import theme

        super().__init__(parent)
        self.state = state
        self._round = 0
        s = wx.BoxSizer(wx.VERTICAL)
        s.Add(theme.heading(self, _("Uređaji firme"), 13), 0, wx.BOTTOM, 4)
        self.note = theme.muted(self, "")
        s.Add(self.note, 0, wx.BOTTOM, 8)
        self.nb = wx.Notebook(self)
        self.lists: dict[DeviceKind, SimpleList] = {}
        for kind, title in self.TABS:
            self.nb.AddPage(self._page(kind), _(title))
        s.Add(self.nb, 1, wx.EXPAND)
        self.SetSizer(s)

    def _page(self, kind: DeviceKind) -> wx.Panel:
        from reklamacije.apps.desktop import theme

        page = wx.Panel(self.nb)
        s = wx.BoxSizer(wx.VERTICAL)
        table = SimpleList(page, [(_("Naziv"), 280), (_("Sistem"), 170), (_("Verzija"), 130), (_("Stanje"), 80),
                                  (_("Poslednji put"), 130)])
        self.lists[kind] = table
        s.Add(table, 1, wx.EXPAND | wx.ALL, 8)
        row = wx.BoxSizer(wx.HORIZONTAL)
        label = {DeviceKind.RACUNAR: _("Kod za novi računar…"), DeviceKind.VEB: _("Kod za veb…"),
                 DeviceKind.APLIKACIJA: _("Kod za aplikaciju…")}[kind]
        code = wx.Button(page, label=label)
        code.Bind(wx.EVT_BUTTON, lambda _e: self._code(kind))
        revoke = wx.Button(page, label=_("Opozovi izabrani uređaj") if kind.is_web else _("Opozovi izabrani računar"))
        revoke.Bind(wx.EVT_BUTTON, lambda _e: self._revoke(kind))
        row.Add(code, 0, wx.RIGHT, 8)
        row.Add(revoke, 0)
        s.Add(row, 0, wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        page.SetSizer(s)
        return page

    def load(self) -> None:
        """Spisak se čita sa servera u pozadini – otvaranje podešavanja ne čeka mrežu i bez veze nema iskačuće poruke."""
        mode = self.state.server
        if mode is None:
            return
        self._round += 1
        mine = self._round
        self._say(_("Učitavanje…") if not any(t.data for t in self.lists.values()) else self.note.GetLabel())

        def work() -> None:
            try:
                devices, problem = mode.connection.devices(), ""
            except (DomainError, ConnectionLost) as exc:
                devices, problem = None, str(exc)
            except Exception:  # noqa: BLE001 – nit ne sme tiho da stane; detalji idu u dnevnik programa
                log.exception("Spisak uređaja nije učitan")
                devices, problem = None, _("Spisak uređaja nije učitan. Detalji su upisani u dnevnik programa.")
            wx.CallAfter(show, devices, problem)

        def show(devices: list[dict[str, Any]] | None, problem: str) -> None:
            if not self or mine != self._round:  # ekran je zatvoren ili je krenulo novo učitavanje
                return
            if devices is not None:
                self._show(devices)
            self._say(problem or _("Svaka grupa ima svoje kodove. Kod važi samo za uređaj te grupe."))

        threading.Thread(target=work, name="uredjaji", daemon=True).start()

    def _say(self, text: str) -> None:
        self.note.SetLabel(text)
        self.Layout()

    def _show(self, devices: list[dict[str, Any]]) -> None:
        from datetime import datetime

        status = {"active": _("aktivan"), "revoked": _("opozvan")}
        groups: dict[DeviceKind, list[tuple[Any, Sequence[str]]]] = {k: [] for k, _t in self.TABS}
        for d in devices:
            kind, last = kind_of(d.get("vrsta"), str(d["os"])), d.get("poslednji_put")
            name = str(d.get("ime") or str(d["naziv"]).removeprefix("Telefon – "))
            groups[kind].append((d, [display_name(kind, name), str(d["os"]), str(d["verzija"]),
                                     status.get(str(d["status"]), str(d["status"])),
                                     fmt_datetime(datetime.fromisoformat(last)) if last else ""]))
        for i, (kind, title) in enumerate(self.TABS):
            self.lists[kind].set_rows(groups[kind])
            active = sum(d["status"] == "active" for d, _cells in groups[kind])
            self.nb.SetPageText(i, _(f"{title} ({active})"))

    def _code(self, kind: DeviceKind) -> None:
        mode = self.state.server
        assert mode is not None
        address = ""
        if kind.is_web:
            if mode.info.revision < PHONE_REVISION:
                show_error(self, _("Server je starije verzije i ne izdaje kodove za veb. Prvo nadogradite server."))
                return
            code, address = run_action(self, lambda: mode.connection.create_phone_code(kind)) or ("", "")
        else:
            code = run_action(self, mode.connection.create_device_code)
        if code:
            dlg = DeviceCodeDialog(self, code, mode.connection.transport.urls, self.state, kind.is_web, address,
                                   app=kind is DeviceKind.APLIKACIJA)
            dlg.ShowModal()
            dlg.Destroy()
            self.load()

    def _stores_of(self, device_id: str) -> str:
        """Upozorenje ako računar unosi reklamacije neke prodavnice (ADR-045)."""
        st = self.state
        names = run_action(self, lambda: [s.name for e in st.org.list_business_entities(st.user)
                                          for s in st.org.list_stores(st.user, e.id)
                                          if s.device_id is not None and str(s.device_id) == device_id]) or []
        if not names:
            return ""
        return _(f"\n\nPAŽNJA: ovaj računar unosi nove reklamacije za: {', '.join(names)}. Prvo proverite da na njemu nema "
                 "neposlatih reklamacija. Posle opoziva odredite drugi računar (Organizacija → Računar za unos…).")

    def _revoke(self, kind: DeviceKind) -> None:
        d = self.lists[kind].selected()
        mode = self.state.server
        if d is None or mode is None:
            return
        if kind.is_web:
            if wx.MessageBox(_(f"Opozvati „{d['naziv']}“?\n\nPristup prestaje odmah. Na tom uređaju nema sačuvanih "
                               "reklamacija."), _("Opoziv uređaja"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING,
                             self) != wx.YES:
                return
        elif wx.MessageBox(_(f"Opozvati računar „{d['naziv']}“?\n\nNa njemu se više niko neće moći prijaviti na "
                           "server. Lokalna kopija podataka na tom računaru briše se kada se sledeći put poveže sa "
                           "serverom; računar koji se više ne poveže drži kopiju zaključanu (posle 7 dana bez veze "
                           "pregled nije moguć).") + self._stores_of(str(d["id"])),
                         _("Opoziv računara"), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_WARNING, self) != wx.YES:
            return
        run_action(self, lambda: mode.connection.revoke_device(uuid.UUID(d["id"])))
        self.load()
