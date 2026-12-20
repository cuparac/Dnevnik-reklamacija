"""Nadogradnja Portable verzije iz ZIP fajla (ADR-027)."""

import io
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from reklamacije.infrastructure import update
from reklamacije.infrastructure.update import PackageInfo, UpdateError

T = "Windows-x64"
EXE = "DnevnikReklamacija/DnevnikReklamacija.exe"


def info(version="0.2.0", built="2026-12-09T10:00:00Z", commit="b" * 40, target=T) -> PackageInfo:
    return PackageInfo(version, target, built, commit, EXE)


def make_zip(path: Path, pi: PackageInfo | None = None, extra: dict[str, bytes] | None = None,
             wrap: bool = False) -> Path:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        if pi is not None:
            z.writestr("DnevnikReklamacija/PAKET.json", pi.to_json())
            z.writestr(f"DnevnikReklamacija/{pi.exe}", b"program")
        z.writestr("DnevnikReklamacija/UPUTSTVO.txt", "nova verzija")
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    data = buf.getvalue()
    if wrap:  # GitHub artefakt: ZIP u ZIP-u
        outer = io.BytesIO()
        with zipfile.ZipFile(outer, "w") as z:
            z.writestr(f"DnevnikReklamacija-{T}-Portable.zip", data)
        data = outer.getvalue()
    path.write_bytes(data)
    return path


def test_inspect_accepts_newer_and_github_wrapped(tmp_path):
    cur = info("0.1.0", "2026-12-08T10:00:00Z", "a" * 40)
    c = update.inspect_zip(make_zip(tmp_path / "a.zip", info(), wrap=True), cur, T)
    assert c.newer and not c.same and c.root == "DnevnikReklamacija" and c.info.version == "0.2.0"
    same = update.inspect_zip(make_zip(tmp_path / "b.zip", cur), cur, T)
    assert same.same and not same.newer
    assert "0.2.0 (izrađeno 2026-12-09 10:00, bbbbbbb)" == c.info.label()


@pytest.mark.parametrize("case,match", [
    ("platforma", "Windows-ARM64"), ("starija", "stariju verziju"), ("bez_opisa", "PAKET.json"),
    ("putanja", "neispravne putanje"), ("nije_zip", "nije ispravan ZIP"),
])
def test_inspect_rejects(tmp_path, case, match):
    cur = info("0.2.0")
    p = tmp_path / "x.zip"
    if case == "platforma":
        make_zip(p, info(target="Windows-ARM64"))
    elif case == "starija":
        make_zip(p, info("0.1.9"))
    elif case == "bez_opisa":
        make_zip(p, None)
    elif case == "putanja":
        make_zip(p, info(), extra={"DnevnikReklamacija/../../zlo.txt": b"x"})
    else:
        p.write_bytes(b"nije zip")
    with pytest.raises(UpdateError, match=match):
        update.inspect_zip(p, cur, T)


def install(root: Path, pi: PackageInfo, text: str) -> None:
    (root / "DnevnikReklamacija").mkdir(parents=True)
    (root / "PAKET.json").write_text(pi.to_json(), encoding="utf-8")
    (root / EXE).write_bytes(b"stari program")
    (root / "UPUTSTVO.txt").write_text(text, encoding="utf-8")


def finished_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_stage_finish_cleanup_replace_program_folder(tmp_path):
    root = tmp_path / "Programi" / "DnevnikReklamacija"
    install(root, info("0.1.0"), "stara verzija")
    (root / "stari-fajl.txt").write_text("x")
    found = update.current_package(str(root / EXE))
    assert found is not None and found[0] == root and found[1].version == "0.1.0"
    cand = update.inspect_zip(make_zip(tmp_path / "n.zip", info()), found[1], T)
    new_root = update.stage(cand, root)
    assert new_root == tmp_path / "Programi" / "DnevnikReklamacija.nadogradnja" / "DnevnikReklamacija"
    assert (root / "UPUTSTVO.txt").read_text() == "stara verzija"  # pre zamene ništa se ne menja
    old = update.finish(finished_pid(), root, new_root, relaunch=False)
    assert (root / "UPUTSTVO.txt").read_text() == "nova verzija" and not (root / "stari-fajl.txt").exists()
    assert (old / "stari-fajl.txt").exists() and old.name.startswith("DnevnikReklamacija.stara-")
    unrelated = tmp_path / "Programi" / "Drugo"
    unrelated.mkdir()
    update.cleanup(root, [new_root.parent, old, unrelated, tmp_path / "Programi"])
    assert not new_root.parent.exists() and not old.exists() and unrelated.exists()
    assert sorted(p.name for p in (tmp_path / "Programi").iterdir()) == ["DnevnikReklamacija", "Drugo"]


