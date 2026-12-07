from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.orm import Session

from reklamacije.infrastructure.database.attachments import AttachmentStore


class Store(Protocol):
    attachments: AttachmentStore | None

    def session(self) -> Session: ...


Clock = Callable[[], datetime]


def utc_clock() -> datetime:
    return datetime.now(UTC)


class ServiceBase:
    def __init__(self, store: Store, clock: Clock = utc_clock) -> None:
        self.store = store
        self.clock = clock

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
