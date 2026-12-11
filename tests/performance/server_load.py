# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – vidi ADR-028)
"""Proba opterećenja: server sa mnogo reklamacija i dva računara (priprema za stvarni rad).

Nije deo ``pytest``-a (traje minutima). Pokretanje:

    uv run --group server --group server-dev python tests/performance/server_load.py --broj 50000

Pravi PostgreSQL (pgembed), pravi HTTP (uvicorn na ovom računaru, bez TLS-a), pravi program
(lokalne kopije sa SQLCipher-om). Podaci su izmišljeni. Rezultat: tabela vremena na ekranu i JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import socket
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))

PASSWORD = "Probna-lozinka-2026"
FIRST = ["Petar", "Marko", "Jelena", "Ana", "Milan", "Dragana", "Nikola", "Ivana", "Đorđe", "Šćepan", "Žarko"]
LAST = ["Petrović", "Jovanović", "Nikolić", "Marković", "Đorđević", "Stojanović", "Ilić", "Čolić", "Živković"]
ITEMS = ["Usisivač", "Fen za kosu", "Mikser", "Toster", "Pegla", "Bojler", "Frižider", "Veš mašina", "Telefon"]
results: list[tuple[str, float, str]] = []


def measure(label: str, fn: Callable[[], Any], note: Callable[[Any], str] | None = None) -> Any:
    t0 = time.perf_counter()
    out = fn()
    dt = time.perf_counter() - t0
    text = note(out) if note else ""
    results.append((label, dt, text))
    print(f"  {label:<58} {dt:8.2f} s  {text}", flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--broj", type=int, default=50_000, help="broj reklamacija")
    ap.add_argument("--prilozi", type=int, default=1_000, help="broj reklamacija sa prilogom (150 KB)")
    ap.add_argument("--niti", type=int, default=4, help="niti za unos podataka")
    ap.add_argument("--izlaz", default="", help="JSON sa rezultatima")
    ap.add_argument("--profil", action="store_true", help="profil prve sinhronizacije (analiza)")
    ap.add_argument("--samo-sinhronizacija", action="store_true", help="kraj posle prve sinhronizacije")
    args = ap.parse_args()

    import pgembed
    import uvicorn
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    from reklamacije.apps.server.app import create_app
    from reklamacije.core.complaints.enums import ConsumerRequest, Module
    from reklamacije.core.complaints.status import Status
    from reklamacije.core.security.permissions import Role, Scope
    from reklamacije.core.services.auth import AuthService
    from reklamacije.core.services.complaints import (
        AttachmentInput, B2CInput, ComplaintService, ConsumerData, ItemInput, SearchFilter,
    )
    from reklamacije.core.services.org import EntityData, StoreData
    from reklamacije.core.services.platform import PlatformService
    from reklamacije.core.services.reports import ReportFilter
    from reklamacije.infrastructure.paths import AppPaths
    from reklamacije.infrastructure.remote.connection import ServerConnection
    from reklamacije.infrastructure.remote.http import HttpTransport
    from reklamacije.infrastructure.remote.mode import ServerMode
    from reklamacije.infrastructure.remote.replica import Replica
    from reklamacije.infrastructure.remote.services import SERVICES
    from reklamacije.infrastructure.security.keystore import MemoryKeyStore
    from reklamacije.infrastructure.server_db.migrate import upgrade
    from reklamacije.infrastructure.server_db.store import PostgresStore, app_url, request_context

    work = Path(tempfile.mkdtemp(prefix="dnevnik-proba-"))
    print(f"Radni folder: {work}")
    pg = pgembed.get_server(  # pyright: ignore[reportPrivateImportUsage]
        work / "pg", cleanup_mode="stop")
    try:
        url = make_url(pg.get_uri()).set(drivername="postgresql+psycopg")
        admin_engine = create_engine(url, isolation_level="AUTOCOMMIT")
        with admin_engine.connect() as c:
            c.execute(text('CREATE DATABASE "proba"'))
        db_url = url.set(database="proba").render_as_string(hide_password=False)
        system = PostgresStore(db_url, rls=False, attachment_key=os.urandom(32))
        upgrade(system.engine)
        data = PostgresStore(app_url(db_url), rls=True)
        PlatformService(system).create_owner("vlasnik", "Vlasnik", PASSWORD)

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(system, data), host="127.0.0.1", port=port,
                                               log_level="warning", access_log=False))
        threading.Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.05)
        base = f"http://127.0.0.1:{port}"

        # ---- firma, administrator i prvi računar (kao u programu)
        owner = ServerConnection(HttpTransport(base))
        owner.login("vlasnik", PASSWORD, "")
        firm: Any = owner.transport.request("POST", "/api/v1/platforma/firme", {"naziv": "Probna firma"}, owner.token)[1]
        code: Any = owner.transport.request("POST", f"/api/v1/platforma/firme/{firm['id']}/poziv", None, owner.token)[1]
        reg = ServerConnection(HttpTransport(base)).accept_invite(code["kod"], "admin", "Admin", PASSWORD, "Kancelarija")

        def computer(token: str, username: str, name: str) -> ServerMode:
            conn = ServerConnection(HttpTransport(base, timeout=300))
            ctx = conn.login(username, PASSWORD, token)
            replica = Replica(AppPaths(work / name), MemoryKeyStore())
            replica.open()
            replica.remember_login(PASSWORD, ctx)
            local = {n: cls(replica.store) for n, cls in SERVICES.items()}
            return ServerMode(conn, replica, local, ctx, online=True)

        a = computer(reg.device_token, "admin", "racunar-a")
        org = a.proxies["org"]
        entity = org.create_business_entity(a.ctx, EntityData(name="Trgovina d.o.o.", pib="123456789",
                                                             maticni_broj="12345678", city="Beograd"))
        stores = [org.create_store(a.ctx, entity, StoreData(name=f"Prodavnica {i}", code=f"P{i}"))
                  for i in range(1, 7)]

        # ---- unos podataka: isti servis kao na serveru, pod RLS-om, bez HTTP-a (brže)
        tid, admin_id = uuid.UUID(firm["id"]), a.ctx.user_id
        ctx = AuthService(system).context(admin_id, tid)
        attach_every = max(1, args.broj // args.prilozi) if args.prilozi else 0
        start_day = date(2026, 1, 1)

        def make(n: int) -> None:
            rng = random.Random(n)
            svc = ComplaintService(data)
            with request_context(tid, admin_id):
                for i in range(n, args.broj, args.niti):
                    received = start_day + timedelta(days=rng.randrange(330))
                    att = ([AttachmentInput(filename=f"racun-{i}.pdf", data=b"%PDF-1.4 " + rng.randbytes(150_000))]
                           if attach_every and i % attach_every == 0 else [])
                    r = svc.create_b2c(ctx, B2CInput(
                        store_id=stores[rng.randrange(len(stores))],
                        consumer=ConsumerData(name=f"{rng.choice(FIRST)} {rng.choice(LAST)} {i}",
                                              phone=f"06{rng.randrange(10**7, 10**8)}"),
                        received_at=datetime(received.year, received.month, received.day, 10, tzinfo=UTC),
                        purchase_date=received - timedelta(days=rng.randrange(1, 300)),
                        proof_of_purchase=f"Račun {i}", consumer_request=ConsumerRequest.OPRAVKA,
                        defect_description="Ne radi kako treba posle kraćeg korišćenja.",
                        items=[ItemInput(name=rng.choice(ITEMS)) for _ in range(rng.randint(1, 3))],
                        attachments=att))
                    if rng.random() < 0.3:
                        svc.change_status(ctx, r.complaint_id, Status.U_OBRADI)
                    if i and i % 5000 < args.niti:
                        print(f"    unos: {i}", flush=True)

        def fill() -> None:
            threads = [threading.Thread(target=make, args=(k,)) for k in range(args.niti)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()

        print(f"\nUnos {args.broj} reklamacija ({args.prilozi} sa prilogom):")
        measure(f"unos {args.broj} reklamacija (server, {args.niti} niti)", fill)
        with system.engine.connect() as c:
            size = c.execute(text("SELECT pg_database_size(current_database())")).scalar_one()
        results.append(("veličina baze servera", 0.0, f"{size / 1048576:.0f} MB"))
        print(f"  veličina baze servera: {size / 1048576:.0f} MB")

        print("\nRačunar A (administrator, sve prodavnice):")
        import cProfile
        import pstats

        prof: cProfile.Profile | None = None
        sql_time: dict[str, list[float]] = {}
        if args.profil:  # gde odlazi vreme prve sinhronizacije (samo za analizu)

            from sqlalchemy import event

            @event.listens_for(a.replica.store.engine, "before_cursor_execute")
            def _b(conn, cursor, stmt, params, context, many):  # noqa: ANN001, ANN202
                conn.info["t0"] = time.perf_counter()

            @event.listens_for(a.replica.store.engine, "after_cursor_execute")
            def _a(conn, cursor, stmt, params, context, many):  # noqa: ANN001, ANN202
                key = " ".join(stmt.split()[:4])[:70]
                sql_time.setdefault(key, []).append(time.perf_counter() - conn.info["t0"])

            prof = cProfile.Profile()
            prof.enable()
        measure("prva sinhronizacija (svi podaci i prilozi)", lambda: a.replica.sync(a.connection, a.ctx),
                lambda r: f"{r}")
        if prof is not None:
            prof.disable()
            pstats.Stats(prof).sort_stats("cumulative").print_stats(5)
            for key, ts in sorted(sql_time.items(), key=lambda kv: -sum(kv[1]))[:15]:
                print(f"  SQL {sum(ts):7.2f} s  {len(ts):7d}×  {key}")

        if args.samo_sinhronizacija:
            server.should_exit = True
            return 0
        db_file = sum(p.stat().st_size for p in (work / "racunar-a").rglob("*") if p.is_file())
        results.append(("lokalna kopija A na disku", 0.0, f"{db_file / 1048576:.0f} MB"))
        print(f"  lokalna kopija A na disku: {db_file / 1048576:.0f} MB")
        cx = a.proxies["complaints"]
        measure("lista, prva strana (server)", lambda: cx.rows(a.ctx, SearchFilter()), lambda r: f"{r[1]} ukupno")
        measure("lista, strana 500 (server)", lambda: cx.rows(a.ctx, SearchFilter(page=500)))
        measure("pretraga po imenu kupca (server)", lambda: cx.rows(a.ctx, SearchFilter(text="Đorđević 4")),
                lambda r: f"{r[1]} nađeno")
        measure("filter: prodavnica + status (server)",
                lambda: cx.rows(a.ctx, SearchFilter(store_id=stores[0], statuses=[Status.U_OBRADI])),
                lambda r: f"{r[1]} nađeno")
        measure("samo istekli rokovi (server)", lambda: cx.rows(a.ctx, SearchFilter(overdue_only=True)),
                lambda r: f"{r[1]} nađeno")
        first_id = cx.rows(a.ctx, SearchFilter())[0][0].id
        measure("otvaranje reklamacije (server)", lambda: cx.get(a.ctx, first_id))
        measure("kontrolna tabla (server)", lambda: cx.dashboard(a.ctx, entity, Module.B2C))
        measure("obaveštenja (server)", lambda: a.proxies["settings"].notifications(a.ctx, date(2026, 12, 11)),
                lambda r: f"{len(r)} prikazano")
        rep = a.proxies["reports"]
        f = ReportFilter(business_entity_id=entity, module=Module.B2C, date_from=start_day, date_to=date(2026, 12, 31))
        for kind in ("period", "prodavnica", "artikal", "status", "rokovi", "vreme"):
            measure(f"izveštaj „{kind}“ za godinu (server)", lambda k=kind: rep.build(a.ctx, k, f))
        report = rep.build(a.ctx, "kupac", f)
        measure("izveštaj „kupac“ za godinu (server)", lambda: rep.build(a.ctx, "kupac", f),
                lambda _r: f"{len(report.rows)} redova")
        loc = a.local["complaints"]
        measure("lista, prva strana (lokalna kopija)", lambda: loc.rows(a.ctx, SearchFilter()))
        measure("pretraga po imenu kupca (lokalna kopija)", lambda: loc.rows(a.ctx, SearchFilter(text="Đorđević 4")))
        measure("nova reklamacija (server)", lambda: cx.create_b2c(a.ctx, B2CInput(
            store_id=stores[0], consumer=ConsumerData(name="Novi Kupac", phone="060111222"),
            received_at=datetime(2026, 12, 11, 10, tzinfo=UTC), purchase_date=date(2026, 12, 1),
            proof_of_purchase="Račun", consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.",
            items=[ItemInput(name="Toster")])))
        measure("sinhronizacija posle 1 izmene", lambda: a.replica.sync(a.connection, a.ctx), lambda r: f"{r}")

        print("\nRačunar B (prodavac, jedna prodavnica):")
        dev = ServerConnection(HttpTransport(base)).register_device(a.connection.create_device_code(), "Kasa")
        op = a.proxies["users"].create_user(a.ctx, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
        a.proxies["users"].set_scopes(a.ctx, op, [Scope(business_entity_id=entity, store_id=stores[1], module="B2C")])
        b = computer(dev.device_token, "prodavac", "racunar-b")
        measure("prva sinhronizacija (samo njegova prodavnica)", lambda: b.replica.sync(b.connection, b.ctx),
                lambda r: f"{r}")
        measure("lista, prva strana (server)", lambda: b.proxies["complaints"].rows(b.ctx, SearchFilter()),
                lambda r: f"{r[1]} ukupno")

        print("\nDva računara istovremeno (po 20 lista i pretraga):")

        def burst(mode: ServerMode) -> None:
            for k in range(20):
                mode.proxies["complaints"].rows(mode.ctx, SearchFilter(page=k + 1, text="" if k % 2 else "Ilić"))

        def both() -> None:
            ts = [threading.Thread(target=burst, args=(m,)) for m in (a, b)]
            for th in ts:
                th.start()
            for th in ts:
                th.join()

        measure("40 zahteva sa dva računara", both)
        server.should_exit = True
    finally:
        pg.cleanup()
        import shutil

        shutil.rmtree(work, ignore_errors=True)  # izmišljeni podaci – ne ostaju na disku
    if args.izlaz:
        Path(args.izlaz).write_text(json.dumps([{"merenje": l, "sekundi": round(t, 3), "napomena": n}
                                                for l, t, n in results], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
