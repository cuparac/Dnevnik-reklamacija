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
