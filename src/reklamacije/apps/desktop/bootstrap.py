"""Pokretanje bez GUI-ja: putanje, logovanje, baza. Koriste ga GUI i smoke test."""

from __future__ import annotations

import logging
import logging.handlers
from dataclasses import dataclass

from sqlalchemy import Engine

from reklamacije import __version__
from reklamacije.infrastructure.database.engine import integrity_check, make_engine
from reklamacije.infrastructure.database.meta import initialize
from reklamacije.infrastructure.diagnostics import DiskStatus, disk_status
from reklamacije.infrastructure.paths import AppPaths, ensure_layout

log = logging.getLogger("reklamacije")


@dataclass
class AppContext:
    paths: AppPaths
    engine: Engine
    meta: dict[str, str]
    integrity: str
    disk: DiskStatus


def setup_logging(paths: AppPaths) -> None:
    """Logovi bez ličnih podataka; rotacija 5 x 1 MB."""
    root = logging.getLogger("reklamacije")
    if root.handlers:
        return
    handler = logging.handlers.RotatingFileHandler(
        paths.logs / "dnevnik.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def bootstrap(paths: AppPaths | None = None) -> AppContext:
    paths = ensure_layout(paths)
    setup_logging(paths)
    log.info("Pokretanje verzije %s", __version__)
    engine = make_engine(paths.database_file)
    meta = initialize(engine)
    result = integrity_check(engine)
    if result != "ok":
        log.error("Provera integriteta baze nije uspela: %s", result)
    disk = disk_status(paths.root)
    if disk.low:
        log.warning("Malo slobodnog prostora na disku: %.2f GB", disk.free_gb)
    return AppContext(paths=paths, engine=engine, meta=meta, integrity=result, disk=disk)
