"""Ulazna tačka desktop aplikacije.

    dnevnik-reklamacija              # GUI
    dnevnik-reklamacija --smoke-test [--report fajl.json]
                                     # provera bez GUI-ja (CI / provera builda)
    dnevnik-reklamacija --gui-smoke  # otvori prozor i zatvori ga posle 2 s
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
    from reklamacije.infrastructure.backups.sqlite_backup import backup_database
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

        report["wx"] = wx.version()
        ctx = bootstrap()
        report["data_root"] = str(ctx.paths.root)
        report["integrity"] = ctx.integrity
        report["free_gb"] = round(ctx.disk.free_gb, 2)
        with tempfile.TemporaryDirectory() as tmp:
            pdf = create_probe_pdf(Path(tmp) / "probni.pdf")
            xlsx = create_probe_xlsx(Path(tmp) / "probni.xlsx")
            report["pdf_bytes"] = pdf.stat().st_size
            report["xlsx_bytes"] = xlsx.stat().st_size
            bk = backup_database(ctx.paths.database_file, Path(tmp) / "bk")
            report["backup_ok"] = bk.exists()
        ctx.engine.dispose()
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


def main() -> int:
    args = sys.argv[1:]
    if "--smoke-test" in args:
        report = None
        if "--report" in args and args.index("--report") + 1 < len(args):
            report = Path(args[args.index("--report") + 1])
        return smoke_test(report)
    from reklamacije.apps.desktop.prototype_window import run

    return run(auto_close_ms=2000 if "--gui-smoke" in args else None)


if __name__ == "__main__":
    sys.exit(main())
