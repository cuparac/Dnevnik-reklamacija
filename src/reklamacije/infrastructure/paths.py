"""Lokacije korisničkih podataka.

Podaci se NIKADA ne čuvaju pored izvršnog fajla (ni u Portable verziji):

* Windows: %LOCALAPPDATA%\\MJ\\DnevnikReklamacija
* macOS:   ~/Library/Application Support/MJ/DnevnikReklamacija

Struktura::

    DnevnikReklamacija/
        Data/
            database/reklamacije.db
            attachments/
            documents/
        Backups/
        Config/
        Logs/

Promenljiva okruženja ``DNEVNIK_DATA_ROOT`` služi samo za razvoj i testove.
"""

from __future__ import annotations

import os
import stat
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path

from reklamacije import APP_NAME, APP_VENDOR

ENV_OVERRIDE = "DNEVNIK_DATA_ROOT"
DB_FILENAME = "reklamacije.db"


class DataLocationError(RuntimeError):
    """Lokacija podataka nije dostupna ili nema dozvolu pisanja."""


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def data(self) -> Path:
        return self.root / "Data"

    @property
    def database_dir(self) -> Path:
        return self.data / "database"

    @property
    def database_file(self) -> Path:
        return self.database_dir / DB_FILENAME

    @property
    def attachments(self) -> Path:
        return self.data / "attachments"

    @property
    def documents(self) -> Path:
        return self.data / "documents"

    @property
    def backups(self) -> Path:
        return self.root / "Backups"

    @property
    def config(self) -> Path:
        return self.root / "Config"

    @property
    def logs(self) -> Path:
        return self.root / "Logs"

    def all_dirs(self) -> list[Path]:
        return [
            self.root,
            self.data,
            self.database_dir,
            self.attachments,
            self.documents,
            self.backups,
            self.config,
            self.logs,
        ]


def default_root() -> Path:
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        return Path(override).expanduser().resolve()
    if sys.platform == "win32":
        base_env = os.environ.get("LOCALAPPDATA")
        base = Path(base_env) if base_env else Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:  # Linux – samo za razvoj/CI, nije ciljana platforma
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_VENDOR / APP_NAME


def ensure_layout(paths: AppPaths | None = None) -> AppPaths:
    """Napravi strukturu foldera i proveri dozvolu pisanja.

    Ne prebacuje podatke tiho na drugu lokaciju: u slučaju problema
    podiže ``DataLocationError`` sa porukom na srpskom.
    """
    paths = paths or AppPaths(default_root())
    try:
        for d in paths.all_dirs():
            d.mkdir(parents=True, exist_ok=True)
        if sys.platform != "win32":
            # Samo vlasnik naloga ima pristup (na Windows-u to već obezbeđuje
            # %LOCALAPPDATA% kroz ACL korisničkog profila).
            os.chmod(paths.root, stat.S_IRWXU)
        probe = paths.data / f".write-test-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
    except OSError as exc:
        raise DataLocationError(
            "Nije moguće pristupiti folderu sa podacima aplikacije:\n"
            f"{paths.root}\n\n"
            "Proverite da li korisnički nalog ima dozvolu pisanja i da li je "
            f"disk dostupan. (Tehnički detalj: {exc.strerror or exc})"
        ) from exc
    return paths
