"""Izbor izgleda (ADR-021): čuvanje po računaru i čitljivost obe palete."""

import json

import pytest

from reklamacije.apps.desktop import preferences, theme
from reklamacije.core.complaints.status import Status


def test_default_is_light_when_missing_or_broken(tmp_path):
    assert preferences.load_appearance(tmp_path) == preferences.LIGHT
    (tmp_path / preferences.FILE_NAME).write_text("{neispravan json", encoding="utf-8")
    assert preferences.load_appearance(tmp_path) == preferences.LIGHT
    (tmp_path / preferences.FILE_NAME).write_text(json.dumps({"izgled": "ljubičasti"}), encoding="utf-8")
    assert preferences.load_appearance(tmp_path) == preferences.LIGHT
    (tmp_path / preferences.FILE_NAME).write_text("[]", encoding="utf-8")
    assert preferences.load_appearance(tmp_path) == preferences.LIGHT


@pytest.mark.parametrize("value", [preferences.SYSTEM, preferences.LIGHT, preferences.DARK])
def test_save_and_load(tmp_path, value):
    cfg = tmp_path / "Config"
    preferences.save_appearance(cfg, value)
    assert preferences.load_appearance(cfg) == value
    assert not list(cfg.glob("*.tmp"))


def test_save_rejects_unknown(tmp_path):
    with pytest.raises(ValueError):
        preferences.save_appearance(tmp_path, "ljubičasti")


def _luminance(hex_value: str) -> float:
    def ch(c: int) -> float:
        v = c / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_value[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_palettes_have_same_names():
    assert set(theme.LIGHT) == set(theme.DARK)
    assert set(theme.STATUS_LIGHT) == set(theme.STATUS_DARK) == set(Status)


@pytest.mark.parametrize("palette,statuses", [(theme.LIGHT, theme.STATUS_LIGHT), (theme.DARK, theme.STATUS_DARK)],
                         ids=["svetla", "tamna"])
def test_text_is_readable(palette, statuses):
    """WCAG AA: najmanje 4,5:1 za običan tekst."""
    pairs = {
        "tekst na stranici": (palette["TEXT"], palette["PAGE_BG"]),
        "tekst na kartici": (palette["TEXT"], palette["CARD_BG"]),
        "naslov": (palette["NAVY"], palette["PAGE_BG"]),
        "sporedni tekst": (palette["MUTED"], palette["PAGE_BG"]),
        "sporedni tekst na kartici": (palette["MUTED"], palette["CARD_BG"]),
        "meni": (palette["SIDEBAR_TEXT"], palette["SIDEBAR_BG"]),
        "aktivna stavka menija": ("#FFFFFF", palette["SIDEBAR_ACTIVE"]),
        "istekao rok": (palette["ROW_OVERDUE_FG"], palette["ROW_OVERDUE_BG"]),
        "rok uskoro": (palette["ROW_SOON_FG"], palette["ROW_SOON_BG"]),
    }
    pairs.update({f"status {s}": (fg, bg) for s, (bg, fg) in statuses.items()})
    weak = {name: round(contrast(fg, bg), 2) for name, (fg, bg) in pairs.items() if contrast(fg, bg) < 4.5}
    assert not weak, weak


def test_apply_switches_active_palette():
    try:
        theme.apply(True)
        assert theme.IS_DARK and theme.PAGE_BG == theme.DARK["PAGE_BG"]
        assert theme.STATUS_COLORS is theme.STATUS_DARK
    finally:
        theme.apply(False)
    assert theme.PAGE_BG == theme.LIGHT["PAGE_BG"] and theme.STATUS_COLORS is theme.STATUS_LIGHT
