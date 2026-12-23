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


def test_news_since_shows_only_what_this_computer_did_not_have():
    md = "# Novosti\n\n## Izmena 9 – x\n\n- devet\n\n## Izmena 8 – x\n\n- osam\n\n## Izmena 7 – x\n\n- sedam\n"
    assert "devet" in manuals.news_since(md, 7) and "osam" in manuals.news_since(md, 7)
    assert "sedam" not in manuals.news_since(md, 7)
    assert manuals.news_since(md, 9) == ""
    only = manuals.news_since(md, None)  # ne zna se šta je bilo: samo najnovije
    assert "devet" in only and "osam" not in only


def test_seen_revision_file(tmp_path):
    from reklamacije.apps.desktop import preferences

    assert preferences.load_seen_revision(tmp_path) is None
    preferences.save_seen_revision(tmp_path, 9)
    assert preferences.load_seen_revision(tmp_path) == 9
    (tmp_path / preferences.SEEN_FILE).write_text('{"izmena": "x"}', encoding="utf-8")
    assert preferences.load_seen_revision(tmp_path) is None  # neispravan sadržaj se ne poštuje


def test_announce_after_update(tmp_path, monkeypatch):
    """Poruka posle nadogradnje: iz programa uvek; posle ručne zamene samo kada je izmena veća; ne pri prvom pokretanju."""
    from types import SimpleNamespace
    from typing import Any

    from reklamacije.apps.desktop import app, preferences, update_ui
    from reklamacije.infrastructure.database.datastore import DataState

    shown = []

    class Fake:
        def __init__(self, _parent, seen, from_program=True):
            shown.append((seen, from_program))

        def ShowModal(self):  # noqa: N802
            return 0

        def Destroy(self):  # noqa: N802
            pass

    monkeypatch.setattr(update_ui, "UpdatedDialog", Fake)
    ctx: Any = SimpleNamespace(paths=SimpleNamespace(config=tmp_path), state=DataState.READY)
    app._announce_update(ctx, updated=False)  # prvi put: samo zapiše izmenu
    assert shown == [] and preferences.load_seen_revision(tmp_path) == __revision__
    app._announce_update(ctx, updated=False)  # ista izmena: ništa
    assert shown == []
    preferences.save_seen_revision(tmp_path, __revision__ - 2)  # ručno zamenjen folder programa
    app._announce_update(ctx, updated=False)
    assert shown == [(__revision__ - 2, False)] and preferences.load_seen_revision(tmp_path) == __revision__
    app._announce_update(ctx, updated=True)  # nadogradnja iz programa (npr. ista izmena ponovo)
    assert shown[-1] == (__revision__, True)
    new: Any = SimpleNamespace(paths=SimpleNamespace(config=tmp_path / "novo"), state=DataState.NEW)
    app._announce_update(new, updated=True)  # prvo pokretanje programa: bez poruke
    assert len(shown) == 2


def test_only_admin_sees_all_manuals():
    for role in (*Role, None):
        seen = manuals.visible_for(role)
        assert seen == (manuals.MANUALS if role is Role.TENANT_ADMIN else (manuals.for_role(role),))


def test_who_waits_for_first_sync():
    """Čeka se samo prvi korisnik računara i računar za unos prodavnice; ostali rade odmah."""
    from datetime import datetime
    from types import SimpleNamespace
    from typing import Any

    from reklamacije.apps.desktop.server_ui import waits_for_first_sync

    def waits(users: int, *, shop: bool = False, online: bool = True, synced: bool = False,
              role: Role = Role.OPERATOR) -> bool:
        mode: Any = SimpleNamespace(online=online, last_sync=datetime(2026, 12, 23) if synced else None,
                                    enters_offline=shop, ctx=SimpleNamespace(role=role))
        cfg: Any = SimpleNamespace(users={str(i): "x" for i in range(users)})
        return waits_for_first_sync(mode, cfg)

    assert waits(1) and not waits(2)
    assert waits(2, shop=True) and not waits(2, shop=True, role=Role.TENANT_ADMIN)
    assert waits(1, role=Role.TENANT_ADMIN)
    assert not waits(1, synced=True) and not waits(2, shop=True, synced=True)
    assert not waits(1, online=False)
