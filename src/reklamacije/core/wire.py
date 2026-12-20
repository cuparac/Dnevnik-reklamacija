"""Oznaka za polje dodato u klasu koja već putuje između servera i programa (vidi infrastructure/remote/codec.py)."""

from __future__ import annotations

from typing import Any

ADDED_KEY = "dodato"
ADDED: dict[str, Any] = {ADDED_KEY: True}
