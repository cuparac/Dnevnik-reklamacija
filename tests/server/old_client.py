"""Radnje starijeg programa uz novi server. Pokreće ga ``test_old_clients.py`` u zasebnom procesu, sa kodom te starije
izmene – zato koristi samo ono što postoji od izmene 3. Ispisuje jedan red po radnji: ``OK`` ili ``GREŠKA``."""

import os
import sys
import time
import traceback
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import reklamacije
from reklamacije.core.complaints.enums import ConsumerRequest, Decision, Module
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import PermissionDenied
from reklamacije.core.services.complaints import AttachmentInput, B2CInput, ConsumerData, ItemInput, SearchFilter
from reklamacije.core.services.reports import ReportFilter
from reklamacije.infrastructure.documents.excel import render_xlsx
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.remote.connection import ServerConnection
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.remote.mode import ServerMode
from reklamacije.infrastructure.remote.replica import Replica
from reklamacije.infrastructure.remote.services import SERVICES
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

URL, TOKEN, ENTITY, STORE, OTHER, TMP, SOURCE = sys.argv[1:]
PASSWORD = os.environ["PROBA_LOZINKA"]
entity, store, other = uuid.UUID(ENTITY), uuid.UUID(STORE), uuid.UUID(OTHER)
assert Path(reklamacije.__file__).is_relative_to(SOURCE), "nije učitan stariji program"
failed = False


def step(name: str, fn: Callable[[], Any]) -> Any:
    global failed
    try:
        result = fn()
        print("OK", name)
        return result
    except Exception:  # noqa: BLE001 – ispisuju se sve neuspele radnje, ne samo prva
        failed = True
        print("GREŠKA", name, traceback.format_exc()[-900:])
        return None


def sign_in(username):
    conn = ServerConnection(HttpTransport(URL))
    ctx = conn.login(username, PASSWORD, TOKEN)
    replica = Replica(AppPaths(Path(TMP) / uuid.uuid4().hex), MemoryKeyStore())
    replica.open()
    replica.remember_login(PASSWORD, ctx)
    mode = ServerMode(conn, replica, {n: cls(replica.store) for n, cls in SERVICES.items()}, ctx, online=True)
    mode.load_info()
    return mode, mode.proxies, ctx


def create(p, ctx, where):
    now = datetime.now()
    return p["complaints"].create_b2c(ctx, B2CInput(
        store_id=where, consumer=ConsumerData(name="Probni Kupac", phone="060111222"),
        received_at=now - timedelta(hours=2), purchase_date=(now - timedelta(days=9)).date(), proof_of_purchase="R1",
        consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.", items=[ItemInput(name="Artikal")],
        attachments=[AttachmentInput(filename="racun.pdf", data=b"%PDF-1.4 racun")]))


def print_document(p, ctx, cid, kind):
    doc = p["documents"].prepare(ctx, cid, kind)
    pdf = p["documents"].render(doc)
    assert pdf.startswith(b"%PDF")
    p["documents"].issue(ctx, cid, doc, pdf)


def denied(fn):
    try:
        fn()
    except PermissionDenied:
        return
    raise AssertionError("server je dozvolio radnju van opsega")


# ---- prodavac jedne prodavnice
mode, p, ctx = step("prijava prodavca", lambda: sign_in("prodavac"))
cid = step("nova reklamacija sa prilogom", lambda: create(p, ctx, store)).complaint_id
step("tuđa prodavnica se odbija", lambda: denied(lambda: create(p, ctx, other)))
step("kontrolna tabla i pretraga", lambda: (p["complaints"].dashboard(ctx, entity, Module.B2C), p["complaints"].rows(ctx, SearchFilter())))
step("otvaranje reklamacije", lambda: p["complaints"].get(ctx, cid))
step("promena statusa", lambda: p["complaints"].change_status(ctx, cid, Status.U_OBRADI))
step("štampa potvrde", lambda: print_document(p, ctx, cid, "potvrda_prijema"))
step("artikli i partneri", lambda: (p["catalog"].search_products(ctx, "a"), p["catalog"].search_partners(ctx, "")))
step("sinhronizacija prodavca", mode.sync)

