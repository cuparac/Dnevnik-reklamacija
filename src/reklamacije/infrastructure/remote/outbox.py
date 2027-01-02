"""Reklamacije unete na računaru prodavnice koje još nisu na serveru (ADR-045).

Zasebna šifrovana baza (SQLCipher), jedna za ceo računar i firmu – ne po korisniku, jer brojeve
prodavnice dodeljuje računar, a na njemu može da radi više korisnika. Zapis nastaje PRE slanja, pa
prekid veze ili nestanak struje ne gubi reklamaciju ni njen broj. Posle prijema na serveru sadržaj se
briše, a ostaje samo broj (da se nikad ne dodeli ponovo).

Baza nije u folderu lokalnih kopija: opoziv računara briše kopije, ali ne i ono što server nema.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import Boolean, Integer, String, Text, Uuid, delete, event, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from reklamacije.core.numbering.format import format_number
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, DeviceEntry
from reklamacije.infrastructure.database.engine import KEY_BYTES, make_engine
from reklamacije.infrastructure.database.models import NumberingSequence
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote import codec
from reklamacije.infrastructure.security.keystore import KeyStore

FOLDER = "Neposlato"
SCHEMA_VERSION = 1

PENDING, PROBLEM, SENT = "ceka", "problem", "poslato"
NUMBER_TAKEN = "broj"  # vrsta problema koju korisnik rešava dodelom novog broja
OTHER = "ostalo"


class OutboxError(RuntimeError):
    pass


class _Base(DeclarativeBase):
    pass


class _Entry(_Base):
    __tablename__ = "entries"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, index=True)
    year: Mapped[int] = mapped_column(Integer)
    number: Mapped[int | None] = mapped_column(Integer)      # None – broj dodeljuje server
    display: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[str] = mapped_column(String(40))
    author_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    seller: Mapped[str | None] = mapped_column(String(200))
    told: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[str] = mapped_column(String(10), default=PENDING, index=True)
    problem: Mapped[str] = mapped_column(String(10), default="")
    reason: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[str | None] = mapped_column(Text)        # B2CInput sa prilozima
    receipt_at: Mapped[str | None] = mapped_column(String(40))
    receipt: Mapped[str | None] = mapped_column(Text)        # izdata potvrda o prijemu (PDF)


class _Store(_Base):
    """Prodavnice ovog računara i poslednji poznat sledeći broj sa servera."""
    __tablename__ = "stores"
    store_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(Uuid)
    next_number: Mapped[int] = mapped_column(Integer)
    year: Mapped[int | None] = mapped_column(Integer)


@dataclass(frozen=True)
class OutboxRow:
    id: uuid.UUID
    store_id: uuid.UUID
    year: int
    number: int | None
    display: str
    created_at: datetime
    author_id: uuid.UUID
    state: str
    problem: str
    reason: str


def _dump(v: object) -> str:
    return json.dumps(codec.encode(v), ensure_ascii=False)


def _load(raw: str) -> object:
    return codec.decode(json.loads(raw), allow_orm=False)


class Outbox:
    def __init__(self, root: Path, keystore: KeyStore, tenant_id: uuid.UUID) -> None:
        folder = root / FOLDER / tenant_id.hex
        folder.mkdir(parents=True, exist_ok=True)
        self.file = folder / "neposlato.db"
        name = "outbox-" + hashlib.sha256(str(self.file).encode()).hexdigest()[:16]
        key = keystore.get(name)
        if key is None or len(key) != KEY_BYTES:
            if self.file.exists():
                raise OutboxError("Neposlate reklamacije na ovom računaru ne mogu da se otvore (nedostaje ključ).")
            key = secrets.token_bytes(KEY_BYTES)
            keystore.put(name, key)
        self.engine = make_engine(self.file, key)
        # reklamacija koja postoji samo ovde mora preživeti i nestanak struje odmah posle čuvanja
        event.listen(self.engine, "connect", lambda conn, _r: conn.execute("PRAGMA synchronous = FULL"))
        try:
            _Base.metadata.create_all(self.engine)
            with self.engine.begin() as c:
                if c.exec_driver_sql("PRAGMA user_version").scalar() == 0:
                    c.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")
        except Exception:
            self.engine.dispose()
            raise
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def close(self) -> None:
        self.engine.dispose()

    def _session(self) -> Session:
        return self._sessions()

    # ---------------------------------------------------------------- prodavnice ovog računara
    def learn(self, device_id: uuid.UUID, stores: dict[uuid.UUID, tuple[int, int | None]]) -> None:
        """Posle potpune sinhronizacije: prodavnice ovog računara → (sledeći broj, godina) sa servera."""
        with self._session() as s, s.begin():
            for row in s.scalars(select(_Store)):
                if row.store_id not in stores:
                    s.delete(row)
            for sid, (number, year) in stores.items():
                s.merge(_Store(store_id=sid, device_id=device_id, next_number=number, year=year))

    def owns(self, store_id: uuid.UUID, device_id: uuid.UUID) -> bool:
        with self._session() as s:
            row = s.get(_Store, store_id)
            return row is not None and row.device_id == device_id

    def has_stores(self, device_id: uuid.UUID) -> bool:
        with self._session() as s:
            return s.scalar(select(_Store.store_id).where(_Store.device_id == device_id).limit(1)) is not None

    # ---------------------------------------------------------------- dodela broja
    @staticmethod
    def _next(s: Session, seq: NumberingSequence, store_id: uuid.UUID, year: int, used: int) -> int:
        """Veći od svega što ovaj računar zna: lokalne kopije, poslednje sinhronizacije i svojih brojeva."""
        mine = select(func.max(_Entry.number)).where(_Entry.store_id == store_id)
        if seq.yearly_reset:
            mine = mine.where(_Entry.year == year)
        known = [used, int(s.scalar(mine) or 0), seq.start_number - 1]
        if not seq.yearly_reset or seq.current_year in (None, year):
            known.append(seq.next_number - 1)
        floor = s.get(_Store, store_id)
        if floor is not None and (not seq.yearly_reset or floor.year in (None, year)):
            known.append(floor.next_number - 1)
        return max(known) + 1

    def add(self, d: B2CInput, seq: NumberingSequence, used: int, *, author_id: uuid.UUID, seller: str | None,
            now: datetime) -> OutboxRow:
        """Dodeljuje broj i trajno čuva reklamaciju – u istoj transakciji."""
        year, payload = d.received_at.year, _dump(d)
        with self._session() as s, s.begin():
            number = self._next(s, seq, d.store_id, year, used)
            e = _Entry(id=uuid.uuid7(), store_id=d.store_id, year=year, number=number,
                       display=format_number(seq.pattern, number, year, seq.digits, seq.prefix, seq.suffix),
                       created_at=now.astimezone(UTC).isoformat(), author_id=author_id, seller=seller, told=False,
                       state=PENDING, problem="", reason="", attempts=0, payload=payload)
            s.add(e)
            return self._row(e)

    def renumber(self, entry_id: uuid.UUID, seq: NumberingSequence | None, used: int) -> OutboxRow:
        """Nov broj za reklamaciju čiji je broj zauzet. ``seq`` None – prodavnica više nije na ovom
        računaru, pa broj dodeljuje server. Broj koji kupac ima na papiru ostaje u napomeni."""
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            d = _load(e.payload or "")
            assert isinstance(d, B2CInput)
            note = f"Broj na potvrdi izdatoj bez veze sa serverom: {e.display}."
            if e.told and note not in d.employee_note:
                e.payload = _dump(replace(d, employee_note=f"{d.employee_note}\n{note}".strip()))
            if seq is None:
                e.number = None
            else:
                number = self._next(s, seq, e.store_id, e.year, used)
                e.number = number
                e.display = format_number(seq.pattern, number, e.year, seq.digits, seq.prefix, seq.suffix)
            e.state, e.problem, e.reason, e.attempts = PENDING, "", "", 0
            return self._row(e)

    # ---------------------------------------------------------------- stanje
    @staticmethod
    def _row(e: _Entry) -> OutboxRow:
        return OutboxRow(e.id, e.store_id, e.year, e.number, e.display, datetime.fromisoformat(e.created_at),
                         e.author_id, e.state, e.problem, e.reason)

    @staticmethod
    def _get(s: Session, entry_id: uuid.UUID) -> _Entry:
        e = s.get(_Entry, entry_id)
        if e is None or e.state == SENT:
            raise OutboxError("Reklamacija je već poslata na server.")
        return e

    def unsent(self) -> list[OutboxRow]:
        """Bez sadržaja – poziva se često (statusna traka)."""
        cols = (_Entry.id, _Entry.store_id, _Entry.year, _Entry.number, _Entry.display, _Entry.created_at,
                _Entry.author_id, _Entry.state, _Entry.problem, _Entry.reason)
        with self._session() as s:
            rows = s.execute(select(*cols).where(_Entry.state != SENT).order_by(_Entry.created_at, _Entry.id)).all()
        return [OutboxRow(r[0], r[1], r[2], r[3], r[4], datetime.fromisoformat(r[5]), *r[6:]) for r in rows]

    def is_unsent(self, entry_id: object) -> bool:
        if not isinstance(entry_id, uuid.UUID):
            return False
        with self._session() as s:
            return s.scalar(select(_Entry.state).where(_Entry.id == entry_id)) in (PENDING, PROBLEM)

    def content(self, entry_id: uuid.UUID) -> tuple[B2CInput, DeviceEntry]:
        with self._session() as s:
            e = self._get(s, entry_id)
            d = _load(e.payload or "")
            receipt = _load(e.receipt) if e.receipt else None
        assert isinstance(d, B2CInput) and (receipt is None or isinstance(receipt, AttachmentInput))
        return d, DeviceEntry(
            complaint_id=e.id, number=e.number, number_display=e.display, author_id=e.author_id, seller=e.seller,
            created_at=datetime.fromisoformat(e.created_at), told=e.told, receipt=receipt,
            receipt_at=datetime.fromisoformat(e.receipt_at) if e.receipt_at else None)

    def mark_told(self, entry_id: uuid.UUID) -> None:
        with self._session() as s, s.begin():
            self._get(s, entry_id).told = True

    def mark_sent(self, entry_id: uuid.UUID, display: str) -> None:
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            e.state, e.problem, e.reason, e.display = SENT, "", "", display[:60]
            e.payload, e.receipt, e.seller = None, None, None  # lični podaci više nisu potrebni ovde

    def mark_problem(self, entry_id: uuid.UUID, problem: str, reason: str) -> None:
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            e.state, e.problem, e.reason = PROBLEM, problem, reason

    def failed_attempt(self, entry_id: uuid.UUID, reason: str, limit: int) -> None:
        """Greška na serveru (ne odbijanje): pokušava se ponovo, a posle više neuspeha prijavljuje se problem."""
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            e.attempts += 1
            e.reason = reason
            if e.attempts >= limit:
                e.state, e.problem = PROBLEM, OTHER

    def set_receipt(self, entry_id: uuid.UUID, at: datetime, receipt: AttachmentInput) -> None:
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            e.receipt_at, e.receipt = e.receipt_at or at.astimezone(UTC).isoformat(), _dump(receipt)

    def discard(self, entry_id: uuid.UUID) -> None:
        with self._session() as s, s.begin():
            s.delete(self._get(s, entry_id))

    def forget_sent(self) -> None:
        """Posle brisanja probnih podataka na serveru brojevi kreću iznova (ADR-058). Neposlate ostaju."""
        with self._session() as s, s.begin():
            s.execute(delete(_Entry).where(_Entry.state == SENT))

    def withdraw(self, entry_id: uuid.UUID) -> None:
        """Administrator uklanja reklamaciju sa računara: sadržaj se briše, broj ostaje potrošen."""
        with self._session() as s, s.begin():
            e = self._get(s, entry_id)
            e.state, e.payload, e.receipt, e.seller = SENT, None, None, None


def open_outbox(paths: AppPaths, keystore: KeyStore, tenant_id: uuid.UUID) -> Outbox:
    return Outbox(paths.root, keystore, tenant_id)


def set_aside_unreadable(paths: AppPaths, keystore: KeyStore, tenant_id: uuid.UUID) -> bool:
    """Pri ponovnom povezivanju: neposlate reklamacije bez ključa se sklanjaju (ne brišu), da bi unos bez veze radio."""
    try:
        open_outbox(paths, keystore, tenant_id).close()
    except OutboxError:
        folder = paths.root / FOLDER / tenant_id.hex
        folder.rename(folder.with_name(f"{folder.name}-necitljivo-{datetime.now():%Y%m%d-%H%M%S}"))
        return True
    return False
