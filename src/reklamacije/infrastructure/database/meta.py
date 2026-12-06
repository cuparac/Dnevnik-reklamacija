"""Tabela app_meta: verzija šeme/aplikacije i tehnički metapodaci.

Prototip Faze 1. U Fazi 2 šemu preuzima Alembic (ova tabela ulazi u
početnu migraciju), a ``create_all`` se više neće koristiti.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Engine, String, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from reklamacije import __version__


class Base(DeclarativeBase):
    pass


class AppMeta(Base):
    __tablename__ = "app_meta"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255))


def initialize(engine: Engine) -> dict[str, str]:
    """Kreira tabelu ako ne postoji i upisuje metapodatke. Postojeće ne briše."""
    Base.metadata.create_all(engine)
    with Session(engine) as s, s.begin():
        existing = {m.key: m for m in s.scalars(select(AppMeta))}
        if "created_at" not in existing:
            s.add(AppMeta(key="created_at", value=datetime.now(UTC).isoformat()))
        if "created_with_version" not in existing:
            s.add(AppMeta(key="created_with_version", value=__version__))
        last = existing.get("last_opened_with_version")
        if last is None:
            s.add(AppMeta(key="last_opened_with_version", value=__version__))
        else:
            last.value = __version__
    with Session(engine) as s:
        return {m.key: m.value for m in s.scalars(select(AppMeta))}
