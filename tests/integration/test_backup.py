import json

import pytest
from sqlalchemy import func, select, text

from reklamacije.infrastructure.backups.service import AUTO_KEEP, BackupService
from reklamacije.infrastructure.backups.sqlite_backup import BackupError, backup_database
from reklamacije.core.services.complaints import AttachmentInput
from reklamacije.infrastructure.database.engine import make_engine
from reklamacije.infrastructure.database.models import Complaint

from integration.test_complaints import b2c


def n_complaints(store):
    with store.session() as s:
        return s.scalar(select(func.count()).select_from(Complaint))


def test_full_backup_contains_db_and_attachments(world):
    b2c(world, attachments=[AttachmentInput("racun.pdf", b"PDF" * 500)])
    bs = BackupService(world.store)
    info = bs.create("rucno")
    assert {p.name for p in info.folder.iterdir()} == {"reklamacije.db", "prilozi.db", "manifest.json"}
    m = json.loads((info.folder / "manifest.json").read_text())
    assert m["revision"] and set(m["files"]) == {"reklamacije.db", "prilozi.db"}
    assert bs.verify(info.folder) == []
    assert not (info.folder / "reklamacije.db").read_bytes()[:16].startswith(b"SQLite format")
    assert bs.list()[0].folder == info.folder


def test_backup_includes_uncheckpointed_wal(world):
    b2c(world)  # podaci su u WAL-u dok je baza otvorena
    info = BackupService(world.store).create("rucno")
    eng = make_engine(info.folder / "reklamacije.db", world.store.key)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM complaints")).scalar() == 1
    eng.dispose()


def test_tampered_backup_detected(world):
    bs = BackupService(world.store)
    info = bs.create("rucno")
    f = info.folder / "prilozi.db"
    raw = bytearray(f.read_bytes())
    raw[-10] ^= 0xFF
    f.write_bytes(bytes(raw))
    problems = bs.verify(info.folder)
    assert problems and "kontrolni zbir" in problems[0]
    with pytest.raises(BackupError):
        bs.restore(info.folder)


def test_auto_rotation_keeps_manual(world):
    bs = BackupService(world.store)
    manual = bs.create("rucno")
    for _ in range(AUTO_KEEP + 2):
        bs.create("auto")
    labels = [b.label for b in bs.list()]
    assert labels.count("auto") == AUTO_KEEP
    assert manual.folder.exists()


def test_restore_moves_current_files_aside(world):
    store = world.store
    b2c(world)
    bs = BackupService(store)
    info = bs.create("rucno")
    b2c(world)
    b2c(world)
    assert n_complaints(store) == 3
    aside = bs.restore(info.folder, actor=world.admin_id)
    assert n_complaints(store) == 1
    assert (aside / "reklamacije.db").exists()  # prethodno stanje nije obrisano
    # posle vraćanja aplikacija radi normalno, a numeracija nastavlja iz kopije
    assert b2c(world).number == "2"
    with store.session() as s:
        assert s.execute(text("SELECT count(*) FROM audit_logs WHERE action='backup.vracen'")).scalar() == 1


def test_export_to_external_folder(world, tmp_path):
    bs = BackupService(world.store)
    info = bs.create("rucno")
    target = bs.export_to(info.folder, tmp_path / "usb")
    assert bs.verify(target) == []
    with pytest.raises(BackupError):
        bs.export_to(info.folder, tmp_path / "usb")  # ne prepisuje postojeću


def test_backup_on_other_machine_needs_recovery_key(world, tmp_path):
    info = BackupService(world.store).create("rucno")
    assert BackupService(world.store).verify(info.folder, key=b"\x00" * 32)


def test_single_file_backup_reports_corrupt_source(app_paths):
    bad = app_paths.database_file
    bad.write_bytes(b"ovo nije baza" * 500)
    with pytest.raises(BackupError):
        backup_database(bad, b"\x01" * 32, app_paths.backups)
    assert list(app_paths.backups.glob("*.db")) == []
