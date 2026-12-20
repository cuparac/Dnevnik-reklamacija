"""Nadogradnja Portable verzije iz ZIP fajla (ADR-027) – bez interneta, podaci se ne diraju.

Tok:
1. ``inspect_zip`` – proverava izabrani ZIP (i ZIP u ZIP-u, kako ga daje GitHub): paket mora imati
   ``PAKET.json`` iste platforme, verzija ne sme biti starija, putanje ne smeju izlaziti iz
   paketa, ograničena veličina.
2. Pozivalac napravi rezervnu kopiju podataka (``pre-nadogradnje``).
3. ``stage`` – raspakuje novu verziju pored trenutne (``<folder>.nadogradnja``).
4. ``start_finish`` – pokreće program iz nove verzije u režimu ``--dovrsi-nadogradnju``; trenutni
   program se zatim zatvara.
5. ``finish`` (nova verzija) – čeka da se stari program zatvori, stari folder preimenuje u
   ``<folder>.stara-…``, novu verziju kopira na mesto starog foldera i pokreće je. Ako nešto ne uspe,
   stari folder se vraća i pokreće se stara verzija.
6. ``cleanup`` (nova verzija, pri pokretanju) – briše privremeni i stari folder.

Folder podataka (``%LOCALAPPDATA%``/``Application Support``) se nigde ne dira; bazu, ako treba,
nadograđuje nova verzija pri pokretanju (uz svoju kopiju pre migracije).
"""

from __future__ import annotations

import io
import json
import logging
import os
import platform
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from reklamacije.core.errors import DomainError

log = logging.getLogger("reklamacije.update")

MANIFEST = "PAKET.json"
FORMAT = "dnevnik-reklamacija-paket"
APP = "DnevnikReklamacija"
MAX_ZIP = 600 * 1024 * 1024
MAX_UNPACKED = 1500 * 1024 * 1024
STAGING_SUFFIX = ".nadogradnja"
OLD_SUFFIX = ".stara-"
FINISH_ARG = "--dovrsi-nadogradnju"
CLEANUP_ARG = "--pocisti-nadogradnju"
FAILED_ARG = "--nadogradnja-nije-uspela"
BUSY_ARG = "--folder-zauzet"  # uz FAILED_ARG: Windows nije dozvolio zamenu foldera (npr. otvoren u Explorer-u)


class UpdateError(DomainError):
    """Nadogradnja nije moguća – poruka je za korisnika."""


@dataclass(frozen=True)
class PackageInfo:
    version: str
    target: str            # npr. Windows-ARM64, macOS-ARM64
    built_at: str          # ISO vreme izrade (UTC)
    commit: str
    exe: str               # putanja programa u paketu, relativno od korena paketa

    @staticmethod
    def parse(data: bytes) -> PackageInfo:
        try:
            d = json.loads(data.decode("utf-8"))
            if d.get("format") != FORMAT:
                raise ValueError
            info = PackageInfo(str(d["verzija"]), str(d["platforma"]), str(d.get("izradjeno", "")),
                               str(d.get("commit", "")), str(d["program"]))
        except (ValueError, KeyError, TypeError, UnicodeDecodeError):
            raise UpdateError("Paket nema ispravan opis (PAKET.json) – nije paket Dnevnika reklamacija.") from None
        if not _safe_relative(info.exe):
            raise UpdateError("Opis paketa nije ispravan.")
        return info

    def to_json(self) -> str:
        return json.dumps({"format": FORMAT, "verzija": self.version, "platforma": self.target,
                           "izradjeno": self.built_at, "commit": self.commit, "program": self.exe},
                          ensure_ascii=False, indent=2)

    def label(self) -> str:
        when = self.built_at[:16].replace("T", " ") if self.built_at else "?"
        return f"{self.version} (izrađeno {when}{', ' + self.commit[:7] if self.commit else ''})"


def target_name() -> str:
    m = platform.machine().lower()
    if sys.platform == "win32":
        if m in ("arm64", "aarch64"):
            return "Windows-ARM64"
        return "Windows-x64" if struct.calcsize("P") * 8 == 64 else "Windows-x86"
    if sys.platform == "darwin":
        return "macOS-ARM64" if m == "arm64" else "macOS-Intel"
    return f"{sys.platform}-{m}"


