"""PostgreSQL skladište servera (ADR-028).

Dve veze sa bazom:
* **sistemska** (vlasnik šeme) – prijava, sesije, uređaji, poslovi vlasnika platforme;
* **aplikacije** (uloga ``dnevnik_app``, bez prava zaobilaženja RLS-a) – podaci firme. Na početku
  svake transakcije postavljaju se ``app.tenant_id`` i ``app.user_id`` iz konteksta zahteva, pa
  Row-Level Security u bazi propušta samo redove firme prijavljenog korisnika – i kada bi kod
  servisa zaboravio proveru.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

APP_ROLE = "dnevnik_app"

current_tenant: ContextVar[uuid.UUID | None] = ContextVar("current_tenant", default=None)
current_user: ContextVar[uuid.UUID | None] = ContextVar("current_user", default=None)


@contextmanager
def request_context(tenant_id: uuid.UUID | None, user_id: uuid.UUID | None) -> Iterator[None]:
    """Firma i korisnik za RLS tokom jednog zahteva."""
    t1, t2 = current_tenant.set(tenant_id), current_user.set(user_id)
    try:
        yield
    finally:
        current_tenant.reset(t1)
        current_user.reset(t2)


def _engine(url: str) -> Engine:
    if not url.startswith("postgresql"):
        raise ValueError("Server radi samo sa PostgreSQL bazom.")
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return create_engine(url, pool_pre_ping=True)


class PostgresStore:
    """Isti interfejs kao lokalni ``DataStore`` (``session()``), pa servisi rade bez izmena."""

    def __init__(self, url: str, *, rls: bool, attachment_key: bytes | None = None) -> None:
        from reklamacije.infrastructure.database.attachments import AttachmentStore

        self.engine = _engine(url)
        self.rls = rls
        # Prilozi: tabele blobs/blob_chunks u istoj bazi, uvek preko SISTEMSKE veze (uloga aplikacije
        # nema prava nad njima); servis pre čitanja pod RLS-om proveri da dokument pripada firmi.
        # Server radi samo sa šifrovanim prilozima (ključ van baze, ADR-029); bez ključa – samo testovi
        # SQL-a servisa (--pg).
        self.attachments: AttachmentStore | None
        if attachment_key is not None:
            from reklamacije.infrastructure.server_db.attachments import EncryptedAttachmentStore

            self.attachments = EncryptedAttachmentStore(self.engine, attachment_key)
        else:
            self.attachments = AttachmentStore(self.engine)
        self._factory = sessionmaker(self.engine, expire_on_commit=False)
        if rls:
            event.listen(self._factory, "after_begin", _set_request_context)

    def session(self) -> Session:
        return self._factory()

    def dispose(self) -> None:
        self.engine.dispose()


def _set_request_context(_session: Session, _tx: object, connection: Any) -> None:
    t, u = current_tenant.get(), current_user.get()
    connection.execute(text("SELECT set_config('app.tenant_id', :t, true), set_config('app.user_id', :u, true)"),
                       {"t": str(t) if t else "", "u": str(u) if u else ""})


def app_url(system_url: str, role: str = APP_ROLE, password: str | None = None) -> str:
    """Adresa za ulogu aplikacije na istoj bazi (zamena korisnika u adresi sistemske veze)."""
    from sqlalchemy.engine import make_url

    u = make_url(system_url).set(username=role, password=password)
    return u.render_as_string(hide_password=False)
