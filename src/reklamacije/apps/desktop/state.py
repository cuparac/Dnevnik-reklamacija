"""Stanje desktop aplikacije: servisi, prijavljeni korisnik i trenutni izbor (firma, modul, prodavnica)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from reklamacije.core.complaints.enums import Module
from reklamacije.core.security.permissions import ROLE_ACTIONS, Action, AuthContext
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


@dataclass
class Selection:
    business_entity_id: uuid.UUID | None = None
    module: Module = Module.B2C
    store_id: uuid.UUID | None = None  # None = sve prodavnice


@dataclass
class AppState:
    store: DataStore
    clock: Clock = utc_clock
    ctx: AuthContext | None = None
    username: str = ""
    session: AppSession | None = None
    selection: Selection = field(default_factory=Selection)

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
        minutes = self.settings.get_int(SESSION_TIMEOUT_KEY)
        self.session = AppSession(self.ctx, self.clock(), timeout=timedelta(minutes=minutes))
        self.selection = Selection()

    def sign_out(self) -> None:
        if self.ctx is not None:
            self.auth.logout(self.ctx)
        self.ctx, self.session, self.username = None, None, ""

    def can_role(self, action: Action) -> bool:
        """Uloga uopšte ima pravo (bez obzira na opseg) – za prikaz stavki menija."""
        return self.ctx is not None and self.ctx.role is not None and action in ROLE_ACTIONS[self.ctx.role]

    def can(self, action: Action, **kw: object) -> bool:
        return self.ctx is not None and self.ctx.can(action, now=self.clock(), **kw)  # type: ignore[arg-type]
