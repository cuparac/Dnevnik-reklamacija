import json
import subprocess
import sys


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
