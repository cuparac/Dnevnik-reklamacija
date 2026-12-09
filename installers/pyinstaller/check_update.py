"""CI/ručna provera: nadogradnja iz ZIP-a na zamrznutom paketu (ADR-027).

    python installers/pyinstaller/check_update.py dist/DnevnikReklamacija-<Platforma>-Portable.zip

Raspakuje paket kao „staru“ instalaciju, pokrene je (drži svoje fajlove otvorene, kao pravi korisnik),
pa nadogradi istim paketom: pomoćni proces iz nove verzije čeka da se stara zatvori, menja foldere i
pokreće novu verziju, koja briše privremeni i stari folder. Podaci idu u privremeni folder.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from reklamacije.infrastructure import update

OLD_BUILD = "2000-01-01T00:00:00Z"


def main() -> int:
    # Windows konzola u CI-ju koristi cp1252 – bez ovoga ispis „đ“ iz dnevnika ruši proveru
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    zip_path = Path(sys.argv[1]).resolve()
    work = Path(tempfile.mkdtemp(prefix="dr-nadogradnja-")).resolve()
    inst = work / "inst"
    if sys.platform == "darwin":
        subprocess.run(["ditto", "-x", "-k", str(zip_path), str(inst)], check=True)
    else:
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(inst)
    root = inst / "DnevnikReklamacija"
    manifest = json.loads((root / "PAKET.json").read_text("utf-8"))
    manifest["izradjeno"] = OLD_BUILD  # „stara“ izrada
    (root / "PAKET.json").write_text(json.dumps(manifest), "utf-8")
    (root / "STARA-VERZIJA.txt").write_text("x", "utf-8")
    current = update.current_package(str(root / manifest["program"]))
    assert current is not None and current[0] == root, current
    cand = update.inspect_zip(zip_path, current[1])
    assert cand.newer, "paket bi trebalo da je noviji od „stare“ instalacije"
    new_root = update.stage(cand, root)
    env = dict(os.environ, DNEVNIK_DATA_ROOT=str(work / "data"))
    exe_dir = str((root / manifest["program"]).parent)
    # Kao u stvarnosti (dvoklik na program): radni folder stare verzije je u folderu programa, a pomoćni
    # proces ga nasleđuje – nadogradnja mora da uspe i tada (na Windows-u ne sme ostati zaključan folder).
    old = subprocess.Popen([str(root / manifest["program"]), "--gui-smoke", "--seconds", "8"], env=env, cwd=exe_dir)
    time.sleep(3)
    subprocess.Popen([str(new_root / cand.info.exe), update.FINISH_ARG, str(old.pid), str(root), str(new_root)],
                     env=env, cwd=exe_dir)
    old.wait()
    ok = False
    deadline = time.time() + 180
    while time.time() < deadline:
        time.sleep(2)
        siblings = sorted(p.name for p in inst.iterdir())
        info = json.loads((root / "PAKET.json").read_text("utf-8")) if (root / "PAKET.json").exists() else {}
        if siblings == ["DnevnikReklamacija"] and info.get("izradjeno") not in (None, OLD_BUILD) \
                and not (root / "STARA-VERZIJA.txt").exists():
            ok = True
            break
    print("folderi:", sorted(p.name for p in inst.iterdir()))
    log = work / "data" / "Logs" / "dnevnik.log"
    if log.exists():
        print("".join(line for line in log.read_text("utf-8").splitlines(True) if "update" in line or "gui" in line))
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "DnevnikReklamacija.exe"], capture_output=True)
    else:
        subprocess.run(["pkill", "-f", str(root)], capture_output=True)
    print("NADOGRADNJA OK" if ok else "NADOGRADNJA NIJE USPELA")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
