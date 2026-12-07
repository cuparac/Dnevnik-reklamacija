"""Izvoz i uvoz kompletnih podataka firme iz interfejsa (ADR-022)."""

from __future__ import annotations

import re
from pathlib import Path

import wx

from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.presenters import fmt_timestamp
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.widgets import confirm, run_action, show_info
from reklamacije.core.services.transfer import ExportPreview, describe

WILDCARD = "Izvoz podataka (*.zip)|*.zip"
PRIVACY = ("Fajl NIJE šifrovan i sadrži lične podatke kupaca, priloge i korisnike sa zaštićenim (heširanim) "
           "lozinkama. Čuvajte ga kao poverljiv dokument i ne šaljite ga nebezbednim putem.")


def _summary(p: ExportPreview) -> str:
    try:
        from datetime import datetime

        made = fmt_timestamp(datetime.fromisoformat(p.created_at))
    except ValueError:
        made = p.created_at
    return _(f"Firma: {p.tenant_name}\nIzvezeno: {made} (verzija programa {p.app_version})\n"
             f"Reklamacija: {p.rows.get('complaints', 0)} · Korisnika: {p.rows.get('users', 0)} · "
             f"Priloga: {p.blobs}")


def _choose_zip(parent: wx.Window | None) -> Path | None:
    with wx.FileDialog(parent, _("Izaberite fajl izvoza podataka"), wildcard=WILDCARD,
                       style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dlg:
        return Path(dlg.GetPath()) if dlg.ShowModal() == wx.ID_OK else None


def export_data(parent: wx.Window, state: AppState) -> None:
    if not confirm(parent, _("Izvoz kompletnih podataka firme (sve reklamacije, prilozi, šifarnici, korisnici).\n\n")
                   + _(PRIVACY) + _("\n\nNastaviti?"), _("Izvoz podataka firme")):
        return
    tenants: dict[object, str] = dict(state.auth.tenants_for(state.user.user_id))
    firm = re.sub(r"[^\w-]+", "-", str(tenants.get(state.user.tenant_id, "firma"))).strip("-")[:40] or "firma"
    stamp = state.clock().astimezone().strftime("%Y%m%d-%H%M")
    with wx.FileDialog(parent, _("Sačuvaj izvoz podataka"), defaultFile=f"DnevnikReklamacija-izvoz-{firm}-{stamp}.zip",
                       wildcard=WILDCARD, style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dlg:
        if dlg.ShowModal() != wx.ID_OK:
            return
        target = Path(dlg.GetPath())
    if target.suffix.lower() != ".zip":
        target = target.with_suffix(".zip")
    busy = wx.BusyInfo(_("Izvoz podataka u toku…"), parent)
    try:
        prev = run_action(parent, lambda: state.transfer.export_tenant(state.user, target))
    finally:
        del busy
    if prev is not None:
        show_info(parent, _(f"Podaci su izvezeni u:\n{target}\n\n") + _summary(prev))


def import_merge(parent: wx.Window, state: AppState) -> bool:
    """Uvoz u trenutnu firmu. Vraća True ako je nešto uvezeno (osvežavanje prikaza)."""
    path = _choose_zip(parent)
    if path is None:
        return False
    prev = run_action(parent, lambda: state.transfer.inspect(path))
    if prev is None:
        return False
    if not confirm(parent, _summary(prev) + _(
            "\n\nDodaće se samo zapisi kojih nema u ovom programu. Postojeći zapisi se ne menjaju – razlike će "
            "biti prijavljene.\nPre uvoza se automatski pravi rezervna kopija.\n\nNastaviti?"), _("Uvoz podataka")):
        return False
    busy = wx.BusyInfo(_("Uvoz podataka u toku…"), parent)
    try:
        def go() -> str:
            state.backups.create("pre-uvoza")
            return describe(state.transfer.import_merge(state.user, path))

        text = run_action(parent, go)
    finally:
        del busy
    if text is None:
        return False
    show_info(parent, _("Uvoz je završen.\n\n") + _(text), _("Uvoz podataka"))
    return True


def import_first_run(parent: wx.Window | None, state: AppState) -> bool:
    """Prvo pokretanje iz izvoza (npr. prelazak na novi računar). Vraća True ako je uvoz uspeo."""
    path = _choose_zip(parent)
    if path is None:
        return False
    prev = run_action(parent, lambda: state.transfer.inspect(path))
    if prev is None:
        return False
    if not confirm(parent, _summary(prev) + _("\n\nPreneti ove podatke u novu instalaciju programa?"),
                   _("Uvoz podataka")):
        return False
    result = run_action(parent, lambda: state.transfer.import_new(path))
    if result is None:
        return False
    show_info(parent, _("Podaci su preneti.\n\n") + _(describe(result)) +
              _("\n\nPrijavite se korisničkim imenom i lozinkom koje ste koristili u izvezenim podacima."))
    return True
