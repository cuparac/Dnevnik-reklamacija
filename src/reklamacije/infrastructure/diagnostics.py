"""Tehničke provere pri pokretanju: prostor na disku, integritet baze."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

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
