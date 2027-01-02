"""Pokretanje desktop aplikacije: otvaranje šifrovanih podataka, prvo podešavanje, prijava, glavni prozor."""

from __future__ import annotations

import io
import logging
import secrets
import shutil
import sys
import tempfile
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path

import wx
from sqlalchemy.exc import SQLAlchemyError

from reklamacije.apps.desktop import preferences, theme
from reklamacije.apps.desktop.bootstrap import AppContext, bootstrap, close_logging
from reklamacije.apps.desktop.dialogs import FirstRunDialog, RecoveryKeyDialog
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.main_frame import MainFrame, run_auto_backup_if_due, sign_in_flow
from reklamacije.apps.desktop.presenters import BACKUP_LABELS, fmt_datetime
from reklamacije.apps.desktop.state import AppState
from reklamacije.core.services.auth import MAX_FAILED
from reklamacije.core.services.settings import LAST_ATTACHMENT_CHECK_KEY, SettingsService
from reklamacije.infrastructure.backups.service import BackupService
from reklamacije.infrastructure.backups.sqlite_backup import BackupError
from reklamacije.infrastructure.database.datastore import CorruptedDatabaseError, DataState, DataStoreError
from reklamacije.infrastructure.database.migrate import MigrationError
from reklamacije.infrastructure.paths import AppPaths, DataLocationError
from reklamacije.infrastructure.remote.config import ServerConfig
from reklamacije.infrastructure.security.keystore import KeyStoreError, MemoryKeyStore

log = logging.getLogger("reklamacije.gui")
ACTIVITY_EVENTS = {wx.wxEVT_KEY_DOWN, wx.wxEVT_LEFT_DOWN, wx.wxEVT_RIGHT_DOWN, wx.wxEVT_MOUSEWHEEL}


class DesktopApp(wx.App):
    """Svaki pritisak tastera ili klik produžava sesiju (zaključavanje posle neaktivnosti)."""

    frame: MainFrame | None = None
    after_exit: Callable[[], None] | None = None  # posle zatvaranja baze: reset ili nadogradnja (ADR-027)

    def FilterEvent(self, event: wx.Event) -> int:  # noqa: N802 – wx API
        if self.frame is not None and event.GetEventType() in ACTIVITY_EVENTS:
            self.frame.touch()
        return self.Event_Skip


def _cleanup_after_update_or_reset(ctx: AppContext) -> bool:
    """Ostaci reseta za probu i nadogradnje (stari/privremeni folder programa) – u pozadini.

    Vraća True kada je ovo prvo pokretanje posle uspešne nadogradnje iz programa."""
    import threading

    from reklamacije.infrastructure import update
    from reklamacije.infrastructure.data_reset import cleanup_leftovers

    cleanup_leftovers(ctx.paths)
    args = sys.argv[1:]
    current = update.current_package()
    if update.FAILED_ARG in args and update.BUSY_ARG in args:
        wx.MessageBox(_("Nadogradnja programa nije uspela – pokrenuta je dosadašnja verzija; podaci nisu menjani.\n\n"
                        "Windows nije dozvolio zamenu foldera programa, jer ga koristi drugi prozor ili program – "
                        "najčešće je folder otvoren u File Explorer-u. Zatvorite te prozore pa ponovo pokrenite "
                        "nadogradnju."), _("Nadogradnja"), wx.OK | wx.ICON_WARNING)
    elif update.FAILED_ARG in args:
        wx.MessageBox(_("Nadogradnja programa nije uspela – pokrenuta je dosadašnja verzija; podaci nisu menjani.\n\n"
                        f"Detalji su u dnevniku programa ({ctx.paths.logs / 'dnevnik.log'}). Novu verziju možete "
                        "instalirati i ručno (uputstvo, odeljak 9)."), _("Nadogradnja"), wx.OK | wx.ICON_WARNING)
        if current is not None:  # privremeni folder neuspele nadogradnje
            threading.Thread(target=update.cleanup, args=(current[0], [update.staging_dir(current[0])]),
                             daemon=True).start()
    if update.CLEANUP_ARG in args and current is not None:
        i = args.index(update.CLEANUP_ARG)
        targets = [Path(a) for a in args[i + 1:i + 3]]
        helper = int(args[i + 3]) if len(args) > i + 3 and args[i + 3].isdigit() else None
        threading.Thread(target=update.cleanup, args=(current[0], targets, helper), daemon=True).start()
        log.info("Nadogradnja završena: verzija %s", current[1].label())
        return True
    if update.FAILED_ARG not in args and current is not None:  # zaostalo od ranije nadogradnje
        threading.Thread(target=update.cleanup_stale, args=(current[0],), daemon=True).start()
    return False


