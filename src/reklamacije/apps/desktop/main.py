"""Ulazna tačka desktop aplikacije.

    dnevnik-reklamacija              # GUI
    dnevnik-reklamacija --smoke-test [--report fajl.json]
                                     # provera bez GUI-ja (CI / provera builda)
    dnevnik-reklamacija --gui-smoke [--seconds N] [--izgled sistemski|svetli|tamni]
                                     # privremeni podaci, prozor se zatvara posle N s (2)
    --dovrsi-nadogradnju / --pocisti-nadogradnju  # interno: nadogradnja iz ZIP-a (ADR-027)
"""

from __future__ import annotations

import json
import platform
import struct
import sys
import tempfile
from pathlib import Path


def smoke_test(report_file: Path | None = None) -> int:
    from reklamacije import __version__
    from reklamacije.apps.desktop.bootstrap import bootstrap
    from reklamacije.infrastructure.documents.excel_probe import create_probe_xlsx
    from reklamacije.infrastructure.documents.pdf_probe import create_probe_pdf

    report: dict[str, object] = {
        "version": __version__,
        "python": platform.python_version(),
        "machine": platform.machine(),
        "pointer_bits": struct.calcsize("P") * 8,
        "platform": platform.platform(),
        "frozen": bool(getattr(sys, "frozen", False)),
    }
    try:
        import wx

        from reklamacije.infrastructure.backups.service import BackupService
        from reklamacije.infrastructure.database.datastore import DataStore
        from reklamacije.infrastructure.paths import AppPaths, ensure_layout
        from reklamacije.infrastructure.security.keystore import MemoryKeyStore

        report["wx"] = wx.version()
        ctx = bootstrap(keystore=MemoryKeyStore())  # stvarna lokacija mora biti upisiva
        report["data_root"] = str(ctx.paths.root)
        report["data_state"] = ctx.state.value
        report["free_gb"] = round(ctx.disk.free_gb, 2)
        with tempfile.TemporaryDirectory() as tmp:
            # Baza se proverava u privremenom folderu: smoke test ne dira korisničke podatke
            # ni sistemsko skladište ključeva.
            store = DataStore(ensure_layout(AppPaths(Path(tmp) / "data")), MemoryKeyStore())
            store.create_new()
            report["encrypted"] = not store.db_file.read_bytes()[:16].startswith(b"SQLite format")
            bk = BackupService(store).create("rucno")
            report["backup_ok"] = not BackupService(store).verify(bk.folder)
            store.close()
            pdf = create_probe_pdf(Path(tmp) / "probni.pdf")
            xlsx = create_probe_xlsx(Path(tmp) / "probni.xlsx")
            report["pdf_bytes"] = pdf.stat().st_size
            report["xlsx_bytes"] = xlsx.stat().st_size
        if not (report["encrypted"] and report["backup_ok"]):
            raise RuntimeError("Provera baze ili rezervne kopije nije uspela.")
        report["result"] = "OK"
        code = 0
    except Exception as exc:  # noqa: BLE001 – smoke test prijavljuje sve
        report["result"] = f"GREŠKA: {type(exc).__name__}: {exc}"
        code = 1
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if report_file:
        report_file.write_text(text, encoding="utf-8")
    if sys.stdout is not None:  # u Windows GUI build-u (bez konzole) stdout je None
        print(text)
    return code


def finish_update(args: list[str]) -> int | None:
    """Pomoćni režim nove verzije pri nadogradnji iz ZIP-a (bez prozora, ADR-027)."""
    from reklamacije.infrastructure import update

    if update.FINISH_ARG not in args:
        return None
    try:
        from reklamacije.apps.desktop.bootstrap import setup_logging
        from reklamacije.infrastructure.paths import ensure_layout

        setup_logging(ensure_layout())
    except Exception:  # noqa: BLE001,S110 – nadogradnja radi i bez dnevnika
        pass
    return update.run_cli(args)


def main() -> int:
    args = sys.argv[1:]
    finished = finish_update(args)
    if finished is not None:
        return finished
    if "--smoke-test" in args:
        report = None
        if "--report" in args and args.index("--report") + 1 < len(args):
            report = Path(args[args.index("--report") + 1])
        return smoke_test(report)
    from reklamacije.apps.desktop.app import run

    if "--gui-smoke" in args:
        seconds = 2
        if "--seconds" in args and args.index("--seconds") + 1 < len(args):
            seconds = max(1, min(3600, int(args[args.index("--seconds") + 1])))
        appearance = None
        if "--izgled" in args and args.index("--izgled") + 1 < len(args):
            appearance = args[args.index("--izgled") + 1]  # sistemski | svetli | tamni
        return run(auto_close_ms=seconds * 1000, appearance=appearance)
    return _exit_now(run())


def _exit_now(code: int) -> int:
    """Kraj programa posle zatvaranja prozora i baze: proces se završava odmah, i ako neka pozadinska
    radnja (sinhronizacija, preuzimanje) još čeka na mrežu – inače bi program ostao u procesima, a
    nadogradnja iz ZIP-a čeka da se stara verzija zatvori."""
    import logging
    import os

    logging.shutdown()
    if sys.stdout is not None:
        sys.stdout.flush()
    os._exit(code)


if __name__ == "__main__":
    sys.exit(main())
