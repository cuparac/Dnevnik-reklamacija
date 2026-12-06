"""SQLite engine sa obaveznim podešavanjima (strani ključevi, WAL, timeout)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from sqlalchemy import Engine, create_engine, event


def _on_connect(dbapi_conn: sqlite3.Connection, _record: object) -> None:
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")
    cur.execute("PRAGMA journal_mode = WAL")
    cur.execute("PRAGMA synchronous = NORMAL")
    cur.execute("PRAGMA busy_timeout = 5000")
    cur.close()


def make_engine(db_file: Path, *, echo: bool = False) -> Engine:
    engine = create_engine(f"sqlite:///{db_file}", echo=echo)
    event.listen(engine, "connect", _on_connect)
    return engine


def integrity_check(engine: Engine) -> str:
    """Vraća 'ok' ako je baza ispravna, inače opis problema."""
    with engine.connect() as conn:
        rows = conn.exec_driver_sql("PRAGMA integrity_check").fetchall()
    return "; ".join(str(r[0]) for r in rows)
