"""Podešavanja izgleda za ovaj računar (ADR-021).

Izgled se mora znati pre prvog prozora (i pre prijave), pa se ne čuva u šifrovanoj bazi nego
u ``Config/izgled.json``. Fajl ne sadrži lične podatke. Neispravan ili nepoznat sadržaj se
tiho zamenjuje podrazumevanim izgledom – program se zbog njega nikad ne sme srušiti.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger("reklamacije.gui")

FILE_NAME = "izgled.json"
SYSTEM, LIGHT, DARK = "sistemski", "svetli", "tamni"
APPEARANCES: dict[str, str] = {SYSTEM: "Sistemski (kao operativni sistem)", LIGHT: "Svetli", DARK: "Tamni"}
DEFAULT = LIGHT


def load_appearance(config_dir: Path) -> str:
    try:
        value = json.loads((config_dir / FILE_NAME).read_text(encoding="utf-8")).get("izgled")
    except (OSError, ValueError, AttributeError):
        return DEFAULT
    return value if value in APPEARANCES else DEFAULT


def save_appearance(config_dir: Path, value: str) -> None:
    if value not in APPEARANCES:
        raise ValueError(value)
    config_dir.mkdir(parents=True, exist_ok=True)
    target = config_dir / FILE_NAME
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"izgled": value}), encoding="utf-8")
    os.replace(tmp, target)  # atomična zamena – nikad poluupisan fajl
    log.info("Izgled programa promenjen: %s (važi od sledećeg pokretanja)", value)


# ------------------------------------------------------------------ glavni prozor (ADR-039)
WINDOW_FILE = "prozor.json"
Window = tuple[int, int, int, int, bool]  # x, y, širina, visina (kad nije uvećan), uvećan


def load_window(config_dir: Path) -> Window | None:
    try:
        d = json.loads((config_dir / WINDOW_FILE).read_text(encoding="utf-8"))
        x, y, w, h = (int(d[k]) for k in ("x", "y", "sirina", "visina"))
        return (x, y, w, h, d.get("uvecan") is True) if w >= 300 and h >= 200 else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return None


def save_window(config_dir: Path, window: Window) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    target = config_dir / WINDOW_FILE
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(zip(("x", "y", "sirina", "visina", "uvecan"), window, strict=True))),
                   encoding="utf-8")
    os.replace(tmp, target)


# ------------------------------------------------------------------ online nadogradnja (ADR-031)
UPDATE_FILE = "nadogradnja.json"
CHECK_INTERVAL_HOURS = 24


def load_update_check(config_dir: Path) -> tuple[bool, str]:
    """(dnevna provera uključena, vreme poslednje provere ISO) – podrazumevano isključeno."""
    try:
        d = json.loads((config_dir / UPDATE_FILE).read_text(encoding="utf-8"))
        return d.get("dnevna_provera") is True, str(d.get("poslednja_provera", ""))
    except (OSError, ValueError, AttributeError):
        return False, ""


def save_update_check(config_dir: Path, enabled: bool, last: str | None = None) -> None:
    old_enabled, old_last = load_update_check(config_dir)
    config_dir.mkdir(parents=True, exist_ok=True)
    target = config_dir / UPDATE_FILE
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"dnevna_provera": enabled, "poslednja_provera": old_last if last is None else last}),
                   encoding="utf-8")
    os.replace(tmp, target)
    if enabled != old_enabled:
        log.info("Dnevna provera nadogradnje: %s", "uključena" if enabled else "isključena")


def update_check_due(config_dir: Path, now_iso: str) -> bool:
    from datetime import datetime, timedelta

    enabled, last = load_update_check(config_dir)
    if not enabled:
        return False
    try:
        return datetime.fromisoformat(now_iso) - datetime.fromisoformat(last) >= timedelta(hours=CHECK_INTERVAL_HOURS)
    except ValueError:
        return True


# ------------------------------------------------------------------ poslednja izmena koju je ovaj računar video
SEEN_FILE = "izmena.json"


def load_seen_revision(config_dir: Path) -> int | None:
    """Izmena programa pri prethodnom pokretanju na ovom računaru; None = nije zapisana (prvi put)."""
    try:
        value = json.loads((config_dir / SEEN_FILE).read_text(encoding="utf-8")).get("izmena")
    except (OSError, ValueError, AttributeError):
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def save_seen_revision(config_dir: Path, revision: int) -> None:
    config_dir.mkdir(parents=True, exist_ok=True)
    target = config_dir / SEEN_FILE
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps({"izmena": revision}), encoding="utf-8")
    os.replace(tmp, target)