# ---- administrator
mode, p, ctx = step("prijava administratora", lambda: sign_in("admin"))
step("odgovor kupcu", lambda: p["complaints"].record_response(
    ctx, cid, sent_on=date.today(), delivered_on=None, decision=Decision.PRIHVACENA, proposed_resolution="Zamena."))
if hasattr(p["complaints"], "record_message") and "record_message" in dir(SERVICES["complaints"]):  # izmena 23
    step("poruka kupcu", lambda: p["complaints"].record_message(ctx, cid, "Reklamacija je prihvacena."))
if hasattr(mode.connection, "send_video"):  # izmena 23
    def send_video():
        source, target = Path(TMP) / "snimak.mp4", Path(TMP) / "preuzet.mp4"
        source.write_bytes(b"\0\0\0\x18ftypisom" + b"0" * 9_000_000)
        mode.connection.send_video(cid, source, lambda *_: None)
        for _ in range(100):
            if not mode.connection.pending_videos(cid):
                break
            time.sleep(0.1)
        doc = next(d for d in p["complaints"].get(ctx, cid)["documents"] if d.kind == "video")
        mode.connection.fetch_video(doc.id, doc.size, target, lambda *_: None)
        assert target.stat().st_size == doc.size

    step("slanje i preuzimanje snimka", send_video)
step("štampa odgovora", lambda: print_document(p, ctx, cid, "odgovor"))
step("korisnici i organizacija", lambda: (p["users"].list_users(ctx), p["org"].list_stores(ctx, entity)))
today = date.today()
for module in (Module.B2C, Module.B2B):
    f = ReportFilter(entity, module, today - timedelta(days=300), today)
    for kind in p["reports"].kinds(module):
        def report(kind=kind, f=f):
            rep = p["reports"].build(ctx, kind, f)
            assert p["documents"].render(p["reports"].document(ctx, rep, f)).startswith(b"%PDF")
            xrep, issuer = p["reports"].excel_report(ctx, rep, f)
            assert render_xlsx(xrep, issuer)
            p["reports"].record_export(ctx, rep, f, "pdf")
        step(f"izveštaj {module.value} {kind}", report)
if "audit" in p:
    from reklamacije.core.services import audit

    step("evidencija aktivnosti", lambda: p["audit"].entries(ctx, ctx.tenant_id, audit.AuditFilter())
         if hasattr(audit, "AuditFilter") else p["audit"].list_for_tenant(ctx, ctx.tenant_id))
    if hasattr(audit.AuditService, "verify"):  # izmena 17
        step("provera evidencije", lambda: p["audit"].verify(ctx))
    if hasattr(audit.AuditService, "access_log"):
        step("prijave i pokušaji", lambda: p["audit"].access_log(ctx, ctx.tenant_id, audit.AuditFilter()))
step("uređaji firme i kod za računar", lambda: (mode.connection.devices(), mode.connection.create_device_code()))
if hasattr(mode.connection, "create_phone_code"):  # izmena 14
    from reklamacije.core.devices import DeviceKind

    step("kod za veb", lambda: mode.connection.create_phone_code(DeviceKind.VEB))
if hasattr(mode.connection, "clear_trial_data"):  # izmena 21; ovde se samo proverava da pogrešna reč ne briše ništa
    from reklamacije.core.errors import ValidationError

    def refused():
        try:
            mode.connection.clear_trial_data("ne", PASSWORD)
        except ValidationError:
            return
        raise AssertionError("brisanje nije odbijeno")

    step("brisanje probnih reklamacija traži potvrdu", refused)
if "delete_store" in dir(SERVICES["org"]):  # izmena 32
    from reklamacije.core.services.org import StoreData

    step("brisanje prodavnice bez reklamacija",
         lambda: p["org"].delete_store(ctx, p["org"].create_store(ctx, entity, StoreData(name="Greškom", code="X"))))
step("sinhronizacija administratora", mode.sync)
mode.online = False
step("pregled bez veze", lambda: p["complaints"].get(ctx, cid))
sys.exit(1 if failed else 0)
