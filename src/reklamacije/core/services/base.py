from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Protocol

from sqlalchemy.orm import Session

from reklamacije.infrastructure.database.attachments import AttachmentStore


class Store(Protocol):
    attachments: AttachmentStore | None

    def session(self) -> Session: ...


Clock = Callable[[], datetime]


def meta_key(s: Session, key: str, tenant_id: uuid.UUID | None = None) -> str:
    """Ključ podešavanja u ``app_meta``. Lokalno (jedna firma) – sam ključ; na serveru (ADR-028)
    podešavanja su posebna za svaku firmu: ``<firma>:<ključ>``. Firma je zadata ili je to firma
    prijavljenog korisnika iz konteksta zahteva (RLS); bez firme (sistemska veza) – zajednički ključ.
    """
    if s.get_bind().dialect.name != "postgresql":
        return key
    if tenant_id is None:
        from sqlalchemy import text

        tenant_id = s.scalar(text("SELECT app_tenant()"))
    return f"{tenant_id.hex}:{key}" if tenant_id else key


def utc_clock() -> datetime:
    return datetime.now(UTC)


class ServiceBase:
    def __init__(self, store: Store, clock: Clock = utc_clock) -> None:
        self.store = store
        self.clock = clock

    def today(self) -> date:
        """Današnji dan po vremenu računara (u Docker-u TZ=Europe/Belgrade), a ne po UTC."""
        return self.clock().astimezone().date()

    def check_password(self, password: str) -> None:
        """Lozinka po pravilu firme (najmanja dužina iz Podešavanja; ADR-025)."""
        from reklamacije.core.services.settings import password_min_length
        from reklamacije.infrastructure.security.passwords import validate_password

        with self.store.session() as s:
            minimum = password_min_length(s)
        validate_password(password, minimum)

    @property
    def blobs(self) -> AttachmentStore:
        if self.store.attachments is None:
            raise RuntimeError("Skladište priloga nije otvoreno.")
        return self.store.attachments