def _announce_update(ctx: AppContext, updated: bool) -> None:
    """Posle nadogradnje (iz programa ili ručne zamene foldera): poruka da je uspela i šta je novo."""
    from reklamacije import __revision__
    from reklamacije.apps.desktop.update_ui import UpdatedDialog

    seen = preferences.load_seen_revision(ctx.paths.config)
    if seen != __revision__:
        try:
            preferences.save_seen_revision(ctx.paths.config, __revision__)
        except OSError:
            log.warning("Izmena programa nije zapisana u podešavanja računara")
    if ctx.state is DataState.NEW or not (updated or (seen is not None and seen < __revision__)):
        return
    dlg = UpdatedDialog(None, seen, from_program=updated)
    dlg.ShowModal()
    dlg.Destroy()


def temp_dir_for(ctx: AppContext) -> Path:
    """Privremene dešifrovane kopije priloga (otvaranje) – u folderu podataka, brišu se pri izlasku."""
    return ctx.paths.data / "privremeno"


def open_data(ctx: AppContext) -> bool:
    """Otvara šifrovanu bazu prema stanju; prvo pokretanje prikazuje ključ za oporavak."""
    try:
        if ctx.state is DataState.NEW:
            dlg = RecoveryKeyDialog(None, ctx.store.create_new())
            dlg.ShowModal()
            dlg.Destroy()
        elif ctx.state is DataState.KEY_MISSING:
            while True:
                dlg = wx.TextEntryDialog(None, _("Ključ baze nije pronađen na ovom računaru (npr. podaci su preneti\n"
                                                 "sa drugog računara). Unesite ključ za oporavak:"),
                                         _("Ključ za oporavak"))
                ok = dlg.ShowModal() == wx.ID_OK
                text = dlg.GetValue()
                dlg.Destroy()
                if not ok:
                    return False
                try:
                    ctx.store.open_with_recovery_key(text)
                    break
                except DataStoreError as exc:
                    wx.MessageBox(str(exc), _("Ključ za oporavak"), wx.OK | wx.ICON_ERROR)
        else:
            ctx.store.open()
    except CorruptedDatabaseError as exc:
        return offer_restore(ctx, exc)
    except (DataStoreError, MigrationError, KeyStoreError, BackupError) as exc:
        wx.MessageBox(str(exc), _("Podaci nisu dostupni"), wx.OK | wx.ICON_ERROR)
        return False
    try:
        if changed := SettingsService(ctx.store).apply_changed_rules():
            log.info("Rokovi ponovo izračunati po novim pravilima: %s", changed)
        SettingsService(ctx.store).add_state_holidays(date.today())
    except SQLAlchemyError:  # oznaka ostaje, pa se pokušava pri sledećem pokretanju; stari rokovi su raniji
        log.exception("Rokovi nisu ponovo izračunati")
    return True


