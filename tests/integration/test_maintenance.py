"""Reset za probu (ADR-027): podaci se brišu, kopije i ključ ostaju; samo administrator."""

import pytest

from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.services.maintenance import MaintenanceService
from reklamacije.infrastructure.backups.service import BackupService
from reklamacije.infrastructure.data_reset import cleanup_leftovers, reset_local_data
from reklamacije.infrastructure.database.datastore import DataState, DataStore


pytestmark = pytest.mark.local_only


def test_reset_keeps_backups_and_key_and_backup_restores(world):
    store = world.store
    paths = store.paths
    m = MaintenanceService(store, world.clock)
    with pytest.raises(ValidationError, match="RESETUJ"):
        m.authorize_reset(world.admin, "resetuj")
    m.authorize_reset(world.admin, "RESETUJ")
    bk = BackupService(store).create("pre-reseta")
    (paths.config / "izgled.json").write_text("{}")
    (paths.config / "keys").mkdir(exist_ok=True)
    (paths.config / "keys" / "dbkey.bin").write_bytes(b"k")
    key = store.key
    store.close()
    reset_local_data(paths)
    assert not paths.database_file.exists() and paths.data.is_dir() and paths.attachments.is_dir()
    assert (paths.config / "keys" / "dbkey.bin").exists() and not (paths.config / "izgled.json").exists()
    assert bk.folder.exists() and not list(paths.root.glob("Data.reset-*"))
    fresh = DataStore(paths, store.keystore)
    assert fresh.state() is DataState.NEW
    fresh.create_new()
    assert fresh.key == key  # isti ključ – kopija se vraća bez ključa za oporavak
    BackupService(fresh).restore(bk.folder)
    from reklamacije.core.services.org import OrgService

    assert OrgService(fresh, world.clock).get_business_entity(world.admin, world.entity).name == "Trgovina d.o.o."
    fresh.close()
    (paths.root / "Data.reset-20260101-000000").mkdir()
    cleanup_leftovers(paths)
    assert not (paths.root / "Data.reset-20260101-000000").exists()


def test_only_admin_may_reset_or_update(world):
    from reklamacije.core.security.permissions import Role

    uid = world.svc["users"].create_user(world.admin, "operater1", "Operater", "lozinka-123", Role.OPERATOR)
    op = world.svc["auth"].context(uid, world.tenant)
    m = MaintenanceService(world.store, world.clock)
    with pytest.raises(PermissionDenied):
        m.authorize_reset(op, "RESETUJ")
    with pytest.raises(PermissionDenied):
        m.authorize_update(op, "0.1.0", "0.2.0")
    m.authorize_update(world.admin, "0.1.0", "0.2.0")
