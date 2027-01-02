"""Prelazak firme sa lokalnog rada na server (ADR-028, 7.5).

Administrator firme u programu bira „Prebaci firmu na server“: program napravi izvoz firme (format
``docs/database/IZVOZ-FORMAT.md``, sa prilozima), pošalje ga serveru u delovima, a server ga uveze kao
**novu firmu sa istim ID-jevima** – korisnici zadržavaju svoja korisnička imena i lozinke (heš), brojevi
reklamacija se nastavljaju.

Pravila:
* uvoz dozvoljava **kod za prelazak** koji izdaje vlasnik platforme (jednokratan, važi 7 dana);
* onaj ko šalje mora da zna lozinku administratora firme iz izvoza (proverava se prema hešu iz izvoza);
* firma ne sme već postojati na serveru; korisnička imena ne smeju biti zauzeta u drugoj firmi;
* uvoz je **sve ili ništa** – ako bilo koji zapis ne može da se upiše, ne upisuje se ništa;
* nalog vlasnika platforme ne može da stigne iz izvoza;
* računar sa kog je poslat izvoz postaje prvi registrovan računar firme.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select

from reklamacije.core.errors import AuthenticationError, ConflictError, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import AuthContext, Role
from reklamacije.core.services import audit, deadlines
from reklamacije.core.services.auth import aware
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.services.server_access import (
    DeviceInfo, Registration, ServerAccessService, _hash, _new_code, _norm_code,
)
from reklamacije.core.services.transfer import TABLES, DataTransferService, ImportResult
from reklamacije.infrastructure.database.models import Tenant, User
from reklamacije.infrastructure.security.passwords import verify_password
from reklamacije.infrastructure.server_db.models import OneTimeCode

KIND = "prelazak"
CODE_TTL = timedelta(days=7)
WRONG_CODE = "Kod za prelazak nije ispravan, već je iskorišćen ili je istekao."


class ServerMigrationService(ServiceBase):
    """Radi preko sistemske veze sa bazom (firma još ne postoji, RLS nema po čemu da filtrira)."""

    def create_code(self, ctx: AuthContext) -> str:
        if not ctx.is_platform_owner:
            raise PermissionDenied("Kod za prelazak firme na server izdaje samo vlasnik platforme.")
        code = _new_code()
        with self.store.session() as s, s.begin():
            # firma se upisuje tek kad se kod iskoristi
            s.add(OneTimeCode(tenant_id=None, kind=KIND, code_hash=_hash(code), created_by=ctx.user_id,
                              created_at=self.clock(), expires_at=self.clock() + CODE_TTL))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=None, action="server.kod_prelaska",
                         object_type="platform", object_id=None)
        return code

    def _code_row(self, s, code: str, lock: bool = False) -> OneTimeCode:  # noqa: ANN001
        q = select(OneTimeCode).where(OneTimeCode.code_hash == _hash(_norm_code(code)), OneTimeCode.kind == KIND)
        row = s.scalar(q.with_for_update() if lock else q)
        expires = aware(row.expires_at) if row else None
        if row is None or row.used_at is not None or expires is None or expires <= self.clock():
            raise AuthenticationError(WRONG_CODE)
        return row

    def check_code(self, code: str) -> None:
        """Pre slanja izvoza (kod se ne troši)."""
        with self.store.session() as s:
            self._code_row(s, code)

    def migrate(self, code: str, path: Path, username: str, password: str, device: DeviceInfo) -> Registration:
        info = device.validated()
        self.check_code(code)
        transfer = DataTransferService(self.store, self.clock)
        m, data, z = transfer._read(path)  # format, revizija šeme, kontrolni zbirovi, jedna firma
        with z:
            tid = uuid.UUID(m["tenant"]["id"])
            admin_id = self._check_export(data, username, password)
            with self.store.session() as s:
                self._check_free(s, tid, data)
            existing = self.blobs.ids()
            for bid in m["blobs"]:  # prilozi pre upisa podataka; neiskorišćeni ostaju kao siročići
                content = transfer._entry(z, f"blobs/{bid}")
                if uuid.UUID(bid) not in existing:
                    self.blobs.put_with_id(uuid.UUID(bid), content)
                elif self.blobs.get(uuid.UUID(bid)) != content:
                    # postoji od ranijeg neuspelog pokušaja (isti sadržaj) – inače bi zapis nove firme
                    # pokazivao na tuđi prilog
                    raise ConflictError("Izvoz sadrži prilog koji na serveru već postoji sa drugim sadržajem – "
                                        "ništa nije upisano.")
            res = ImportResult(tenant_id=tid)
            access = ServerAccessService(self.store, self.clock)
            with self.store.session() as s, s.begin():
                row = self._code_row(s, code, lock=True)
                self._check_free(s, tid, data)
                for name in TABLES:
                    transfer._import_table(s, name, data[name], res)
                if res.conflicts or res.rejected:
                    raise ConflictError("Podaci firme ne mogu da se upišu na server bez izmena "
                                        "(neki zapisi već postoje ili nisu ispravni) – ništa nije upisano.")
                transfer._fix_sequences(s, tid)
                deadlines.add_missing_reminders(s, tid)
                tenant = s.get(Tenant, tid)
                assert tenant is not None
                tenant.status = "active"
                row.used_at, row.tenant_id = self.clock(), tid
                d, token = access._new_device(s, tid, info, admin_id)
                row.used_device_id = d.id
                audit.record(s, self.clock(), user_id=admin_id, tenant_id=tid, action="server.firma_prebacena",
                             object_type="tenant", object_id=tid,
                             details={"dodato": res.total_inserted, "priloga": len(m["blobs"]),
                                      "izvoz_od": m["created_at"], "uredjaj": str(d.id)})
        return Registration(d.id, token, tid, admin_id)

    @staticmethod
    def _check_export(data: dict, username: str, password: str) -> uuid.UUID:  # noqa: ANN001
        """Pošiljalac zna lozinku aktivnog administratora firme; izvoz nema naloga vlasnika platforme."""
        if any(u.get("is_platform_owner") for u in data["users"]):
            raise ValidationError("Izvoz sadrži nalog vlasnika platforme – takav izvoz se ne prima.")
        uname = username.strip().lower()
        user = next((u for u in data["users"] if u.get("username") == uname), None)
        member = user and next((tu for tu in data["tenant_users"] if tu.get("user_id") == user["id"]), None)
        ok = (user is not None and member is not None and user.get("is_active")
              and member.get("is_active") and member.get("role_code") == Role.TENANT_ADMIN.value
              and verify_password(password, str(user.get("password_hash") or "")))
        if not ok:
            raise AuthenticationError("Pogrešno korisničko ime ili lozinka administratora firme.")
        assert user is not None
        return uuid.UUID(user["id"])

    @staticmethod
    def _check_free(s, tid: uuid.UUID, data: dict) -> None:  # noqa: ANN001
        if s.get(Tenant, tid) is not None:
            raise ConflictError("Ova firma već postoji na serveru – prelazak je već urađen.")
        ids = [uuid.UUID(u["id"]) for u in data["users"]]
        names = [u["username"] for u in data["users"]]
        taken = sorted(s.scalars(select(User.username).where(User.id.in_(ids) | User.username.in_(names))))
        if taken:
            raise ConflictError("Na serveru već postoje korisnička imena: " + ", ".join(taken) +
                                ". Promenite ih u programu (Korisnici) pa ponovite prelazak.")
