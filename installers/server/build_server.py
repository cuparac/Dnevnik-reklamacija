"""Paketi servera za instalaciju u firmi (ADR-030).

    python installers/server/build_server.py           # zamrznut server (PyInstaller) za ovu platformu
    python installers/server/build_server.py --linux   # paket za Docker Compose (bilo koja platforma)

Izlaz:
* ``dist/DnevnikServer-Windows-x64.zip`` – ``dnevnik-server.exe`` + instalacione skripte (gradi se na
  Windows-u x64; na drugim platformama se pravi paket te platforme samo radi provere zamrzavanja);
* ``dist/DnevnikServer-Linux.tar.gz`` – Dockerfile, compose.yaml, instaliraj.sh i izvorni kod servera
  sa ``uv.lock`` (slika se gradi na računaru firme – ništa se ne objavljuje u registru slika).

Zahteva instaliranu grupu ``server`` (``uv sync --group server``).
"""

from __future__ import annotations

import platform
import shutil
import struct
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
NAME = "DnevnikServer"
GUIDE = ROOT / "docs" / "installation" / "UPUTSTVO-SERVER.md"


def _target() -> str:
    m = platform.machine().lower()
    if sys.platform == "win32":
        if m in ("arm64", "aarch64") or struct.calcsize("P") * 8 != 64:
            raise SystemExit("Server na Windows-u se gradi samo za x64 (ADR-030).")
        return "Windows-x64"
    return f"{platform.system()}-{m}"


def _server_packages() -> list[str]:
    groups = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["dependency-groups"]
    names = [req.split("==")[0].split("[")[0] for req in groups["server"]]
    return names + (["psycopg-binary"] if "psycopg" in names else [])


def _common_files(dest: Path, frozen: bool) -> None:
    from reklamacije import __version__

    shutil.copyfile(GUIDE, dest / "UPUTSTVO-SERVER.txt")
    sys.path.insert(0, str(ROOT / "installers" / "pyinstaller"))
    from third_party import write_notices  # pyright: ignore[reportMissingImports]  (installers/pyinstaller)

    write_notices(dest, _server_packages(), "Dnevnik reklamacija – server", build_tools=frozen)
    (dest / "VERZIJA.txt").write_text(f"Dnevnik reklamacija – server {__version__}\n", encoding="utf-8")


def build_frozen() -> Path:
    target = _target()
    work, dist = ROOT / "build" / f"server-{target}", ROOT / "dist" / f"server-{target}"
    shutil.rmtree(dist, ignore_errors=True)
    subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--workpath", str(work),
                    "--distpath", str(dist), str(HERE / "dnevnik-server.spec")], check=True)
    pkg = dist / "paket" / NAME
    pkg.mkdir(parents=True)
    shutil.move(str(dist / "dnevnik-server"), pkg / "dnevnik-server")
    for f in ("instaliraj.ps1", "zadatak.ps1"):
        # UTF-8 sa BOM: Windows PowerShell 5.1 inače čita skriptu u kodnoj strani sistema (š, č, ž)
        text = (HERE / "windows" / f).read_text(encoding="utf-8")
        (pkg / f).write_text(text, encoding="utf-8-sig", newline="\r\n")
    _common_files(pkg, frozen=True)
    out = ROOT / "dist" / f"{NAME}-{target}.zip"
    out.unlink(missing_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(pkg.rglob("*")):
            z.write(f, f.relative_to(pkg.parent))
    return out


def _skip(path: Path) -> bool:
    return "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")


def build_linux() -> Path:
    stage = ROOT / "build" / "server-linux" / NAME
    shutil.rmtree(stage.parent, ignore_errors=True)
    app = stage / "app"
    app.mkdir(parents=True)
    for f in ("Dockerfile", "compose.yaml", "instaliraj.sh", "nadogradi.sh", "telefon.sh", "Caddyfile"):
        shutil.copyfile(HERE / "linux" / f, stage / f)
    for f in ("pyproject.toml", "uv.lock"):
        shutil.copyfile(ROOT / f, app / f)
    shutil.copytree(ROOT / "src" / "reklamacije", app / "src" / "reklamacije",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _common_files(stage, frozen=False)
    out = ROOT / "dist" / f"{NAME}-Linux.tar.gz"
    out.parent.mkdir(exist_ok=True)
    out.unlink(missing_ok=True)

    def norm(info: tarfile.TarInfo) -> tarfile.TarInfo:
        info.uid = info.gid = 0
        info.uname = info.gname = "root"
        if info.isfile():
            info.mode = 0o755 if info.name.endswith(".sh") else 0o644
        return info

    with tarfile.open(out, "w:gz") as tar:
        for f in sorted(stage.rglob("*")):
            if not _skip(f):
                tar.add(f, f.relative_to(stage.parent).as_posix(), recursive=False, filter=norm)
    return out


if __name__ == "__main__":
    result = build_linux() if "--linux" in sys.argv[1:] else build_frozen()
    print(f"\nGotovo: {result}")
