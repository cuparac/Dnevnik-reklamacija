"""Korisnici firme, uloge i opseg ovlašćenja (administrator firme)."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import exists, select

from reklamacije.core.errors import AuthenticationError, ConflictError, NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import (
    CUSTOM_ACTIONS, ROLE_ACTIONS, Action, AuthContext, Role, Scope, effective_actions, format_actions, parse_actions,
)
from reklamacije.core.services import audit
from reklamacije.core.services.auth import refuse_password
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.services.platform import _validate_username
from reklamacije.core.text import natural_key
from reklamacije.infrastructure.database.models import TenantUser, User, UserPermission
from reklamacije.infrastructure.security.passwords import hash_password


@dataclass(frozen=True)
class UserRow:
    user_id: uuid.UUID
    username: str
    display_name: str
    role: Role
    active: bool
    scopes: tuple[Scope, ...]
    actions: frozenset[Action] | None = None  # pojedinačna prava; None = prava šablona
    sellers: tuple[str, ...] = ()  # nalog prodavnice: imena prodavaca (ADR-038)

    @property
    def allowed(self) -> frozenset[Action]:
        return effective_actions(self.role, self.actions)


def normalize_actions(role: Role, actions: frozenset[Action] | None) -> frozenset[Action] | None:
    """Pojedinačna prava za upis: samo prava koja se štikliraju; ista kao šablon → None (šablon)."""
    if actions is None:
        return None
    if role is Role.TENANT_ADMIN:
        raise ValidationError("Administrator firme uvek ima sva prava – pojedinačna prava se ne podešavaju.")
    custom = frozenset(a for a in actions if a in CUSTOM_ACTIONS)
    if custom | {Action.VIEW} == ROLE_ACTIONS[role]:
        return None
    return custom


USED_ACCOUNT = ("Korisnik se već prijavljivao i ima zapise u istoriji i dnevniku – ne može se obrisati. "
                "Deaktivirajte ga (neaktivni se ne prikazuju na spisku).")


MAX_SELLERS = 50


def parse_sellers(raw: str | None) -> tuple[str, ...]:
    return tuple(x for x in (raw or "").split("\n") if x.strip())


def normalize_sellers(names: list[str]) -> list[str]:
    out: list[str] = []
    for n in names:
        n = " ".join(n.split())
        if n and n.lower() not in {x.lower() for x in out}:
            if len(n) > 200:
                raise ValidationError("Ime prodavca je predugačko (najviše 200 znakova).")
            out.append(n)
    if len(out) > MAX_SELLERS:
        raise ValidationError(f"Najviše {MAX_SELLERS} prodavaca po nalogu.")
    return out


class UserService(ServiceBase):
    # server posle promene lozinke odjavljuje korisnika (ADR-068); lokalni rad nema prijave na serveru
    password_changed: Callable[[AuthContext, uuid.UUID], None] | None = None

    def _password_changed(self, ctx: AuthContext, user_id: uuid.UUID) -> None:
        if self.password_changed is not None:
            self.password_changed(ctx, user_id)

    def _admin(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Korisnicima upravlja administrator firme.")
        return ctx.tenant_id

    def create_user(self, ctx: AuthContext, username: str, display_name: str, password: str,
                    role: Role, actions: frozenset[Action] | None = None) -> uuid.UUID:
        tid = self._admin(ctx)
        actions = normalize_actions(role, actions)
        self.check_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            if s.scalar(select(exists().where(User.username == uname))):
                raise ConflictError("Korisničko ime je zauzeto.")
            u = User(username=uname, display_name=display_name.strip() or uname,
                     password_hash=hash_password(password), created_by=ctx.user_id)
            s.add(u)
            s.flush()
            s.add(TenantUser(tenant_id=tid, user_id=u.id, role_code=role, permissions=format_actions(actions),
                             created_by=ctx.user_id))
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="korisnik.kreiran",
                         object_type="user", object_id=u.id,
                         details={"uloga": role.value, "prava": format_actions(actions) or "šablon"})
            return u.id

    def _membership(self, s, tid: uuid.UUID, user_id: uuid.UUID) -> TenantUser:  # noqa: ANN001
        tu = s.scalar(select(TenantUser).where(TenantUser.tenant_id == tid, TenantUser.user_id == user_id))
        if tu is None:
            raise NotFound("Korisnik nije član ove firme.")
        return tu

    def set_role(self, ctx: AuthContext, user_id: uuid.UUID, role: Role,
                 actions: frozenset[Action] | None = None) -> None:
        """Šablon prava (radno mesto) i, po želji, pojedinačna prava (None = prava šablona)."""
        tid = self._admin(ctx)
        actions = normalize_actions(role, actions)
        if user_id == ctx.user_id:
            raise PermissionDenied("Sopstvena prava ne možete menjati – to radi drugi administrator firme.")
        with self.store.session() as s, s.begin():
            tu = self._membership(s, tid, user_id)
            old = f"{tu.role_code}:{tu.permissions or 'šablon'}"
            tu.role_code, tu.permissions, tu.updated_by = role, format_actions(actions), ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="korisnik.uloga_promenjena", object_type="user", object_id=user_id,
                         details={"staro": old, "novo": f"{role.value}:{format_actions(actions) or 'šablon'}"})

    def set_scopes(self, ctx: AuthContext, user_id: uuid.UUID, scopes: list[Scope]) -> None:
        tid = self._admin(ctx)
        if user_id == ctx.user_id:  # sa opsegom više ne bi mogao da upravlja korisnicima, ni da ga sam ukloni
            raise PermissionDenied("Sopstveni opseg ne možete menjati – to radi drugi administrator firme.")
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


    def update_user(self, ctx: AuthContext, user_id: uuid.UUID, username: str, display_name: str) -> None:
        """Ime i prezime i korisničko ime korisnika svoje firme (ADR-038)."""
        tid = self._admin(ctx)
        uname = _validate_username(username)
        name = display_name.strip()
        if not name:
            raise ValidationError("Ime i prezime je obavezno.")
        with self.store.session() as s, s.begin():
            self._membership(s, tid, user_id)
            u = s.get(User, user_id)
            if u is None or u.is_platform_owner:
                raise PermissionDenied("Ovaj nalog se ne menja kroz administraciju firme.")
            if uname != u.username and s.scalar(select(exists().where(User.username == uname,
                                                                      User.id != user_id))):
                raise ConflictError("Korisničko ime je zauzeto.")
            changed = [k for k, old, new in (("korisnicko_ime", u.username, uname), ("ime", u.display_name, name))
                       if old != new]
            if not changed:
                return
            u.username, u.display_name, u.updated_by = uname, name, ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="korisnik.izmenjen",
                         object_type="user", object_id=user_id, details={"polja": ",".join(changed)})

    def delete_user(self, ctx: AuthContext, user_id: uuid.UUID) -> None:
        """Brisanje samo korisnika koji se nikad nije prijavio (npr. napravljen greškom – ADR-038).
        Ko je radio ostaje u istoriji i dnevniku: njega administrator deaktivira."""
        tid = self._admin(ctx)
        if user_id == ctx.user_id:
            raise PermissionDenied("Ne možete obrisati sopstveni nalog.")
        with self.store.session() as s, s.begin():
            tu = self._membership(s, tid, user_id)
            u = s.get(User, user_id)
            if u is None or u.is_platform_owner:
                raise PermissionDenied("Ovaj nalog se ne briše kroz administraciju firme.")
            if u.last_login_at is not None:
                raise ValidationError(USED_ACCOUNT)
            for p in s.scalars(select(UserPermission).where(UserPermission.tenant_user_id == tu.id)):
                s.delete(p)
            s.flush()  # redom: opseg, članstvo, nalog (strani ključevi)
            s.delete(tu)
            s.flush()
            s.delete(u)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="korisnik.obrisan",
                         object_type="user", object_id=user_id)

    def set_sellers(self, ctx: AuthContext, user_id: uuid.UUID, names: list[str]) -> None:
        """Nalog prodavnice (ADR-038): prodavci koji rade pod ovim nalogom; prazno = lični nalog.
        Uklonjeno ime ostaje u već upisanim reklamacijama i istoriji (snimak imena)."""
        tid = self._admin(ctx)
        clean = normalize_sellers(names)
        with self.store.session() as s, s.begin():
            tu = self._membership(s, tid, user_id)
            tu.sellers, tu.updated_by = ("\n".join(clean) or None), ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="korisnik.prodavci",
                         object_type="user", object_id=user_id, details={"broj_prodavaca": len(clean)})

    def my_sellers(self, ctx: AuthContext) -> list[str]:
        """Prodavci naloga prijavljenog korisnika (prazno – lični nalog)."""
        if ctx.tenant_id is None:
            return []
        with self.store.session() as s:
            raw = s.scalar(select(TenantUser.sellers).where(TenantUser.tenant_id == ctx.tenant_id,
                                                            TenantUser.user_id == ctx.user_id))
        return list(parse_sellers(raw))

    def check_seller(self, ctx: AuthContext, name: str) -> str:
        """Prodavac mora biti sa spiska naloga (bira se posle prijave i pri smeni)."""
        name = name.strip()
        if name not in self.my_sellers(ctx):
            raise ValidationError("Izaberite prodavca sa spiska ovog naloga.")
        return name

    def list_users(self, ctx: AuthContext) -> list[UserRow]:
        tid = self._admin(ctx)
        with self.store.session() as s:
            rows = s.execute(select(TenantUser, User).join(User, User.id == TenantUser.user_id)
                             .where(TenantUser.tenant_id == tid).order_by(User.display_name)).all()
            out = []
            for tu, u in rows:
                scopes = tuple(Scope(p.business_entity_id, p.store_id, p.module) for p in s.scalars(
                    select(UserPermission).where(UserPermission.tenant_user_id == tu.id,
                                                 UserPermission.deleted_at.is_(None))))
                out.append(UserRow(u.id, u.username, u.display_name, Role(tu.role_code),
                                   tu.is_active and u.is_active, scopes, parse_actions(tu.permissions),
                                   parse_sellers(tu.sellers)))
            return sorted(out, key=lambda r: natural_key(r.display_name or r.username))

    def reset_password(self, ctx: AuthContext, user_id: uuid.UUID, new_password: str) -> None:
        """Administrator firme postavlja novu lozinku korisniku svoje firme."""
        tid = self._admin(ctx)
        self.check_password(new_password)
        with self.store.session() as s, s.begin():
            self._membership(s, tid, user_id)
            u = s.get(User, user_id)
            if u is None or u.is_platform_owner:
                raise PermissionDenied("Lozinka ovog naloga se ne menja kroz administraciju firme.")
            u.password_hash, u.failed_logins, u.locked_until = hash_password(new_password), 0, None
            u.updated_by = ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid,
                         action="korisnik.lozinka_postavljena", object_type="user", object_id=user_id)
        self._password_changed(ctx, user_id)

    def change_own_password(self, ctx: AuthContext, old_password: str, new_password: str) -> None:
        self.check_password(new_password)
        with self.store.session() as s, s.begin():  # pogrešna lozinka se broji kao pri prijavi
            u = s.scalar(select(User).where(User.id == ctx.user_id).with_for_update(key_share=True))
            error, reason = refuse_password(s, u, old_password, self.clock(), ctx.tenant_id) if u else ("", "lozinka")
        if reason:
            raise AuthenticationError("Trenutna lozinka nije ispravna." if reason == "lozinka" else error)
        with self.store.session() as s, s.begin():
            u = s.get(User, ctx.user_id)
            assert u is not None
            u.password_hash, u.updated_by = hash_password(new_password), ctx.user_id
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id,
                         action="korisnik.lozinka_promenjena", object_type="user", object_id=ctx.user_id)
        self._password_changed(ctx, ctx.user_id)
