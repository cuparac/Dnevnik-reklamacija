# pyright: reportMissingImports=false
"""Brisanje probnih reklamacija pre zvaničnog rada i računari posle zamene podataka na serveru (ADR-058)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select, text

from reklamacije.apps.server.app import create_app
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.settings import SettingsService
from reklamacije.infrastructure.database.models import Complaint, ComplaintDocument, Customer, Holiday, Store
from reklamacije.infrastructure.server_db import backup, trial_reset

from .conftest import PASSWORD
from .test_desktop_server_mode import LiveServer, b2c
from .test_offline_entry import firm, pc, total  # noqa: F401 – fixture
from .test_server_install import pg_bin  # noqa: F401 – fixture


@pytest.fixture
def live(server_db, tmp_path, pg_bin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(trial_reset, "LIVE_FROM", date(2999, 1, 1))
    PlatformService(server_db.system).create_owner("vlasnik", "Vlasnik Platforme", PASSWORD)
    folder = tmp_path / "kopije"
    srv = LiveServer(create_app(server_db.system, server_db.data, upload_dir=tmp_path / "prelazak",
                                make_backup=lambda: backup.create(server_db.url, folder).path.name))
    srv.start()
    yield srv
    srv.stop()


def rows(c, model) -> int:  # noqa: ANN001
    with c.replica.store.session() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


def sound(c) -> None:  # noqa: ANN001
    with c.replica.store.session() as s:
        assert s.scalar(text("SELECT count(*) FROM sqlite_master WHERE type='trigger' AND tbl_name="
                             "'complaint_status_history'")) == 2
        assert not s.execute(text("PRAGMA foreign_key_check")).all()


def test_reset_clears_server_and_computers(live, server_db, firm, tmp_path):  # noqa: F811
    shop = firm.shop.login("ana")
    shop.mode.sync()
    first = b2c(shop, firm.store, data=b"%PDF-1.4 racun")
    b2c(shop, firm.store)
    shop.mode.sync()
    admin = firm.admin
    admin.mode.sync()
    assert admin.mode.load_info() is None and admin.mode.info.trial_reset
    assert rows(admin, Complaint) == 2 and len(shop.replica.store.attachments.ids()) == 1

    # ništa bez ispravne reči, lozinke i administratora
    for word, password in (("resetuj", PASSWORD), ("RESETUJ", "pogrešna")):
        with pytest.raises(ValidationError):
            admin.conn.clear_trial_data(word, password)
    with pytest.raises(PermissionDenied):
        shop.conn.clear_trial_data("RESETUJ", PASSWORD)
    assert total(server_db, firm.store) == 2 and not backup.list_backups(tmp_path / "kopije")

    n, copy = admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    assert n == 2 and [b.path.name for b in backup.list_backups(tmp_path / "kopije")] == [copy]
    with server_db.system.session() as s:
        for table in ("complaints", "complaint_items", "complaint_status_history", "complaint_documents", "blobs", "blob_chunks"):
            assert s.scalar(text(f"SELECT count(*) FROM {table}")) == 0, table
        assert s.scalar(text("SELECT count(*) FROM customers WHERE kind = 'person'")) == 0
        assert s.scalar(text("SELECT count(*) FROM pg_trigger WHERE NOT tgisinternal AND tgenabled <> 'O'")) == 0
        assert s.scalar(text("SELECT count(*) FROM audit_logs WHERE action = 'program.reset'")) == 1

    # računari se sami osveže: bez starih reklamacija i priloga, brojevi iznova, zaštita istorije ostaje
    for c in (admin, shop):
        c.mode.sync()
        assert (rows(c, Complaint), rows(c, Customer), rows(c, Store)) == (0, 0, 1)
        sound(c)
    assert not shop.replica.store.attachments.ids()
    again = b2c(shop, firm.store)
    assert again.number == first.number == "P1-1/2026"
    admin.mode.sync()
    assert rows(admin, Complaint) == 1
    live.stop()  # i bez veze se nastavlja od novog broja
    assert b2c(shop, firm.store).number == "P1-2/2026"
    live.start()
    # nov računar dobija samo novo stanje
    new = pc(live, admin, tmp_path, "Novi").login("admin")
    new.mode.sync()
    assert rows(new, Complaint) == 1


def test_first_real_complaint_in_new_year_after_reset(live, firm):  # noqa: F811
    """Probne iz 2026, brisanje, pa prave: 2027. kreće od 1, naknadno uneta iz 2026. ima svoj niz."""
    shop = firm.shop.login("ana")
    shop.mode.sync()
    assert [b2c(shop, firm.store).number for _ in range(3)] == ["P1-1/2026", "P1-2/2026", "P1-3/2026"]
    firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    new_year = datetime(2027, 1, 1, 0, 1)
    assert b2c(shop, firm.store, received=new_year).number == "P1-1/2027"
    assert b2c(shop, firm.store).number == "P1-1/2026"
    live.stop()
    assert b2c(shop, firm.store, received=new_year).number == "P1-2/2027"


def test_reset_is_locked_after_the_start_date(live, firm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(trial_reset, "LIVE_FROM", date(2000, 1, 1))
    firm.admin.mode.load_info()
    assert not firm.admin.mode.info.trial_reset
    with pytest.raises(ValidationError, match="više nije dostupno"):
        firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)


def test_locks_on_first_working_day_in_serbia():
    """Stvarni datum iz programa: 03.01.2027. u 23:59 još može, 04.01.2027. u 00:00 više ne."""
    assert trial_reset.available(datetime(2027, 1, 1, 12, 0, tzinfo=UTC))
    assert trial_reset.available(datetime(2027, 1, 3, 22, 59, tzinfo=UTC))
    assert not trial_reset.available(datetime(2027, 1, 3, 23, 0, tzinfo=UTC))


def test_computers_follow_restored_backup(live, server_db, firm, tmp_path):  # noqa: F811
    shop, admin = firm.shop.login("ana"), firm.admin
    shop.mode.sync()
    b2c(shop, firm.store, data=b"%PDF-1.4 a")
    copy = backup.create(server_db.url, tmp_path / "kopije")
    for _ in range(3):
        b2c(shop, firm.store)
    shop.mode.sync()
    admin.mode.sync()
    assert rows(admin, Complaint) == 4
    live.stop()
    server_db.system.engine.dispose()
    server_db.data.engine.dispose()
    backup.restore(server_db.url, copy.path)
    live.start()
    # kupci imaju potvrde sa brojevima do 4 – prodavnica ih ne izdaje ponovo
    assert b2c(shop, firm.store).number == "P1-5/2026"
    for c in (admin, shop):
        c.mode.try_reconnect()
        c.mode.sync()
        with c.replica.store.session() as s:
            assert sorted(s.scalars(select(Complaint.number))) == [1, 5]
        assert rows(c, ComplaintDocument) == 1
        sound(c)
    assert b2c(shop, firm.store).number == "P1-6/2026"


def test_state_holidays_reach_computers_once(live, server_db, firm):  # noqa: F811
    svc = SettingsService(server_db.system)
    assert svc.add_state_holidays(date(2026, 12, 27)) > 20
    with server_db.system.session() as s, s.begin():
        s.delete(s.get(Holiday, date(2027, 1, 2)))
    assert svc.add_state_holidays(date(2026, 12, 28)) == 0  # uklonjen dan se ne vraća
    firm.admin.mode.sync()
    with firm.admin.replica.store.session() as s:
        assert s.get(Holiday, date(2027, 5, 4)) is not None and s.get(Holiday, date(2027, 1, 2)) is None


def numbers(c) -> list[str]:  # noqa: ANN001
    with c.replica.store.session() as s:
        return sorted(s.scalars(select(Complaint.number_display)))


def test_sellers_sign_in_after_reset(live, server_db, firm):  # noqa: F811
    """Dva prodavca na istom računaru, svaki sa svojom punom kopijom; program jednog je otvoren tokom brisanja."""
    ana, bora = firm.shop.login("ana"), firm.shop.login("bora")
    ana.mode.sync()
    for _ in range(3):
        b2c(ana, firm.store)
    ana.mode.sync()
    bora.mode.sync()
    assert len(numbers(ana)) == len(numbers(bora)) == 3
    firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    assert total(server_db, firm.store) == 0

    # otvoren program: nova reklamacija pre prve sinhronizacije posle brisanja
    assert b2c(ana, firm.store).number == "P1-1/2026"
    ana.mode.sync()
    assert numbers(ana) == ["P1-1/2026"]
    # drugi prodavac se prijavljuje kasnije – stara kopija nestaje, a brojevi se nastavljaju
    bora = firm.shop.login("bora")
    assert len(numbers(bora)) == 3
    bora.mode.sync()
    assert numbers(bora) == ["P1-1/2026"]
    assert b2c(bora, firm.store).number == "P1-2/2026"
    live.stop()
    assert b2c(bora, firm.store).number == "P1-3/2026"
    live.start()
    assert bora.mode.try_reconnect()
    bora.mode.sync()
    ana.mode.try_reconnect()
    ana.mode.sync()
    assert numbers(ana) == numbers(bora) == ["P1-1/2026", "P1-2/2026", "P1-3/2026"]
    assert total(server_db, firm.store) == 3
    sound(ana)
    sound(bora)


def test_offline_computer_and_unsent_complaint(live, server_db, firm, tmp_path):  # noqa: F811
    """Računar bez veze tokom brisanja: vidi staro, a neposlata reklamacija se ne gubi."""
    shop = firm.shop.login("ana")
    shop.mode.sync()
    for _ in range(2):
        b2c(shop, firm.store)
    shop.mode.sync()
    live.stop()
    assert b2c(shop, firm.store, data=b"%PDF-1.4 a").number == "P1-3/2026"
    live.start()
    firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    assert len(numbers(shop)) == 3 and len(shop.mode.unsent()) == 1
    assert shop.mode.try_reconnect()
    shop.mode.sync()
    assert shop.mode.unsent() == [] and total(server_db, firm.store) == 1
    assert numbers(shop) == ["P1-3/2026"]  # kupac već ima taj broj
    sound(shop)
    # drugo brisanje uklanja i zaostalu probnu
    assert firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)[0] == 1
    shop.mode.sync()
    assert numbers(shop) == [] and b2c(shop, firm.store).number == "P1-1/2026"


def test_list_stays_readable_while_copy_is_replaced(live, firm):  # noqa: F811
    """Ekran čita kopiju dok je pozadinska sinhronizacija prazni."""
    import threading

    shop = firm.shop.login("ana")
    shop.mode.sync()
    for _ in range(5):
        b2c(shop, firm.store)
    shop.mode.sync()
    firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    seen, errors, stop = set(), [], threading.Event()

    def read() -> None:
        while not stop.is_set():
            try:
                seen.add(len(numbers(shop)))
            except Exception as exc:  # noqa: BLE001
                errors.append(repr(exc))

    t = threading.Thread(target=read)
    t.start()
    shop.mode.sync()
    stop.set()
    t.join()
    assert not errors and seen <= {0, 5} and numbers(shop) == []


def test_older_program_recovers_after_upgrade(live, firm, tmp_path):  # noqa: F811
    """Računar koji nije nadograđen pre brisanja (izmena 20), pa se nadogradi."""
    import io
    import os
    import pickle
    import subprocess
    import sys
    import tarfile
    from pathlib import Path

    from reklamacije.infrastructure.paths import AppPaths
    from reklamacije.infrastructure.remote.connection import ServerConnection
    from reklamacije.infrastructure.remote.http import HttpTransport
    from reklamacije.infrastructure.remote.replica import Replica
    from reklamacije.infrastructure.security.keystore import MemoryKeyStore

    from .test_old_clients import git, old_revisions

    commit = old_revisions().get(20)
    if commit is None:
        pytest.skip("nema istorije repozitorijuma")
    src, folder = tmp_path / "izmena20", tmp_path / "stari-racunar"
    folder.mkdir()
    with tarfile.open(fileobj=io.BytesIO(git("archive", commit, "src"))) as tar:
        tar.extractall(src, filter="data")
    token = ServerConnection(HttpTransport(live.url)).register_device(firm.admin.conn.create_device_code(), "Stari").device_token

    def old() -> list[str]:
        p = subprocess.run([sys.executable, str(Path(__file__).with_name("old_copy.py")), live.url, token, str(folder), str(src)],
                           env={**os.environ, "PYTHONPATH": str(src / "src"), "PROBA_LOZINKA": PASSWORD,
                                "PYTHONIOENCODING": "utf-8"}, capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert p.returncode == 0, p.stderr[-1500:]
        print(p.stdout)
        return p.stdout.splitlines()

    shop = firm.shop.login("ana")
    shop.mode.sync()
    for _ in range(2):
        b2c(shop, firm.store)
    assert old() == ["SINHRONIZACIJA ok", "KOPIJA P1-1/2026 P1-2/2026"]
    firm.admin.conn.clear_trial_data("RESETUJ", PASSWORD)
    assert old()[1] == "KOPIJA P1-1/2026 P1-2/2026"  # stari program i dalje prikazuje staro
    shop.mode.sync()
    b2c(shop, firm.store)
    old()  # nova reklamacija ima isti broj kao stara u kopiji
    # posle nadogradnje: isti folder, novi program
    keys = MemoryKeyStore()
    keys._data = pickle.loads((folder / "kljuc-probe").read_bytes())
    conn = ServerConnection(HttpTransport(live.url))
    ctx = conn.login("admin", PASSWORD, token)
    replica = Replica(AppPaths(folder / "kopija"), keys)
    replica.open()
    replica.remember_login(PASSWORD, ctx)
    replica.sync(conn, ctx)
    with replica.store.session() as s:
        assert list(s.scalars(select(Complaint.number_display))) == ["P1-1/2026"]
        assert s.scalar(select(Complaint.id)) not in (None,)
    replica.close()
