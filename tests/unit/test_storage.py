"""Zauzeće prostora na računaru (ADR-033)."""

from reklamacije.apps.desktop.presenters import fmt_size
from reklamacije.infrastructure.diagnostics import folder_size, storage_usage
from reklamacije.infrastructure.paths import AppPaths


def test_fmt_size():
    assert fmt_size(0) == "0 KB" and fmt_size(820 * 1024) == "820 KB"
    assert fmt_size(int(12.4 * 1024 ** 2)) == "12,4 MB"
    assert fmt_size(int(3.1 * 1024 ** 3)) == "3,1 GB"


def test_storage_usage_splits_database_attachments_backups(tmp_path):
    paths = AppPaths(tmp_path / "DnevnikReklamacija")
    paths.database_dir.mkdir(parents=True)
    (paths.database_dir / "reklamacije.db").write_bytes(b"x" * 3000)
    (paths.database_dir / "reklamacije.db-wal").write_bytes(b"x" * 1000)
    (paths.database_dir / "prilozi.db").write_bytes(b"x" * 50_000)
    (paths.database_dir / "prilozi.db-wal").write_bytes(b"x" * 5_000)
    (paths.backups / "auto-1").mkdir(parents=True)
    (paths.backups / "auto-1" / "baza.db").write_bytes(b"x" * 70_000)
    u = storage_usage(paths)
    assert (u.database, u.attachments, u.documents, u.backups) == (4000, 55_000, 0, 70_000)
    assert u.total == 129_000 and u.free > 0
    assert folder_size(tmp_path / "nema") == 0