def test_finish_restores_old_version_when_copy_fails(tmp_path, monkeypatch):
    root = tmp_path / "DnevnikReklamacija"
    install(root, info("0.1.0"), "stara verzija")
    new_root = update.stage(update.inspect_zip(make_zip(tmp_path / "n.zip", info()), None, T), root)

    def boom(*_a, **_k):
        raise OSError("disk pun")

    monkeypatch.setattr(update.shutil, "copytree", boom)
    with pytest.raises(OSError):
        update.finish(finished_pid(), root, new_root, relaunch=False)
    assert (root / "UPUTSTVO.txt").read_text() == "stara verzija"
    assert not list(tmp_path.glob("DnevnikReklamacija.stara-*"))


def test_finish_rejects_unexpected_paths(tmp_path):
    with pytest.raises(UpdateError):
        update.finish(finished_pid(), tmp_path / "A", tmp_path / "B" / "C", relaunch=False)


def test_not_a_portable_install_in_development():
    assert update.current_package() is None


def test_failed_update_relaunches_old_version(tmp_path, monkeypatch):
    """Ako zamena ne uspe, pomoćni proces ponovo pokreće staru verziju sa porukom (korisnik nije bez programa)."""
    root = tmp_path / "DnevnikReklamacija"
    install(root, info("0.1.0"), "stara verzija")
    new_root = update.stage(update.inspect_zip(make_zip(tmp_path / "n.zip", info()), None, T), root)
    launched = []
    monkeypatch.setattr(update, "launch", lambda exe, args, gui=True: launched.append((exe, args)))
    monkeypatch.setattr(update, "finish", lambda *a, **k: (_ for _ in ()).throw(OSError("zaključano")))
    monkeypatch.chdir(tmp_path)
    assert update.run_cli([update.FINISH_ARG, "1", str(root), str(new_root)]) == 1
    assert launched == [(root / EXE, [update.FAILED_ARG])]
    assert update.run_cli(["--nesto"]) is None and update.run_cli([update.FINISH_ARG, "x"]) == 1


def test_cleanup_waits_for_helper_and_removes_stale_leftovers(tmp_path, monkeypatch):
    """Privremeni folder se briše tek kad se pomoćni proces zatvori; zaostali se brišu pri pokretanju."""
    import os
    import time

    root = tmp_path / "DnevnikReklamacija"
    install(root, info("0.1.0"), "program")
    staging = tmp_path / "DnevnikReklamacija.nadogradnja"
    (staging / "x").mkdir(parents=True)
    alive = iter([True, True, False])
    monkeypatch.setattr(update, "_process_alive", lambda pid: next(alive))
    monkeypatch.setattr(update.time, "sleep", lambda s: None)
    update.cleanup(root, [staging], wait_pid=1234)
    assert not staging.exists()
    fresh = tmp_path / "DnevnikReklamacija.nadogradnja"
    fresh.mkdir()
    old = tmp_path / "DnevnikReklamacija.stara-20261209-120000"
    old.mkdir()
    other = tmp_path / "Nesto.nadogradnja"
    other.mkdir()
    long_ago = time.time() - 3600
    os.utime(old, (long_ago, long_ago))
    os.utime(other, (long_ago, long_ago))
    update.cleanup_stale(root)
    assert fresh.exists() and not old.exists() and other.exists() and root.exists()  # sveži = u toku


def test_failed_update_because_folder_is_open_says_so(tmp_path, monkeypatch):
    """Folder programa otvoren u Explorer-u (Windows: WinError 5): stara verzija dobija razlog za poruku."""
    root = tmp_path / "DnevnikReklamacija"
    install(root, info("0.1.0"), "stara verzija")
    new_root = update.stage(update.inspect_zip(make_zip(tmp_path / "n.zip", info()), None, T), root)
    launched = []
    monkeypatch.setattr(update, "launch", lambda exe, args, gui=True: launched.append((exe, args)))
    monkeypatch.setattr(update, "finish", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "Access is denied")))
    monkeypatch.chdir(tmp_path)
    assert update.run_cli([update.FINISH_ARG, "1", str(root), str(new_root)]) == 1
    assert launched == [(root / EXE, [update.FAILED_ARG, update.BUSY_ARG])]
    busy = OSError(13, "x")
    busy.winerror = 32  # type: ignore[attr-defined]  # fajl koristi drugi proces
    assert update.folder_busy(busy) and not update.folder_busy(OSError("disk"))
