"""Ulazna tačka zamrznutog servera (PyInstaller, ADR-030)."""

import sys

from reklamacije.apps.server.cli import main

if __name__ == "__main__":
    # izlaz preusmeren u log (Planer zadataka): UTF-8, ne kodna strana sistema
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and not stream.isatty() and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    sys.exit(main())
