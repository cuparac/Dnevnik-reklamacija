"""Ikonice aplikacije postoje i ispravne su (ADR-023)."""

from pathlib import Path

from PIL import Image

ICONS = Path(__file__).resolve().parents[2] / "src" / "reklamacije" / "assets" / "icons"


def test_window_icon_has_transparent_corners():
    img = Image.open(ICONS / "ikonica.png")
    assert img.mode == "RGBA" and img.size == (256, 256)
    alpha = img.getchannel("A")
    assert alpha.getpixel((0, 0)) == 0 and alpha.getpixel((128, 128)) == 255


def test_windows_ico_has_all_sizes():
    ico = Image.open(ICONS / "ikonica.ico")
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(ico.info["sizes"])


def test_macos_icns_opens():
    icns = Image.open(ICONS / "ikonica.icns")
    assert icns.format == "ICNS"
