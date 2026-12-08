"""Reset lokalnih podataka za probu (ADR-027): program posle toga kreće kao prvi put.

Briše se folder ``Data`` (baza, prilozi, privremeni fajlovi) i podešavanja u ``Config``.
Ostaju: rezervne kopije (``Backups``), dnevnik rada (``Logs``) i ključ za šifrovanje – nova baza
dobija isti ključ, pa se kopija napravljena pre reseta vraća bez ključa za oporavak.
Folder ``Data`` se prvo preimenuje (jedan korak – ako ne uspe, ništa nije promenjeno), pa briše;
ostatke koje Windows ne da da se obrišu briše ``cleanup_leftovers`` pri sledećem pokretanju.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

from reklamacije.core.errors import DomainError
from reklamacije.infrastructure.paths import AppPaths, ensure_layout

log = logging.getLogger("reklamacije.reset")
ASIDE = ".reset-"
KEEP_IN_CONFIG = {"keys"}  # Windows: ključ baze zaštićen DPAPI-jem


class ResetError(DomainError):
    pass


def reset_local_data(paths: AppPaths) -> None:
    """Pozvati tek kada je baza zatvorena."""
    aside = paths.data.with_name(f"{paths.data.name}{ASIDE}{datetime.now():%Y%m%d-%H%M%S}")
    if paths.data.exists():
        try:
            paths.data.rename(aside)
        except OSError as exc:
            raise ResetError("Reset nije urađen: neki fajl podataka je još otvoren. Zatvorite druge programe "
                             "koji koriste podatke i pokušajte ponovo. Ništa nije obrisano.") from exc
    if paths.config.exists():
        for child in paths.config.iterdir():
            if child.name in KEEP_IN_CONFIG:
                continue
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
    shutil.rmtree(aside, ignore_errors=True)
    ensure_layout(paths)
    log.info("Lokalni podaci resetovani (rezervne kopije i ključ su sačuvani)")


def cleanup_leftovers(paths: AppPaths) -> None:
    for p in paths.root.glob(f"{paths.data.name}{ASIDE}*"):
        if p.is_dir() and p.parent == paths.root:
            shutil.rmtree(p, ignore_errors=True)


def is_reset_leftover(path: Path) -> bool:
    return ASIDE in path.name
