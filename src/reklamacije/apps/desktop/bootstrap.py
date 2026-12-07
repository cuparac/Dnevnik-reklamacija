"""Pokretanje bez GUI-ja: putanje, logovanje, skladište ključeva, baza. Koriste ga GUI i smoke test."""

from __future__ import annotations

import logging
import logging.handlers
from dataclasses import dataclass

from reklamacije import __version__
from reklamacije.infrastructure.database.datastore import DataState, DataStore
from reklamacije.infrastructure.diagnostics import DiskStatus, disk_status
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.security.keystore import KeyStore, default_keystore

log = logging.getLogger("reklamacije")


@dataclass
class AppContext:
    paths: AppPaths
    store: DataStore
    state: DataState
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


def close_logging() -> None:
    """Zatvara log fajl (Windows ne dozvoljava brisanje otvorenog fajla – npr. privremeni folder provere)."""
    root = logging.getLogger("reklamacije")
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()


def bootstrap(paths: AppPaths | None = None, keystore: KeyStore | None = None) -> AppContext:
    """Priprema okruženje; bazu NE otvara – to radi GUI prema stanju (NEW / READY / KEY_MISSING).

    Prvo pokretanje (NEW) mora proći kroz GUI jer korisnik mora da vidi i sačuva ključ za oporavak.
    """
    paths = ensure_layout(paths)
    setup_logging(paths)
    log.info("Pokretanje verzije %s", __version__)
    store = DataStore(paths, keystore or default_keystore(paths.config))
    disk = disk_status(paths.root)
    if disk.low:
        log.warning("Malo slobodnog prostora na disku: %.2f GB", disk.free_gb)
    return AppContext(paths=paths, store=store, state=store.state(), disk=disk)
