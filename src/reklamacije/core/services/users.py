"""Korisnici firme, uloge i opseg ovlašćenja (administrator firme)."""

from __future__ import annotations

import uuid

from sqlalchemy import exists, select

from reklamacije.core.errors import ConflictError, NotFound, PermissionDenied
from reklamacije.core.security.permissions import Action, AuthContext, Role, Scope
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.services.platform import _validate_username
from reklamacije.infrastructure.database.models import TenantUser, User, UserPermission
from reklamacije.infrastructure.security.passwords import hash_password, validate_password


class UserService(ServiceBase):
    def _admin(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Korisnicima upravlja administrator firme.")
        return ctx.tenant_id

    def create_user(self, ctx: AuthContext, username: str, display_name: str, password: str,
                    role: Role) -> uuid.UUID:
        tid = self._admin(ctx)
        validate_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            if s.scalar(select(exists().where(User.username == uname))):
                raise ConflictError("Korisničko ime je zauzeto.")
            u = User(username=uname, display_name=display_name.strip() or uname,
                     password_hash=hash_password(password), created_by=ctx.user_id)
            s.add(u)
            s.flush()
            s.add(TenantUser(tenant_id=tid, user_id=u.id, role_code=role, created_by=ctx.user_id))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="korisnik.kreiran",
                         object_type="user", object_id=u.id, details={"uloga": role.value})
            return u.id

    def _membership(self, s, tid: uuid.UUID, user_id: uuid.UUID) -> TenantUser:  # noqa: ANN001
        tu = s.scalar(select(TenantUser).where(TenantUser.tenant_id == tid, TenantUser.user_id == user_id))
        if tu is None:
            raise NotFound("Korisnik nije član ove firme.")
        return tu

    def change_role(self, ctx: AuthContext, user_id: uuid.UUID, role: Role) -> None:
        tid = self._admin(ctx)
        with self.store.session() as s, s.begin():
            tu = self._membership(s, tid, user_id)
            old, tu.role_code, tu.updated_by = tu.role_code, role, ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="korisnik.uloga_promenjena", object_type="user", object_id=user_id,
                         details={"staro": old, "novo": role.value})

    def set_scopes(self, ctx: AuthContext, user_id: uuid.UUID, scopes: list[Scope]) -> None:
        tid = self._admin(ctx)
        now = self.clock()
        with self.store.session() as s, s.begin():
            tu = self._membership(s, tid, user_id)
            for p in s.scalars(select(UserPermission).where(UserPermission.tenant_user_id == tu.id,
                                                            UserPermission.deleted_at.is_(None))):
                p.deleted_at = now
            for sc in scopes:
                s.add(UserPermission(tenant_id=tid, tenant_user_id=tu.id,
                                     business_entity_id=sc.business_entity_id, store_id=sc.store_id,
                                     module=sc.module, created_by=ctx.user_id))
            audit.record(s, now, user_id=ctx.user_id, tenant_id=tid, action="korisnik.ovlascenja_promenjena",
                         object_type="user", object_id=user_id, details={"broj_opsega": len(scopes)})

    def set_active(self, ctx: AuthContext, user_id: uuid.UUID, active: bool) -> None:
        tid = self._admin(ctx)
        with self.store.session() as s, s.begin():
            u = s.get(User, user_id)
            if u is not None and u.is_platform_owner:
                raise PermissionDenied("Vlasnički nalog se ne može deaktivirati kroz administraciju firme.")
            if user_id == ctx.user_id and not active:
                raise PermissionDenied("Ne možete deaktivirati sopstveni nalog.")
            tu = self._membership(s, tid, user_id)
            tu.is_active, tu.updated_by = active, ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="korisnik.aktiviran" if active else "korisnik.deaktiviran",
                         object_type="user", object_id=user_id)