def _version_tuple(v: str) -> tuple[int, ...]:
    parts = []
    for p in v.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _safe_relative(name: str) -> bool:
    p = PurePosixPath(name.replace("\\", "/"))
    return bool(name) and not p.is_absolute() and ".." not in p.parts and ":" not in name


# ------------------------------------------------------------------ trenutna instalacija
def current_package(executable: str | None = None) -> tuple[Path, PackageInfo] | None:
    """Koren Portable paketa u kome program radi (folder sa ``PAKET.json``); None u razvoju."""
    if executable is None and not getattr(sys, "frozen", False):
        return None
    here = Path(executable or sys.executable).resolve()
    for folder in list(here.parents)[:6]:
        f = folder / MANIFEST
        if f.is_file():
            try:
                return folder, PackageInfo.parse(f.read_bytes())
            except UpdateError:
                return None
    return None


# ------------------------------------------------------------------ provera ZIP-a
@dataclass
class Candidate:
    info: PackageInfo
    zip_bytes: bytes       # ZIP sa paketom (unutrašnji, ako je bio ZIP u ZIP-u)
    root: str              # ime korenskog foldera u ZIP-u (npr. DnevnikReklamacija)
    newer: bool            # novija izrada od trenutne
    same: bool             # ista izrada kao trenutna


def inspect_zip(path: Path, current: PackageInfo | None, target: str | None = None) -> Candidate:
    target = target or target_name()
    if path.stat().st_size > MAX_ZIP:
        raise UpdateError("ZIP fajl je prevelik za paket programa.")
    data = path.read_bytes()
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = [n for n in z.namelist() if not n.endswith("/")]
        inner = [n for n in names if n.lower().endswith(".zip")]
        if len(names) == 1 and len(inner) == 1:  # GitHub artefakt: ZIP u ZIP-u
            info_entry = z.getinfo(inner[0])
            if info_entry.file_size > MAX_ZIP:
                raise UpdateError("ZIP fajl je prevelik za paket programa.")
            data = z.read(inner[0])
            z = zipfile.ZipFile(io.BytesIO(data))
        manifest = [n for n in z.namelist() if PurePosixPath(n).name == MANIFEST and len(PurePosixPath(n).parts) == 2]
        if len(manifest) != 1:
            raise UpdateError("U ZIP fajlu nije paket Dnevnika reklamacija (nema PAKET.json). Izaberite "
                              f"preuzeti fajl {APP}-{target}-Portable.zip.")
        root = PurePosixPath(manifest[0]).parts[0]
        total = 0
        for zi in z.infolist():
            if not _safe_relative(zi.filename) or PurePosixPath(zi.filename).parts[0] != root:
                raise UpdateError("ZIP fajl sadrži neispravne putanje – nadogradnja je odbijena.")
            total += zi.file_size
        if total > MAX_UNPACKED:
            raise UpdateError("Raspakovan paket bi bio prevelik.")
        info = PackageInfo.parse(z.read(manifest[0]))
        if f"{root}/{info.exe}" not in z.namelist():
            raise UpdateError("U paketu nema programa koji opis navodi.")
    except zipfile.BadZipFile:
        raise UpdateError("Fajl nije ispravan ZIP.") from None
    if info.target != target:
        raise UpdateError(f"Paket je za {info.target}, a ovaj računar traži {target}. Preuzmite "
                          f"{APP}-{target}-Portable.zip.")
    newer = same = False
    if current is not None:
        if _version_tuple(info.version) < _version_tuple(current.version):
            raise UpdateError(f"Paket ima stariju verziju ({info.version}) od trenutne ({current.version}). "
                              "Starija verzija ne može da otvori podatke koje je nova verzija već nadogradila.")
        key_new, key_cur = (_version_tuple(info.version), info.built_at), (_version_tuple(current.version),
                                                                            current.built_at)
        newer, same = key_new > key_cur, key_new == key_cur and info.commit == current.commit
    return Candidate(info, data, root, newer, same)


# ------------------------------------------------------------------ raspakivanje
def staging_dir(install_root: Path) -> Path:
    return install_root.with_name(install_root.name + STAGING_SUFFIX)


