"""Otvaranje lokalnih podataka: ključ, šifrovane baze, migracije, provera integriteta."""

from __future__ import annotations

import hashlib
import logging
import secrets
import shutil
from datetime import datetime
from enum import StrEnum
from pathlib import Path

import sqlcipher3.dbapi2 as sqlcipher
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from reklamacije.infrastructure.database import migrate
from reklamacije.infrastructure.database.attachments import AttachmentStore
from reklamacije.infrastructure.database.engine import KEY_BYTES, integrity_check, make_engine
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.security.keystore import KeyStore

log = logging.getLogger("reklamacije.datastore")
ATTACHMENTS_DB = "prilozi.db"


class DataState(StrEnum):
    NEW = "new"  # nema baze – prvo pokretanje
    READY = "ready"  # baza i ključ postoje
    KEY_MISSING = "key_missing"  # baza postoji, ključ nije u skladištu (npr. drugi računar)


class DataStoreError(RuntimeError):
    pass


class WrongKeyError(DataStoreError):
    pass


class CorruptedDatabaseError(DataStoreError):
    def __init__(self, message: str, quarantine: Path) -> None:
        super().__init__(message)
        self.quarantine = quarantine


def format_recovery_key(key: bytes) -> str:
    h = key.hex().upper()
    return "-".join(h[i:i + 8] for i in range(0, len(h), 8))


def parse_recovery_key(text: str) -> bytes:
    cleaned = "".join(ch for ch in text if ch.isalnum())
    try:
        key = bytes.fromhex(cleaned)
    except ValueError as exc:
        raise DataStoreError("Ključ za oporavak nije ispravnog oblika.") from exc
    if len(key) != KEY_BYTES:
        raise DataStoreError("Ključ za oporavak nije ispravne dužine.")
    return key


class DataStore:
    def __init__(self, paths: AppPaths, keystore: KeyStore) -> None:
        self.paths = paths
        self.keystore = keystore
        self.key_name = "dbkey-" + hashlib.sha256(str(paths.root).encode()).hexdigest()[:16]
        self._key: bytes | None = None
        self.engine: Engine | None = None
        self.attachments: AttachmentStore | None = None
        self._sessions: sessionmaker[Session] | None = None

    @property
    def db_file(self) -> Path:
        return self.paths.database_file

    @property
    def attachments_file(self) -> Path:
        return self.paths.database_dir / ATTACHMENTS_DB

    @property
    def key(self) -> bytes:
        if self._key is None:
            raise DataStoreError("Baza nije otvorena.")
        return self._key

    def state(self) -> DataState:
        if not self.db_file.exists():
            return DataState.NEW
        return DataState.READY if self.keystore.get(self.key_name) else DataState.KEY_MISSING

    def create_new(self) -> str:
        """Prvo pokretanje. Vraća ključ za oporavak koji korisnik mora da sačuva."""
        if self.db_file.exists():
            raise DataStoreError("Baza već postoji – nova baza se neće napraviti preko postojeće.")
        # Ključ koji je ostao posle reseta za probu (ADR-027) se zadržava – kopije napravljene pre
        # reseta tada se vraćaju bez ključa za oporavak.
        key = self.keystore.get(self.key_name)
        if key is None or len(key) != KEY_BYTES:
            key = secrets.token_bytes(KEY_BYTES)
            self.keystore.put(self.key_name, key)
        self._open(key)
        return format_recovery_key(key)

    def open(self) -> None:
        key = self.keystore.get(self.key_name)
        if key is None:
            raise DataStoreError("Ključ baze nije pronađen na ovom računaru. Unesite ključ za oporavak.")
        self._open(key)

    def stored_key(self) -> bytes | None:
        """Ključ iz sistemskog skladišta (bez otvaranja baze) – za vraćanje oštećene baze iz kopije."""
        return self.keystore.get(self.key_name)

    def open_with_key(self, key: bytes) -> None:
        """Ponovno otvaranje već poznatim ključem (npr. posle vraćanja iz kopije)."""
        self._open(key)

    def open_with_recovery_key(self, text: str) -> None:
        key = parse_recovery_key(text)
        self._open(key)  # proverava ključ pre upisa u skladište
        if self.keystore.get(self.key_name) is None:
            self.keystore.put(self.key_name, key)

    def _open(self, key: bytes) -> None:
        engine = make_engine(self.db_file, key)
        try:
            with engine.connect() as c:
                c.exec_driver_sql("SELECT count(*) FROM sqlite_master").scalar()
        except Exception as exc:
            engine.dispose()
            cause = exc.__cause__ or exc
            if isinstance(cause, sqlcipher.DatabaseError):
                raise WrongKeyError("Ključ ne odgovara bazi ili baza nije čitljiva.") from exc
            raise
        try:
            result = integrity_check(engine) if self.db_file.stat().st_size else "ok"
        except Exception as exc:  # noqa: BLE001 – SQLCipher javlja oštećenu stranicu kao grešku
            result = f"greška pri proveri: {type(exc).__name__}"
        if result != "ok":
            engine.dispose()
            q = self.quarantine("ostecena")
            raise CorruptedDatabaseError(
                "Baza je oštećena. Kopija oštećene baze je sačuvana za dijagnostiku; "
                "podatke vratite iz rezervne kopije.", q)
        migrate.upgrade(engine, self.db_file, key, self.paths.backups,
                        self.paths.database_dir / "dijagnostika")
        att = AttachmentStore(make_engine(self.attachments_file, key))
        att.initialize()
        self._key, self.engine, self.attachments = key, engine, att
        self._sessions = sessionmaker(engine, expire_on_commit=False)

    def session(self) -> Session:
        if self._sessions is None:
            raise DataStoreError("Baza nije otvorena.")
        return self._sessions()

    def quarantine(self, label: str) -> Path:
        """Kopira (ne premešta) bazu u folder za dijagnostiku; original se ne dira."""
        dest = self.paths.database_dir / "dijagnostika" / f"{label}-{datetime.now():%Y%m%d-%H%M%S}"
        dest.mkdir(parents=True, exist_ok=True)
        for f in self.paths.database_dir.glob("*.db*"):
            if f.is_file():
                shutil.copy2(f, dest / f.name)
        log.error("Baza kopirana u dijagnostiku: %s", dest.name)
        return dest

    def close(self) -> None:
        if self.engine is not None:
            self.engine.dispose()
        if self.attachments is not None:
            self.attachments.engine.dispose()
        self.engine, self.attachments, self._sessions = None, None, None
