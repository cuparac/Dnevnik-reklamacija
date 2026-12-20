"""Nadogradnja programa iz prozora: iz ZIP-a (ADR-027) i preko interneta (ADR-031).

Isti tok na dva mesta: Podešavanja → Program (administrator firme; zapis u evidenciji i kopija
``pre-nadogradnje``) i prijava na server kada server traži noviju verziju programa (bez prijave nema
evidencije ni kopije – podaci su na serveru; prihvata se samo izdanje koje je CI napravio posle odobrenja vlasnika).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import wx

from reklamacije import __version__
from reklamacije.apps.desktop import preferences
from reklamacije.apps.desktop.i18n import _
from reklamacije.apps.desktop.widgets import confirm, run_action, show_info
from reklamacije.infrastructure import online_update, update

log = logging.getLogger("reklamacije.gui")

Prepare = Callable[[update.PackageInfo, update.PackageInfo], None]  # (instalirana, nova) – pre zamene
Launch = Callable[[Callable[[], None]], None]  # kako se pokreće zamena (posle zatvaranja programa)


def install(parent: wx.Window | None, cand: update.Candidate, info: update.PackageInfo, install_root: Path,
            prepare: Prepare, launch: Launch) -> bool:
    """Potvrda, priprema (evidencija/kopija), raspakivanje pored programa i zamena po zatvaranju."""
    note = (_("\n\nPAŽNJA: to je ista izrada koja je već instalirana.") if cand.same else
            "" if cand.newer else _("\n\nPAŽNJA: paket nije noviji od instalirane verzije."))
    if not confirm(parent, _(f"Instalirana verzija: {info.label()}\nNova verzija: {cand.info.label()}{note}\n\n"
                             "Program će se zatvoriti, zameniti svoje fajlove i ponovo pokrenuti. Podaci se ne "
                             "brišu.\n\nPre toga zatvorite prozore File Explorer-a u kojima je otvoren folder "
                             "programa – inače Windows ne dozvoljava zamenu. Nastaviti?")):
        return False

    def stage() -> Path:
        prepare(info, cand.info)
        return update.stage(cand, install_root)

    new_root = run_action(parent, stage)
    if new_root is None:
        return False
    launch(lambda: update.start_finish(new_root, cand.info, install_root))
    return True


def check_online(parent: wx.Window | None, config_dir: Path, temp_folder: Path, prepare: Prepare, launch: Launch,
                 intro: str = "") -> bool:
    """Provera poslednjeg objavljenog izdanja, preuzimanje i nadogradnja. True – zamena je pokrenuta."""
    current = update.current_package()
    version = current[1].version if current else __version__
    target = current[1].target if current else update.target_name()
    busy_text = _("Proveravam da li postoji novija verzija…")
    with wx.BusyInfo(busy_text, parent) if parent is not None else wx.BusyInfo(busy_text):
        found = run_action(parent, lambda: (online_update.check(version, target),))
    enabled, _last = preferences.load_update_check(config_dir)
    preferences.save_update_check(config_dir, enabled, datetime.now(UTC).isoformat())
    if found is None:  # greška – poruku je prikazao run_action
        return False
    offer = found[0]
    if offer is None:
        show_info(parent, intro + _(f"Imate najnoviju objavljenu verziju programa ({version})."))
        return False
    notes = f"\n\n{offer.notes[:800]}" if offer.notes else ""
    if current is None:
        show_info(parent, _(f"Dostupna je verzija {offer.version} (objavljena {offer.published}).{notes}\n\n"
                            "Ovo je razvojno pokretanje – nadogradnja iz programa radi samo u Portable verziji."))
        return False
    if not confirm(parent, intro + _(f"Dostupna je nova verzija {offer.version} (objavljena {offer.published}), "
                                     f"objavljena od vlasnika programa.{notes}\n\n"
                                     f"Preuzeti je ({offer.file.size / 1048576:.0f} MB) i instalirati?")):
        return False
    install_root, info = current
    dlg = wx.ProgressDialog(_("Preuzimanje nove verzije"), _(f"Preuzimam verziju {offer.version}…"),
                            maximum=1000, parent=parent,
                            style=wx.PD_APP_MODAL | wx.PD_CAN_ABORT | wx.PD_AUTO_HIDE | wx.PD_ELAPSED_TIME)

    def progress(done: int, total: int) -> bool:
        keep, _skip = dlg.Update(min(999, done * 1000 // max(total, 1)),
                                 _(f"Preuzeto {done / 1048576:.1f} od {total / 1048576:.1f} MB"))
        return bool(keep)

    try:
        path = run_action(parent, lambda: online_update.download(offer, temp_folder, progress))
    finally:
        dlg.Destroy()
    if path is None:
        return False
    try:
        cand = run_action(parent, lambda: update.inspect_zip(path, info))
    finally:
        path.unlink(missing_ok=True)  # paket je u memoriji (Candidate), fajl više ne treba
    return cand is not None and install(parent, cand, info, install_root, prepare, launch)


def required_by_server(message: str, config_dir: Path, temp_folder: Path) -> bool:
    """Server odbija ovu verziju programa: poruka i ponuda nadogradnje (bez prijave). True – zamena je
    pokrenuta i program treba da se zatvori."""
    if not confirm(None, _(f"{message}\n\nProveriti nadogradnju preko interneta sada?")):
        return False

    def prepare(old: update.PackageInfo, new: update.PackageInfo) -> None:
        log.info("Nadogradnja programa jer je server traži: %s → %s", old.label(), new.label())

    return check_online(None, config_dir, temp_folder, prepare, lambda start: start())