def stage(candidate: Candidate, install_root: Path) -> Path:
    """Raspakuje paket u ``<folder>.nadogradnja`` (pored trenutnog foldera). Vraća koren nove verzije."""
    dest = staging_dir(install_root)
    if dest.exists():
        shutil.rmtree(dest)
    try:
        dest.mkdir()
    except OSError as exc:
        raise UpdateError(f"Nova verzija ne može da se raspakuje pored programa ({install_root.parent}): "
                          "folder nije upisiv. Raspakujte ZIP ručno.") from exc
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "paket.zip"
        zpath.write_bytes(candidate.zip_bytes)
        if sys.platform == "darwin":
            # ditto čuva simboličke linkove i dozvole unutar .app paketa (zipfile ih gubi)
            subprocess.run(["ditto", "-x", "-k", str(zpath), str(dest)], check=True)
        else:
            with zipfile.ZipFile(zpath) as z:
                z.extractall(dest)
    root = dest / candidate.root
    if not (root / MANIFEST).is_file() or not (root / candidate.info.exe).is_file():
        shutil.rmtree(dest, ignore_errors=True)
        raise UpdateError("Raspakovan paket nije potpun – nadogradnja je prekinuta, ništa nije promenjeno.")
    return root


# ------------------------------------------------------------------ pokretanje
def launch(exe: Path, args: list[str], gui: bool = True) -> None:
    """Pokreće program odvojeno od trenutnog procesa (``gui`` = kao aplikaciju, na macOS-u preko ``open``).

    Radni folder novog procesa je folder programa koji se pokreće – nikad folder koji će se kasnije
    preimenovati (Windows ne dozvoljava preimenovanje foldera koji je nekom procesu radni folder).
    """
    if gui and sys.platform == "darwin" and ".app/Contents/MacOS/" in exe.as_posix():
        app = Path(exe.as_posix().split(".app/")[0] + ".app")
        subprocess.Popen(["open", "-n", str(app), "--args", *args], cwd=str(app.parent))  # noqa: S603,S607
        return
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        subprocess.Popen([str(exe), *args], creationflags=flags, close_fds=True, cwd=str(exe.parent))  # noqa: S603
    else:
        subprocess.Popen([str(exe), *args], start_new_session=True, close_fds=True, cwd=str(exe.parent))  # noqa: S603


def start_finish(new_root: Path, info: PackageInfo, install_root: Path) -> None:
    """Pomoćni proces iz nove verzije (bez prozora) koji menja foldere kada se ovaj program zatvori."""
    launch(new_root / info.exe, [FINISH_ARG, str(os.getpid()), str(install_root), str(new_root)], gui=False)


def _process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _retry(fn, what: str, seconds: float = 30.0) -> None:  # type: ignore[no-untyped-def]
    deadline = time.monotonic() + seconds
    while True:
        try:
            fn()
            return
        except OSError:
            if time.monotonic() > deadline:
                log.error("Nadogradnja: %s nije uspelo", what)
                raise
            time.sleep(0.5)  # antivirus ili Explorer kratko drže fajl


def finish(pid: int, install_root: Path, new_root: Path, wait_seconds: float = 60.0,
           relaunch: bool = True) -> Path:
    """Izvršava nova verzija: zamena foldera programa posle zatvaranja stare. Vraća stari folder."""
    if not new_root.resolve().parent.name.endswith(STAGING_SUFFIX) or \
            new_root.resolve().parent.parent != install_root.resolve().parent:
        raise UpdateError("Neispravne putanje nadogradnje.")
    deadline = time.monotonic() + wait_seconds
    while _process_alive(pid):
        if time.monotonic() > deadline:
            raise UpdateError("Stara verzija programa se nije zatvorila – nadogradnja nije urađena.")
        time.sleep(0.3)
    old = install_root.with_name(f"{install_root.name}{OLD_SUFFIX}{datetime.now():%Y%m%d-%H%M%S}")
    _retry(lambda: install_root.rename(old), "preimenovanje starog foldera")
    try:
        shutil.copytree(new_root, install_root, symlinks=True)
    except Exception:
        log.exception("Nadogradnja: kopiranje nove verzije nije uspelo – vraća se stara")
        shutil.rmtree(install_root, ignore_errors=True)
        _retry(lambda: old.rename(install_root), "vraćanje starog foldera")
        raise  # run_cli ponovo pokreće staru verziju sa porukom
    log.info("Nadogradnja: nova verzija na mestu stare (stari folder: %s)", old.name)
    if relaunch:
        info = PackageInfo.parse((install_root / MANIFEST).read_bytes())
        # PID pomoćnog procesa: nova verzija briše privremeni folder tek kad se on zatvori (na Windows-u
        # se folder sa pokrenutim programom ne može obrisati)
        launch(install_root / info.exe, [CLEANUP_ARG, str(new_root.parent), str(old), str(os.getpid())])
    return old


