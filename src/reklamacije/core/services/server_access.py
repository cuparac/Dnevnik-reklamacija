"""Pristup serveru (ADR-028): pozivi za firmu, uređaji, prijava tokenom, opoziv.

Radi preko **sistemske** veze sa bazom (prijava i uređaji se proveravaju pre nego što je poznata
firma korisnika). Tajne – token sesije, token uređaja, jednokratni kodovi – vraćaju se korisniku
samo jednom, a u bazi se čuva samo njihov SHA-256 heš.

Pravila:
* Korisnik firme se prijavljuje samo sa **registrovanog, aktivnog uređaja svoje firme**; firma
  prijave je firma uređaja. Vlasnik platforme se prijavljuje bez uređaja i bez firme.
* Uređaj se registruje jednokratnim kodom koji izda administrator firme (važi 24 h). Prvi uređaj i
  prvog administratora firme pravi poziv vlasnika platforme (važi 7 dana).
* Opoziv uređaja odmah poništava sve njegove sesije na serveru; program na tom računaru pri sledećem
  povezivanju dobija ``DeviceRevoked`` i briše svoju lokalnu kopiju (podfaza 7.5).
"""

from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select, update

from reklamacije.core.devices import DeviceKind, unique_name
from reklamacije.core.errors import (
    AuthenticationError, ConflictError, DeviceRevoked, DomainError, NotFound, PermissionDenied, SessionExpired, ValidationError,
)
from reklamacije.core.security.permissions import Action, AuthContext, Role
from reklamacije.core.services import audit
from reklamacije.core.services.auth import AuthService, aware, because
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.services.platform import _validate_username
from reklamacije.core.wire import ADDED
from reklamacije.infrastructure.database.models import Tenant, TenantUser, User
from reklamacije.infrastructure.security.passwords import hash_password
from reklamacije.infrastructure.server_db.models import AccessLog, ApiSession, OneTimeCode, ServerDevice

log = logging.getLogger("reklamacije.server")
CODE_KINDS = {DeviceKind.RACUNAR: "device", DeviceKind.VEB: "tel_veb", DeviceKind.APLIKACIJA: "tel_app"}
CODE_FOR = {"device": "program na računaru", "tel_veb": "veb (pregledač)", "tel_app": "mobilnu aplikaciju"}
SESSION_TTL = timedelta(hours=12)
ACCESS_KEEP = timedelta(days=90)  # koliko se čuvaju prijave i pokušaji sa IP adresom (ADR-053)
ACCESS_GROUP = timedelta(hours=1)
SEEN_EVERY = timedelta(seconds=30)  # koliko često se upisuje da je uređaj tu (ne pri svakom zahtevu)
WRONG_PLACE = "Uređaj je odobren za drugi način rada (program na računaru ili veb)."
REVOKED = "Ovaj računar nije registrovan na serveru ili mu je pristup opozvan."
DEVICE_CODE_TTL = timedelta(hours=24)
INVITE_TTL = timedelta(days=7)
# Kod se kuca ručno: bez slova i cifara koje se lako pomešaju (0/O, 1/I/L)
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def _new_code() -> str:
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def _norm_code(code: str) -> str:
    raw = "".join(ch for ch in code.upper() if ch.isalnum())
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


@dataclass(frozen=True)
class DeviceInfo:
    name: str
    os: str = ""
    app_version: str = ""

    def validated(self) -> DeviceInfo:
        name = self.name.strip()
        if not name:
            raise ValidationError("Naziv uređaja je obavezan (npr. „Prodavnica 1 – kasa“).")
        return DeviceInfo(name[:200], self.os.strip()[:100], self.app_version.strip()[:40])


@dataclass(frozen=True)
class Registration:
    device_id: uuid.UUID
    device_token: str          # čuva ga program na uređaju (šifrovano); prikazuje se samo jednom
    tenant_id: uuid.UUID
    user_id: uuid.UUID | None = None
    name: str = field(default="", metadata=ADDED)  # naziv koji je server upisao (isti naziv dobija broj)


@dataclass(frozen=True)
class LoginResult:
    token: str
    expires_at: datetime
    user_id: uuid.UUID
    tenant_id: uuid.UUID | None


def name_hint(typed: str) -> str:
    """Nepoznato ime se ne čuva celo: ljudi greškom u to polje ukucaju lozinku."""
    typed = "".join(ch for ch in typed.strip() if ch.isprintable())
    return f"{typed[:2]}…" if typed else ""