def offer_restore(ctx: AppContext, exc: CorruptedDatabaseError) -> bool:
    """Oštećena baza: ponudi vraćanje iz ispravne rezervne kopije (samo administrator firme).

    Oštećena baza se ne briše – kopija je u dijagnostici, a original se premešta u ``pre-vracanja-…``.
    """
    title = _("Baza je oštećena")
    key = ctx.store.stored_key()
    bs = BackupService(ctx.store)
    good = [b for b in bs.list() if key and not bs.verify(b.folder, key)]
    if not good:
        wx.MessageBox(_("Baza je oštećena, a na ovom računaru nema ispravne rezervne kopije.\n\n"
                        "Ako imate kopiju na spoljnom disku, iskopirajte njen folder u:\n") + str(ctx.paths.backups) +
                      _("\ni ponovo pokrenite program. Kopija oštećene baze za dijagnostiku je u:\n") +
                      str(exc.quarantine), title, wx.OK | wx.ICON_ERROR)
        return False
    labels = [f"{fmt_datetime(b.created_at)}  –  {_(BACKUP_LABELS.get(b.label, b.label))}" for b in good]
    choice = wx.SingleChoiceDialog(None, _("Baza je oštećena i ne može da se otvori. Oštećena baza se neće obrisati.\n\n"
                                           "Izaberite rezervnu kopiju iz koje se vraćaju podaci\n"
                                           "(sve ponuđene kopije su proverene):"), title, labels)
    ok = choice.ShowModal() == wx.ID_OK
    picked = good[choice.GetSelection()] if ok else None
    choice.Destroy()
    if picked is None or key is None:
        return False
    for _attempt in range(MAX_FAILED):  # kao pri prijavi – provera u kopiji ne vodi brojač
        user_dlg = wx.TextEntryDialog(None, _("Vraćanje podataka može da izvrši samo administrator firme.\n"
                                              "Korisničko ime administratora:"), title)
        ok = user_dlg.ShowModal() == wx.ID_OK
        username = user_dlg.GetValue()
        user_dlg.Destroy()
        if not ok:
            return False
        pw_dlg = wx.PasswordEntryDialog(None, _("Lozinka administratora:"), title)
        ok = pw_dlg.ShowModal() == wx.ID_OK
        password = pw_dlg.GetValue().strip()  # kao pri prijavi
        pw_dlg.Destroy()
        if not ok:
            return False
        try:
            actor = bs.admin_in_backup(picked.folder, key, username, password)
            aside = bs.restore(picked.folder, actor=actor, key=key)
        except (BackupError, DataStoreError, MigrationError) as err:
            log.warning("Vraćanje oštećene baze iz kopije nije uspelo")
            wx.MessageBox(str(err), title, wx.OK | wx.ICON_ERROR)
            continue
        log.info("Oštećena baza vraćena iz kopije %s", picked.folder.name)
        wx.MessageBox(_("Podaci su vraćeni iz kopije.\nOštećena baza je sačuvana u:\n") + str(aside),
                      title, wx.OK | wx.ICON_INFORMATION)
        return True
    return False


def _startup_checks(state: AppState, ctx: AppContext) -> None:
    if ctx.disk.low:
        wx.MessageBox(_(f"Na disku je ostalo malo slobodnog prostora ({ctx.disk.free_gb:.2f} GB).\n"
                        "Oslobodite prostor da bi čuvanje reklamacija, priloga i rezervnih kopija bilo pouzdano."),
                      _("Malo prostora na disku"), wx.OK | wx.ICON_WARNING)
    # da su svi prilozi tu – pri svakom pokretanju; ceo sadržaj jednom nedeljno, jer se čitaju svi fajlovi
    now = datetime.now(UTC)
    whole = state.settings.get_text(LAST_ATTACHMENT_CHECK_KEY) != f"{now:%G-%V}"
    problems = state.complaints.verify_attachment_links(content=whole)
    if whole and not problems:
        state.settings.set_system_text(LAST_ATTACHMENT_CHECK_KEY, f"{now:%G-%V}")
    if problems:
        log.error("Provera priloga: %d problema", len(problems))
        wx.MessageBox(_("Provera priloga je pronašla probleme:\n• ") + "\n• ".join(problems[:10]) +
                      _("\n\nVratite podatke iz rezervne kopije ili se obratite podršci."),
                      _("Provera podataka"), wx.OK | wx.ICON_WARNING)
    try:
        run_auto_backup_if_due(state)
    except Exception:  # noqa: BLE001
        log.exception("Automatska rezervna kopija pri pokretanju nije uspela")
        wx.MessageBox(_("Automatska rezervna kopija nije uspela. Napravite kopiju ručno (Podešavanja)."),
                      _("Rezervna kopija"), wx.OK | wx.ICON_WARNING)


