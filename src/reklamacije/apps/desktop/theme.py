"""Boje, fontovi i zajednički izgled – svetla i tamna paleta (ADR-021).

Paleta se bira jednom, pri pokretanju (``apply``), pre otvaranja prvog prozora. Svi ekrani
čitaju boje kao ``theme.IME`` u trenutku pravljenja prozora, zato se ime ovde nikad ne
uvozi direktno (``from theme import PAGE_BG`` bi zadržao staru vrednost).
"""

from __future__ import annotations

import wx

from reklamacije.apps.desktop.presenters import STATUS_COLORS as STATUS_COLORS_LIGHT
from reklamacije.core.complaints.status import Status

LIGHT: dict[str, str] = {
    "NAVY": "#1F3A5F",            # naslovi
    "SIDEBAR_BG": "#18212E",
    "SIDEBAR_HOVER": "#243142",
    "SIDEBAR_ACTIVE": "#2F4A6E",
    "SIDEBAR_TEXT": "#C5D0DE",
    "SIDEBAR_SECTION": "#7C8BA1",
    "PAGE_BG": "#F2F5F8",
    "CARD_BG": "#FFFFFF",
    "BORDER": "#DDE3EA",
    "MUTED": "#556477",
    "TEXT": "#1E293B",
    "ACCENT": "#2563EB",
    "DANGER": "#B91C1C",
    "WARNING": "#B45309",
    "SUCCESS": "#15803D",
    "ROW_OVERDUE_BG": "#FEE2E2",
    "ROW_OVERDUE_FG": "#B91C1C",
    "ROW_SOON_BG": "#FEF3C7",
    "ROW_SOON_FG": "#92400E",
    "CARD_TOTAL": "#1F3A5F",
    "CARD_NEW": "#2563EB",
    "CARD_IN_PROGRESS": "#D97706",
    "CARD_ACCEPTED": "#16A34A",
    "CARD_REJECTED": "#DC2626",
    "CARD_OVERDUE": "#B91C1C",
    "CARD_SOON": "#F59E0B",
    "CARD_DONE": "#475569",
}

DARK: dict[str, str] = {
    "NAVY": "#BFD4F2",
    "SIDEBAR_BG": "#10151C",
    "SIDEBAR_HOVER": "#1B2430",
    "SIDEBAR_ACTIVE": "#2A3F5C",
    "SIDEBAR_TEXT": "#C5D0DE",
    "SIDEBAR_SECTION": "#7C8BA1",
    "PAGE_BG": "#1A1D22",
    "CARD_BG": "#262A31",
    "BORDER": "#383E48",
    "MUTED": "#9AA6B6",
    "TEXT": "#E5E7EB",
    "ACCENT": "#3B82F6",
    "DANGER": "#F87171",
    "WARNING": "#FBBF24",
    "SUCCESS": "#4ADE80",
    "ROW_OVERDUE_BG": "#4A1D1D",
    "ROW_OVERDUE_FG": "#FECACA",
    "ROW_SOON_BG": "#45330F",
    "ROW_SOON_FG": "#FDE68A",
    "CARD_TOTAL": "#7C9CC4",
    "CARD_NEW": "#3B82F6",
    "CARD_IN_PROGRESS": "#F59E0B",
    "CARD_ACCEPTED": "#22C55E",
    "CARD_REJECTED": "#EF4444",
    "CARD_OVERDUE": "#F87171",
    "CARD_SOON": "#FBBF24",
    "CARD_DONE": "#94A3B8",
}

# boje oznake statusa: (pozadina, tekst)
STATUS_LIGHT = STATUS_COLORS_LIGHT  # isti izvor kao za buduće dokumente (presenters, bez wx)

STATUS_DARK: dict[Status, tuple[str, str]] = {
    Status.PRIMLJENA: ("#1E3A5F", "#BFDBFE"),
    Status.CEKA_PREGLED: ("#2E2A5C", "#C7D2FE"),
    Status.U_OBRADI: ("#45330F", "#FDE68A"),
    Status.CEKA_DOKUMENTACIJU: ("#4A2A12", "#FDBA74"),
    Status.CEKA_IZJASNJENJE: ("#4A2A12", "#FDBA74"),
    Status.PRIHVACENA: ("#14402A", "#BBF7D0"),
    Status.DELIMICNO_PRIHVACENA: ("#2E3F12", "#D9F99D"),
    Status.ODBIJENA: ("#4A1D1D", "#FECACA"),
    Status.CEKA_REALIZACIJU: ("#123F3A", "#99F6E4"),
    Status.REALIZOVANA: ("#0F3D2E", "#A7F3D0"),
    Status.ZATVORENA: ("#2D3239", "#D1D5DB"),
    Status.STORNIRANA: ("#26292E", "#9CA3AF"),
}

# Aktivna paleta (podrazumevano svetla). Imena su ovde navedena zbog provere tipova.
NAVY = SIDEBAR_BG = SIDEBAR_HOVER = SIDEBAR_ACTIVE = SIDEBAR_TEXT = SIDEBAR_SECTION = ""
PAGE_BG = CARD_BG = BORDER = MUTED = TEXT = ACCENT = DANGER = WARNING = SUCCESS = ""
ROW_OVERDUE_BG = ROW_OVERDUE_FG = ROW_SOON_BG = ROW_SOON_FG = ""
CARD_TOTAL = CARD_NEW = CARD_IN_PROGRESS = CARD_ACCEPTED = CARD_REJECTED = ""
CARD_OVERDUE = CARD_SOON = CARD_DONE = ""
STATUS_COLORS: dict[Status, tuple[str, str]] = STATUS_LIGHT
IS_DARK = False


def apply(dark: bool) -> None:
    """Postavlja aktivnu paletu. Poziva se pre pravljenja prozora."""
    global STATUS_COLORS, IS_DARK
    globals().update(DARK if dark else LIGHT)
    STATUS_COLORS = STATUS_DARK if dark else STATUS_LIGHT
    IS_DARK = dark


apply(False)


def colour(hex_value: str) -> wx.Colour:
    return wx.Colour(hex_value)


def status_colours(value: str) -> tuple[wx.Colour, wx.Colour]:
    try:
        bg, fg = STATUS_COLORS[Status(value)]
    except ValueError:
        bg, fg = CARD_BG, TEXT
    return wx.Colour(bg), wx.Colour(fg)


def font(size: int = 0, bold: bool = False) -> wx.Font:
    f = wx.SystemSettings.GetFont(wx.SYS_DEFAULT_GUI_FONT)
    if size:
        f.SetPointSize(size)
    if bold:
        f.SetWeight(wx.FONTWEIGHT_BOLD)
    return f


def heading(parent: wx.Window, text: str, size: int = 17) -> wx.StaticText:
    t = wx.StaticText(parent, label=text)
    t.SetFont(font(size, bold=True))
    t.SetForegroundColour(colour(NAVY))
    return t


def muted(parent: wx.Window, text: str) -> wx.StaticText:
    t = wx.StaticText(parent, label=text)
    t.SetForegroundColour(colour(MUTED))
    return t


def page(parent: wx.Window) -> wx.Panel:
    p = wx.Panel(parent)
    p.SetBackgroundColour(colour(PAGE_BG))
    return p
