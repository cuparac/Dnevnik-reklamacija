from pathlib import Path

import pytest

from reklamacije.infrastructure.paths import ENV_OVERRIDE, AppPaths


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "MJ" / "DnevnikReklamacija"
    monkeypatch.setenv(ENV_OVERRIDE, str(root))
    return root


@pytest.fixture
def app_paths(data_root: Path) -> AppPaths:
    from reklamacije.infrastructure.paths import ensure_layout

    return ensure_layout(AppPaths(data_root))


# ---------------------------------------------------------------- Faza 2: baza i servisi
import os  # noqa: E402
import uuid  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

PASSWORD = "Probna-lozinka-2026"


class FakeClock:
    """Kontrolisano vreme za testove rokova i zaključavanja."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock(datetime(2026, 12, 7, 9, 0, tzinfo=UTC))


@pytest.fixture
def keystore():
    from reklamacije.infrastructure.security.keystore import MemoryKeyStore

    return MemoryKeyStore()


def pytest_addoption(parser):
    parser.addoption("--pg", action="store_true",
                     help="servisi nad PostgreSQL-om servera (pgembed; ADR-028) umesto lokalne SQLite baze")
    parser.addoption("--api", action="store_true",
                     help="kao --pg, a servisi firme se pozivaju preko API-ja servera (RLS, uloga aplikacije)")


def _server_mode(config) -> bool:
    return bool(config.getoption("--pg") or config.getoption("--api"))


def pytest_collection_modifyitems(config, items):
    if not _server_mode(config):
        return
    skip = pytest.mark.skip(reason="samo lokalna SQLite baza (fajlovi baze, rezervne kopije, SQLite trigeri)")
    for item in items:
        if item.get_closest_marker("local_only"):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def pg_cluster_uri(tmp_path_factory):
    pgembed = pytest.importorskip("pgembed")
    srv = pgembed.get_server(tmp_path_factory.mktemp("pg") / "data", cleanup_mode="stop")
    try:
        yield srv.get_uri()
    finally:
        srv.cleanup()


@pytest.fixture
def store(request, app_paths, keystore):
    if _server_mode(request.config):
        yield from _pg_store(request.getfixturevalue("pg_cluster_uri"))
        return
    from reklamacije.infrastructure.database.datastore import DataStore

    ds = DataStore(app_paths, keystore)
    ds.create_new()
    yield ds
    ds.close()


def _pg_store(uri: str):
    """Sistemska veza na praznu serversku bazu (bez RLS-a) – proverava SQL servisa na PostgreSQL-u."""
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.infrastructure.server_db.migrate import upgrade
    from reklamacije.infrastructure.server_db.store import PostgresStore

    name = f"t_{uuid.uuid4().hex[:12]}"
    admin = create_engine("postgresql+psycopg://" + uri.removeprefix("postgresql://"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    store = PostgresStore(make_url(uri).set(database=name).render_as_string(hide_password=False), rls=False,
                          attachment_key=os.urandom(32))  # prilozi šifrovani kao na serveru (ADR-029)
    upgrade(store.engine)
    try:
        yield store
    finally:
        store.dispose()
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@dataclass
class World:
    store: object
    clock: FakeClock
    owner: object  # AuthContext vlasnika platforme (bez firme)
    owner_id: uuid.UUID
    tenant: uuid.UUID
    admin: object  # AuthContext administratora firme
    admin_id: uuid.UUID
    entity: uuid.UUID
    store_a: uuid.UUID
    store_b: uuid.UUID
    partner: uuid.UUID
    svc: dict


@pytest.fixture
def world(request, store, clock) -> World:
    from reklamacije.core.services.auth import AuthService
    from reklamacije.core.services.catalog import CatalogService, PartnerData
    from reklamacije.core.services.complaints import ComplaintService
    from reklamacije.core.services.org import EntityData, OrgService, StoreData
    from reklamacije.core.services.platform import PlatformService
    from reklamacije.core.services.users import UserService

    svc = {name: cls(store, clock) for name, cls in {
        "platform": PlatformService, "auth": AuthService, "org": OrgService,
        "catalog": CatalogService, "complaints": ComplaintService, "users": UserService}.items()}
    owner_id = svc["platform"].create_owner("vlasnik", "Vlasnik platforme", PASSWORD)
    owner = svc["auth"].context(owner_id)
    tenant = svc["platform"].create_tenant(owner, "Firma A")
    admin_id = svc["platform"].create_tenant_admin(owner, tenant, "admin", "Admin A", PASSWORD)
    admin = svc["auth"].context(admin_id, tenant)
    entity = svc["org"].create_business_entity(admin, EntityData(
        name="Trgovina d.o.o.", pib="123456789", maticni_broj="12345678", address="Glavna 1",
        city="Beograd"))
    store_a = svc["org"].create_store(admin, entity, StoreData(name="Prodavnica Centar", code="P1",
                                                               address="Knez Mihailova 5", city="Beograd"))
    store_b = svc["org"].create_store(admin, entity, StoreData(name="Prodavnica Novi Sad", code="P2",
                                                               city="Novi Sad"))
    partner = svc["catalog"].create_partner(admin, PartnerData(
        name="Kupac d.o.o.", pib="987654321", agreed_response_days=5, agreed_resolution_days=20))
    from reklamacije.core.services.documents import DocumentService
    from reklamacije.core.services.reports import ReportService
    from reklamacije.core.services.settings import SettingsService

    svc.update(settings=SettingsService(store, clock), documents=DocumentService(store, clock),
               reports=ReportService(store, clock))
    if request.config.getoption("--api"):
        svc.update(_remote_services(store, clock, svc, admin))
    elif request.config.getoption("--pg"):
        # kao na serveru: upiti teku u kontekstu firme (podešavanja po firmi), ali bez RLS-a
        from sqlalchemy import event

        from reklamacije.infrastructure.server_db.store import _set_request_context, request_context

        event.listen(store._factory, "after_begin", _set_request_context)
        cm = request_context(tenant, admin_id)
        cm.__enter__()
        request.addfinalizer(lambda: cm.__exit__(None, None, None))
    return World(store, clock, owner, owner_id, tenant, admin, admin_id, entity, store_a, store_b,
                 partner, svc)


def _remote_services(store, clock, local: dict, signed_in) -> dict:
    """Servisi firme preko API-ja servera (podfaza 7.3): isti testovi, sada kroz HTTP, kodiranje,
    RLS (uloga aplikacije) i proveru prava na serveru. Token se pravi direktno u bazi – prijava
    preko uređaja ima svoje testove u tests/server."""
    import hashlib
    import secrets
    import threading

    from fastapi.testclient import TestClient  # pyright: ignore[reportMissingImports]

    from reklamacije.apps.server.app import create_app
    from reklamacije.infrastructure.remote.client import RemoteService
    from reklamacije.infrastructure.remote.services import SERVICES
    from reklamacije.infrastructure.server_db.models import ApiSession
    from reklamacije.infrastructure.server_db.store import PostgresStore, app_url

    data = PostgresStore(app_url(store.engine.url.render_as_string(hide_password=False)), rls=True)
    client = TestClient(create_app(store, data, clock), client=("127.0.0.1", 50000), raise_server_exceptions=False)
    tokens: dict[tuple, str] = {}
    lock = threading.Lock()

    def token_for(ctx) -> str:
        key = (ctx.user_id, ctx.tenant_id, ctx.seller)  # prodavac (ADR-038) važi za prijavu
        with lock:  # druga nit ne sme da dobije prijavu koja još nije upisana u bazu
            if key not in tokens:
                tokens[key] = secrets.token_urlsafe(32)
                with store.session() as s, s.begin():
                    s.add(ApiSession(token_hash=hashlib.sha256(tokens[key].encode()).hexdigest(),
                                     user_id=ctx.user_id, tenant_id=ctx.tenant_id, device_id=None,
                                     created_at=clock(), expires_at=datetime(2100, 1, 1, tzinfo=UTC),
                                     seller_name=ctx.seller))
            return tokens[key]

    def transport(path, body, token):
        r = client.post(path, json=body, headers={"Authorization": f"Bearer {token}"})
        return r.status_code, r.json()

    class Remote:
        """Radnje dostupne preko API-ja idu na server; ostale (održavanje bez korisnika, npr.
        ``referenced_blob_ids``) nisu radnje programa – izvršava ih sam server, ovde direktno."""

        def __init__(self, name: str) -> None:
            # radnje bez ctx (opšti podaci) idu sa prijavom administratora firme
            self._remote = RemoteService(name, transport, token_for, lambda: token_for(signed_in))
            self._local = local.get(name) or SERVICES[name](store, clock)

        def __getattr__(self, method: str):
            try:
                return getattr(self._remote, method)
            except AttributeError:
                return getattr(self._local, method)

    return {name: Remote(name) for name in SERVICES}
