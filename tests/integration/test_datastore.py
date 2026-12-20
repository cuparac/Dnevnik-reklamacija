import sqlite3

import pytest
from sqlalchemy import text

from reklamacije.infrastructure.database import migrate
from reklamacije.infrastructure.database.datastore import (
    CorruptedDatabaseError, DataState, DataStore, DataStoreError, WrongKeyError,
)
from reklamacije.infrastructure.security.keystore import MemoryKeyStore


pytestmark = pytest.mark.local_only


def test_first_run_creates_encrypted_db_and_seeds(store, app_paths):
    assert not app_paths.database_file.read_bytes()[:16].startswith(b"SQLite format")
    assert not store.attachments_file.read_bytes()[:16].startswith(b"SQLite format")
    with pytest.raises(sqlite3.DatabaseError):  # običan SQLite ne može da je pročita
        with sqlite3.connect(app_paths.database_file) as c:
            c.execute("SELECT * FROM sqlite_master").fetchall()
    assert store.engine is not None
    with store.engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        codes = {r[0] for r in c.execute(text("SELECT code FROM legal_rules"))}
        assert {"ZZP2026_ODGOVOR", "ZZP2026_RESAVANJE", "ZZP2026_IZJASNJENJE"} <= codes
        assert c.execute(text("SELECT count(*) FROM roles")).scalar() == 9  # šabloni prava (ADR-032)
    assert migrate.current_revision(store.engine) == migrate.head_revision()


def test_states_reopen_and_recovery_key(app_paths):
    ks = MemoryKeyStore()
    ds = DataStore(app_paths, ks)
    assert ds.state() is DataState.NEW
    recovery = ds.create_new()
    with ds.session() as s, s.begin():
        s.execute(text("INSERT INTO app_meta(key, value) VALUES ('test', 'sacuvano')"))
    ds.close()
    with pytest.raises(DataStoreError):
        ds.create_new()  # nikad nova baza preko postojeće

    ds2 = DataStore(app_paths, ks)
    assert ds2.state() is DataState.READY
    ds2.open()
    with ds2.session() as s:
        assert s.execute(text("SELECT value FROM app_meta WHERE key='test'")).scalar() == "sacuvano"
    ds2.close()

    # drugi računar: ključa nema u skladištu
    other = MemoryKeyStore()
    ds3 = DataStore(app_paths, other)
    assert ds3.state() is DataState.KEY_MISSING
    with pytest.raises(DataStoreError):
        ds3.open()
    with pytest.raises(WrongKeyError):
        ds3.open_with_recovery_key("00" * 32)
    assert other.get(ds3.key_name) is None  # pogrešan ključ se ne upisuje
    ds3.open_with_recovery_key(recovery)
    assert other.get(ds3.key_name) is not None
    ds3.close()


def test_corrupted_db_is_quarantined_not_overwritten(app_paths):
    ks = MemoryKeyStore()
    ds = DataStore(app_paths, ks)
    ds.create_new()
    ds.close()
    db = app_paths.database_file
    for f in app_paths.database_dir.glob("reklamacije.db-*"):
        f.unlink()
    raw = bytearray(db.read_bytes())
    for i in range(8192, min(len(raw), 8192 + 4096)):
        raw[i] ^= 0xFF  # oštećenje druge stranice
    db.write_bytes(bytes(raw))
    before = db.read_bytes()
    with pytest.raises(CorruptedDatabaseError) as exc:
        DataStore(app_paths, ks).open()
    assert db.read_bytes() == before  # original netaknut
    assert (exc.value.quarantine / "reklamacije.db").read_bytes() == before


def test_audit_and_history_are_append_only(world):
    with world.store.engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM audit_logs")).scalar() > 0
        for sql in ("UPDATE audit_logs SET action='x'", "DELETE FROM audit_logs"):
            with pytest.raises(Exception, match="(?i)audit|nije dozvoljen|izmen|bris"):
                c.execute(text(sql))
            c.rollback()


