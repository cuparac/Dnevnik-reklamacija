"""Meni „Pomoć“: uputstva i spisak izmena (ADR-043)."""

import re

from reklamacije import __revision__
from reklamacije.core.security.permissions import Role
from reklamacije.infrastructure import manuals
from reklamacije.infrastructure.documents.manual_pdf import render


def test_every_role_has_its_manual_and_pictures_exist():
    for role in Role:
        assert sum(role in m.roles for m in manuals.MANUALS) == 1
        assert role in manuals.for_role(role).roles
    assert {m.file for m in manuals.MANUALS} == {f.name for f in manuals.folder().glob("[0-9]-*.md")}
    for m in manuals.MANUALS:
        assert render(manuals.folder() / m.file).startswith(b"%PDF")  # slika koja nedostaje ruši prikaz


def test_news_start_with_this_revision():
    """Uz svako povećanje __revision__ u NOVOSTI.md se upisuje šta je novo."""
    html = manuals.news_html((manuals.folder() / manuals.NEWS).read_text(encoding="utf-8"))
    first = re.search(r"<h3>(.*?)</h3>", html)
    assert first and first[1].startswith(f"Izmena {__revision__} – ")
    assert "**" not in html and "##" not in html


def test_news_html():
    html = manuals.news_html("# Naslov\n\n## Prvo\n\n- **Jedan** i\n  nastavak <x>\n- dva\n\nPasus.\n")
    assert html.replace("\n", "") == ("<h3>Prvo</h3><ul><li><b>Jedan</b> i nastavak &lt;x&gt;</li><li>dva</li></ul>"
                                      "<p>Pasus.</p>")
