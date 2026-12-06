"""Unicode font za PDF dokumente (srpska latinica i ćirilica).

Koristi se isključivo font upakovan uz aplikaciju: Noto Sans, SIL Open Font
License 1.1 (ADR-013). Sistemski fontovi se ne koriste, da bi dokumenti
izgledali isto na svih 5 platformi.
"""

from __future__ import annotations

import sys
from pathlib import Path

REGULAR = "NotoSans-Regular.ttf"
BOLD = "NotoSans-Bold.ttf"

_SOURCE_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"


def fonts_dir() -> Path:
    """Folder sa fontovima – u izvornom kodu ili u PyInstaller paketu."""
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen) / "reklamacije" / "assets" / "fonts"
    return _SOURCE_DIR


def find_unicode_font() -> tuple[Path, Path]:
    """Vraća putanje (regular, bold)."""
    folder = fonts_dir()
    regular, bold = folder / REGULAR, folder / BOLD
    if not regular.exists() or not bold.exists():
        raise FileNotFoundError(
            "Nedostaje font za PDF dokumente (Noto Sans). Instalacija aplikacije nije "
            f"potpuna – očekivani folder: {folder}"
        )
    return regular, bold
