# PyInstaller spec servera (ADR-030) – Windows x64 (konzolni program, bez wxPython-a).
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parents[1]
SRC = ROOT / "src" / "reklamacije"

datas = []
fonts = SRC / "assets" / "fonts"
if fonts.exists():
    datas.append((str(fonts), "reklamacije/assets/fonts"))
for f in (SRC / "apps" / "server" / "telefon").iterdir():  # stranica za telefon (ADR-048)
    datas.append((str(f), "reklamacije/apps/server/telefon"))
# Alembic učitava migracije kao izvorne fajlove; serverska s0001 čita i lokalnu 0001 (uloge, rokovi).
for folder in (SRC / "infrastructure" / "server_db" / "migrations",
               SRC / "infrastructure" / "database" / "migrations"):
    for f in folder.rglob("*"):
        if f.is_file() and f.suffix in (".py", ".mako") and "__pycache__" not in f.parts:
            datas.append((str(f), str(Path("reklamacije") / f.parent.relative_to(SRC))))

a = Analysis(
    [str(Path(SPECPATH) / "launcher_server.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=collect_submodules("alembic") + collect_submodules("uvicorn")
    + ["psycopg_binary", "logging.config"],
    excludes=["tkinter", "numpy", "pytest", "wx", "sqlcipher3", "pypdfium2", "truststore"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="dnevnik-server", console=True,
          icon=str(SRC / "assets" / "icons" / "ikonica.ico"), target_arch=None)
coll = COLLECT(exe, a.binaries, a.datas, name="dnevnik-server")