_WX_APPEARANCE = {preferences.SYSTEM: "System", preferences.LIGHT: "Light", preferences.DARK: "Dark"}


def apply_appearance(app: wx.App, value: str) -> bool:
    """Postavlja izgled pre prvog prozora i bira paletu boja; vraća True za tamni izgled.

    Ako sistem ne prihvati zahtev (npr. starija verzija Windows-a), paleta prati izgled koji
    je sistem stvarno dao, da tekst i pozadina uvek ostanu čitljivi.
    """
    wanted = getattr(wx.App.Appearance, _WX_APPEARANCE.get(value, "Light"))
    result = app.SetAppearance(wanted)  # type: ignore[attr-defined]  # stub opisuje enum kao Union
    dark = wx.SystemSettings.GetAppearance().IsDark()
    if result != getattr(wx.App.AppearanceResult, "Ok"):  # stub opisuje enum kao Union
        log.warning("Sistem nije prihvatio izgled %s; koristi se izgled sistema", value)
    theme.apply(dark)
    return dark


def run(auto_close_ms: int | None = None, appearance: str | None = None) -> int:
    app = DesktopApp(False)
    if auto_close_ms:
        apply_appearance(app, appearance or preferences.DEFAULT)
        return _gui_smoke(app, auto_close_ms)
    try:
        ctx = bootstrap()
    except (DataLocationError, KeyStoreError) as exc:
        apply_appearance(app, preferences.DEFAULT)
        wx.MessageBox(str(exc), _("Podaci nisu dostupni"), wx.OK | wx.ICON_ERROR)
        return 2
    updated = _cleanup_after_update_or_reset(ctx)
    apply_appearance(app, appearance or preferences.load_appearance(ctx.paths.config))
    _announce_update(ctx, updated)
    from reklamacije.infrastructure.remote import config as remote_config

    try:
        server_cfg = remote_config.load(ctx.paths)
    except DataLocationError as exc:
        log.exception("Podešavanje servera nije čitljivo")
        wx.MessageBox(str(exc), _("Veza sa serverom"), wx.OK | wx.ICON_ERROR)
        return 2
    if server_cfg is None and ctx.state is DataState.NEW:  # prvo pokretanje: lokalno ili sa serverom
        from reklamacije.apps.desktop.server_ui import ServerSetupDialog, ask_mode

        mode = ask_mode()
        if mode is None:
            return 0
        if mode == "server":
            setup = ServerSetupDialog(ctx.paths, ctx.store.keystore)
            setup.ShowModal()
            server_cfg = setup.config
            setup.Destroy()
            if server_cfg is None:
                return 0
    if server_cfg is not None:
        return run_server_mode(app, ctx, server_cfg)
    if not open_data(ctx):
        return 2
    temp = temp_dir_for(ctx)
    shutil.rmtree(temp, ignore_errors=True)
    state = AppState(ctx.store)
    moved = state.transfer.moved_to_server()
    if moved is not None:  # podaci su prebačeni na server, a računar nije (više) povezan (7.5)
        cfg = _reconnect_after_move(ctx, moved)
        if cfg is None:
            ctx.store.close()
            return 0
        ctx.store.close()
        return run_server_mode(app, ctx, cfg)
    try:
        if not state.setup.is_initialized():
            first = FirstRunDialog(state)
            ok = first.ShowModal() == wx.ID_OK
            result, imported = first.result, first.imported
            first.Destroy()
            if imported:  # podaci preneti iz izvoza – prijava postojećim nalogom
                if not sign_in_flow(state):
                    return 0
            elif not ok or result is None:
                return 0
            else:
                tid, uid, username = result
                state.sign_in(uid, username, tid)
        elif not sign_in_flow(state):
            return 0
        _startup_checks(state, ctx)
        frame = MainFrame(state, temp)
        app.frame = frame
        frame.Show()
        app.MainLoop()
    finally:
        shutil.rmtree(temp, ignore_errors=True)
        ctx.store.close()
    return run_after_exit(app)


