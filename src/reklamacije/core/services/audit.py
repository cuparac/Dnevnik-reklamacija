"""Neizmenjiva evidencija aktivnosti sa heš lancem (bez ličnih podataka u detaljima)."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from reklamacije.core.errors import PermissionDenied
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.base import ServiceBase
from reklamacije.infrastructure.database.models import AuditLog

GENESIS = "0" * 64
AUDIT_LOCK = 7245_0001  # ključ savetodavnog zaključavanja lanca na serveru


def _naive(dt: datetime) -> datetime:
    return dt.replace(tzinfo=None)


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
    def verify_chain(self) -> list[str]:
        """Prazna lista = lanac je neprekinut i nijedan zapis nije izmenjen."""
        problems, prev = [], GENESIS
        with self.store.session() as s:
            for e in s.scalars(select(AuditLog).order_by(AuditLog.seq)):
                if e.prev_hash != prev:
                    problems.append(f"zapis {e.seq}: prekinut lanac")
                expected = _digest(e.prev_hash, e.occurred_at, e.tenant_id, e.user_id, e.action,
                                   e.object_type, e.object_id, e.details)
                if expected != e.hash:
                    problems.append(f"zapis {e.seq}: sadržaj je izmenjen")
                prev = e.hash
        return problems

    def list_for_tenant(self, ctx: AuthContext, tenant_id: uuid.UUID, limit: int = 200) -> list[AuditLog]:
        ctx.require_tenant(tenant_id)
        if not ctx.can(Action.MANAGE_USERS):
            raise PermissionDenied("Evidenciju aktivnosti može da pregleda samo administrator firme.")
        with self.store.session() as s:
            return list(s.scalars(select(AuditLog).where(AuditLog.tenant_id == tenant_id)
                                  .order_by(AuditLog.seq.desc()).limit(limit)))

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
