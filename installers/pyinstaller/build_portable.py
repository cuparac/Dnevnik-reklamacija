"""Pravi Portable ZIP za arhitekturu na kojoj se pokreće.

    python installers/pyinstaller/build_portable.py

Izlaz: dist/DnevnikReklamacija-<Platforma>-Portable.zip
"""

from __future__ import annotations

import platform
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = "DnevnikReklamacija"

README = """Dnevnik reklamacija – Portable verzija {version} ({target})

Pokretanje: raspakujte arhivu i pokrenite {exe}.
Instalacija Python-a nije potrebna.

VAŽNO – gde su podaci:
Podaci se NE čuvaju u ovom folderu, već u sistemskom folderu korisnika:
  Windows: %LOCALAPPDATA%\\MJ\\DnevnikReklamacija
  macOS:   ~/Library/Application Support/MJ/DnevnikReklamacija
Ovaj folder možete premestiti, zameniti novom verzijom ili obrisati –
baza, dokumenti i prilozi ostaju sačuvani.

Nadogradnja: u programu Podešavanja → Program → Nadogradi iz ZIP fajla…
(ili ručno: zamenite ovaj folder novom verzijom). PAKET.json opisuje ovaj paket – ne menjajte ga.

Uputstvo (prvo pokretanje, rezervne kopije i vraćanje, nadogradnja): UPUTSTVO.txt
Format šablona izgleda dokumenata: SABLON-DOKUMENATA.txt
Licence komponenti otvorenog koda: THIRD-PARTY-NOTICES.txt
"""


def target_name() -> str:
    m = platform.machine().lower()
    bits = struct.calcsize("P") * 8
    if sys.platform == "win32":
        if m in ("arm64", "aarch64"):
            return "Windows-ARM64"
        return "Windows-x64" if bits == 64 else "Windows-x86"
    if sys.platform == "darwin":
        return "macOS-ARM64" if m == "arm64" else "macOS-Intel"
    raise SystemExit("Nepodržana platforma za Portable build.")


def write_manifest(portable: Path, version: str, target: str, exe: str) -> None:
    """PAKET.json – opis paketa za nadogradnju iz programa (ADR-027)."""
    import os
    from datetime import UTC, datetime

    from reklamacije.infrastructure.update import PackageInfo

    commit = os.environ.get("GITHUB_SHA", "")
    if not commit:
        try:
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                                    check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            commit = ""
    if not (portable / exe).is_file():
        raise SystemExit(f"Program nije na očekivanom mestu u paketu: {exe}")
    info = PackageInfo(version, target, datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), commit, exe)
    (portable / "PAKET.json").write_text(info.to_json(), encoding="utf-8")


def main() -> None:
    from reklamacije import __version__

    target = target_name()
    work, dist = ROOT / "build" / target, ROOT / "dist" / target
    shutil.rmtree(dist, ignore_errors=True)
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
         "--workpath", str(work), "--distpath", str(dist),
         str(ROOT / "installers" / "pyinstaller" / "dnevnik.spec")],
        check=True,
    )
    if sys.platform == "darwin":
        payload, exe = dist / f"{APP}.app", f"{APP}.app"
        shutil.rmtree(dist / APP, ignore_errors=True)  # ostaje samo .app
    else:
        payload, exe = dist / APP, f"{APP}.exe"
    portable = dist / "portable" / APP
    portable.mkdir(parents=True)
    shutil.move(str(payload), portable / payload.name)
    (portable / "README.txt").write_text(
        README.format(version=__version__, target=target, exe=exe), encoding="utf-8"
    )
    write_manifest(portable, __version__, target, f"{APP}/{APP}.exe" if sys.platform == "win32"
                   else f"{APP}.app/Contents/MacOS/{APP}")
    shutil.copyfile(ROOT / "docs" / "KORISNICKO-UPUTSTVO.md", portable / "UPUTSTVO.txt")
    shutil.copyfile(ROOT / "docs" / "documents" / "SABLON-DOKUMENATA.md", portable / "SABLON-DOKUMENATA.txt")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from third_party import write_notices

    write_notices(portable)  # licence svih komponenti u paketu
    zpath = ROOT / "dist" / f"{APP}-{target}-Portable.zip"
    zpath.unlink(missing_ok=True)
    if sys.platform == "darwin":
        # ditto čuva simboličke linkove i atribute .app paketa
        subprocess.run(["ditto", "-c", "-k", "--keepParent", str(portable), str(zpath)], check=True)
    else:
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for f in portable.rglob("*"):
                z.write(f, f.relative_to(portable.parent))
    print(f"\nGotovo: {zpath}")


if __name__ == "__main__":
    main()
