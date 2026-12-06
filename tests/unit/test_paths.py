import os
import stat
import sys
from pathlib import Path

import pytest

from reklamacije.infrastructure import paths as P


def test_windows_location(monkeypatch, tmp_path):
    monkeypatch.delenv(P.ENV_OVERRIDE, raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert P.default_root() == tmp_path / "Local" / "MJ" / "DnevnikReklamacija"


def test_macos_location(monkeypatch):
    monkeypatch.delenv(P.ENV_OVERRIDE, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert P.default_root() == (
        Path.home() / "Library" / "Application Support" / "MJ" / "DnevnikReklamacija"
    )


def test_data_never_next_to_executable(monkeypatch):
    monkeypatch.delenv(P.ENV_OVERRIDE, raising=False)
    exe_dir = Path(sys.executable).resolve().parent
    assert exe_dir not in P.default_root().parents


def test_layout_created(app_paths):
    for d in app_paths.all_dirs():
        assert d.is_dir()
    assert app_paths.database_file.parent == app_paths.data / "database"
    assert app_paths.backups.parent == app_paths.root  # odvojeno od aktivne baze


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX dozvole")
def test_root_private_to_owner(app_paths):
    mode = stat.S_IMODE(os.stat(app_paths.root).st_mode)
    assert mode == 0o700


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="POSIX, ne-root")
def test_not_writable_raises_clear_error(tmp_path):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    try:
        with pytest.raises(P.DataLocationError, match="Nije moguće pristupiti"):
            P.ensure_layout(P.AppPaths(ro / "MJ" / "DnevnikReklamacija"))
    finally:
        ro.chmod(0o700)
