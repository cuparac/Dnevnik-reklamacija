# pyright: reportMissingImports=false
"""Novi server uz starije programe (zahtev vlasnika 24.12.2026): računari se ne nadograde uvek na vreme.

Kod svake ranije izmene od 3 vadi se iz istorije repozitorijuma i kao zaseban program radi sa sadašnjim serverom
(``old_client.py``). Preskače se bez istorije (npr. plitak klon na CI-ju). Obavezno pre svakog slanja izmene.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

pytest.importorskip("sqlcipher3")  # program na računaru; na Linux serveru (CI) nije instaliran

from reklamacije import __revision__  # noqa: E402
from reklamacije.core.security.permissions import Role, Scope  # noqa: E402
from reklamacije.core.services.org import EntityData, StoreData  # noqa: E402
from reklamacije.infrastructure.remote.connection import ServerConnection  # noqa: E402
from reklamacije.infrastructure.remote.http import HttpTransport  # noqa: E402

from .conftest import PASSWORD  # noqa: E402
from .test_desktop_server_mode import first_admin, live  # noqa: E402, F401 – fixture

ROOT = Path(__file__).resolve().parents[2]
INIT = "src/reklamacije/__init__.py"
OLDEST = 3


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, timeout=30).stdout


def old_revisions() -> dict[int, str]:
    """Izmena → poslednji commit te izmene (pre nego što je broj povećan)."""
    try:
        commits = git("log", "--format=%H", "--", INIT).decode().split()
        out: dict[int, str] = {}
        last = git("rev-parse", "HEAD").decode().strip()
        for c in commits:  # od najnovijeg
            m = re.search(r"__revision__ = (\d+)", git("show", f"{c}:{INIT}").decode())
            if m is None:
                break
            if OLDEST <= int(m[1]) < __revision__:
                out.setdefault(int(m[1]), last)
            last = git("rev-parse", f"{c}^").decode().strip()
        return out
    except (OSError, subprocess.SubprocessError):
        return {}


def test_older_programs_work_with_new_server(live, tmp_path):  # noqa: F811
    revisions = old_revisions()
    if not revisions:
        pytest.skip("nema istorije repozitorijuma")
    a = first_admin(live, tmp_path)
    entity = a.org.create_business_entity(a.ctx, EntityData(name="Primer d.o.o.", city="Beograd"))
    s1, s2 = (a.org.create_store(a.ctx, entity, StoreData(name=f"P{i}", code=f"P{i}")) for i in (1, 2))
    uid = a.users.create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    a.users.set_scopes(a.ctx, uid, [Scope(entity, s1, "B2C")])
    codes = {r: ServerConnection(HttpTransport(live.url)).register_device(
        a.conn.create_device_code(), f"Izmena {r}").device_token for r in revisions}

    def run(rev: int) -> tuple[int, int, str]:
        src = tmp_path / f"izmena{rev}"
        with tarfile.open(fileobj=io.BytesIO(git("archive", revisions[rev], "src"))) as tar:
            tar.extractall(src, filter="data")
        p = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("old_client.py")), live.url, codes[rev], str(entity), str(s1),
             str(s2), str(tmp_path / f"rad{rev}"), str(src)],
            env={**os.environ, "PYTHONPATH": str(src / "src"), "PROBA_LOZINKA": PASSWORD, "PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, encoding="utf-8", timeout=150)
        return rev, p.returncode, p.stdout + p.stderr[-1500:]

    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(run, sorted(revisions)))
    for rev, code, out in results:
        print(f"== izmena {rev} ({revisions[rev][:7]}): {'u redu' if code == 0 else 'GREŠKA'}, "
              f"{out.count('OK ')} radnji")
    bad = [f"izmena {rev}:\n" + "\n".join(x for x in out.splitlines() if not x.startswith("OK"))
           for rev, code, out in results if code]
    assert not bad, "\n\n".join(bad)