def cleanup(install_root: Path, paths: list[Path], wait_pid: int | None = None,
            wait_seconds: float = 120.0) -> None:
    """Briše privremeni i stari folder – samo foldere uz program sa očekivanim imenom.

    ``wait_pid`` = pomoćni proces nadogradnje koji radi iz privremenog foldera: prvo se čeka da se
    zatvori. Brisanje se ponavlja dok ne uspe (antivirus/Explorer kratko drže fajlove).
    """
    deadline = time.monotonic() + wait_seconds
    while wait_pid and _process_alive(wait_pid) and time.monotonic() < deadline:
        time.sleep(0.3)
    for p in paths:
        p = p.resolve()
        ok_name = p.name == install_root.name + STAGING_SUFFIX or p.name.startswith(install_root.name + OLD_SUFFIX)
        if p.parent != install_root.resolve().parent or not ok_name or not p.is_dir():
            continue
        while True:
            shutil.rmtree(p, ignore_errors=True)
            if not p.exists():
                break
            if time.monotonic() > deadline:
                log.warning("Nadogradnja: folder %s nije obrisan – briše se pri sledećem pokretanju", p.name)
                break
            time.sleep(1.0)


def cleanup_stale(install_root: Path, min_age_seconds: float = 600.0) -> None:
    """Pri običnom pokretanju: privremeni ili stari folder koji je zaostao od ranije nadogradnje."""
    parent = install_root.resolve().parent
    now = time.time()
    for p in parent.iterdir() if parent.is_dir() else []:
        name_ok = p.name == install_root.name + STAGING_SUFFIX or p.name.startswith(install_root.name + OLD_SUFFIX)
        try:
            old_enough = now - p.stat().st_mtime > min_age_seconds  # ne dirati nadogradnju koja je u toku
        except OSError:
            continue
        if name_ok and p.is_dir() and old_enough:
            cleanup(install_root, [p], wait_seconds=10.0)


def folder_busy(exc: BaseException) -> bool:
    """Windows odbija zamenu foldera dok ga drži drugi program (Explorer, antivirus, otvoren fajl)."""
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32)


def run_cli(args: list[str]) -> int | None:
    """Režimi nadogradnje iz komandne linije (bez GUI-ja); None = nije režim nadogradnje.

    Ako nadogradnja ne uspe, a stara verzija je na svom mestu, ona se ponovo pokreće sa porukom –
    korisnik nikad ne ostaje bez programa.
    """
    if FINISH_ARG not in args:
        return None
    i = args.index(FINISH_ARG)
    try:
        pid, install_root, new_root = int(args[i + 1]), Path(args[i + 2]), Path(args[i + 3])
    except (IndexError, ValueError):
        log.error("Nadogradnja: neispravni argumenti")
        return 1
    try:
        # Radni folder pomoćnog procesa ne sme biti u folderu programa (npr. nasleđen od stare verzije
        # pokrenute dvoklikom) – Windows tada odbija preimenovanje tog foldera.
        os.chdir(install_root.resolve().parent)
        finish(pid, install_root, new_root)
        return 0
    except Exception as exc:  # noqa: BLE001 – nema prozora; greška ide u dnevnik
        log.exception("Nadogradnja nije završena")
        try:
            if (install_root / MANIFEST).is_file():
                info = PackageInfo.parse((install_root / MANIFEST).read_bytes())
                launch(install_root / info.exe, [FAILED_ARG] + ([BUSY_ARG] if folder_busy(exc) else []))
        except Exception:  # noqa: BLE001
            log.exception("Nadogradnja: stara verzija nije ponovo pokrenuta")
        return 1
