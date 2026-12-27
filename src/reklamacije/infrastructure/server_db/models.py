"""Tabele koje postoje samo na serveru (ADR-028): sesije, uređaji, jednokratni kodovi.

Odvojena ``MetaData`` – lokalna (SQLite) baza ih nema i Alembic lokalne baze ih ne vidi. Strani
ključevi ka zajedničkim tabelama (``users``, ``tenants``) dodaju se u serverskoj migraciji.
Tajne (token sesije, token uređaja, kodovi) čuvaju se samo kao SHA-256 heš.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from reklamacije.infrastructure.database.models import new_id, utcnow


class ServerBase(DeclarativeBase):
    pass


class ServerDevice(ServerBase):
    """Računar ili telefon firme koji sme da se poveže sa serverom."""

    __tablename__ = "server_devices"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(12), default="racunar", server_default="racunar")  # DeviceKind
    os: Mapped[str] = mapped_column(String(100), default="")
    app_version: Mapped[str] = mapped_column(String(40), default="")
    secret_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / revoked
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    registered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    __table_args__ = (Index("ix_server_devices_tenant", "tenant_id"),)


class OneTimeCode(ServerBase):
    """Jednokratni kod: ``device`` / ``tel_veb`` / ``tel_app`` – računar, telefon (veb), telefon (aplikacija); ``invite`` – prvi administrator firme;
    ``prelazak`` – prelazak firme sa lokalnog rada na server (firma se upisuje kad se kod iskoristi)."""

    __tablename__ = "one_time_codes"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(String(10))
    code_hash: Mapped[str] = mapped_column(String(64), unique=True)
    role_code: Mapped[str | None] = mapped_column(String(40))
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)


class ApiSession(ServerBase):
    """Prijava preko API-ja: token ima rok i može se opozvati (odjava, opoziv uređaja, deaktivacija)."""

    __tablename__ = "api_sessions"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    seller_name: Mapped[str | None] = mapped_column(String(200))  # izabrani prodavac (ADR-038)
    __table_args__ = (Index("ix_api_sessions_user", "user_id"), Index("ix_api_sessions_device", "device_id"))


class AccessLog(ServerBase):
    """Prijave i pokušaji sa IP adresom (ADR-053): ista pojava u roku od sat vremena je jedan red sa brojem ponavljanja.
    Čuva se 90 dana; zato nije u neizmenjivoj evidenciji."""

    __tablename__ = "access_log"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=new_id)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    event: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(String(20), default="")
    ip: Mapped[str] = mapped_column(String(45), default="")
    user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    name_hint: Mapped[str] = mapped_column(String(80), default="")
    device_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)
    device_name: Mapped[str] = mapped_column(String(200), default="")
    device_kind: Mapped[str] = mapped_column(String(12), default="")
    first_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, default=1)
    __table_args__ = (Index("ix_access_log_last", "last_at"),)
