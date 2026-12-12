"""Tehničke provere pri pokretanju: prostor na disku, integritet baze."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from reklamacije.infrastructure.paths import AppPaths

LOW_SPACE_BYTES = 500 * 1024 * 1024  # 500 MB – upozorenje (podesivo u Fazi 2)


@dataclass(frozen=True)
class DiskStatus:
    free_bytes: int
    total_bytes: int

    @property
    def low(self) -> bool:
        return self.free_bytes < LOW_SPACE_BYTES

    @property
    def free_gb(self) -> float:
        return self.free_bytes / 1024**3


def disk_status(path: Path) -> DiskStatus:
    usage = shutil.disk_usage(path)
    return DiskStatus(free_bytes=usage.free, total_bytes=usage.total)


@dataclass(frozen=True)
class StorageUsage:
    """Zauzeće podataka programa na ovom računaru (ADR-033)."""
    database: int      # glavna baza (sa dnevnikom WAL)
    attachments: int   # baza priloga
    documents: int     # privremeni i generisani dokumenti
    backups: int       # rezervne kopije
    free: int          # slobodno na disku

    @property
    def total(self) -> int:
        return self.database + self.attachments + self.documents + self.backups


def folder_size(path: Path) -> int:
    """Ukupna veličina fajlova u folderu (bez praćenja prečica); 0 ako folder ne postoji."""
    if not path.is_dir():
        return 0
    total = 0
    for f in path.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                total += f.stat().st_size
        except OSError:
            continue
    return total


def storage_usage(paths: AppPaths) -> StorageUsage:
    from reklamacije.infrastructure.database.datastore import ATTACHMENTS_DB

    db_dir = paths.database_dir
    attach_db = sum(f.stat().st_size for f in db_dir.glob(ATTACHMENTS_DB + "*") if f.is_file()) if db_dir.is_dir() else 0
    return StorageUsage(database=folder_size(db_dir) - attach_db,
                        attachments=attach_db + folder_size(paths.attachments),
                        documents=folder_size(paths.documents),
                        backups=folder_size(paths.backups),
                        free=shutil.disk_usage(paths.root).free if paths.root.exists() else 0)

