# PyInstaller spec – isti za svih 5 platformi; build se pokreće NATIVNO na
# svakoj ciljanoj arhitekturi (PyInstaller ne podržava cross-compile).
import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
APP = "DnevnikReklamacija"

datas = []
fonts = ROOT / "src" / "reklamacije" / "assets" / "fonts"
if fonts.exists():
    datas.append((str(fonts), "reklamacije/assets/fonts"))

a = Analysis(
    [str(Path(SPECPATH) / "launcher.py")],
    pathex=[str(ROOT / "src")],
    datas=datas,
    hiddenimports=[],
    excludes=["tkinter", "numpy", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP,
    console=False,
    target_arch=None,  # nativna arhitektura interpretera kojim se gradi
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP)
if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP}.app",
        bundle_identifier="rs.mj.dnevnikreklamacija",
        info_plist={
            "CFBundleDisplayName": "Dnevnik reklamacija",
            "CFBundleShortVersionString": "0.1.0",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
        },
    )
