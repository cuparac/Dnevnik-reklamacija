"""Kontrolisane migracije: backup pre migracije, vraćanje originala ako ne uspe."""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine

log = logging.getLogger("reklamacije.migrate")
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class MigrationResult:
    from_revision: str | None
    to_revision: str
    backup: Path | None


def _config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    return cfg


def head_revision() -> str:
    head = ScriptDirectory.from_config(_config()).get_current_head()
    assert head is not None
    return head


def is_known_revision(rev: str) -> bool:
    """Da li ova verzija programa poznaje reviziju (stariju ili istu)."""
    try:
        return ScriptDirectory.from_config(_config()).get_revision(rev) is not None
    except Exception:  # noqa: BLE001 – nepoznata revizija
        return False


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def _run_upgrade(engine: Engine, cfg: Config, target: str = "head", downgrade: bool = False) -> None:
    """Migracija sa isključenim stranim ključevima (SQLite preporuka za izmenu šeme).

    Kada SQLite mora da napravi tabelu iznova (batch režim Alembic-a), ``DROP TABLE`` bi pao
    zbog stranih ključeva. Zato se ključevi isključuju samo za vreme migracije, a pre potvrde
    transakcije ``PRAGMA foreign_key_check`` mora biti prazan – inače se sve poništava.
    """
    with engine.connect() as conn:
        raw = conn.connection.dbapi_connection
        assert raw is not None
        raw.execute("PRAGMA foreign_keys = OFF")  # van transakcije, inače SQLite ignoriše
        try:
            with conn.begin():
                cfg.attributes["connection"] = conn
                if downgrade:
                    command.downgrade(cfg, target)
                else:
                    command.upgrade(cfg, target)
                broken = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if broken:
                    raise MigrationError(f"Migracija bi narušila veze između podataka ({len(broken)} zapisa).")
        finally:
            raw.execute("PRAGMA foreign_keys = ON")


def upgrade(engine: Engine, db_file: Path, key: bytes, backup_dir: Path,
            failed_dir: Path) -> MigrationResult:
    from reklamacije.infrastructure.backups.sqlite_backup import backup_database

    before = current_revision(engine)
    head = head_revision()
    if before is not None and not is_known_revision(before):
        raise MigrationError("Baza je napravljena novijom verzijom programa. Nadogradite program; "
                             "baza nije menjana.")
    if before == head:
        return MigrationResult(before, head, None)
    with engine.connect() as conn:
        has_tables = bool(conn.exec_driver_sql(
            "SELECT count(*) FROM sqlite_master WHERE type='table'").scalar())
    backup = None
    if has_tables:
        backup = backup_database(db_file, key, backup_dir, label=f"pre-migracije-{before}",
                                 keep=0)
    cfg = _config()
    try:
        _run_upgrade(engine, cfg)
    except Exception as exc:
        log.error("Migracija %s -> %s nije uspela: %s", before, head, type(exc).__name__)
        engine.dispose()
        failed_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        for suffix in ("", "-wal", "-shm"):
            src = Path(f"{db_file}{suffix}")
            if src.exists():
                shutil.move(src, failed_dir / f"neuspela-migracija-{stamp}-{src.name}")
        if backup is not None:
            shutil.copy2(backup, db_file)
            msg = ("Nadogradnja baze nije uspela. Originalna baza je vraćena iz rezervne kopije, "
                   "a neuspešna verzija sačuvana za dijagnostiku.")
        else:
            msg = ("Pravljenje nove baze nije uspelo. Nepotpuna baza je sačuvana za "
                   "dijagnostiku; pokušajte ponovo ili se obratite podršci.")
        raise MigrationError(msg) from exc
    log.info("Baza nadograđena %s -> %s", before, head)
    return MigrationResult(before, head, backup)
