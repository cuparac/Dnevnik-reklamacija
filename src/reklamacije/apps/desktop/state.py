"""Stanje desktop aplikacije: servisi, prijavljeni korisnik i trenutni izbor (firma, modul, prodavnica)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from reklamacije.core.complaints import lists
from reklamacije.core.complaints.enums import Module
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.auth import AppSession, AuthService
from reklamacije.core.services.base import Clock, utc_clock
from reklamacije.core.services.catalog import CatalogService
from reklamacije.core.services.complaints import ComplaintService
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.maintenance import MaintenanceService
from reklamacije.core.services.reports import ReportService
from reklamacije.core.services.transfer import DataTransferService
from reklamacije.core.services.org import OrgService
from reklamacije.core.services.settings import SESSION_TIMEOUT_KEY, SettingsService
from reklamacije.core.services.setup import SetupService
from reklamacije.core.services.users import UserService
from reklamacije.infrastructure.backups.service import BackupService
from reklamacije.infrastructure.database.datastore import DataStore
from reklamacije.infrastructure.remote.mode import ServerMode


@dataclass
class Selection:
    business_entity_id: uuid.UUID | None = None
    module: Module = Module.B2C
    store_id: uuid.UUID | None = None  # None = sve prodavnice


class ServerAuth:
    """Provera lozinke u serverskom režimu (otključavanje ekrana): na vezi – server (i nova sesija),
    bez veze – heš lozinke iz lokalne kopije."""

    def __init__(self, mode: ServerMode, device_token: str) -> None:
        self.mode, self.device_token = mode, device_token

    def login(self, username: str, password: str) -> uuid.UUID:
        from reklamacije.core.errors import AuthenticationError
        from reklamacije.infrastructure.remote.http import ConnectionLost

        if self.mode.online:
            try:
                ctx = self.mode.connection.login(username, password, self.device_token)
                self.mode.ctx = ctx
                return ctx.user_id
            except ConnectionLost:
                self.mode.went_offline()
        ctx = self.mode.replica.offline_context(password)
        if ctx is None:
            raise AuthenticationError("Pogrešna lozinka.")
        return ctx.user_id


@dataclass
class AppState:
    store: DataStore
    clock: Clock = utc_clock
    ctx: AuthContext | None = None
    username: str = ""
    session: AppSession | None = None
    selection: Selection = field(default_factory=Selection)
    server: ServerMode | None = None  # rad sa serverom (ADR-028, 7.4); None = lokalni režim
    server_auth: ServerAuth | None = None

    def __post_init__(self) -> None:
        s, c = self.store, self.clock
        self.setup = SetupService(s, c)
        self.auth = AuthService(s, c)
        self.org = OrgService(s, c)
        self.catalog = CatalogService(s, c)
        self.complaints = ComplaintService(s, c)
        self.users = UserService(s, c)
        self.settings = SettingsService(s, c)
        self.audit = AuditService(s, c)
        self.backups = BackupService(s)
        self.documents = DocumentService(s, c)
        self.reports = ReportService(s, c)
        self.transfer = DataTransferService(s, c)
        self.maintenance = MaintenanceService(s, c)

    @property
    def user(self) -> AuthContext:
        if self.ctx is None:
            raise RuntimeError("Korisnik nije prijavljen.")
        return self.ctx

    def sign_in(self, user_id: uuid.UUID, username: str, tenant_id: uuid.UUID) -> None:
        from datetime import timedelta

        self.ctx = self.auth.context(user_id, tenant_id)
        self.username = username
        self.session = AppSession(self.ctx, self.clock(), timeout=timedelta(minutes=self.lock_minutes()))
        self.selection = Selection()

    def use_store(self, store: DataStore) -> None:
        """Druga baza (serverski režim: lokalna kopija drugog korisnika) – servisi se prave ponovo."""
        self.store = store
        self.server, self.server_auth = None, None
        lists.use(lists.BUILTIN)
        self.__post_init__()

    def enter_server_mode(self, mode: ServerMode, username: str, device_token: str) -> None:
        """Servisi firme idu preko servera (bez veze: pregled lokalne kopije); prava daje server."""
        from datetime import timedelta

        self.server = mode
        mode.load_info()
        self.server_auth = ServerAuth(mode, device_token)
        for name, proxy in mode.proxies.items():
            setattr(self, name, proxy)
        self.ctx = mode.ctx
        self.username = username
        self.session = AppSession(self.ctx, self.clock(), timeout=timedelta(minutes=self.lock_minutes()))
        self.selection = Selection()

    def lock_minutes(self) -> int:
        return self.server.lock_minutes if self.server is not None else self.settings.get_int(SESSION_TIMEOUT_KEY)

    def refresh_lock_timeout(self, saved: int | None = None) -> None:
        """Promenjeno vreme zaključavanja (``saved``: upravo sačuvano ovde) važi odmah, bez nove prijave. Uz server ga ostali
        računari dobijaju pri sinhronizaciji."""
        from datetime import timedelta

        if saved is not None and self.server is not None:
            self.server.lock_minutes = saved
        if self.session is not None:
            self.session.timeout = timedelta(minutes=self.lock_minutes())

    def choose_seller(self, name: str) -> None:
        """Nalog prodavnice (ADR-038): prodavac koji radi; upisuje se uz reklamacije i istoriju.
        U serverskom režimu ga pamti server (za ovu prijavu)."""
        from dataclasses import replace

        ctx = self.user
        if self.server is not None:
            new = self._server_seller(ctx, name)
            self.server.ctx = new
        else:
            new = replace(ctx, extra={"prodavac": self.users.check_seller(ctx, name)})
        self.ctx = new
        if self.session is not None:
            self.session.ctx = new

    def _server_seller(self, ctx: AuthContext, name: str) -> AuthContext:
        from dataclasses import replace

        from reklamacije.infrastructure.remote.http import ConnectionLost

        assert self.server is not None
        if self.server.online:
            try:
                return self.server.connection.choose_seller(name)
            except ConnectionLost:
                self.server.went_offline()
        # bez veze (ADR-045): ime se proverava u lokalnoj kopiji, a serveru se javlja kad se veza vrati
        chosen = self.users.check_seller(ctx, name)
        self.server.connection.choose_seller_offline(chosen)
        return replace(ctx, extra={**ctx.extra, "prodavac": chosen})

    def close_server(self) -> None:
        if self.server is not None and self.server.outbox is not None:
            self.server.outbox.close()

    @property
    def authenticator(self) -> AuthService | ServerAuth:
        """Provera lozinke za otključavanje ekrana."""
        return self.server_auth if self.server_auth is not None else self.auth

    def tenants(self) -> list[tuple[uuid.UUID, str]]:
        """Firme prijavljenog korisnika (u serverskom režimu: samo firma ovog računara)."""
        if self.ctx is None:
            return []
        if self.server is not None:
            from reklamacije.infrastructure.database.models import Tenant

            with self.store.session() as s:
                t = s.get(Tenant, self.ctx.tenant_id)
            return [(self.ctx.tenant_id, t.name if t else "")] if self.ctx.tenant_id else []
        return self.auth.tenants_for(self.ctx.user_id)

    def sign_out(self) -> None:
        if self.server is not None:
            from reklamacije.infrastructure.remote.http import ConnectionLost

            from reklamacije.core.errors import AuthenticationError

            try:
                if self.server.online:
                    self.server.connection.logout()
            except (ConnectionLost, AuthenticationError):  # prijava već nije važeća – odjava je urađena
                pass
        elif self.ctx is not None:
            self.auth.logout(self.ctx)
        self.ctx, self.session, self.username = None, None, ""

    def supports(self, service: str, method: str) -> bool:
        """Da li server ume ovu radnju (ADR-040); lokalni režim ume sve."""
        return self.server is None or self.server.info.supports(service, method)

    @property
    def catalog_by_entity(self) -> bool:
        """Artikli i partneri se vode po pravnom licu (ADR-042); ne važi uz stariji server."""
        return self.server is None or self.server.info.catalog_by_entity

    def can_role(self, action: Action) -> bool:
        """Uloga uopšte ima pravo (bez obzira na opseg) – za prikaz stavki menija."""
        return self.ctx is not None and action in self.ctx.allowed

    def can_any(self, action: Action) -> bool:
        """Pravo bar u delu firme – za opšte podatke (šifarnik, pravna lica i prodavnice)."""
        return self.ctx is not None and self.ctx.can_any(action, now=self.clock())

    def can(self, action: Action, **kw: object) -> bool:
        return self.ctx is not None and self.ctx.can(action, now=self.clock(), **kw)  # type: ignore[arg-type]