def run_after_exit(app: DesktopApp) -> int:
    """Radnja posle zatvaranja programa i baze (nadogradnja, reset) – i u lokalnom radu i sa serverom."""
    if app.after_exit is None:
        return 0
    try:
        app.after_exit()
    except Exception as exc:  # noqa: BLE001 – poruka korisniku, detalji u dnevniku
        log.exception("Radnja posle zatvaranja programa nije uspela")
        wx.MessageBox(str(exc), _("Greška"), wx.OK | wx.ICON_ERROR)
        return 1
    return 0


def _reconnect_after_move(ctx: AppContext, moved: tuple[str, datetime]) -> ServerConfig | None:
    """Lokalna baza je arhiva posle prelaska na server: rad je moguć samo preko servera."""
    address, when = moved
    return _connect_again(ctx, address, _(
        f"Podaci firme sa ovog računara prebačeni su na server {address} ({fmt_datetime(when)}).\n\n"
        "Lokalna baza se čuva kao arhiva i više se ne koristi za rad. Ovaj računar sada nije povezan sa "
        "serverom (npr. pristup mu je opozvan) – za rad je potreban kod računara od administratora firme."))


def _reconnect_without_token(ctx: AppContext, old: ServerConfig) -> ServerConfig | None:
    """Ključ računara nedostaje ili Windows ne može da ga otključa (ADR-071): povezivanje novim kodom."""
    from reklamacije.infrastructure.remote.outbox import set_aside_unreadable

    cfg = _connect_again(ctx, old.url, _(
        "Ovaj računar više ne može da se prijavi na server, jer njegov ključ nedostaje ili Windows ne može da ga "
        "otključa (na primer posle promene Windows lozinke). Podaci na serveru su sačuvani.\n\n"
        "Za rad je potreban nov kod računara od administratora firme (Podešavanja → Server). Ako se na ovom računaru "
        "unose reklamacije i bez veze, administrator treba ponovo da ga izabere (Organizacija → Računar za unos…)."))
    if cfg is not None and set_aside_unreadable(ctx.paths, ctx.store.keystore, old.tenant_id):
        wx.MessageBox(_("Reklamacije sačuvane bez veze, koje još nisu bile poslate, ne mogu da se otvore na ovom računaru. "
                        "Fajl nije obrisan. Ako ih je bilo, unesite ih ponovo i javite administratoru."),
                      _("Rad sa serverom"), wx.OK | wx.ICON_WARNING)
    return cfg


def _connect_again(ctx: AppContext, address: str, message: str) -> ServerConfig | None:
    from reklamacije.apps.desktop.server_ui import ServerSetupDialog

    dlg = wx.MessageDialog(None, message, _("Rad sa serverom"), wx.YES_NO | wx.ICON_INFORMATION)
    dlg.SetYesNoLabels(_("Poveži sa serverom…"), _("Izlaz"))
    answer = dlg.ShowModal()
    dlg.Destroy()
    if answer != wx.ID_YES:
        return None
    setup = ServerSetupDialog(ctx.paths, ctx.store.keystore, url=address)
    setup.ShowModal()
    cfg = setup.config
    setup.Destroy()
    return cfg


