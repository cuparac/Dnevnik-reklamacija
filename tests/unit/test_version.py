"""Verzija programa je ista na svim mestima (izdanje se pravi za oznaku vX.Y.Z – ADR-031)."""

import re
import tomllib
from pathlib import Path

from reklamacije import __version__

ROOT = Path(__file__).resolve().parents[2]


def test_version_is_consistent():
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    assert tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"] == __version__


def test_build_scripts_read_text_as_utf8():
    """Windows podrazumevano ne čita UTF-8: slovo „č“ u fajlu je zaustavilo pravljenje paketa (19.12.2026)."""
    for f in (ROOT / "installers").rglob("*"):
        if f.suffix in (".py", ".spec"):
            assert ".read_text()" not in f.read_text(encoding="utf-8"), f.name
