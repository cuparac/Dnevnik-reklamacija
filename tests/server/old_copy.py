"""Računar sa starijim programom i trajnom lokalnom kopijom, za ``test_trial_reset.py`` (zaseban proces, kod starije izmene).
Prijavi se, sinhronizuje i ispiše šta je u kopiji ili vrstu greške. Ključ kopije je u fajlu, da bi je posle otvorio novi program."""

import os
import pickle
import sys
from pathlib import Path

from sqlalchemy import select

import reklamacije
from reklamacije.infrastructure.database.models import Complaint
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.remote.replica import Replica
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

url, token, folder, source = sys.argv[1:]
assert Path(reklamacije.__file__).is_relative_to(source), "nije učitan stariji program"
password, keys = os.environ["PROBA_LOZINKA"], Path(folder) / "kljuc-probe"
store = MemoryKeyStore()
if keys.exists():
    store._data = pickle.loads(keys.read_bytes())
conn = ServerConnection(HttpTransport(url))
ctx = conn.login("admin", password, token)
replica = Replica(AppPaths(Path(folder) / "kopija"), store)
replica.open()
replica.remember_login(password, ctx)
try:
    replica.sync(conn, ctx)
    print("SINHRONIZACIJA ok")
except Exception as exc:  # noqa: BLE001 – ishod je ono što se proverava
    print("SINHRONIZACIJA", type(exc).__name__)
with replica.store.session() as s:
    print("KOPIJA", " ".join(sorted(s.scalars(select(Complaint.number_display)))))
replica.close()
keys.write_bytes(pickle.dumps(store._data))
