import sqlite3

import pytest

from reklamacije.infrastructure.backups.sqlite_backup import BackupError, backup_database


def test_backup_includes_wal_data(app_paths):
    db = app_paths.database_file
    live = sqlite3.connect(db)
    live.execute("PRAGMA journal_mode=WAL")
    live.execute("CREATE TABLE t(x)")
    live.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(100)])
    live.commit()  # podaci su u WAL-u, glavni fajl još nije checkpoint-ovan
    bk = backup_database(db, app_paths.backups)
    live.close()
    with sqlite3.connect(bk) as c:
        assert c.execute("SELECT count(*) FROM t").fetchone()[0] == 100
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_rotation_keeps_newest(app_paths):
    db = app_paths.database_file
    sqlite3.connect(db).close()
    made = [backup_database(db, app_paths.backups, keep=3) for _ in range(5)]
    left = sorted(app_paths.backups.glob("reklamacije-*.db"))
    assert left == made[-3:]


def test_corrupt_source_reports_error(app_paths):
    bad = app_paths.database_file
    bad.write_bytes(b"ovo nije sqlite baza" * 100)
    with pytest.raises(BackupError):
        backup_database(bad, app_paths.backups)
    assert list(app_paths.backups.glob("*.db")) == []
