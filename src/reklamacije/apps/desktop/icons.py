"""Ikonica aplikacije za prozore (ADR-023). Ikonicu .exe/.app postavlja PyInstaller spec."""

from __future__ import annotations

import sys
from pathlib import Path

import wx

_SOURCE_DIR = Path(__file__).resolve().parents[2] / "assets" / "icons"


def icons_dir() -> Path:
    frozen = getattr(sys, "_MEIPASS", None)
    return Path(frozen) / "reklamacije" / "assets" / "icons" if frozen else _SOURCE_DIR


def app_icons() -> wx.IconBundle | None:
    """Sve veličine ikonice (Windows .ico), inače PNG; ``None`` ako fajla nema."""
    folder = icons_dir()
    ico, png = folder / "ikonica.ico", folder / "ikonica.png"
    if sys.platform == "win32" and ico.exists():
        return wx.IconBundle(str(ico), wx.BITMAP_TYPE_ICO)
    if png.exists():
        bundle = wx.IconBundle()
        bundle.AddIcon(wx.Icon(str(png), wx.BITMAP_TYPE_PNG))
        return bundle
    return None


def apply_icon(window: wx.TopLevelWindow) -> None:
    bundle = app_icons()
    if bundle is not None:
        window.SetIcons(bundle)
