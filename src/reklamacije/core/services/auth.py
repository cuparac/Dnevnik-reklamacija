"""Prijava, kontekst ovlašćenja i zaključavanje sesije posle neaktivnosti."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass
from functools import cache
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session

from reklamacije.core.errors import AuthenticationError, PermissionDenied
from reklamacije.core.security.permissions import AuthContext, Role, Scope, parse_actions
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import (
    SupportAccessGrant, Tenant, TenantUser, User, UserPermission,
)
from reklamacije.infrastructure.security.passwords import hash_password, verify_password

MAX_FAILED = 5
LOCKOUT = timedelta(minutes=15)


def aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt is not None and dt.tzinfo is None else dt


def because[E: Exception](exc: E, reason: str) -> E:
    """Razlog odbijanja za pregled prijava administratora (ADR-053); korisniku se ne prikazuje."""
    exc.reason = reason  # type: ignore[attr-defined]
    return exc


def refuse_password(s: Session, u: User, password: str, now: datetime, tenant_id: uuid.UUID | None = None) -> tuple[str, str]:
    """Poruka i razlog odbijanja, ili prazno ako je lozinka tačna. Pogrešna se broji i zaključava nalog; upis mora da se
    potvrdi, pa se greška prijavljuje tek posle transakcije. Red korisnika pozivalac drži zaključan."""
    if (locked := aware(u.locked_until)) and locked > now:
        return (f"Nalog je privremeno zaključan zbog više neuspešnih prijava. Pokušajte posle {locked.astimezone():%H:%M}.",
                "zakljucan")
    if not u.is_active:
        return "Nalog je deaktiviran.", "deaktiviran"
    if verify_password(password, u.password_hash):
        u.failed_logins, u.locked_until = 0, None
        return "", ""
    u.failed_logins += 1
    if u.failed_logins >= MAX_FAILED:
        u.locked_until, u.failed_logins = now + LOCKOUT, 0
        audit.record(s, now, user_id=u.id, tenant_id=tenant_id, action="prijava.nalog_zakljucan",
                     object_type="user", object_id=u.id)
    audit.record(s, now, user_id=u.id, tenant_id=tenant_id, action="prijava.neuspesna", object_type="user", object_id=u.id)
    return "Pogrešno korisničko ime ili lozinka.", "lozinka"


@cache
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


class AuthService(ServiceBase):
    def login(self, username: str, password: str) -> uuid.UUID:
        now = self.clock()
        error = reason = ""
        user_id: uuid.UUID | None = None
        # Neuspeh se upisuje (brojač, zaključavanje, audit) i transakcija se POTVRĐUJE;
        # greška se prijavljuje tek posle commit-a – inače bi se brojač poništio.
        with self.store.session() as s, s.begin():
            # red se zaključava da se istovremeni pogrešni pokušaji ne bi brojali kao jedan; ``key_share`` – upisi koji samo
            # pokazuju na korisnika (evidencija) ne čekaju, inače bi se dve radnje uzajamno čekale
            u = s.scalar(select(User).where(User.username == username.strip().lower()).with_for_update(key_share=True))
            if u is None:
                # isto trajanje kao provera prave lozinke – iz brzine odgovora se ne vidi da li ime postoji
                verify_password(password, _dummy_hash())
                audit.record(s, now, user_id=None, tenant_id=None, action="prijava.neuspesna",
                             object_type="user", details={"razlog": "nepoznat_korisnik"})
                error, reason = "Pogrešno korisničko ime ili lozinka.", "nepoznat"
            else:
                error, reason = refuse_password(s, u, password, now)
            if u is not None and not error:
                u.last_login_at = now
                audit.record(s, now, user_id=u.id, tenant_id=None, action="prijava.uspesna",
                             object_type="user", object_id=u.id)
                user_id = u.id
        if user_id is None:
            raise because(AuthenticationError(error), reason)
        return user_id

    def logout(self, ctx: AuthContext) -> None:
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id,
                         action="odjava", object_type="user", object_id=ctx.user_id)

    def tenants_for(self, user_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
        with self.store.session() as s:
            rows = s.execute(select(Tenant.id, Tenant.name).join(TenantUser, TenantUser.tenant_id == Tenant.id)
                             .where(TenantUser.user_id == user_id, TenantUser.is_active.is_(True),
                                    Tenant.status == "active").order_by(Tenant.name))
            return [(r[0], r[1]) for r in rows]

    def context(self, user_id: uuid.UUID, tenant_id: uuid.UUID | None = None) -> AuthContext:
        now = self.clock()
        with self.store.session() as s:
            u = s.get(User, user_id)
            if u is None or not u.is_active:
                raise AuthenticationError("Nalog nije aktivan.")
            if tenant_id is None:
                return AuthContext(user_id=u.id, is_platform_owner=u.is_platform_owner)
            t = s.get(Tenant, tenant_id)
            if t is None or t.status != "active":
                raise PermissionDenied("Firma nije aktivna.")
            tu = s.scalar(select(TenantUser).where(TenantUser.tenant_id == tenant_id,
                                                   TenantUser.user_id == user_id,
                                                   TenantUser.is_active.is_(True)))
            if tu is not None:
                scopes = tuple(Scope(p.business_entity_id, p.store_id, p.module) for p in
                               s.scalars(select(UserPermission).where(
                                   UserPermission.tenant_user_id == tu.id,
                                   UserPermission.deleted_at.is_(None))))
                return AuthContext(user_id=u.id, is_platform_owner=u.is_platform_owner,
                                   tenant_id=tenant_id, role=Role(tu.role_code), scopes=scopes,
                                   actions=parse_actions(tu.permissions))
            if u.is_platform_owner:
                grant = s.scalar(select(SupportAccessGrant).where(
                    SupportAccessGrant.tenant_id == tenant_id,
                    SupportAccessGrant.grantee_user_id == user_id,
                    SupportAccessGrant.revoked_at.is_(None)).order_by(SupportAccessGrant.valid_until.desc()))
                until = aware(grant.valid_until) if grant else None
                if until and until > now:
                    return AuthContext(user_id=u.id, is_platform_owner=True, tenant_id=tenant_id,
                                       support_access_until=until)
            raise PermissionDenied("Nemate pristup podacima ove firme.")


class PasswordCheck(Protocol):
    """Provera lozinke: lokalno ``AuthService``; u serverskom režimu prijava na server (ADR-028)."""

    def login(self, username: str, password: str) -> uuid.UUID: ...


@dataclass
class AppSession:
    """Zaključavanje posle neaktivnosti; otključavanje ponovnim unosom lozinke."""

    ctx: AuthContext
    last_activity: datetime
    timeout: timedelta = timedelta(minutes=10)
    locked: bool = False

    def touch(self, now: datetime) -> None:
        if not self.is_locked(now):
            self.last_activity = now

    def is_locked(self, now: datetime) -> bool:
        if not self.locked and now - self.last_activity >= self.timeout:
            self.locked = True
        return self.locked

    def unlock(self, auth: PasswordCheck, username: str, password: str, now: datetime) -> None:
        if auth.login(username, password) != self.ctx.user_id:
            raise AuthenticationError("Sesiju može da otključa samo prijavljeni korisnik.")
        self.locked, self.last_activity = False, now
