"""Bezbedan backup šifrovane SQLite baze preko Backup API-ja (uzima u obzir WAL)."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
from pathlib import Path

import sqlcipher3.dbapi2 as sqlcipher

from reklamacije.infrastructure.database.engine import connect_raw


class BackupError(RuntimeError):
    pass


def copy_database(src_file: Path, key: bytes, target: Path) -> None:
    """Konzistentna kopija (Backup API) + provera integriteta. Kopija ostaje šifrovana."""
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        # closing(): `with conn:` u Python-u NE zatvara konekciju.
        with closing(connect_raw(src_file, key)) as src, closing(connect_raw(target, key)) as dst:
            src.backup(dst)
        result = verify_database(target, key)
        if result != "ok":
            raise BackupError(f"Provera rezervne kopije nije uspela: {result}")
    except (sqlcipher.Error, OSError) as exc:
        target.unlink(missing_ok=True)
        raise BackupError(f"Pravljenje rezervne kopije nije uspelo: {exc}") from exc
    except BackupError:
        target.unlink(missing_ok=True)
        raise


def verify_database(db_file: Path, key: bytes) -> str:
    with closing(connect_raw(db_file, key)) as c:
        return str(c.execute("PRAGMA integrity_check").fetchone()[0])


def backup_database(db_file: Path, key: bytes, backup_dir: Path, *, label: str = "auto",
                    keep: int = 10) -> Path:
    """Kopija jedne baze u ``backup_dir``. Rotacija (``keep`` > 0) važi samo za istu oznaku."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    target = backup_dir / f"{label}-{stamp}-{db_file.name}"
    copy_database(db_file, key, target)
    if keep > 0:
        files = sorted(backup_dir.glob(f"{label}-*-{db_file.name}"))
        for old in files[:-keep]:
            old.unlink(missing_ok=True)
    return target
