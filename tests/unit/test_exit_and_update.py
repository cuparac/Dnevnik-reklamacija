"""Nadogradnja iz ZIP-a u radu sa serverom i završetak procesa (prijava vlasnika, 13.12.2026)."""

from __future__ import annotations

import types

import pytest

pytest.importorskip("wx")

from reklamacije.apps.desktop import app as desktop_app  # noqa: E402
from reklamacije.apps.desktop import server_ui  # noqa: E402


def test_update_after_exit_runs_in_server_mode(monkeypatch, tmp_path):
    """Ranije se radnja posle zatvaranja (zamena fajlova pri nadogradnji) pokretala samo u lokalnom radu."""
    done: list[str] = []
    closed: list[bool] = []
    store = types.SimpleNamespace(close=lambda: closed.append(True))
    monkeypatch.setattr(server_ui, "server_sign_in", lambda *a, **k: object())
    monkeypatch.setattr(server_ui, "build_state", lambda sign, cfg=None: types.SimpleNamespace(store=store, close_server=lambda: None))
    monkeypatch.setattr(server_ui, "first_sync", lambda parent, state, cfg=None: None)

    class FakeApp:
        after_exit = None
        frame = None

        def MainLoop(self) -> None:  # noqa: N802
            # korisnik je u Podešavanja → Program izabrao nadogradnju iz ZIP-a
            self.after_exit = lambda: done.append("zamena fajlova")

    class FakeFrame:
        def __init__(self, *a, **k) -> None:  # noqa: ANN002, ANN003
            pass

        def Show(self) -> None:  # noqa: N802
            pass

    monkeypatch.setattr(desktop_app, "MainFrame", FakeFrame)
    ctx = types.SimpleNamespace(paths=types.SimpleNamespace(data=tmp_path), store=types.SimpleNamespace(keystore=None))
    assert desktop_app.run_server_mode(FakeApp(), ctx, object()) == 0  # type: ignore[arg-type]
    assert done == ["zamena fajlova"] and closed == [True]  # baza zatvorena pre zamene


def test_after_exit_error_is_reported(monkeypatch):
    shown: list[str] = []
    monkeypatch.setattr(desktop_app.wx, "MessageBox", lambda msg, *a, **k: shown.append(msg))

    def fail() -> None:
        raise OSError("disk je pun")

    app = types.SimpleNamespace(after_exit=fail)
    assert desktop_app.run_after_exit(app) == 1 and shown == ["disk je pun"]  # type: ignore[arg-type]
    assert desktop_app.run_after_exit(types.SimpleNamespace(after_exit=None)) == 0  # type: ignore[arg-type]
