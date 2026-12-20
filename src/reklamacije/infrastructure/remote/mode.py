"""Rad programa sa serverom (ADR-028, 7.4): na vezi – sve preko servera; bez veze – samo pregled.

Ekrani programa pozivaju iste servise kao u lokalnom režimu (``state.complaints.get(...)``); iza njih
je ``ModeProxy``:

* **na vezi**: svaka radnja ide na server; „sačuvano“ tek kad server potvrdi;
* **bez veze**: radnje pregleda (spisak ``READ_METHODS``) čitaju lokalnu kopiju; svaka izmena se odbija
  porukom – ništa se ne upisuje lokalno (ADR-011, odluka O2);
* veza prekinuta **usred izmene**: program ne zna da li je server sačuvao izmenu, pa to i kaže.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from enum import Enum
from typing import Any

from reklamacije.core.complaints import lists
from reklamacije.core.errors import (
    DeviceRevoked, DomainError, NotFound, NotSupported, SessionExpired, ValidationError,
)
from reklamacije.core.security.permissions import AuthContext
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost
from reklamacije.infrastructure.remote.info import ServerInfo, parse
from reklamacije.infrastructure.remote.replica import (
    NOT_DOWNLOADED, OFFLINE_DAYS, OFFLINE_EXPIRED, ProgressFn, Replica, SyncProgress, SyncResult,
)
from reklamacije.infrastructure.remote.services import UNKNOWN_ACTION
from reklamacije.infrastructure.database.attachments import AttachmentError

log = logging.getLogger("reklamacije.server")
INFO = "server_mogucnosti"  # poslednji odgovor servera, za rad bez veze (ADR-040)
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
    "reports": {"build", "document", "excel_report", "kinds"},
    "audit": set(),  # evidencija se ne kopira na računare – samo uz vezu
}.items()}

OFFLINE_WRITE = "Nema veze sa serverom – sada je moguć samo pregled. Izmena NIJE sačuvana."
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
                 ctx: AuthContext, online: bool) -> None:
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
        self.info = ServerInfo()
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
        if self.online:
            self.refresh_info()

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
            self.online = True
            self._changed()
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
            result = self.replica.sync(self.connection, self.ctx, progress=report)
            self.sync_failed = False
            self.refresh_info()  # server je možda u međuvremenu nadograđen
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
            if mode.online:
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
                    raise
                except DeviceRevoked:
                    mode.mark_revoked()
                    raise
                except SessionExpired:
                    mode.mark_needs_login()
                    raise
                except ConnectionLost as exc:
                    mode.went_offline()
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
