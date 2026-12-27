"""Neizmenjiva evidencija aktivnosti sa heš lancem (bez ličnih podataka u detaljima)."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import AuditLog, Complaint, ComplaintStatusHistory, Tenant, User

GENESIS = "0" * 64
AUDIT_LOCK = 7245_0001  # ključ savetodavnog zaključavanja lanca na serveru


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None)


def _utc_naive(dt: datetime) -> datetime:
    """Trenutak kao UTC bez zone (za poređenje sa vremenom evidencije)."""
    return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt


# Vreme zapisa evidencije upisuje se kao UTC bez zone (i ulazi u heš lanca). PostgreSQL ga čuva u koloni sa zonom
# i vraća sa zonom sesije baze, pa je pravo UTC vreme ono bez te zone – ne preračunava se (vidi verify_chain).


SELLER_MATCH = timedelta(seconds=10)  # zapis istorije reklamacije nastaje u istoj radnji kao zapis evidencije
MAX_ENTRIES = 5000


@dataclass(frozen=True)
class AuditFilter:
    """Pregled evidencije: period (UTC, ``until`` isključivo), korisnik i najveći broj zapisa."""

    since: datetime | None = None
    until: datetime | None = None
    user_id: uuid.UUID | None = None
    limit: int = 1000


@dataclass(frozen=True)
class AuditEntry:
    """Zapis evidencije za prikaz: ko (ime naloga, prodavac kod naloga prodavnice) i koja reklamacija."""

    occurred_at: datetime
    action: str
    object_type: str
    user_id: uuid.UUID | None = None
    user_name: str = ""
    seller: str | None = None
    complaint_id: uuid.UUID | None = None
    complaint_number: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AccessEntry:
    """Prijava ili pokušaj za prikaz (ADR-053); ``count`` – koliko puta između ``first_at`` i ``last_at``."""

    first_at: datetime
    last_at: datetime
    count: int
    event: str
    reason: str = ""
    ip: str = ""
    user_name: str = ""
    name_hint: str = ""
    device_name: str = ""
    device_kind: str = ""


def complaint_of(log: AuditLog) -> uuid.UUID | None:
    """Reklamacija na koju se zapis odnosi: sama reklamacija ili „reklamacija“ u detaljima (prilog, artikal)."""
    raw = log.object_id if log.object_type == "complaint" else (log.details or {}).get("reklamacija")
    try:
        return uuid.UUID(str(raw)) if raw else None
    except ValueError:
        return None


def _digest(prev: str, occurred_at: datetime, tenant_id: uuid.UUID | None,
            user_id: uuid.UUID | None, action: str, object_type: str, object_id: str | None,
            details: dict[str, Any]) -> str:
    payload = json.dumps({
        "t": _naive(occurred_at).isoformat(), "tenant": str(tenant_id) if tenant_id else None,
        "user": str(user_id) if user_id else None, "a": action, "ot": object_type,
        "oid": object_id, "d": details,
    }, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256((prev + payload).encode()).hexdigest()


def record(s: Session, at: datetime, *, user_id: uuid.UUID | None, tenant_id: uuid.UUID | None,
           action: str, object_type: str, object_id: object = None,
           details: dict[str, Any] | None = None) -> None:
    """Upisuje zapis u istoj transakciji kao i sama radnja (ili oba ili nijedan)."""
    s.flush()
    if s.get_bind().dialect.name == "postgresql":
        # Server (ADR-028): više istovremenih upisa – lanac mora ostati jedan. Zaključavanje traje do
        # kraja transakcije; heš poslednjeg zapisa daje funkcija baze (vidi i redove koje RLS skriva).
        s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": AUDIT_LOCK})
        prev = s.scalar(text("SELECT audit_last_hash()")) or GENESIS
    else:
        prev = s.scalar(select(AuditLog.hash).order_by(AuditLog.seq.desc()).limit(1)) or GENESIS
    oid = str(object_id) if object_id is not None else None
    det = details or {}
    at = _naive(at)
    s.add(AuditLog(occurred_at=at, tenant_id=tenant_id, user_id=user_id, action=action,
                   object_type=object_type, object_id=oid, details=det, prev_hash=prev,
                   hash=_digest(prev, at, tenant_id, user_id, action, object_type, oid, det)))


class AuditService(ServiceBase):
    chain_store: Any = None  # server: sistemska veza – lanac je zajednički, a RLS firmi krije tuđe zapise

    def verify(self, ctx: AuthContext) -> list[str]:
        """Provera lanca iz programa, i preko servera (izmena 17); vraća samo redne brojeve spornih zapisa."""
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Evidenciju aktivnosti može da proveri samo administrator firme.")
        return self.verify_chain()

    def verify_chain(self) -> list[str]:
        """Prazna lista = lanac je neprekinut i nijedan zapis nije izmenjen."""
        problems, prev = [], GENESIS
        with (self.chain_store or self.store).session() as s:
            for e in s.scalars(select(AuditLog).order_by(AuditLog.seq)):
                if e.prev_hash != prev:
                    problems.append(f"zapis {e.seq}: prekinut lanac")
                expected = _digest(e.prev_hash, e.occurred_at, e.tenant_id, e.user_id, e.action,
                                   e.object_type, e.object_id, e.details)
                if expected != e.hash:
                    problems.append(f"zapis {e.seq}: sadržaj je izmenjen")
                prev = e.hash
        return problems

    def access_log(self, ctx: AuthContext, tenant_id: uuid.UUID, f: AuditFilter) -> list[AccessEntry]:
        """Prijave i pokušaji sa IP adresom (ADR-053) – najnovije prvo. Pokušaji bez odobrenog uređaja ne pripadaju
        nijednoj firmi: vide se samo ako je na serveru jedna firma, da se tuđe adrese ne otkrivaju."""
        ctx.require_tenant(tenant_id)
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Prijave može da pregleda samo administrator firme.")
        if self.chain_store is None:
            raise ValidationError("Pregled prijava postoji samo kada program radi sa serverom.")
        from reklamacije.infrastructure.server_db.models import AccessLog as L

        with self.chain_store.session() as s:
            alone = s.scalar(select(func.count()).select_from(Tenant)) == 1
            q = select(L).where(or_(L.tenant_id == tenant_id, L.tenant_id.is_(None)) if alone else L.tenant_id == tenant_id)
            if f.since is not None:
                q = q.where(L.last_at >= f.since)
            if f.until is not None:
                q = q.where(L.first_at < f.until)
            if f.user_id is not None:
                q = q.where(L.user_id == f.user_id)
            rows = list(s.scalars(q.order_by(L.last_at.desc()).limit(max(1, min(f.limit, MAX_ENTRIES)))))
            ids = {r.user_id for r in rows if r.user_id is not None}
            names = {u.id: u.display_name or u.username
                     for u in s.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
            return [AccessEntry(first_at=r.first_at, last_at=r.last_at, count=r.count, event=r.event, reason=r.reason, ip=r.ip,
                                user_name=names.get(r.user_id, "") if r.user_id else "", name_hint=r.name_hint,
                                device_name=r.device_name, device_kind=r.device_kind) for r in rows]

    def list_for_tenant(self, ctx: AuthContext, tenant_id: uuid.UUID, limit: int = 200) -> list[AuditLog]:
        ctx.require_tenant(tenant_id)
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Evidenciju aktivnosti može da pregleda samo administrator firme.")
        with self.store.session() as s:
            return list(s.scalars(select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                                  .order_by(AuditLog.seq.desc()).limit(limit)))

    def entries(self, ctx: AuthContext, tenant_id: uuid.UUID, f: AuditFilter) -> list[AuditEntry]:
        """Evidencija firme sa imenom korisnika, prodavcem i brojem reklamacije – najnovije prvo."""
        ctx.require_tenant(tenant_id)
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Evidenciju aktivnosti može da pregleda samo administrator firme.")
        q = select(AuditLog).where(AuditLog.tenant_id == tenant_id)
        if f.since is not None:
            q = q.where(AuditLog.occurred_at >= _utc_naive(f.since))
        if f.until is not None:
            q = q.where(AuditLog.occurred_at < _utc_naive(f.until))
        if f.user_id is not None:
            q = q.where(AuditLog.user_id == f.user_id)
        with self.store.session() as s:
            logs = list(s.scalars(q.order_by(AuditLog.seq.desc()).limit(max(1, min(f.limit, MAX_ENTRIES)))))
            user_ids = {log.user_id for log in logs if log.user_id is not None}
            names = {u.id: u.display_name or u.username
                     for u in s.scalars(select(User).where(User.id.in_(user_ids)))} if user_ids else {}
            of = {log.seq: complaint_of(log) for log in logs}
            ids = {c for c in of.values() if c is not None}
            numbers: dict[uuid.UUID, str] = {}
            received_by: dict[uuid.UUID, str | None] = {}  # prodavac koji je primio reklamaciju
            sellers: dict[tuple[uuid.UUID, uuid.UUID], list[tuple[datetime, str]]] = {}
            if ids:
                for cid, num, seller in s.execute(
                        select(Complaint.id, Complaint.number_display, Complaint.seller_name)
                        .where(Complaint.tenant_id == tenant_id, Complaint.id.in_(ids))):
                    numbers[cid], received_by[cid] = num, seller
                H = ComplaintStatusHistory
                for cid, uid, at, seller in s.execute(
                        select(H.complaint_id, H.user_id, H.changed_at, H.seller_name)
                        .where(H.tenant_id == tenant_id, H.complaint_id.in_(ids), H.seller_name.is_not(None))):
                    sellers.setdefault((cid, uid), []).append((_utc_naive(at), seller or ""))
        def seller_of(log: AuditLog, cid: uuid.UUID | None) -> str | None:
            if cid is None or log.user_id is None:
                return None
            if log.action == "reklamacija.kreirana":  # unos bez veze: istorija nosi vreme unosa, ne prijema
                return received_by.get(cid)
            at = _naive(log.occurred_at)
            near = [(abs(t - at), name) for t, name in sellers.get((cid, log.user_id), []) if abs(t - at) <= SELLER_MATCH]
            return min(near)[1] if near else None
        out = []
        for log in logs:
            cid = of[log.seq]
            out.append(AuditEntry(occurred_at=_naive(log.occurred_at).replace(tzinfo=UTC), action=log.action, object_type=log.object_type,
                                  user_id=log.user_id, user_name=names.get(log.user_id, "") if log.user_id else "",
                                  seller=seller_of(log, cid), complaint_id=cid,
                                  complaint_number=numbers.get(cid) if cid else None, details=dict(log.details or {})))
        return out

    MAIL_KINDS = frozenset({"kod_racunara", "probni_mejl"})

    def note_mail_sent(self, ctx: AuthContext, kind: str) -> None:
        """Mejl poslat iz programa (ADR-036): samo vrsta poruke – bez adrese primaoca i sadržaja."""
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Slanje mejla iz programa je za administratora firme.")
        if kind not in self.MAIL_KINDS:
            raise PermissionDenied("Nepoznata vrsta poruke.")
        with self.store.session() as s, s.begin():
            record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id, action="mejl.poslat",
                   object_type="mejl", details={"vrsta": kind})
