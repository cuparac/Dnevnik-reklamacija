"""Vlasnik platforme: prvo pokretanje, firme (tenanti), odobreni pristup podrške.

Nema podrazumevanih lozinki ni ugrađenih naloga: vlasnički nalog se pravi samo jednom,
kroz postupak prvog pokretanja, sa lozinkom koju unosi vlasnik.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import exists, select

from reklamacije.core.errors import ConflictError, NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import SupportAccessGrant, Tenant, TenantUser, User
from reklamacije.infrastructure.security.passwords import hash_password, validate_password


def _require_owner(ctx: AuthContext) -> None:
    if not ctx.is_platform_owner:
        raise PermissionDenied("Ovu radnju može da izvrši samo vlasnik platforme.")


def _validate_username(username: str) -> str:
    u = username.strip().lower()
    if not (3 <= len(u) <= 80) or not all(ch.isalnum() or ch in "._-" for ch in u):
        raise ValidationError("Korisničko ime: 3–80 znakova, samo slova, cifre, tačka, crtica i donja crta.")
    return u


class PlatformService(ServiceBase):
    def is_initialized(self) -> bool:
        with self.store.session() as s:
            return bool(s.scalar(select(exists().where(User.is_platform_owner.is_(True)))))

    def create_owner(self, username: str, display_name: str, password: str) -> uuid.UUID:
        validate_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            if s.scalar(select(exists().where(User.is_platform_owner.is_(True)))):
                raise ConflictError("Vlasnički nalog već postoji. Drugi vlasnički nalog se ne može napraviti.")
            owner = User(username=uname, display_name=display_name.strip() or uname,
                         password_hash=hash_password(password), is_platform_owner=True)
            s.add(owner)
            s.flush()
            audit.record(s, self.clock(), user_id=owner.id, tenant_id=None,
                         action="platforma.vlasnik_kreiran", object_type="user", object_id=owner.id)
            return owner.id

    def create_tenant(self, ctx: AuthContext, name: str) -> uuid.UUID:
        _require_owner(ctx)
        if not name.strip():
            raise ValidationError("Naziv firme je obavezan.")
        with self.store.session() as s, s.begin():
            t = Tenant(name=name.strip(), created_by=ctx.user_id)
            s.add(t)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=t.id,
                         action="platforma.firma_kreirana", object_type="tenant", object_id=t.id)
            return t.id

    def set_tenant_status(self, ctx: AuthContext, tenant_id: uuid.UUID, status: str) -> None:
        _require_owner(ctx)
        if status not in ("active", "suspended"):
            raise ValidationError("Nepoznat status firme.")
        with self.store.session() as s, s.begin():
            t = s.get(Tenant, tenant_id)
            if t is None:
                raise NotFound("Firma nije pronađena.")
            old, t.status, t.updated_by = t.status, status, ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=t.id,
                         action="platforma.status_firme", object_type="tenant", object_id=t.id,
                         details={"staro": old, "novo": status})

    def list_tenants(self, ctx: AuthContext) -> list[Tenant]:
        _require_owner(ctx)
        with self.store.session() as s:
            return list(s.scalars(select(Tenant).order_by(Tenant.name)))

    def create_tenant_admin(self, ctx: AuthContext, tenant_id: uuid.UUID, username: str,
                            display_name: str, password: str) -> uuid.UUID:
        """Vlasnik kreira administratora firme (u lokalnoj verziji: lokalni administrator)."""
        _require_owner(ctx)
        validate_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            if s.get(Tenant, tenant_id) is None:
                raise NotFound("Firma nije pronađena.")
            if s.scalar(select(exists().where(User.username == uname))):
                raise ConflictError("Korisničko ime je zauzeto.")
            u = User(username=uname, display_name=display_name.strip() or uname,
                     password_hash=hash_password(password), created_by=ctx.user_id)
            s.add(u)
            s.flush()
            s.add(TenantUser(tenant_id=tenant_id, user_id=u.id, role_code=Role.TENANT_ADMIN,
                             created_by=ctx.user_id))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tenant_id,
                         action="korisnik.kreiran", object_type="user", object_id=u.id,
                         details={"uloga": Role.TENANT_ADMIN.value})
            return u.id

    # ---- pristup vlasnika platforme podacima firme (podrška)
    def grant_support_access(self, ctx: AuthContext, grantee_user_id: uuid.UUID, hours: int,
                             reason: str) -> uuid.UUID:
        """Administrator FIRME odobrava vlasniku platforme vremenski ograničen pregled."""
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Pristup podrške može da odobri samo administrator firme.")
        if not (1 <= hours <= 72):
            raise ValidationError("Trajanje pristupa mora biti od 1 do 72 sata.")
        if not reason.strip():
            raise ValidationError("Razlog pristupa je obavezan.")
        now = self.clock()
        with self.store.session() as s, s.begin():
            grantee = s.get(User, grantee_user_id)
            if grantee is None or not grantee.is_platform_owner:
                raise ValidationError("Pristup podrške se odobrava samo vlasniku platforme.")
            g = SupportAccessGrant(tenant_id=ctx.tenant_id, granted_by=ctx.user_id,
                                   grantee_user_id=grantee_user_id, reason=reason.strip(),
                                   valid_from=now, valid_until=now + timedelta(hours=hours))
            s.add(g)
            s.flush()
            audit.record(s, now, user_id=ctx.user_id, tenant_id=ctx.tenant_id,
                         action="podrska.pristup_odobren", object_type="support_grant",
                         object_id=g.id, details={"sati": hours})
            return g.id

    def revoke_support_access(self, ctx: AuthContext, grant_id: uuid.UUID) -> None:
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Pristup podrške može da opozove samo administrator firme.")
        with self.store.session() as s, s.begin():
            g = s.get(SupportAccessGrant, grant_id)
            if g is None or g.tenant_id != ctx.tenant_id:
                raise NotFound("Odobrenje nije pronađeno.")
            g.revoked_at = self.clock()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id,
                         action="podrska.pristup_opozvan", object_type="support_grant", object_id=g.id)
