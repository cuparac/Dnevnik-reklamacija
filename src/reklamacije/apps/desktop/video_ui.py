"""Slanje i preuzimanje video snimaka u serverskom režimu (ADR-061): fajl ide u delovima, uz napredak i „Odustani“."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import wx

from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import run_action
from reklamacije.core.complaints.video import KIND
from reklamacije.core.errors import DeviceRevoked, SessionExpired, ValidationError
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import ConnectionLost

SENT = "Snimak je poslat. Server ga sada smanjuje, a među prilozima će se pojaviti kada bude gotov."


@dataclass(frozen=True)
class VideoFile:
    """Izabran snimak koji se šalje sa diska – ne učitava se ceo u memoriju."""

    path: Path
    size: int
    kind: str = KIND

    @property
    def filename(self) -> str:
        return self.path.name


class _Cancelled(Exception):
    pass


def server_takes_videos(state: AppState) -> bool:
    return state.server is not None and state.server.info.videos


def _connection(state: AppState) -> ServerConnection:
    mode = state.server
    if mode is None or not mode.online:
        raise ValidationError(_("Nema veze sa serverom. Snimci se šalju i otvaraju samo uz vezu."))
    return mode.connection


def _with_progress(parent: wx.Window, state: AppState, title: str, text: str,
                   work: Callable[[ServerConnection, Callable[[int, int], None]], None]) -> bool:
    """Prenos u posebnoj niti; ``False`` – otkazan ili nije uspeo (poruka je prikazana)."""
    now = [0, 1]
    stop = threading.Event()
    box: dict[str, Any] = {}

    def step(done: int, total: int) -> None:
        if stop.is_set():
            raise _Cancelled
        now[:] = [done, max(total, 1)]

    def run() -> None:
        try:
            work(_connection(state), step)
        except Exception as exc:  # noqa: BLE001 – prikazuje se posle, u glavnoj niti
            box["greska"] = exc

    dlg = wx.ProgressDialog(title, text + "\n" + " " * 60, 1000, parent,
                            wx.PD_APP_MODAL | wx.PD_AUTO_HIDE | wx.PD_CAN_ABORT | wx.PD_ELAPSED_TIME)
    worker = threading.Thread(target=run, name="snimak", daemon=True)
    worker.start()
    try:
        while worker.is_alive():
            done, total = now
            shown = _("Odustajem…") if stop.is_set() else _(f"{done / 1048576:.0f} od {total / 1048576:.0f} MB")
            if not dlg.Update(min(999, done * 1000 // total), f"{text}\n{shown}")[0]:
                stop.set()
            worker.join(0.1)
    finally:
        dlg.Destroy()
    exc = box.get("greska")
    if exc is None:
        return True
    if isinstance(exc, _Cancelled):
        return False
    mode = state.server
    if mode is not None:  # isto kao i kod ostalih radnji (ModeProxy)
        if isinstance(exc, DeviceRevoked):
            mode.mark_revoked()
        elif isinstance(exc, SessionExpired):
            mode.mark_needs_login()
        elif isinstance(exc, ConnectionLost):
            mode.went_offline()

    def show() -> None:
        raise exc

    run_action(parent, show)
    return False


def send_video(parent: wx.Window, state: AppState, complaint_id: uuid.UUID, video: VideoFile) -> bool:
    return _with_progress(parent, state, _("Slanje snimka"), video.filename,
                          lambda conn, step: conn.send_video(complaint_id, video.path, step))


def fetch_video(parent: wx.Window, state: AppState, document: Any, target: Path) -> bool:
    return _with_progress(parent, state, _("Preuzimanje snimka"), document.filename,
                          lambda conn, step: conn.fetch_video(document.id, document.size, target, step))
