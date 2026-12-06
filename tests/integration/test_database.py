from sqlalchemy.orm import Session

from reklamacije.infrastructure.database.engine import integrity_check, make_engine
from reklamacije.infrastructure.database.meta import AppMeta, initialize


def test_pragmas(app_paths):
    engine = make_engine(app_paths.database_file)
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
    engine.dispose()


def test_meta_idempotent_and_preserved(app_paths):
    engine = make_engine(app_paths.database_file)
    first = initialize(engine)
    engine.dispose()
    engine = make_engine(app_paths.database_file)  # "ponovno pokretanje"
    second = initialize(engine)
    assert first["created_at"] == second["created_at"]
    with Session(engine) as s:
        assert s.get(AppMeta, "created_with_version") is not None
    assert integrity_check(engine) == "ok"
    engine.dispose()
