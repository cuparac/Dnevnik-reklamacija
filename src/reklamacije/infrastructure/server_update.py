"""Nadogradnja servera sa GitHub izdanja (ADR-037) – deo koji radi u kontejneru servera.

Kontejner samo proverava izdanje (isto pravilo kao program na računaru, ADR-031), preuzima paket
servera (veličina i SHA-256 iz opisa izdanja) i bezbedno ga raspakuje u ``<folder>/DnevnikServer``.
Zamenu fajlova, pravljenje slike i ponovno pokretanje radi ``nadogradi.sh`` na samom računaru –
kontejner nema nikakva prava nad sistemom.
"""

from __future__ import annotations

import shutil
import tarfile
from pathlib import Path, PurePosixPath

from reklamacije import __version__
from reklamacije.infrastructure import online_update
from reklamacije.infrastructure.update import UpdateError

TARGET = "Linux"
ROOT_DIR = "DnevnikServer"
REQUIRED = ("Dockerfile", "compose.yaml", "instaliraj.sh", "nadogradi.sh", "app/pyproject.toml", "app/uv.lock")
NO_UPDATE = 3  # izlazni kod: nema novije verzije


def check(opener: online_update.Opener = online_update.https_open,
          api_url: str = online_update.API_LATEST) -> online_update.Offer | None:
    return online_update.check(__version__, TARGET, opener=opener, api_url=api_url, server=True)


def extract(package: Path, folder: Path) -> Path:
    """Raspakuje paket servera; prihvata samo obične fajlove i foldere unutar ``DnevnikServer/``."""
    dest = folder / ROOT_DIR
    shutil.rmtree(dest, ignore_errors=True)
    try:
        with tarfile.open(package, "r:gz") as tar:
            members = tar.getmembers()
            for m in members:
                p = PurePosixPath(m.name)
                if (p.is_absolute() or ".." in p.parts or p.parts[:1] != (ROOT_DIR,)
                        or not (m.isfile() or m.isdir())):
                    raise UpdateError(f"Paket servera sadrži nedozvoljenu putanju ({m.name}) – ne nadograđujte.")
            tar.extractall(folder, members=members, filter="data")
    except (tarfile.TarError, OSError, EOFError) as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise UpdateError("Paket servera nije ispravan (oštećen arhiv).") from exc
    missing = [f for f in REQUIRED if not (dest / f).is_file()]
    if missing:
        shutil.rmtree(dest, ignore_errors=True)
        raise UpdateError(f"Paket servera nije potpun (nedostaje: {', '.join(missing)}) – ne nadograđujte.")
    return dest


def prepare(folder: Path, opener: online_update.Opener = online_update.https_open,
            api_url: str = online_update.API_LATEST) -> online_update.Offer | None:
    """Proverava izdanje i, ako ima novije, preuzima i raspakuje paket u ``folder``."""
    offer = check(opener, api_url)
    if offer is None:
        return None
    package = online_update.download(offer, folder, opener=opener)
    try:
        extract(package, folder)
    finally:
        package.unlink(missing_ok=True)
    (folder / "NOVA-VERZIJA.txt").write_text(offer.version + "\n", encoding="utf-8")
    return offer