def test_newer_db_revision_is_refused(store, app_paths, keystore):
    with store.engine.begin() as c:
        c.execute(text("UPDATE alembic_version SET version_num='ffffnovija'"))
    store.close()
    ds = DataStore(app_paths, keystore)
    with pytest.raises(migrate.MigrationError, match="novijom verzijom"):
        ds.open()


def test_failed_migration_keeps_original(store, app_paths, keystore, monkeypatch):
    with store.session() as s, s.begin():
        s.execute(text("INSERT INTO app_meta(key, value) VALUES ('test', 'original')"))
    current = migrate.head_revision()  # simulacija: program ima noviju reviziju od baze
    store.close()

    def boom(*a, **k):
        raise RuntimeError("simulirana greška migracije")

    monkeypatch.setattr(migrate, "head_revision", lambda: "9999")
    monkeypatch.setattr(migrate, "is_known_revision", lambda rev: True)
    monkeypatch.setattr(migrate.command, "upgrade", boom)
    ds = DataStore(app_paths, keystore)
    with pytest.raises(migrate.MigrationError, match="Originalna baza je vraćena"):
        ds.open()
    assert list((app_paths.database_dir / "dijagnostika").glob("neuspela-migracija-*"))
    assert list(app_paths.backups.glob(f"pre-migracije-{current}-*"))
    monkeypatch.undo()
    ds = DataStore(app_paths, keystore)
    ds.open()
    with ds.session() as s:
        assert s.execute(text("SELECT value FROM app_meta WHERE key='test'")).scalar() == "original"
    ds.close()


def test_memory_keystore():
    ks = MemoryKeyStore()
    assert ks.get("a") is None
    ks.put("a", b"x" * 32)
    assert ks.get("a") == b"x" * 32
    ks.delete("a")
    assert ks.get("a") is None


def test_upgrade_0001_to_head_keeps_data(store, app_paths, keystore):
    """Prava nadogradnja šeme: baza revizije 0001 sa podacima → najnovija revizija, podaci ostaju."""
    from reklamacije.core.services.org import EntityData, OrgService
    from reklamacije.core.services.setup import SetupService
    from reklamacije.core.security.permissions import AuthContext, Role

    tid, uid = SetupService(store).create_local_installation("Firma", "admin1", "Admin", "Probna-lozinka-2026")
    ctx = AuthContext(user_id=uid, tenant_id=tid, role=Role.TENANT_ADMIN)
    OrgService(store).create_business_entity(ctx, EntityData(name="Staro pravno lice"))
    migrate._run_upgrade(store.engine, migrate._config(), "0001", downgrade=True)  # noqa: SLF001
    assert migrate.current_revision(store.engine) == "0001"
    store.close()
    ds = DataStore(app_paths, keystore)
    ds.open()
    assert ds.engine is not None
    assert migrate.current_revision(ds.engine) == migrate.head_revision()
    with ds.session() as s:
        row = s.execute(text("SELECT name, document_script, document_style FROM business_entities")).one()
    assert tuple(row) == ("Staro pravno lice", "latinica", "")
    assert list(app_paths.backups.glob("pre-migracije-0001-*"))
    ds.close()