def run_server_mode(app: DesktopApp, ctx: AppContext, cfg: ServerConfig) -> int:
    """Rad sa serverom (ADR-028, 7.4): baza lokalnog režima se ne otvara i ne menja."""
    from reklamacije.apps.desktop.server_ui import build_state, first_sync, server_sign_in

    if not cfg.device_token(ctx.store.keystore):
        again = _reconnect_without_token(ctx, cfg)
        if again is None:
            return 0
        cfg = again
    temp = temp_dir_for(ctx)
    shutil.rmtree(temp, ignore_errors=True)
    sign = server_sign_in(None, ctx.paths, ctx.store.keystore, cfg)
    if sign is None:
        return 0
    state = build_state(sign, cfg=cfg)
    try:
        first_sync(None, state, cfg)
        frame = MainFrame(state, temp, server_cfg=cfg)
        app.frame = frame
        frame.Show()
        app.MainLoop()
    finally:
        shutil.rmtree(temp, ignore_errors=True)
        state.close_server()
        state.store.close()
    # nadogradnja iz Podešavanja → Program i u radu sa serverom (ranije se ovde nije pokretala)
    return run_after_exit(app)


def _probe_docx() -> bytes:
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>')
        z.writestr("word/document.xml",
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r>'
                   "<w:t>Proba čćžšđ</w:t></w:r></w:p></w:body></w:document>")
    return out.getvalue()


def _probe_xlsx() -> bytes:
    from openpyxl import Workbook

    out, wb = io.BytesIO(), Workbook()
    wb.create_sheet("Proba", 0).append(["Proba čćžšđ", 1.5])
    wb.save(out)
    return out.getvalue()


def _check_auto_lock(frame: MainFrame, state: AppState, password: str) -> None:
    """Izmena 29: istek vremena → prozor za lozinku, sakriven sadržaj, pa nastavak rada; i kad je taster pritisnut posle isteka."""
    from datetime import timedelta

    from reklamacije.apps.desktop import main_frame

    session, seen = state.session, []
    assert session is not None

    def answer(_parent: object, st: AppState) -> bool:
        seen.append(frame.book.IsShown())
        session.unlock(st.authenticator, st.username, password, st.clock())
        return True

    original, main_frame.unlock = main_frame.unlock, answer
    try:
        frame._on_lock_timer(None)  # noqa: SLF001 – vreme nije isteklo
        assert not seen
        for late_key in (False, True):
            session.last_activity -= session.timeout + timedelta(seconds=1)
            if late_key:
                frame.touch()
            frame._on_lock_timer(None)  # noqa: SLF001 – isto što i otkucaj tajmera
            assert frame.book.IsShown() and not session.locked
        assert seen == [False, False], seen
    finally:
        main_frame.unlock = original


