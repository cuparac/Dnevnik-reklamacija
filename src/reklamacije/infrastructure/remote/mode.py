"""Rad programa sa serverom (ADR-028, 7.4): na vezi – sve preko servera; bez veze – samo pregled.

Ekrani programa pozivaju iste servise kao u lokalnom režimu (``state.complaints.get(...)``); iza njih
je ``ModeProxy``:

* **na vezi**: svaka radnja ide na server; „sačuvano“ tek kad server potvrdi;
* **bez veze**: radnje pregleda (spisak ``READ_METHODS``) čitaju lokalnu kopiju; svaka izmena se odbija
  porukom – ništa se ne upisuje lokalno (ADR-011, odluka O2);
* **računar određen za prodavnicu** (ADR-045) sam dodeljuje broj novoj B2C reklamaciji: prvo je trajno
  sačuva (``Outbox``), pa pošalje. Bez veze reklamacija ostaje na računaru i šalje se kad se veza vrati;
* veza prekinuta **usred izmene**: program ne zna da li je server sačuvao izmenu, pa to i kaže.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from reklamacije.core.complaints import lists
from reklamacije.core.errors import (
    AuthenticationError, DeviceRevoked, DomainError, NotFound, NotSupported, NumberTaken, SessionExpired,
    ValidationError,
)
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services import numbering
from reklamacije.core.services.complaints import (
    MAX_ATTACHMENT, AttachmentInput, B2CInput, ComplaintSaveError, SaveResult,
)
from reklamacije.core.services.settings import SESSION_TIMEOUT_KEY, SETTINGS
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost
from reklamacije.infrastructure.remote.info import ServerInfo, parse
from reklamacije.infrastructure.database.models import NumberingSequence, Store
from reklamacije.infrastructure.remote.outbox import NUMBER_TAKEN, OTHER, PENDING, Outbox, OutboxRow
from reklamacije.infrastructure.remote.replica import (
    NOT_DOWNLOADED, OFFLINE_DAYS, OFFLINE_EXPIRED, ProgressFn, Replica, SyncProgress, SyncResult,
)
from reklamacije.infrastructure.remote.services import UNKNOWN_ACTION
from reklamacije.infrastructure.database.attachments import AttachmentError

log = logging.getLogger("reklamacije.server")
COPY_PENDING = ("Podaci za ovaj računar se još preuzimaju sa servera, a iz njih se dodeljuje broj reklamacije. Sačekajte da "
                "se preuzimanje završi (napredak piše dole u prozoru), pa ponovo sačuvajte.")
INFO = "server_mogucnosti"  # poslednji odgovor servera, za rad bez veze (ADR-040)
LOCK_MINUTES = "server_zakljucavanje_minuta"  # podešavanja firme se ne kopiraju na računare; ovo mora da važi i bez veze
NOT_SUPPORTED = "Server je starija verzija i ne podržava ovu radnju. Potrebno je nadograditi server."

# Radnje pregleda koje rade i bez veze (iz lokalne kopije)
READ_METHODS: dict[str, frozenset[str]] = {k: frozenset(v) for k, v in {
    "complaints": {"dashboard", "deleted_items", "get", "open_attachment", "open_in_other_years", "rows", "search",
                   "years"},
    "catalog": {"count_partners", "count_products", "count_shared", "get_partner", "search_partners", "search_products",
                "suggest_products"},
    "org": {"document_style", "get_business_entity", "get_logo", "get_store", "list_business_entities",
            "list_stores", "sequence_of"},
    "users": {"list_users", "my_sellers", "check_seller"},
    "settings": {"get_int", "get_text", "legal_rules", "list_holidays", "notifications"},
    "documents": {"kinds", "prepare", "preview_style", "render", "store_notice", "with_name"},
    "reports": {"build", "build_selected", "document", "excel_report", "kinds"},
    "audit": set(),  # evidencija se ne kopira na računare – samo uz vezu
}.items()}

ONLINE_READS = {("audit", "entries"), ("audit", "list_for_tenant"), ("audit", "verify"), ("audit", "access_log")}  # čitanje bez lokalne kopije

OFFLINE_WRITE = "Nema veze sa serverom – sada je moguć samo pregled. Izmena NIJE sačuvana."
OFFLINE_NEW = ("Nema veze sa serverom. Nove reklamacije bez veze može da unosi samo računar koji je administrator "
               "odredio za tu prodavnicu (Organizacija → Računar za unos). Reklamacija NIJE sačuvana.")
SAVED_HERE = ("Nema veze sa serverom: reklamacija je sačuvana na ovom računaru i biće poslata sama kada se veza vrati. "
              "Broj je konačan – možete odštampati potvrdu o prijemu.")
SERVER_ERROR = ("Server je javio grešku: reklamacija je sačuvana na ovom računaru i program će ponovo pokušati da je "
                "pošalje. Možete odštampati potvrdu o prijemu.")
MAX_TRIES = 5  # posle toliko grešaka servera reklamacija se prikazuje kao problem
SUPPORTED = ("complaints", "receive_b2c")
OFFLINE_UNAVAILABLE = "Nema veze sa serverom – ovo je dostupno samo uz vezu."
REVOKED_MESSAGE = ("Pristup ovog računara serveru je opozvan. Lokalna kopija podataka se briše sa ovog "
                   "računara; za ponovni rad administrator firme izdaje novi kod računara.")
LOST_DURING_WRITE = ("Veza sa serverom je prekinuta tokom čuvanja – nije potvrđeno da je izmena sačuvana.\n"
                     "Kada se veza vrati, proverite podatke pre ponovnog unosa.")


class Status(Enum):
    ONLINE = "Na vezi sa serverom"
    SYNCING = "Sinhronizacija u toku"
    NEEDS_SYNC = "Potrebna sinhronizacija"
    OFFLINE = "Bez veze – samo pregled"
    LOCKED = f"Bez veze duže od {OFFLINE_DAYS} dana – pregled zaključan"
    REVOKED = "Pristup ovog računara serveru je opozvan"
    RELOGIN = "Server je dostupan – prijavite se ponovo"


class ServerMode:
    def __init__(self, connection: ServerConnection, replica: Replica, local_services: dict[str, Any],
                 ctx: AuthContext, online: bool, *, outbox: Outbox | None = None,
                 device_id: uuid.UUID | None = None) -> None:
        self.connection, self.replica, self.local = connection, replica, local_services
        self.ctx = ctx
        self.online = online
        self.syncing = False
        self.progress: SyncProgress | None = None  # napredak tekuće sinhronizacije (statusna traka)
        self.sync_failed = False
        self.revoked = False  # server je odbio ovaj računar (opoziv) – program briše kopiju i zatvara se
        # prijava bez veze ili istekla prijava (12 h): server je dostupan, ali za rad treba nova prijava
        self.needs_login = False
        self.listeners: list[Callable[[], None]] = []
        self._sync_lock = threading.Lock()
        self.outbox, self.device_id = outbox, device_id
        self.sent_count = 0  # poslate naknadno (ekran se osvežava kad se promeni)
        self.change_count = 0  # sinhronizacije koje su donele promene sa servera
        self._send_lock = threading.RLock()  # jedna reklamacija se nikad ne šalje iz dve niti istovremeno
        self._retry_problems = True  # posle svake prijave i neuspele se probaju još jednom
        self.copy_pending = False  # radi se pre kraja prve kopije – broj se do tada ne dodeljuje iz nje
        self.info = ServerInfo()
        self.lock_minutes = SETTINGS[SESSION_TIMEOUT_KEY].default
        self.proxies = {name: ModeProxy(self, name) for name in READ_METHODS}

    # ---------------------------------------------------------------- stanje
    @property
    def status(self) -> Status:
        if self.revoked:
            return Status.REVOKED
        if self.needs_login:
            return Status.RELOGIN
        if not self.online:
            return Status.LOCKED if self.replica.offline_expired() else Status.OFFLINE
        if self.syncing:
            return Status.SYNCING
        return Status.NEEDS_SYNC if self.sync_failed or self.replica.last_sync is None else Status.ONLINE

    @property
    def last_sync(self) -> datetime | None:
        return self.replica.last_sync

    # ---------------------------------------------------------------- šta server ume (ADR-040)
    def load_info(self) -> None:
        """Pri prijavi: odgovor servera, a bez veze poslednji zapamćen."""
        raw = self.replica.meta(INFO)
        try:
            self.info = parse(json.loads(raw)) if raw else ServerInfo()
        except ValueError:
            self.info = ServerInfo()
        lists.use(self.info.lists)
        saved = self.replica.meta(LOCK_MINUTES)
        if saved and saved.isdigit():
            self.lock_minutes = int(saved)
        if self.online:
            self.refresh_info()
            self.refresh_lock_minutes()

    def refresh_lock_minutes(self) -> None:
        """Vreme zaključavanja koje je izabrao administrator; bez odgovora ostaje poslednje poznato."""
        try:
            minutes = int(self.connection.services["settings"].get_int(SESSION_TIMEOUT_KEY))
        except (ConnectionLost, DomainError, RuntimeError) as exc:
            log.info("Vreme zaključavanja nije pročitano: %s", type(exc).__name__)
            return
        if str(minutes) != self.replica.meta(LOCK_MINUTES):
            self.replica.set_meta(**{LOCK_MINUTES: str(minutes)})
        self.lock_minutes = minutes

    def refresh_info(self) -> None:
        """Greška ovde nikad ne zaustavlja rad – ostaje ono što je poslednje poznato."""
        try:
            info = self.connection.server_info()
            self.replica.set_meta(**{INFO: json.dumps(
                {} if info.actions is None else
                {"verzija": info.version, "revizija": info.revision, "radnje": sorted(info.actions),
                 "liste": lists.to_json(info.lists)})})
        except (ConnectionLost, DomainError, RuntimeError) as exc:  # RuntimeError: greška 5xx na serveru
            log.info("Mogućnosti servera nisu pročitane: %s", type(exc).__name__)
            return
        self.info = info
        lists.use(info.lists)

    def _changed(self) -> None:
        for fn in list(self.listeners):
            fn()

    def mark_revoked(self) -> None:
        if not self.revoked:
            self.revoked = True
            self.online = False
            self._changed()

    def mark_needs_login(self) -> None:
        """Do nove prijave: pregled iz kopije, izmene se odbijaju (kao bez veze)."""
        self.online = False
        if not self.needs_login:
            self.needs_login = True
            self._changed()

    def went_offline(self) -> None:
        if self.online:
            self.online = False
            self._changed()

    def try_reconnect(self) -> bool:
        """Provera veze (bez veze: povremeno). Prijava ostaje ista – token ima svoj rok na serveru."""
        try:
            self.connection.health()
        except ConnectionLost:
            return False
        if self.connection.token is None:  # prijavljen bez veze – za rad sa serverom treba prijava
            self.mark_needs_login()
            return False
        if not self.online:
            self._seller_to_server()
            self.online = True
            self._changed()
        return True

    def _seller_to_server(self) -> None:
        """Prodavac izabran dok nije bilo veze."""
        if not self.connection.seller_sent and self.connection.seller:
            try:
                self.connection.choose_seller(self.connection.seller)
            except (ConnectionLost, DomainError, RuntimeError) as exc:
                log.info("Prodavac nije javljen serveru: %s", type(exc).__name__)

    # ---------------------------------------------------------------- unos na računaru prodavnice (ADR-045)
    def owns(self, store_id: uuid.UUID) -> bool:
        """Ovaj računar dodeljuje brojeve reklamacijama prodavnice."""
        return (self.outbox is not None and self.device_id is not None and self.info.supports(*SUPPORTED)
                and self.info.actions is not None and self.outbox.owns(store_id, self.device_id))

    @property
    def enters_offline(self) -> bool:
        return self.outbox is not None and self.device_id is not None and self.outbox.has_stores(self.device_id)

    def unsent(self) -> list[OutboxRow]:
        return self.outbox.unsent() if self.outbox is not None else []

    def _sequence(self, store_id: uuid.UUID, year: int) -> tuple[NumberingSequence, int]:
        with self.replica.store.session() as s:
            st = s.get(Store, store_id)
            if st is None:
                raise NotFound("Prodavnica nije pronađena.")
            seq = numbering.sequence_for(s, st.tenant_id, "B2C", st.business_entity_id, st.id)
            return seq, numbering.max_used(s, seq.id, year if seq.yearly_reset else None)

    def _show_locally(self, entry_id: uuid.UUID, ctx: AuthContext | None = None) -> list[str]:
        """Upis neposlate reklamacije u lokalnu kopiju – vidi se, otvara i štampa kao i ostale."""
        assert self.outbox is not None
        d, entry = self.outbox.content(entry_id)
        if entry.number is None or self.replica.has_complaint(entry_id):
            return []
        if ctx is None:  # uneo je možda drugi korisnik ovog računara; prava su proverena pri unosu
            ctx = AuthContext(user_id=entry.author_id, tenant_id=self.ctx.tenant_id, role=Role.TENANT_ADMIN)
        self.replica.expect_unsent(entry_id)
        return self.local["complaints"].show_unsent(ctx, d, entry).warnings

    def restore_unsent(self) -> None:
        """Posle prijave: neposlate reklamacije svih korisnika ovog računara u kopiju prijavljenog
        (samo iz prodavnica koje sme da vidi)."""
        for row in self.unsent():
            try:
                with self.replica.store.session() as s:
                    st = s.get(Store, row.store_id)
                if st is not None and self.ctx.can(Action.VIEW, business_entity_id=st.business_entity_id,
                                                   store_id=st.id, module="B2C"):
                    self._show_locally(row.id)
            except (DomainError, RuntimeError) as exc:  # ostaje u spisku neposlatih
                log.warning("Neposlata reklamacija nije prikazana u kopiji: %s", type(exc).__name__)

    def create_b2c(self, ctx: AuthContext, d: B2CInput) -> SaveResult:
        assert self.outbox is not None
        if self.copy_pending:
            raise ValidationError(COPY_PENDING)
        if not self.online and self.replica.offline_expired():
            raise ValidationError(OFFLINE_EXPIRED)
        if sum(len(a.data) for a in d.attachments) > MAX_ATTACHMENT:  # server ne prima veći zahtev
            raise ValidationError("Prilozi uz reklamaciju mogu zajedno imati najviše 50 MB.")
        for attempt in range(3):
            try:
                with self._send_lock:
                    return self._create_once(ctx, d)
            except NumberTaken:  # brojevi su u međuvremenu promenjeni na serveru; kupac broj još nije dobio
                if attempt == 2 or not self._refresh_numbers():  # van brave – sinhronizacija je možda u toku
                    raise
        raise ComplaintSaveError("Reklamacija NIJE sačuvana – pokušajte ponovo.")

    def _replaced_on_server(self) -> bool:
        """Pre dodele broja: da li su podaci na serveru zamenjeni posle poslednje sinhronizacije (ADR-058). Bez ovoga
        bi otvoren program posle brisanja probnih reklamacija nastavio stare brojeve."""
        try:
            return self.replica.is_replaced(self.connection)
        except ConnectionLost:
            self.went_offline()
        except (DomainError, RuntimeError):  # odbijanje i greške servera obrađuje samo slanje
            pass
        return False

    def _create_once(self, ctx: AuthContext, d: B2CInput) -> SaveResult:
        assert self.outbox is not None
        if self.online and self._replaced_on_server():
            raise NumberTaken("Podaci na serveru su zamenjeni – brojevi se osvežavaju. Pokušajte ponovo.")
        seq, used = self._sequence(d.store_id, d.received_at.year)
        row = self.outbox.add(d, seq, used, author_id=ctx.user_id, seller=ctx.seller, now=datetime.now(UTC))
        if not self.online:
            return self._keep(ctx, row, SAVED_HERE)
        try:
            result = self._send(row.id)
        except ConnectionLost:
            self.went_offline()
            return self._keep(ctx, row, SAVED_HERE)
        except SessionExpired:
            self.mark_needs_login()
            return self._keep(ctx, row, SAVED_HERE)
        except DomainError as exc:  # server je odbio – korisnik ispravlja u otvorenoj formi; broj nije potrošen
            self.outbox.discard(row.id)
            if isinstance(exc, DeviceRevoked):
                self.mark_revoked()
            raise
        except RuntimeError:  # greška 5xx
            return self._keep(ctx, row, SERVER_ERROR)
        self.outbox.mark_sent(row.id, result.number)
        return result

    def _keep(self, ctx: AuthContext, row: OutboxRow, message: str) -> SaveResult:
        """Reklamacija ostaje na računaru. Ako podaci nisu ispravni, ne ostaje ništa (ni broj)."""
        assert self.outbox is not None
        try:
            warnings = self._show_locally(row.id, ctx)
        except Exception:
            self.outbox.discard(row.id)
            self.replica.drop_unsent(row.id)
            raise
        self.outbox.mark_told(row.id)
        self._changed()
        return SaveResult(row.id, row.display, [message, *warnings])

    def _refresh_numbers(self) -> bool:
        if not self._sync_lock.acquire(timeout=30):
            return False
        try:
            self._after_replacing(self.replica.sync(self.connection, self.ctx))
            self._learn()
            return True
        except (ConnectionLost, RuntimeError):
            return False
        finally:
            self._sync_lock.release()

    def _after_replacing(self, result: SyncResult) -> None:
        """Podaci na serveru su zamenjeni (ADR-058): posle reseta brojevi kreću iznova, a posle vraćanja kopije brojevi
        koje kupci već imaju ostaju zauzeti. Neposlate reklamacije se vraćaju u kopiju."""
        if not result.replaced or self.outbox is None:
            return
        if result.replaced.startswith("reset"):
            self.outbox.forget_sent()
        self.restore_unsent()

    def _learn(self) -> None:
        if self.outbox is not None and self.device_id is not None:
            self.outbox.learn(self.device_id, self.replica.own_stores(self.device_id))

    def _send(self, entry_id: uuid.UUID) -> SaveResult:
        assert self.outbox is not None
        d, entry = self.outbox.content(entry_id)
        return self.connection.services["complaints"].receive_b2c(self.ctx, d, entry)

    def flush(self, *, problems: bool = False) -> int:
        """Šalje neposlate reklamacije redom; vraća broj poslatih. Prekid veze ostavlja ostale za kasnije,
        a odbijena reklamacija ne zaustavlja sledeće."""
        if self.outbox is None or not self.online or not self.info.supports(*SUPPORTED):
            return 0
        sent = 0
        for row in self.unsent():
            if row.state != PENDING and not problems:
                continue
            with self._send_lock:
                if not self.outbox.is_unsent(row.id):
                    continue
                sent += self._try_send(row.id)
        if sent:
            self.sent_count += sent
            self._changed()
        return sent

    def _try_send(self, entry_id: uuid.UUID) -> bool:
        assert self.outbox is not None
        try:
            result = self._send(entry_id)
        except (ConnectionLost, AuthenticationError):
            raise
        except NumberTaken as exc:
            self.outbox.mark_problem(entry_id, NUMBER_TAKEN, str(exc))
        except DomainError as exc:
            self.outbox.mark_problem(entry_id, OTHER, str(exc))
        except RuntimeError:
            self.outbox.failed_attempt(entry_id, "Server je javio grešku.", MAX_TRIES)
        else:
            self.outbox.mark_sent(entry_id, result.number)
            return True
        log.warning("Neposlata reklamacija nije primljena na server")
        return False

    def send_now(self) -> int:
        """Dugme „Pošalji sada“: i one koje je server ranije odbio."""
        return self._while_online(lambda: self.flush(problems=True))

    def assign_new_number(self, entry_id: uuid.UUID) -> str | None:
        """Broj je zauzet: nov broj i slanje. Vraća nov broj; ``None`` – nije poslato (razlog je u spisku)."""
        def work() -> str | None:
            assert self.outbox is not None
            if not self._refresh_numbers():
                raise ValidationError("Server trenutno nije dostupan – pokušajte ponovo.")
            with self._send_lock:
                old = next((r for r in self.unsent() if r.id == entry_id), None)
                if old is None:
                    raise ValidationError("Ova reklamacija je već poslata.")
                mine = self.owns(old.store_id)
                seq, used = self._sequence(old.store_id, old.year) if mine else (None, 0)
                self.outbox.renumber(entry_id, seq, used)
                self.replica.drop_unsent(entry_id)
                self._show_locally(entry_id)
                result = self._send_kept(entry_id)
            self._changed()
            return result

        return self._while_online(work)

    def _send_kept(self, entry_id: uuid.UUID) -> str | None:
        assert self.outbox is not None
        try:
            result = self._send(entry_id)
        except NumberTaken as exc:
            self.outbox.mark_problem(entry_id, NUMBER_TAKEN, str(exc))
            return None
        self.outbox.mark_sent(entry_id, result.number)
        self.sent_count += 1
        return result.number

    def withdraw(self, entry_id: uuid.UUID, reason: str) -> None:
        """Administrator uklanja neposlatu reklamaciju (npr. već uneta na drugom računaru)."""
        def work() -> None:
            assert self.outbox is not None
            with self._send_lock:
                row = next((r for r in self.unsent() if r.id == entry_id), None)
                if row is None:
                    raise ValidationError("Ova reklamacija je već poslata.")
                self.connection.services["complaints"].note_discarded(self.ctx, row.store_id, row.display, reason)
                self.outbox.withdraw(entry_id)
                self.replica.drop_unsent(entry_id)
            self._changed()

        self._while_online(work)

    def _while_online(self, fn: Callable[[], Any]) -> Any:
        if not self.online and not self.try_reconnect():
            raise ValidationError(OFFLINE_UNAVAILABLE)
        try:
            return fn()
        except ConnectionLost as exc:
            self.went_offline()
            raise ValidationError("Veza sa serverom je prekinuta. Reklamacija je i dalje sačuvana na ovom računaru.") \
                from exc
        except DeviceRevoked:
            self.mark_revoked()
            raise
        except SessionExpired:
            self.mark_needs_login()
            raise

    def issue_receipt(self, entry_id: uuid.UUID, pdf: bytes, filename: str, kind: str) -> bool:
        """Dokument izdat za neposlatu reklamaciju: potvrda o prijemu ide na server zajedno sa njom."""
        with self._send_lock:
            if self.outbox is None or not self.outbox.is_unsent(entry_id):
                return False  # u međuvremenu je poslata – izdaje se kao i ostale
            if kind != "potvrda_prijema":
                raise ValidationError("Ova reklamacija još nije poslata na server – do tada može da se izda samo "
                                      "potvrda o prijemu.")
            now = datetime.now(UTC)
            name = f"{filename.removesuffix('.pdf')}-{now.astimezone():%Y%m%d-%H%M}.pdf"
            self.outbox.set_receipt(entry_id, now, AttachmentInput(name, pdf, "generisan", "application/pdf"))
            if self.replica.has_complaint(entry_id):  # i u kopiji, da se vidi pri otvaranju
                self.replica.drop_unsent(entry_id)
                self._show_locally(entry_id)
            return True

    def _on_progress(self, p: SyncProgress) -> None:
        old = self.progress
        self.progress = p
        # obaveštenje samo kad se prikaz menja (bez zatrpavanja ekrana na hiljade priloga)
        if old is None or old.phase != p.phase or old.percent != p.percent or (p.percent is None and old.done != p.done):
            self._changed()

    def sync(self, progress: ProgressFn | None = None) -> SyncResult | None:
        """Osvežavanje lokalne kopije; najviše jedno istovremeno (poziva se i iz pozadinske niti)."""
        if not self.online or not self._sync_lock.acquire(blocking=False):
            return None

        def report(p: SyncProgress) -> None:
            self._on_progress(p)
            if progress is not None:
                progress(p)

        try:
            self.syncing = True
            self.progress = None
            self._changed()
            # prvo ono što je uneto bez veze – server mora da ga dobije pre svega ostalog
            problems, self._retry_problems = self._retry_problems, False
            self.flush(problems=problems)
            result = self.replica.sync(self.connection, self.ctx, progress=report)
            self._after_replacing(result)
            self.change_count += bool(result.changes)
            self._learn()
            self.copy_pending = False
            self.sync_failed = False
            self.refresh_info()  # server je možda u međuvremenu nadograđen
            self.refresh_lock_minutes()
            return result
        except ConnectionLost:
            self.online = False
            self.sync_failed = True
            return None
        except DeviceRevoked:
            self.sync_failed = True
            self.syncing = False
            self.mark_revoked()
            raise
        except SessionExpired:
            self.sync_failed = True
            self.syncing = False
            self.mark_needs_login()
            return None
        except Exception:
            self.sync_failed = True
            raise
        finally:
            self.syncing = False
            self.progress = None
            self._sync_lock.release()
            self._changed()


class ModeProxy:
    def __init__(self, mode: ServerMode, name: str) -> None:
        self._mode, self._name = mode, name
        self._reads = READ_METHODS[name]

    def __getattr__(self, method: str) -> Callable[..., Any]:
        mode, name = self._mode, self._name
        remote = mode.connection.services[name]
        local = mode.local[name]
        is_read = method in self._reads

        def call(*args: Any, **kwargs: Any) -> Any:
            if mode.revoked:
                raise DeviceRevoked(REVOKED_MESSAGE)
            if (name, method) == ("complaints", "create_b2c"):
                if mode.owns(args[1].store_id):
                    return mode.create_b2c(*args)
                if not mode.online:
                    raise ValidationError(OFFLINE_NEW)
            if (name, method) == ("documents", "issue") and mode.outbox is not None and mode.outbox.is_unsent(args[1]):
                doc = args[2]
                if mode.issue_receipt(args[1], args[3], doc.filename, doc.kind):
                    return args[1]
            unsent = mode.outbox is not None and any(mode.outbox.is_unsent(a) for a in args)
            if unsent and not is_read:
                raise ValidationError("Ova reklamacija još nije poslata na server – izmene su moguće posle slanja.")
            if mode.online and not unsent:
                if not mode.info.supports(name, method):
                    raise NotSupported(NOT_SUPPORTED)
                sent = kwargs
                if name == "catalog" and not mode.info.catalog_by_entity:  # stariji server ne zna za ovaj podatak
                    sent = {k: v for k, v in kwargs.items() if k != "entity_id"}
                try:
                    return getattr(remote, method)(*args, **sent)
                except NotFound as exc:  # server pre ADR-040 ne javlja šta ume
                    if str(exc) == UNKNOWN_ACTION:
                        raise NotSupported(NOT_SUPPORTED) from exc
                    if is_read and mode.unsent():  # npr. prilog reklamacije koja još nije poslata
                        try:
                            return getattr(local, method)(*args, **kwargs)
                        except (DomainError, AttachmentError):
                            raise exc from None
                    raise
                except DeviceRevoked:
                    mode.mark_revoked()
                    raise
                except SessionExpired:
                    mode.mark_needs_login()
                    raise
                except ConnectionLost as exc:
                    mode.went_offline()
                    if (name, method) in ONLINE_READS:
                        raise ValidationError(OFFLINE_UNAVAILABLE) from exc
                    if not is_read:
                        raise ValidationError(LOST_DURING_WRITE) from exc
            if not is_read:
                raise ValidationError(OFFLINE_WRITE if _is_write(name, method) else OFFLINE_UNAVAILABLE)
            if mode.replica.offline_expired():
                raise ValidationError(OFFLINE_EXPIRED)
            try:
                return getattr(local, method)(*args, **kwargs)
            except AttachmentError as exc:  # stariji prilog nije preuzet unapred (ADR-033)
                raise ValidationError(NOT_DOWNLOADED) from exc

        return call


def _is_write(name: str, method: str) -> bool:
    from reklamacije.infrastructure.remote.services import methods

    return (name, method) in methods() and name != "audit"
