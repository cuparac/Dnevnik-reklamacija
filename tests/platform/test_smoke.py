import json
import subprocess
import sys

import pytest


def test_smoke_cli(data_root):
    import os

    out = subprocess.run(
        [sys.executable, "-m", "reklamacije.apps.desktop.main", "--smoke-test"],
        capture_output=True, text=True, timeout=120, env=os.environ.copy(),
    )
    report = json.loads(out.stdout)
    assert out.returncode == 0, report
    assert report["result"] == "OK"
    assert report["data_root"] == str(data_root)


def test_smoke_report_file(data_root, tmp_path):
    import os

    rep = tmp_path / "smoke.json"
    out = subprocess.run(
        [sys.executable, "-m", "reklamacije.apps.desktop.main", "--smoke-test", "--report", str(rep)],
        capture_output=True, text=True, timeout=120, env=os.environ.copy(),
    )
    assert out.returncode == 0
    assert json.loads(rep.read_text(encoding="utf-8"))["result"] == "OK"


@pytest.mark.parametrize("appearance", ["svetli", "tamni"])
def test_gui_smoke(data_root, appearance):
    """Otvara glavni prozor sa primerom podataka, prolazi kroz sve stranice, B2B i detalj reklamacije.

    Treba ekran (macOS/Windows); na Linux CI bez ekrana se preskače.
    """
    import os

    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("nema ekrana")
    out = subprocess.run(
        [sys.executable, "-m", "reklamacije.apps.desktop.main", "--gui-smoke", "--seconds", "2",
         "--izgled", appearance],
        capture_output=True, text=True, timeout=120, env=os.environ.copy(),
    )
    assert out.returncode == 0, out.stderr[-2000:]
