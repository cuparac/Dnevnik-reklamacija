"""Prvo pokretanje lokalne instalacije (ADR-018).

Na računaru klijenta prvo pokretanje pravi FIRMU (tenant) i njenog ADMINISTRATORA.
Nalog vlasnika platforme se ne pravi lokalno – uvodi se sa serverom. Postupak se može
izvršiti samo jednom (dok u bazi nema nijednog korisnika); nema podrazumevanih lozinki.
"""

from __future__ import annotations

import uuid

from sqlalchemy import exists, select

from reklamacije.core.errors import ConflictError, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.services.platform import _validate_username
from reklamacije.infrastructure.database.models import Tenant, TenantUser, User
from reklamacije.infrastructure.security.passwords import hash_password, validate_password


class SetupService(ServiceBase):
    def is_initialized(self) -> bool:
        with self.store.session() as s:
            return bool(s.scalar(select(exists().where(User.id.is_not(None)))))

    def create_local_installation(self, company_name: str, username: str, display_name: str,
                                  password: str) -> tuple[uuid.UUID, uuid.UUID]:
        if not company_name.strip():
            raise ValidationError("Naziv firme je obavezan.")
        validate_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            if s.scalar(select(exists().where(User.id.is_not(None)))):
                raise ConflictError("Program je već podešen. Prvo pokretanje se ne može ponoviti.")
            t = Tenant(name=company_name.strip())
            u = User(username=uname, display_name=display_name.strip() or uname,
                     password_hash=hash_password(password))
            s.add_all([t, u])
            s.flush()
            t.created_by = u.id
            s.add(TenantUser(tenant_id=t.id, user_id=u.id, role_code=Role.TENANT_ADMIN, created_by=u.id))
            audit.record(s, self.clock(), user_id=u.id, tenant_id=t.id, action="instalacija.podesena",
                         object_type="tenant", object_id=t.id)
            return t.id, u.id
