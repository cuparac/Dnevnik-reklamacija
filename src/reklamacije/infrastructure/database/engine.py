"""Šifrovani SQLite (SQLCipher) engine sa obaveznim podešavanjima."""

from __future__ import annotations

from pathlib import Path

import sqlcipher3.dbapi2 as sqlcipher
from sqlalchemy import Engine, create_engine, event

KEY_BYTES = 32


def connect_raw(db_file: Path, key: bytes) -> sqlcipher.Connection:
    """DB-API konekcija sa ključem. Ključ je sirov (bez PBKDF2), 256 bita."""
    if len(key) != KEY_BYTES:
        raise ValueError("Ključ baze mora imati 32 bajta.")
    conn = sqlcipher.connect(str(db_file), check_same_thread=False)
    conn.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
    return conn


def _apply_pragmas(dbapi_conn: sqlcipher.Connection, _record: object) -> None:
    # Transakcijama upravlja SQLAlchemy (događaj "begin"), ne drajver.
    dbapi_conn.isolation_level = None
    # ugrađeni lower() zna samo engleska slova, pa pretraga (ilike) bez ovoga ne izjednačava Š i š (ADR-087)
    dbapi_conn.create_function("lower", 1, lambda v: v.lower() if isinstance(v, str) else v, deterministic=True)
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")
    cur.execute("PRAGMA journal_mode = WAL")
    cur.execute("PRAGMA synchronous = NORMAL")
    cur.execute("PRAGMA busy_timeout = 10000")
    cur.close()


def make_engine(db_file: Path, key: bytes, *, echo: bool = False) -> Engine:
    engine = create_engine(
        "sqlite://", module=sqlcipher, creator=lambda: connect_raw(db_file, key), echo=echo
    )
    event.listen(engine, "connect", _apply_pragmas)
    # BEGIN IMMEDIATE: upisna brava se uzima na početku transakcije, pa dve istovremene
    # transakcije ne mogu dobiti isti broj reklamacije niti razgranati lanac audita.
    event.listen(engine, "begin", lambda conn: conn.exec_driver_sql("BEGIN IMMEDIATE"))
    return engine


def integrity_check(engine: Engine) -> str:
    """'ok' ako je baza ispravna, inače opis problema."""
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("PRAGMA integrity_check").fetchall()
        fk = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    result = "; ".join(str(r[0]) for r in rows)
    if fk:
        result = (result if result != "ok" else "") + f" narušeni strani ključevi: {len(fk)}"
    return result.strip() or "ok"
