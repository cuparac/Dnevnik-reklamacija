"""Bezbedan backup SQLite baze preko SQLite Backup API-ja (uzima u obzir WAL)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path


class BackupError(RuntimeError):
    pass


def backup_database(db_file: Path, backup_dir: Path, *, keep: int = 10) -> Path:
    """Napravi konzistentnu kopiju baze, proveri je i zadrži poslednjih ``keep``."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = backup_dir / f"reklamacije-{stamp}.db"
    try:
        # closing(): `with sqlite3.connect()` sam po sebi NE zatvara konekciju.
        with closing(sqlite3.connect(db_file)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
        with closing(sqlite3.connect(target)) as chk:
            result = chk.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise BackupError(f"Provera rezervne kopije nije uspela: {result}")
    except (sqlite3.Error, OSError) as exc:
        target.unlink(missing_ok=True)
        raise BackupError(f"Pravljenje rezervne kopije nije uspelo: {exc}") from exc
    _rotate(backup_dir, keep)
    return target


def _rotate(backup_dir: Path, keep: int) -> None:
    files = sorted(backup_dir.glob("reklamacije-*.db"))
    for old in files[:-keep] if keep > 0 else []:
        old.unlink(missing_ok=True)
