"""Tehničke provere pri pokretanju: prostor na disku, integritet baze."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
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


SERVER_LOW = 10 * 1024 ** 3     # administrator dobija upozorenje (ADR-061)
SERVER_RESERVE = 3 * 1024 ** 3  # ispod ovoga server ne prima snimke, da reklamacije uvek mogu da se čuvaju


def server_disk_warning(free: int | None) -> str:
    """Upozorenje administratoru za slobodan prostor na serveru; prazno – mesta ima ili nije poznato."""
    if free is None or free >= SERVER_LOW:
        return ""
    left = f"Na disku servera je ostalo još {free / 1024 ** 3:.1f} GB. ".replace(".", ",", 1)
    if free < SERVER_RESERVE:
        return left + "Server više ne prima video snimke. Oslobodite prostor što pre: kada se disk napuni, reklamacije neće moći da se čuvaju."
    return left + "Oslobodite prostor ili dodajte veći disk. Kada ostane manje od 3 GB, server prestaje da prima video snimke."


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


# ---------------------------------------------------------------- procena rasta (ADR-033)
GROWTH_WINDOW_DAYS = 90   # rast se računa iz poslednjih 90 dana
MIN_HISTORY_DAYS = 14     # sa kraćom istorijom procena nije pouzdana


def daily_growth(*, recent_items: int, total_items: int, data_bytes: int, recent_file_bytes: int,
                 history_days: float, copies_factor: float = 0.0) -> float | None:
    """Procena rasta u bajtovima dnevno; ``None`` ako ima premalo podataka.

    Baza raste za prosečnu veličinu reklamacije po novoj reklamaciji, prilozi za stvarnu veličinu novih
    priloga; ``copies_factor`` – koliko puta se to još čuva u rezervnim kopijama."""
    if total_items <= 0 or history_days < MIN_HISTORY_DAYS:
        return None
    days = min(history_days, GROWTH_WINDOW_DAYS)
    per_item = data_bytes / total_items
    return (recent_items * per_item + recent_file_bytes) * (1 + max(0.0, copies_factor)) / days


def days_until_full(free: int, per_day: float | None) -> float | None:
    if per_day is None or per_day <= 0:
        return None
    return free / per_day


def local_growth(store, usage: StorageUsage, now: datetime | None = None) -> float | None:  # noqa: ANN001
    """Rast podataka na ovom računaru (lokalna baza ili kopija sa servera)."""
    from sqlalchemy import func, select

    from reklamacije.infrastructure.database.models import Complaint, ComplaintDocument

    now = now or datetime.now(UTC)
    since = now - timedelta(days=GROWTH_WINDOW_DAYS)
    with store.session() as s:
        total = s.scalar(select(func.count()).select_from(Complaint)) or 0
        first = s.scalar(select(func.min(Complaint.created_at)))
        recent = s.scalar(select(func.count()).select_from(Complaint).where(Complaint.created_at >= since)) or 0
        files = s.scalar(select(func.coalesce(func.sum(ComplaintDocument.size), 0))
                         .where(ComplaintDocument.created_at >= since)) or 0
    if first is None:
        return None
    first = first if first.tzinfo else first.replace(tzinfo=UTC)
    stored = usage.database + usage.attachments
    return daily_growth(recent_items=int(recent), total_items=int(total), data_bytes=usage.database,
                        recent_file_bytes=int(files), history_days=(now - first).total_seconds() / 86400,
                        copies_factor=usage.backups / stored if stored else 0.0)


def fmt_time_left(days: float | None) -> str:
    """Procena do punog diska: „oko 8 meseci“, „oko 3 godine“, „više od 20 godina“."""
    if days is None:
        return "još nema dovoljno podataka za procenu (potrebne su bar 2 nedelje rada)"
    if days > 20 * 365:
        return "više od 20 godina"
    if days < 60:
        return f"oko {max(1, round(days))} dana – OSLOBODITE PROSTOR ILI POVEĆAJTE DISK"
    if days < 730:
        n = round(days / 30.4)
        return f"oko {n} " + _plural(n, "mesec", "meseca", "meseci")
    n = round(days / 365)
    return f"oko {n} " + _plural(n, "godinu", "godine", "godina")


def _plural(n: int, one: str, few: str, many: str) -> str:
    if n % 10 == 1 and n % 100 != 11:
        return one
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return few
    return many
