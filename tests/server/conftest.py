"""Testovi servera na pravom PostgreSQL-u (pgembed, u okruženju projekta – ADR-028).

Preskaču se ako serverske grupe nisu instalirane (``uv sync --group server --group server-dev``).
Svaki test dobija svoju praznu bazu sa svim serverskim migracijama.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import pytest

pgembed = pytest.importorskip("pgembed")
pytest.importorskip("psycopg")
pytest.importorskip("fastapi")

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from reklamacije.infrastructure.server_db.migrate import upgrade  # noqa: E402
from reklamacije.infrastructure.server_db.store import PostgresStore, app_url  # noqa: E402

PASSWORD = "Probna-lozinka-2026"


@pytest.fixture(scope="session")
def pg_uri(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    srv = pgembed.get_server(tmp_path_factory.mktemp("pg") / "data", cleanup_mode="stop")
    try:
        yield srv.get_uri()
    finally:
        srv.cleanup()


@dataclass
class ServerDb:
    url: str            # sistemska veza (vlasnik šeme)
    system: PostgresStore
    data: PostgresStore  # uloga dnevnik_app, RLS


@pytest.fixture
def server_db(pg_uri: str) -> Iterator[ServerDb]:
    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine("postgresql+psycopg://" + pg_uri.removeprefix("postgresql://"),
                          isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(pg_uri).set(database=name).render_as_string(hide_password=False)
    system = PostgresStore(url, rls=False, attachment_key=os.urandom(32))
    upgrade(system.engine)
    data = PostgresStore(app_url(url), rls=True)
    try:
        yield ServerDb(url, system, data)
    finally:
        system.dispose()
        data.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()
