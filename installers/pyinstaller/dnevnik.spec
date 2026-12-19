# PyInstaller spec – isti za svih 5 platformi; build se pokreće NATIVNO na
# svakoj ciljanoj arhitekturi (PyInstaller ne podržava cross-compile).
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
APP = "DnevnikReklamacija"
# verzija iz koda (pyproject.toml mora biti ista – test; postupak: docs/installation/IZDANJE-PROGRAMA.md)
VERSION = re.search(r'__version__ = "([^"]+)"', (ROOT / "src" / "reklamacije" / "__init__.py").read_text(encoding="utf-8")).group(1)

datas = []
fonts = ROOT / "src" / "reklamacije" / "assets" / "fonts"
if fonts.exists():
    datas.append((str(fonts), "reklamacije/assets/fonts"))
icons = ROOT / "src" / "reklamacije" / "assets" / "icons"
for name in ("ikonica.png", "ikonica.ico"):  # ikonica prozora (ADR-023)
    datas.append((str(icons / name), "reklamacije/assets/icons"))
manuals = ROOT / "docs" / "uputstva"  # meni „Pomoć“ (ADR-043)
datas += [(str(f), "reklamacije/assets/uputstva") for f in manuals.glob("*.md")]
datas.append((str(manuals / "slike"), "reklamacije/assets/uputstva/slike"))
# Alembic učitava env.py i migracije kao izvorne fajlove – moraju biti u paketu kao podaci.
migrations = ROOT / "src" / "reklamacije" / "infrastructure" / "database" / "migrations"
for f in migrations.rglob("*"):
    if f.is_file() and f.suffix in (".py", ".mako") and "__pycache__" not in f.parts:
        datas.append((str(f), str(Path("reklamacije/infrastructure/database/migrations")
                                  / f.parent.relative_to(migrations))))

a = Analysis(
    [str(Path(SPECPATH) / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=collect_submodules("alembic") + ["sqlcipher3.dbapi2", "logging.config"],
    excludes=["tkinter", "numpy", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP,
    console=False,
    icon=str(icons / "ikonica.ico"),  # Windows: ikonica .exe fajla
    target_arch=None,  # nativna arhitektura interpretera kojim se gradi
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP}.app",
        bundle_identifier="rs.mj.dnevnikreklamacija",
        icon=str(icons / "ikonica.icns"),
        info_plist={
            "CFBundleDisplayName": "Dnevnik reklamacija",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "13.0",  # pypdfium2 (pdfium) zahteva macOS 13 – ADR-022
        },
    )