class ServerAccessService(ServiceBase):
    # ------------------------------------------------------------------ pregled prijava (ADR-053)
    def note(self, ip: str, event: str, reason: str = "", *, username: str = "", device_token: str | None = None,
             device_id: uuid.UUID | None = None, device_name: str = "") -> None:
        """Beleži prijavu ili pokušaj. Greška u beleženju ne sme da spreči prijavu – ide u dnevnik servera."""
        now = self.clock()
        try:
            with self.store.session() as s, s.begin():
                d = s.get(ServerDevice, device_id) if device_id else s.scalar(
                    select(ServerDevice).where(ServerDevice.secret_hash == _hash(device_token))) if device_token else None
                tid = d.tenant_id if d else None
                uid = None
                if tid is not None and username.strip():
                    uid = s.scalar(select(User.id).join(TenantUser, TenantUser.user_id == User.id).where(
                        User.username == username.strip().lower(), TenantUser.tenant_id == tid))
                row = AccessLog(tenant_id=tid, event=event, reason=reason, ip=ip[:45], user_id=uid,
                                name_hint="" if uid else name_hint(username), device_id=d.id if d else None,
                                device_name=(d.name if d else device_name.strip())[:200], device_kind=d.kind if d else "",
                                first_at=now, last_at=now, count=1)
                same = [getattr(AccessLog, c).is_not_distinct_from(getattr(row, c)) for c in (
                    "tenant_id", "event", "reason", "ip", "user_id", "name_hint", "device_id", "device_name")]
                old = s.scalar(select(AccessLog).where(*same, AccessLog.first_at > now - ACCESS_GROUP)
                               .order_by(AccessLog.first_at.desc()).limit(1).with_for_update())
                if old is not None:
                    old.last_at, old.count = now, old.count + 1
                else:
                    s.add(row)
                    s.execute(delete(AccessLog).where(AccessLog.last_at < now - ACCESS_KEEP))
        except Exception as exc:  # noqa: BLE001
            log.error("Prijava nije zabeležena u pregledu: %s", type(exc).__name__)

    # ------------------------------------------------------------------ jednokratni kodovi
    def _issue(self, s, *, tenant_id: uuid.UUID, kind: str, created_by: uuid.UUID,  # noqa: ANN001
               ttl: timedelta, role: Role | None = None) -> str:
        code = _new_code()
        s.add(OneTimeCode(tenant_id=tenant_id, kind=kind, code_hash=_hash(code), created_by=created_by,
                          created_at=self.clock(), expires_at=self.clock() + ttl,
                          role_code=role.value if role else None))
        return code

    def _use(self, s, code: str, kind: str) -> tuple[OneTimeCode, uuid.UUID]:  # noqa: ANN001
        row = s.scalar(select(OneTimeCode).where(OneTimeCode.code_hash == _hash(_norm_code(code))).with_for_update())
        expires = aware(row.expires_at) if row else None
        wrong = row is not None and row.kind != kind
        if row is None or row.used_at is not None or expires is None or expires <= self.clock() or (
                wrong and not (row.kind in CODE_FOR and kind in CODE_FOR)):
            raise because(AuthenticationError("Kod nije ispravan, već je iskorišćen ili je istekao."), "kod")
        if wrong:  # kod se ne troši – važi i dalje za uređaj za koji je izdat
            raise because(AuthenticationError(f"Ovaj kod je za {CODE_FOR[row.kind]}, a ovde treba kod za {CODE_FOR[kind]}. "
                                              "Zatražite odgovarajući kod od administratora."), "kod_vrsta")
        tenant = s.get(Tenant, row.tenant_id) if row.tenant_id is not None else None
        if tenant is None or tenant.status != "active":
            raise PermissionDenied("Firma nije aktivna.")
        row.used_at = self.clock()
        return row, tenant.id

    def _new_device(self, s, tenant_id: uuid.UUID, info: DeviceInfo,  # noqa: ANN001
                    by: uuid.UUID | None, kind: DeviceKind = DeviceKind.RACUNAR) -> tuple[ServerDevice, str]:
        token = secrets.token_urlsafe(32)
        taken = set(s.scalars(select(ServerDevice.name).where(
            ServerDevice.tenant_id == tenant_id, ServerDevice.kind == kind.value, ServerDevice.status == "active")))
        d = ServerDevice(tenant_id=tenant_id, name=unique_name(info.name, taken), kind=kind.value, os=info.os, app_version=info.app_version,
                         secret_hash=_hash(token), registered_at=self.clock(), registered_by=by)
        s.add(d)
        s.flush()
        return d, token

    def create_invite(self, ctx: AuthContext, tenant_id: uuid.UUID) -> str:
        """Vlasnik platforme: poziv za prvog administratora firme (i njen prvi uređaj)."""
        if not ctx.is_platform_owner:
            raise PermissionDenied("Poziv za firmu izdaje samo vlasnik platforme.")
        with self.store.session() as s, s.begin():
            if s.get(Tenant, tenant_id) is None:
                raise NotFound("Firma nije pronađena.")
            code = self._issue(s, tenant_id=tenant_id, kind="invite", created_by=ctx.user_id,
                               ttl=INVITE_TTL, role=Role.TENANT_ADMIN)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tenant_id,
                         action="server.poziv_izdat", object_type="tenant", object_id=tenant_id)
        return code

    def accept_invite(self, code: str, username: str, display_name: str, password: str,
                      device: DeviceInfo, ip: str = "") -> Registration:
        """Sa računara firme: pravi administratora firme i registruje taj računar."""
        try:
            r = self._accept_invite(code, username, display_name, password, device)
        except DomainError as exc:
            self.note(ip, "kod_odbijen", getattr(exc, "reason", ""), device_name=device.name)
            raise
        self.note(ip, "uredjaj_povezan", device_id=r.device_id)
        return r

    def _accept_invite(self, code: str, username: str, display_name: str, password: str,
                       device: DeviceInfo) -> Registration:
        info = device.validated()
        self.check_password(password)
        uname = _validate_username(username)
        with self.store.session() as s, s.begin():
            row, tid = self._use(s, code, "invite")
            if s.scalar(select(exists().where(User.username == uname))):
                raise ConflictError("Korisničko ime je zauzeto.")
            u = User(username=uname, display_name=display_name.strip() or uname,
                     password_hash=hash_password(password))
            s.add(u)
            s.flush()
            s.add(TenantUser(tenant_id=tid, user_id=u.id, role_code=row.role_code or Role.TENANT_ADMIN,
                             created_by=row.created_by))
            d, token = self._new_device(s, tid, info, u.id)
            row.used_device_id = d.id
            audit.record(s, self.clock(), user_id=u.id, tenant_id=tid, action="server.poziv_prihvacen",
                         object_type="user", object_id=u.id, details={"uredjaj": str(d.id)})
            return Registration(d.id, token, tid, u.id, d.name)

    # ------------------------------------------------------------------ uređaji
    def create_device_code(self, ctx: AuthContext, kind: DeviceKind = DeviceKind.RACUNAR) -> str:
        tid = self._tenant_admin(ctx)
        with self.store.session() as s, s.begin():
            code = self._issue(s, tenant_id=tid, kind=CODE_KINDS[kind], created_by=ctx.user_id,
                               ttl=DEVICE_CODE_TTL)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="server.kod_uredjaja",
                         object_type="tenant", object_id=tid, details={"vrsta": kind.value})
        return code

    def register_device(self, code: str, device: DeviceInfo, kind: DeviceKind = DeviceKind.RACUNAR,
                        ip: str = "") -> Registration:
        try:
            r = self._register_device(code, device, kind)
        except DomainError as exc:
            self.note(ip, "kod_odbijen", getattr(exc, "reason", ""), device_name=device.name)
            raise
        self.note(ip, "uredjaj_povezan", device_id=r.device_id)
        return r

    def _register_device(self, code: str, device: DeviceInfo, kind: DeviceKind) -> Registration:
        info = device.validated()
        with self.store.session() as s, s.begin():
            row, tid = self._use(s, code, CODE_KINDS[kind])
            d, token = self._new_device(s, tid, info, row.created_by, kind)
            row.used_device_id = d.id
            audit.record(s, self.clock(), user_id=row.created_by, tenant_id=tid,
                         action="server.uredjaj_registrovan", object_type="device", object_id=d.id,
                         details={"vrsta": kind.value})
            return Registration(d.id, token, tid, name=d.name)

    def list_devices(self, ctx: AuthContext) -> list[ServerDevice]:
        tid = self._tenant_admin(ctx)
        with self.store.session() as s:
            return list(s.scalars(select(ServerDevice).where(ServerDevice.tenant_id == tid)
                                  .order_by(ServerDevice.registered_at)))

    def revoke_device(self, ctx: AuthContext, device_id: uuid.UUID) -> None:
        tid = self._tenant_admin(ctx)
        now = self.clock()
        with self.store.session() as s, s.begin():
            d = s.get(ServerDevice, device_id)
            if d is None or d.tenant_id != tid:
                raise NotFound("Uređaj nije pronađen.")
            if d.status == "revoked":
                return
            d.status, d.revoked_at, d.revoked_by = "revoked", now, ctx.user_id
            s.execute(update(ApiSession).where(ApiSession.device_id == d.id, ApiSession.revoked_at.is_(None))
                      .values(revoked_at=now))
            audit.record(s, now, user_id=ctx.user_id, tenant_id=tid, action="server.uredjaj_opozvan",
                         object_type="device", object_id=d.id, details={"vrsta": d.kind})

    def _tenant_admin(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_ORG):
            raise PermissionDenied("Uređajima upravlja administrator firme.")
        return ctx.tenant_id

    # ------------------------------------------------------------------ prijava i sesije
    def login(self, username: str, password: str, device_token: str | None,
              owner_allowed: bool = True, phone: bool = False, ip: str = "") -> LoginResult:
        try:
            r = self._login(username, password, device_token, owner_allowed, phone)
        except DomainError as exc:
            self.note(ip, "prijava_odbijena", getattr(exc, "reason", ""), username=username, device_token=device_token)
            raise
        self.note(ip, "prijava", username=username, device_token=device_token)
        return r

    def _login(self, username: str, password: str, device_token: str | None, owner_allowed: bool,
               phone: bool) -> LoginResult:
        """``owner_allowed`` – vlasnik platforme sme da se prijavi (server ga dozvoljava samo sa samog
        servera). Inače se njegova prijava odbija kao pogrešna lozinka, BEZ provere lozinke i brojača
        neuspeha – spolja se nalog vlasnika ne može ni pogađati ni zaključati."""
        auth = AuthService(self.store, self.clock)
        wrong = "Pogrešno korisničko ime ili lozinka."
        if device_token:  # uređaj pre lozinke: ko ga nema ne može ni da pogađa lozinke ni da zaključa nalog
            with self.store.session() as s:
                self._login_device(s, device_token, phone)
        if not owner_allowed:
            with self.store.session() as s, s.begin():
                owner = s.scalar(select(User).where(User.username == username.strip().lower(),
                                                    User.is_platform_owner.is_(True)))
                if owner is not None:
                    audit.record(s, self.clock(), user_id=owner.id, tenant_id=None,
                                 action="prijava.vlasnik_spolja_odbijena", object_type="user", object_id=owner.id)
            if owner is not None or not device_token:  # ista poruka i trajanje, da se ne vidi koji je nalog vlasnikov
                from reklamacije.core.services.auth import _dummy_hash
                from reklamacije.infrastructure.security.passwords import verify_password

                verify_password(password, _dummy_hash())  # isto trajanje kao prava provera
                raise because(AuthenticationError(wrong), "nepoznat" if owner is not None else "uredjaj")
        user_id = auth.login(username, password)  # brojač neuspeha, zaključavanje naloga, evidencija
        now = self.clock()
        with self.store.session() as s, s.begin():
            u = s.get(User, user_id)
            assert u is not None
            device = self._login_device(s, device_token, phone) if device_token else None
            if device is None and not u.is_platform_owner:
                raise because(AuthenticationError("Prijava je moguća samo sa računara registrovanog na serveru."), "uredjaj")
            tenant_id = device.tenant_id if device else None
            if tenant_id is not None:
                member = s.scalar(select(exists().where(TenantUser.tenant_id == tenant_id,
                                                        TenantUser.user_id == user_id,
                                                        TenantUser.is_active.is_(True))))
                if not member:
                    raise because(PermissionDenied("Nemate nalog u firmi kojoj pripada ovaj računar."), "druga_firma")
                tenant = s.get(Tenant, tenant_id)
                if tenant is None or tenant.status != "active":
                    raise PermissionDenied("Firma nije aktivna.")
                assert device is not None
                device.last_seen_at = now
            token = secrets.token_urlsafe(32)
            for old in (ApiSession, OneTimeCode):  # istekle prijave i kodovi se ne čuvaju zauvek
                s.execute(delete(old).where(old.expires_at < now - ACCESS_KEEP))
            s.add(ApiSession(token_hash=_hash(token), user_id=user_id, tenant_id=tenant_id,
                             device_id=device.id if device else None, created_at=now,
                             expires_at=now + SESSION_TTL))
        return LoginResult(token, now + SESSION_TTL, user_id, tenant_id)

    @staticmethod
    def _login_device(s, device_token: str, phone: bool) -> ServerDevice:  # noqa: ANN001
        device = s.scalar(select(ServerDevice).where(ServerDevice.secret_hash == _hash(device_token)))
        if device is None or device.status != "active":
            raise because(DeviceRevoked(REVOKED), "uredjaj")
        if DeviceKind(device.kind).is_web != phone:
            raise because(AuthenticationError(WRONG_PLACE), "vrsta_uredjaja")
        return device

    def end_sessions(self, ctx: AuthContext, user_id: uuid.UUID) -> None:
        """Nova lozinka odjavljuje korisnika sa svih uređaja (ADR-068). Ko menja svoju ostaje prijavljen na uređaju
        na kojem radi."""
        q = update(ApiSession).where(ApiSession.user_id == user_id, ApiSession.revoked_at.is_(None))
        here = ctx.extra.get("uredjaj")
        if user_id == ctx.user_id and here:
            q = q.where(ApiSession.device_id.is_distinct_from(uuid.UUID(here)))
        with self.store.session() as s, s.begin():
            s.execute(q.values(revoked_at=self.clock()))

    def device_active(self, device_token: str) -> bool:
        """Da li je telefon odobren – proverava se pre lozinke (ADR-048)."""
        if not device_token:
            return False
        with self.store.session() as s:
            return s.scalar(select(ServerDevice.kind).where(
                ServerDevice.secret_hash == _hash(device_token), ServerDevice.status == "active",
                ServerDevice.kind != DeviceKind.RACUNAR.value)) is not None

    def device_name(self, device_id: uuid.UUID) -> str:
        with self.store.session() as s:
            return s.scalar(select(ServerDevice.name).where(ServerDevice.id == device_id)) or ""

    def authenticate(self, token: str, idle: timedelta | None = None, phone: bool = False,
                     version: str = "") -> AuthContext:
        """Token iz zaglavlja zahteva → prava korisnika (ponovo se proveravaju na svaki zahtev). ``idle`` – prijava
        bez ijednog zahteva duže od toga više ne važi (telefon, ADR-048). ``phone`` – prijava sa telefona važi samo za
        adrese telefona, a prijava sa računara samo za ostale (ADR-050). ``version`` – sadašnja verzija programa
        na računaru, jer se posle odobravanja nadograđuje."""
        now = self.clock()
        bad = SessionExpired("Prijava je istekla ili je opozvana. Prijavite se ponovo.")
        with self.store.session() as s, s.begin():
            sess = s.scalar(select(ApiSession).where(ApiSession.token_hash == _hash(token)))
            d = s.get(ServerDevice, sess.device_id) if sess is not None and sess.device_id is not None else None
            if sess is not None and sess.device_id is not None and (d is None or d.status != "active"):
                raise DeviceRevoked(REVOKED)  # opoziv računara (i njegove sesije) – program briše kopiju
            expires = aware(sess.expires_at) if sess else None
            if sess is None or sess.revoked_at is not None or expires is None or expires <= now:
                raise bad
            if (d is not None and DeviceKind(d.kind).is_web) != phone:
                raise bad
            last = aware(sess.last_used_at or sess.created_at)
            # aplikacija se zaključava na telefonu (otisak prsta ili PIN), pa za nju važi samo rok prijave (ADR-054)
            app = d is not None and d.kind == DeviceKind.APLIKACIJA.value
            if idle is not None and not app and last is not None and now - last > idle:
                raise bad
            seen = aware(sess.last_used_at)
            fresh = seen is not None and now - seen < SEEN_EVERY
            if d is not None:
                if not fresh:
                    d.last_seen_at = now
                if version and d.app_version != version:
                    d.app_version = version[:40]
            if not fresh:
                sess.last_used_at = now
            user_id, tenant_id, seller = sess.user_id, sess.tenant_id, sess.seller_name
        ctx = AuthService(self.store, self.clock).context(user_id, tenant_id)
        # računar (ADR-045): nove reklamacije prodavnice unosi samo računar određen za nju
        extra = ({"prodavac": seller} if seller else {}) | ({"uredjaj": d.id.hex} if d is not None else {}) | (
            {"veb": True} if phone else {})
        return replace(ctx, extra=extra) if extra else ctx

    def set_seller(self, token: str, name: str) -> None:
        """Izabrani prodavac za ovu prijavu (ADR-038); ime je već provereno sa spiska naloga."""
        with self.store.session() as s, s.begin():
            sess = s.scalar(select(ApiSession).where(ApiSession.token_hash == _hash(token)))
            if sess is None or sess.revoked_at is not None:
                raise SessionExpired("Prijava je istekla ili je opozvana. Prijavite se ponovo.")
            sess.seller_name = name or None

    def logout(self, token: str) -> None:
        with self.store.session() as s, s.begin():
            sess = s.scalar(select(ApiSession).where(ApiSession.token_hash == _hash(token)))
            if sess is None or sess.revoked_at is not None:
                return
            sess.revoked_at = self.clock()
            audit.record(s, self.clock(), user_id=sess.user_id, tenant_id=sess.tenant_id, action="odjava",
                         object_type="user", object_id=sess.user_id)
