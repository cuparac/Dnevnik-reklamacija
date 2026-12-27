"""Paketi servera nisu u okruženju u kome GitHub pravi Portable: fajl koji ih uvozi mora to da kaže proveri tipova.
Na računaru programera su instalirani, pa bi propust pao tek na GitHub-u (izmena 17)."""

import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
SERVER_ONLY = re.compile(r"^\s*(?:from|import) (?:fastapi|starlette|uvicorn|psycopg|cryptography|pgembed)\b", re.M)


def test_files_with_server_packages_are_marked():
    files = [f for d in ("src", "tests", "installers") for f in (ROOT / d).rglob("*.py")]
    users = [f for f in files if SERVER_ONLY.search(f.read_text(encoding="utf-8"))]
    assert users
    assert [str(f.relative_to(ROOT)) for f in users
            if not re.search(r"pyright: .*(?:reportMissingImports=false|ignore)", f.read_text(encoding="utf-8"))] == []