def _gui_smoke(app: DesktopApp, auto_close_ms: int) -> int:
    """Provera GUI-ja (CI/build): privremeni podaci, nasumična lozinka, glavni prozor sa primerom podataka."""
    from datetime import UTC, datetime, timedelta

    from reklamacije.apps.desktop.complaint_dialogs import ComplaintFormDialog, ItemDialog, ResponseDialog
    from reklamacije.apps.desktop.document_dialogs import DocumentChooserDialog, DocumentStyleDialog
    from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
    from reklamacije.apps.desktop.views.detail import ComplaintDetailDialog
    from reklamacije.apps.desktop.views.reports import ReportsView, StoresDialog
    from reklamacije.apps.desktop.widgets import conceal_windows
    from reklamacije.core.complaints.enums import ConsumerRequest, Module
    from reklamacije.core.documents.style import EXAMPLE
    from reklamacije.core.services.catalog import ProductRow
    from reklamacije.core.complaints.status import Status
    from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ConsumerData, ItemInput
    from reklamacije.core.services.org import EntityData, StoreData

    with tempfile.TemporaryDirectory() as tmp:
        ctx = bootstrap(AppPaths(Path(tmp)), MemoryKeyStore())
        ctx.store.create_new()
        state = AppState(ctx.store)
        password = secrets.token_urlsafe(16) + "-1a"
        tid, uid = state.setup.create_local_installation("Probna firma", "proba", "Proba", password)
        state.sign_in(uid, "proba", tid)
        ent = state.org.create_business_entity(state.user, EntityData(name="Probno pravno lice"))
        store = state.org.create_store(state.user, ent, StoreData(name="Probna prodavnica"))
        store2 = state.org.create_store(state.user, ent, StoreData(name="Druga probna prodavnica"))
        first = None
        for i in range(12):
            r = state.complaints.create_b2c(state.user, B2CInput(
                store_id=store if i % 3 else store2,
                consumer=ConsumerData(name=f"Probni kupac {i + 1}", phone="060000000"),
                items=[ItemInput(name=f"Probni artikal {i + 1}")], proof_of_purchase=f"Račun {i + 1}",
                purchase_date=(datetime.now() - timedelta(days=2 * i + 10)).date(),
                consumer_request=ConsumerRequest.OPRAVKA, defect_description="Probni opis nedostatka",
                received_at=datetime.now() - timedelta(days=2 * i, hours=i)))
            first = first or r.complaint_id
            if i % 4 == 1:
                state.complaints.change_status(state.user, r.complaint_id, Status.U_OBRADI)
            elif i % 4 == 2:
                state.complaints.change_status(state.user, r.complaint_id, Status.PRIHVACENA)
        state.catalog.import_products(state.user, [ProductRow(f"Probni artikal {i + 1}", f"{10000 + i}")
                                                   for i in range(12)])
        frame = MainFrame(state, Path(tmp) / "privremeno")
        app.frame = frame
        frame.Show()
        problems: list[str] = []

        def exercise() -> None:
            """Otvara sve stranice, B2B režim i detalj reklamacije – greška u prikazu ruši proveru."""
            try:
                for key in frame.pages:
                    frame.show_page(key)
                assert first is not None
                # ADR-055: pregled PDF priloga na kartici Prilozi
                proof = state.documents.render(state.documents.prepare(state.user, first, "potvrda_prijema"))
                state.complaints.add_attachment(state.user, first, AttachmentInput(
                    "proba.pdf", proof, "dokument", "application/pdf"))
                detail = ComplaintDetailDialog(frame, state, first, Path(tmp) / "privremeno")
                detail.nb.SetSelection(detail.nb.FindPage(detail.att))
                detail._select_doc()  # noqa: SLF001 – isto što i otvaranje kartice
                assert detail.preview.loaded
                photo = io.BytesIO()
                wx.Image(1200, 800).SaveFile(photo, wx.BITMAP_TYPE_JPEG)  # pyright: ignore[reportCallIssue,reportArgumentType]
                assert detail.preview.show(photo.getvalue())  # slike na svakoj platformi
                assert detail.preview.show(_probe_docx()) and "Proba čćžšđ" in detail.preview.html.ToText()
                assert detail.preview.show(_probe_xlsx()) and "Proba čćžšđ" in detail.preview.html.ToText()
                # zaključavanje (izmena 27): sakriven je i sadržaj ostalih prozora, a posle otključavanja je tu i nesačuvan unos
                detail.Show()
                state.complaints.change_status(state.user, first, Status.DELIMICNO_PRIHVACENA)  # ADR-077: odgovor posle statusa
                answer = ResponseDialog(detail, state, state.complaints.get(state.user, first)["complaint"])
                answer.Show()
                reason = answer.form.fields["reason"]
                assert isinstance(reason, wx.TextCtrl)
                reason.SetValue("nesačuvan unos")
                title = detail.GetTitle()
                show_windows = conceal_windows(frame)
                assert not reason.IsShownOnScreen() and not detail.nb.IsShownOnScreen() and detail.GetTitle() != title
                show_windows()
                assert detail.nb.IsShown() and detail.GetTitle() == title and reason.IsShown() and reason.GetValue() == "nesačuvan unos"
                answer.Destroy()
                detail.Destroy()
                _check_auto_lock(frame, state, password)
                # dokumenti (Faza 4): izbor, PDF i pregled pre štampe
                c = state.complaints.get(state.user, first)["complaint"]
                DocumentChooserDialog(frame, state, c).Destroy()
                doc = state.documents.prepare(state.user, first, "potvrda_prijema")
                PdfPreviewDialog(frame, state.documents.render(doc), doc.title, doc.filename).Destroy()
                FirstRunDialog(state).Destroy()  # uvoz pri prvom pokretanju (dugme u dijalogu)
                # ADR-025: artikal iz šifarnika, šablon dokumenata i njegov pregled
                ItemDialog(frame, Module.B2C, state=state).Destroy()
                # ADR-032: šablon i pojedinačna prava korisnika
                from reklamacije.apps.desktop.admin_dialogs import RightsDialog, UserDialog
                from reklamacije.apps.desktop.views.help import HelpView
                from reklamacije.core.security.permissions import Action, Role
                from reklamacije.infrastructure import manuals
                from reklamacije.infrastructure.documents import manual_pdf

                UserDialog(frame, state).Destroy()
                rd = RightsDialog(frame, state, uid, "Proba", Role.STORE_MANAGER, frozenset({Action.EDIT}))
                assert rd.rights.actions == frozenset({Action.EDIT})
                rd.rights.role_choice.SetSelection(list(Role).index(Role.OPERATOR))
                rd.rights._apply_template()  # noqa: SLF001 – isto što i izbor šablona
                assert rd.rights.actions is None
                rd.Destroy()
                DocumentStyleDialog(frame, state, ent, "Probno pravno lice").Destroy()
                PdfPreviewDialog(frame, state.documents.render(
                    state.documents.preview_style(state.user, ent, EXAMPLE)), "Šablon", "sablon.pdf").Destroy()
                # ADR-043: uputstva i spisak izmena
                for m in manuals.MANUALS:
                    PdfPreviewDialog(frame, manual_pdf.render(manuals.folder() / m.file), m.title, "u.pdf").Destroy()
                help_page = frame.pages["help"]
                assert isinstance(help_page, HelpView) and "izmena" in help_page.news.ToText()
                reports = frame.pages["reports"]
                assert isinstance(reports, ReportsView)
                frame.show_page("reports")
                for i in range(len(reports.kind_keys)):
                    reports.kind.SetSelection(i)
                    reports.show()
                    assert reports.report is not None
                StoresDialog(reports, reports.stores, {store}).Destroy()  # ADR-049: izbor prodavnica
                frame.b2b.SetValue(True)
                frame._module_changed()  # noqa: SLF001 – isto što i klik na „B2B“
                frame.show_page("dashboard")
                # ADR-070: partner nije unapred izabran, a tek dodat jeste
                from reklamacije.core.services.catalog import PartnerData

                added = [state.catalog.create_partner(state.user, PartnerData(name=f"Probni partner {x}"), ent) for x in "AB"]
                b2b = ComplaintFormDialog(frame, state, Module.B2B, store_id=None, entity_id=ent)
                assert b2b.partner_choice.GetSelection() == 0
                b2b._load_partners(added[1])  # noqa: SLF001 – isto što i „Novi partner…“
                assert b2b.partner_choice.GetStringSelection() == "Probni partner B"
                b2b.Destroy()
            except Exception as exc:  # noqa: BLE001
                log.exception("GUI provera nije uspela")
                problems.append(repr(exc))

        wx.CallAfter(exercise)
        wx.CallLater(auto_close_ms, frame.Close)
        app.MainLoop()
        ctx.store.close()
        close_logging()  # log je u privremenom folderu – na Windows-u mora biti zatvoren pre brisanja
    if problems:
        print("GUI provera nije uspela: " + "; ".join(problems), file=sys.stderr)
        return 1
    return 0