@pytest.mark.parametrize("firms", [1, 2])
def test_upgrade_assigns_catalog_only_when_there_is_one_firm(store, app_paths, keystore, firms):
    """ADR-042: jedno pravno lice → postojeći artikli i partneri su njegovi; više njih → ostaju zajednički."""
    from reklamacije.core.security.permissions import AuthContext, Role
    from reklamacije.core.services.catalog import CatalogService, PartnerData
    from reklamacije.core.services.org import EntityData, OrgService
    from reklamacije.core.services.setup import SetupService
    from reklamacije.infrastructure.database.models import Customer

    tid, uid = SetupService(store).create_local_installation("Firma", "admin1", "Admin", "Probna-lozinka-2026")
    ctx = AuthContext(user_id=uid, tenant_id=tid, role=Role.TENANT_ADMIN)
    ids = [OrgService(store).create_business_entity(ctx, EntityData(name=f"Pravno lice {i}")) for i in range(firms)]
    cat = CatalogService(store)
    cat.create_product(ctx, "Artikal", "1")
    cat.create_partner(ctx, PartnerData(name="Partner", agreed_response_days=5))
    with store.session() as s, s.begin():
        s.add(Customer(tenant_id=tid, kind="person", name="Potrošač"))
    migrate._run_upgrade(store.engine, migrate._config(), "0008", downgrade=True)  # noqa: SLF001
    store.close()
    ds = DataStore(app_paths, keystore)
    ds.open()
    new = CatalogService(ds)
    want = ids[0] if firms == 1 else None
    assert new.search_products(ctx, "")[0].business_entity_id == want
    partner = new.search_partners(ctx, "")[0]
    assert (partner.business_entity_id, partner.agreed_response_days) == (want, 5)
    assert new.count_shared(ctx, "products") == new.count_shared(ctx, "partners") == firms - 1
    with ds.session() as s:  # potrošač nema firmu; ograničenja i indeksi tabele su sačuvani
        assert s.scalar(text("SELECT count(*) FROM customers WHERE kind='person' AND business_entity_id IS NULL")) == 1
        ddl = " ".join(s.scalars(text("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND "
                                      "tbl_name IN ('customers','products')")))
    for part in ("ck_customer_kind", "fk_customer_entity", "fk_product_entity", "fk_product_supplier", "uq_products_tid",
                 "uq_customers_tid", "ix_customers_name", "ix_products_name", "ix_products_code"):
        assert part in ddl
    ds.close()


def test_upgrade_moves_sunday_deadlines(store, app_paths, keystore):
    """ADR-046: postojeća baza 0010 sa otvorenom reklamacijom → posle nadogradnje rok iz nedelje je u ponedeljak."""
    from datetime import UTC, datetime

    from reklamacije.core.complaints.enums import ConsumerRequest
    from reklamacije.core.security.permissions import AuthContext, Role
    from reklamacije.core.services.complaints import B2CInput, ComplaintService, ConsumerData, ItemInput
    from reklamacije.core.services.org import EntityData, OrgService, StoreData
    from reklamacije.core.services.settings import SettingsService
    from reklamacije.core.services.setup import SetupService

    tid, uid = SetupService(store).create_local_installation("Firma", "admin1", "Admin", "Probna-lozinka-2026")
    ctx = AuthContext(user_id=uid, tenant_id=tid, role=Role.TENANT_ADMIN)
    org = OrgService(store)
    shop = org.create_store(ctx, org.create_business_entity(ctx, EntityData(name="Firma")), StoreData(name="P"))
    migrate._run_upgrade(store.engine, migrate._config(), "0010", downgrade=True)  # noqa: SLF001
    r = ComplaintService(store).create_b2c(ctx, B2CInput(
        store_id=shop, consumer=ConsumerData(name="K", phone="060"), items=[ItemInput(name="X")],
        received_at=datetime(2026, 12, 5, 10, tzinfo=UTC), purchase_date=datetime(2026, 11, 1).date(),
        proof_of_purchase="R", defect_description="Ne radi", consumer_request=ConsumerRequest.OPRAVKA))

    def due(ds) -> dict[str, str]:
        return {k: str(d.due_date) for k, d in ComplaintService(ds).get(ctx, r.complaint_id)["deadlines"].items()}

    assert due(store) == {"odgovor": "2026-12-13", "resavanje": "2026-12-20"}
    store.close()
    ds = DataStore(app_paths, keystore)
    ds.open()
    assert SettingsService(ds).apply_changed_rules() == 1
    assert due(ds) == {"odgovor": "2026-12-14", "resavanje": "2026-12-21"}
    ds.close()
