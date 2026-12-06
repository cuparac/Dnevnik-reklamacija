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


@pytest.fixture
def store(app_paths, keystore):
    from reklamacije.infrastructure.database.datastore import DataStore

    ds = DataStore(app_paths, keystore)
    ds.create_new()
    yield ds
    ds.close()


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
def world(store, clock) -> World:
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
    return World(store, clock, owner, owner_id, tenant, admin, admin_id, entity, store_a, store_b,
                 partner, svc)
