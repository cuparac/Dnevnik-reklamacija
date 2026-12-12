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


def test_year_choices_and_warning():
    from reklamacije.apps.desktop.presenters import other_years_text, year_choices

    assert year_choices([2025, 2026, 2024]) == [2026, 2025, 2024, None]
    assert year_choices([2025]) == [2025, None]  # nova godina bez reklamacija se ne prikazuje
    assert year_choices([]) == [None]
    assert other_years_text(0) == ""
    assert "1 otvorena reklamacija" in other_years_text(1)
    assert "3 otvorene reklamacije" in other_years_text(3)
    assert "12 otvorenih reklamacija" in other_years_text(12)
    assert "21 otvorena reklamacija" in other_years_text(21)


def test_growth_and_time_left():
    from reklamacije.infrastructure.diagnostics import daily_growth, days_until_full, fmt_time_left

    # 300 novih od 1000 za 90 dana, baza 6 MB (6 KB po reklamaciji), novi prilozi 900 MB, kopije 1× toliko
    g = daily_growth(recent_items=300, total_items=1000, data_bytes=6_000_000, recent_file_bytes=900_000_000,
                     history_days=400, copies_factor=1.0)
    assert g is not None and round(g) == round((300 * 6000 + 900_000_000) * 2 / 90)
    assert daily_growth(recent_items=5, total_items=5, data_bytes=1, recent_file_bytes=1, history_days=3) is None
    assert days_until_full(100_000, None) is None and days_until_full(1000, 10) == 100
    assert fmt_time_left(None).startswith("još nema dovoljno podataka")
    assert fmt_time_left(30).startswith("oko 30 dana – OSLOBODITE")
    assert fmt_time_left(240) == "oko 8 meseci"
    assert fmt_time_left(3 * 365) == "oko 3 godine" and fmt_time_left(5 * 365) == "oko 5 godina"
    assert fmt_time_left(65) == "oko 2 meseca"
    assert fmt_time_left(30 * 365) == "više od 20 godina"


def test_local_growth_from_database(world):
    """Rast iz stvarnih podataka: nove reklamacije i njihovi prilozi u poslednjih 90 dana."""
    from datetime import UTC, datetime, timedelta

    from integration.test_complaints import b2c
    from reklamacije.core.services.complaints import AttachmentInput
    from reklamacije.infrastructure.diagnostics import StorageUsage, local_growth

    for _ in range(3):
        b2c(world, attachments=[AttachmentInput(filename="slika.jpg", data=b"x" * 100_000)])
    u = StorageUsage(database=30_000, attachments=300_000, documents=0, backups=330_000, free=10 ** 9)
    assert local_growth(world.store, u) is None  # danas počela – premalo istorije
    later = datetime.now(UTC) + timedelta(days=30)
    g = local_growth(world.store, u, now=later)
    assert g is not None and round(g) == round((3 * 10_000 + 300_000) * 2 / 30)
