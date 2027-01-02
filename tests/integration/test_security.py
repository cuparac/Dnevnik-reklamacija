import os
import sys
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from conftest import PASSWORD
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import (
    AuthenticationError, ConflictError, NotFound, PermissionDenied, ValidationError,
)
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.auth import AppSession
from reklamacije.core.services.complaints import SearchFilter
from reklamacije.core.services.org import EntityData, StoreData
from reklamacije.infrastructure.database.models import Store, new_id

from integration.test_complaints import b2c


def second_tenant(world):
    p, org = world.svc["platform"], world.svc["org"]
    t2 = p.create_tenant(world.owner, "Firma B")
    a2 = p.create_tenant_admin(world.owner, t2, "admin2", "Admin B", PASSWORD)
    ctx2 = world.svc["auth"].context(a2, t2)
    e2 = org.create_business_entity(ctx2, EntityData(name="Druga firma"))
    s2 = org.create_store(ctx2, e2, StoreData(name="Radnja B"))
    return t2, ctx2, e2, s2


# ------------------------------------------------------------ vlasnik platforme
def test_owner_created_only_once(world):
    with pytest.raises(ConflictError):
        world.svc["platform"].create_owner("drugi", "Drugi", PASSWORD)


def test_owner_has_no_default_access_to_client_data(world):
    r = b2c(world)
    with pytest.raises(PermissionDenied):
        world.svc["auth"].context(world.owner_id, world.tenant)
    with pytest.raises(ValidationError):  # kontekst vlasnika nema firmu
        world.svc["complaints"].search(world.owner, SearchFilter())
    assert r.complaint_id


def test_support_access_grant_is_view_only_and_time_limited(world):
    r = b2c(world)
    p, auth, svc = world.svc["platform"], world.svc["auth"], world.svc["complaints"]
    with pytest.raises(PermissionDenied):  # vlasnik ne može sam sebi da odobri
        p.grant_support_access(world.owner, world.owner_id, 2, "podrška")
    gid = p.grant_support_access(world.admin, world.owner_id, 2, "provera greške")
    sup = auth.context(world.owner_id, world.tenant)
    assert svc.get(sup, r.complaint_id)["complaint"].id == r.complaint_id
    assert svc.search(sup, SearchFilter())[1] == 1
    with pytest.raises(PermissionDenied):
        svc.change_status(sup, r.complaint_id, Status.U_OBRADI)
    world.clock.advance(hours=3)
    with pytest.raises(PermissionDenied):
        auth.context(world.owner_id, world.tenant)
    world.clock.advance(hours=-3)
    p.revoke_support_access(world.admin, gid)
    with pytest.raises(PermissionDenied):
        auth.context(world.owner_id, world.tenant)


def test_owner_cannot_be_deactivated(world):
    with pytest.raises(PermissionDenied):
        world.svc["users"].set_active(world.admin, world.owner_id, False)
    with pytest.raises(PermissionDenied):
        world.svc["users"].set_active(world.admin, world.admin_id, False)


# ------------------------------------------------------------ izolacija firmi
def test_tenant_isolation_in_services(world):
    r = b2c(world)
    t2, ctx2, e2, s2 = second_tenant(world)
    svc = world.svc["complaints"]
    with pytest.raises(NotFound):
        svc.get(ctx2, r.complaint_id)
    assert svc.search(ctx2, SearchFilter())[1] == 0
    with pytest.raises(NotFound):  # prodavnica druge firme
        b2c(world, store=s2)
    with pytest.raises(PermissionDenied):  # korisnik nije član firme A
        world.svc["auth"].context(ctx2.user_id, world.tenant)


def test_composite_fk_rejects_mixing_tenants_in_db(world):
    t2, ctx2, e2, s2 = second_tenant(world)
    with world.store.session() as s:
        with pytest.raises(IntegrityError):
            with s.begin():
                # prodavnica firme A pod pravnim licem firme B
                s.add(Store(tenant_id=world.tenant, business_entity_id=e2, name="Mešavina"))


# ------------------------------------------------------------ uloge i opseg
def test_roles_and_store_scope(world):
    users, auth, svc = world.svc["users"], world.svc["auth"], world.svc["complaints"]
    ro = users.create_user(world.admin, "citalac", "Čitalac", PASSWORD, Role.READ_ONLY)
    op = users.create_user(world.admin, "operater", "Operater", PASSWORD, Role.OPERATOR)
    users.set_scopes(world.admin, op, [Scope(business_entity_id=world.entity, store_id=world.store_a,
                                             module="B2C")])
    r_a = b2c(world)
    r_b = b2c(world, store=world.store_b)
    ro_ctx, op_ctx = auth.context(ro, world.tenant), auth.context(op, world.tenant)
    assert svc.search(ro_ctx, SearchFilter())[1] == 2
    with pytest.raises(PermissionDenied):
        svc.change_status(ro_ctx, r_a.complaint_id, Status.U_OBRADI)
    # operater vidi i menja samo svoju prodavnicu
    assert svc.search(op_ctx, SearchFilter())[1] == 1
    svc.change_status(op_ctx, r_a.complaint_id, Status.U_OBRADI)
    with pytest.raises(PermissionDenied):
        svc.get(op_ctx, r_b.complaint_id)
    with pytest.raises(PermissionDenied):  # odluka zahteva pravo odobravanja
        svc.change_status(op_ctx, r_a.complaint_id, Status.PRIHVACENA)
    with pytest.raises(PermissionDenied):
        users.create_user(op_ctx, "x", "x", PASSWORD, Role.OPERATOR)


def test_templates_and_individual_rights(world):
    """ADR-032: šablon (radno mesto) daje prava; administrator može pojedinačno da ih prilagodi."""
    from datetime import date

    from integration.test_complaints import RECEIVED
    from reklamacije.core.complaints.enums import ConsumerRequest
    from reklamacije.core.security.permissions import Action
    from reklamacije.core.services.catalog import PartnerData
    from reklamacije.core.services.complaints import B2CInput, ConsumerData, ItemInput

    users, auth, svc, cat = world.svc["users"], world.svc["auth"], world.svc["complaints"], world.svc["catalog"]
    boss = users.create_user(world.admin, "poslovodja", "Poslovođa", PASSWORD, Role.STORE_MANAGER)
    clerk = users.create_user(world.admin, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    books = users.create_user(world.admin, "knjige", "Knjigovodstvo", PASSWORD, Role.ACCOUNTING)
    r = b2c(world)
    boss_ctx, clerk_ctx = auth.context(boss, world.tenant), auth.context(clerk, world.tenant)

    def new_complaint(ctx):
        return svc.create_b2c(ctx, B2CInput(
            store_id=world.store_a, consumer=ConsumerData(name="Kupac", phone="060123456"),
            received_at=RECEIVED, items=[ItemInput(name="Fen")], consumer_request=ConsumerRequest.OPRAVKA,
            defect_description="x", proof_of_purchase="Račun 5", purchase_date=date(2026, 11, 20)))

    # poslovođa: odluka da, storno ne; prodavac: odluka ne
    svc.change_status(boss_ctx, r.complaint_id, Status.U_OBRADI)
    with pytest.raises(PermissionDenied):
        svc.change_status(clerk_ctx, r.complaint_id, Status.PRIHVACENA)
    svc.change_status(boss_ctx, r.complaint_id, Status.PRIHVACENA)
    r2 = b2c(world)
    with pytest.raises(PermissionDenied):
        svc.change_status(boss_ctx, r2.complaint_id, Status.STORNIRANA)
    # knjigovodstvo: samo pregled i izveštaji; bez unosa, izmena, partnera
    books_ctx = auth.context(books, world.tenant)
    assert books_ctx.can(Action.EXPORT) and not books_ctx.can(Action.EDIT)
    assert svc.search(books_ctx, SearchFilter())[1] == 2
    with pytest.raises(PermissionDenied):
        new_complaint(books_ctx)
    with pytest.raises(PermissionDenied):
        cat.create_partner(books_ctx, PartnerData(name="Novi partner"))

    # prilagođeno: prodavac dobija odluku, a gubi unos novih reklamacija i partnere
    users.set_role(world.admin, clerk, Role.OPERATOR, frozenset({Action.EDIT, Action.APPROVE}))
    clerk_ctx = auth.context(clerk, world.tenant)
    assert clerk_ctx.allowed == {Action.VIEW, Action.EDIT, Action.APPROVE}
    svc.change_status(clerk_ctx, r2.complaint_id, Status.ODBIJENA)
    with pytest.raises(PermissionDenied):
        new_complaint(clerk_ctx)
    with pytest.raises(PermissionDenied):
        cat.create_partner(clerk_ctx, PartnerData(name="Novi partner"))
    row = next(u for u in users.list_users(world.admin) if u.user_id == clerk)
    assert row.actions == {Action.EDIT, Action.APPROVE}
    # ista prava kao šablon → čuva se kao šablon; „vrati na šablon“
    users.set_role(world.admin, clerk, Role.OPERATOR, frozenset(
        {Action.CREATE, Action.EDIT, Action.EXPORT, Action.CATALOG}))
    assert next(u for u in users.list_users(world.admin) if u.user_id == clerk).actions is None
    new_complaint(auth.context(clerk, world.tenant))

    # administrator firme uvek ima sva prava; sopstvena prava se ne menjaju; samo administrator menja prava
    with pytest.raises(ValidationError):
        users.set_role(world.admin, boss, Role.TENANT_ADMIN, frozenset({Action.EDIT}))
    with pytest.raises(PermissionDenied):
        users.set_role(world.admin, world.admin_id, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        users.set_role(boss_ctx, clerk, Role.MANAGER)
    # promena prava je u evidenciji
    log = [e for e in AuditService(world.store, world.clock).list_for_tenant(world.admin, world.tenant)
           if e.action == "korisnik.uloga_promenjena"]
    assert any("operator:edit,approve" in str(e.details) for e in log)


# ------------------------------------------------------------ prijava i zaključavanje
def test_login_lockout_and_unlock_after_timeout(world):
    auth = world.svc["auth"]
    assert auth.login("admin", PASSWORD) == world.admin_id
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            auth.login("admin", "pogresna-lozinka-1")
    with pytest.raises(AuthenticationError, match="zaključan"):
        auth.login("admin", PASSWORD)
    world.clock.advance(minutes=16)
    assert auth.login("admin", PASSWORD) == world.admin_id
    with pytest.raises(AuthenticationError):
        auth.login("nepostojeci", PASSWORD)


def test_session_locks_after_inactivity(world):
    auth = world.svc["auth"]
    sess = AppSession(world.admin, world.clock())
    assert not sess.is_locked(world.clock() + timedelta(minutes=9))
    assert sess.is_locked(world.clock() + timedelta(minutes=10))
    with pytest.raises(AuthenticationError):
        sess.unlock(auth, "admin", "pogresna-lozinka-1", world.clock())
    sess.unlock(auth, "admin", PASSWORD, world.clock())
    assert not sess.locked


# ------------------------------------------------------------ audit
@pytest.mark.local_only  # na serveru: tests/server/test_server_db.py (trigeri PostgreSQL-a)
def test_audit_chain_detects_tampering(world, app_paths, keystore):
    b2c(world)
    audit = AuditService(world.store)
    assert audit.verify_chain() == []
    logs = audit.list_for_tenant(world.admin, world.tenant)
    actions = {entry.action for entry in logs}
    assert {"reklamacija.kreirana", "prodavnica.kreirana", "korisnik.kreiran"} <= actions
    # zaobilaženjem trigera (direktno, van aplikacije) – lanac otkriva izmenu
    with world.store.engine.begin() as c:
        c.execute(text("DROP TRIGGER audit_logs_no_update"))
        c.execute(text("UPDATE audit_logs SET action='izmenjeno' WHERE seq = 2"))
    assert audit.verify_chain()


def test_no_personal_data_in_audit_or_logs(world, app_paths):
    import logging

    b2c(world)
    for h in logging.getLogger("reklamacije").handlers:
        h.flush()
    with world.store.engine.connect() as c:
        details = " ".join(str(r[0]) for r in c.execute(text("SELECT details FROM audit_logs")))
    assert "Petrović" not in details and "060111222" not in details
    for f in app_paths.logs.glob("*.log*"):
        content = f.read_text(encoding="utf-8", errors="ignore")
        assert "Petrović" not in content and PASSWORD not in content


@pytest.mark.skipif(os.environ.get("DNEVNIK_TEST_KEYCHAIN") != "1", reason="samo uz DNEVNIK_TEST_KEYCHAIN=1")
def test_macos_keychain_roundtrip():
    from reklamacije.infrastructure.security.keystore import KeyStoreError, MacKeychainKeyStore

    ks = MacKeychainKeyStore(service="rs.mj.dnevnikreklamacija.test")
    name = f"test-{uuid.uuid4().hex[:8]}"
    try:
        ks.put(name, b"k" * 32)
        assert ks.get(name) == b"k" * 32
        with pytest.raises(KeyStoreError):  # postojeći ključ se nikad ne prepisuje
            ks.put(name, b"z" * 32)
        assert ks.get(name) == b"k" * 32
    finally:
        ks.delete(name)
    assert ks.get(name) is None



def test_key_windows_cannot_unlock(tmp_path, monkeypatch):
    """Ključ koji Windows više ne otključava: unosi se ključ za oporavak ili se računar povezuje ponovo; ništa se ne briše."""
    import reklamacije.infrastructure.remote.outbox as outbox
    from reklamacije.infrastructure.database.datastore import DataState, DataStore
    from reklamacije.infrastructure.paths import AppPaths, ensure_layout
    from reklamacije.infrastructure.remote.replica import Replica
    from reklamacije.infrastructure.security.keystore import KeyStoreError, WindowsDpapiKeyStore

    account = b"stari:"

    def call(self, fn, data):
        if fn == "CryptProtectData":
            return account + data
        if not data.startswith(account):
            raise KeyStoreError("Windows DPAPI greška")
        return data[len(account):]

    monkeypatch.setattr(WindowsDpapiKeyStore, "__init__", lambda self, folder: setattr(self, "_folder", folder))
    monkeypatch.setattr(WindowsDpapiKeyStore, "_call", call)
    ks = WindowsDpapiKeyStore(tmp_path / "keys")
    local, tenant = DataStore(ensure_layout(AppPaths(tmp_path / "lokalno")), ks), uuid.uuid4()
    recovery = local.create_new()
    local.close()
    replica = Replica(AppPaths(tmp_path / "kopija"), ks)
    replica.open()
    replica.close()
    unsent = AppPaths(tmp_path / "pc")
    assert not outbox.set_aside_unreadable(unsent, ks, tenant)  # ispravan ključ – ništa se ne sklanja

    account = b"novi:"
    assert local.state() is DataState.KEY_MISSING
    local.open_with_recovery_key(recovery)
    local.close()
    assert local.state() is DataState.READY
    replica.open()  # podaci su na serveru – nova prazna kopija
    assert replica.cursor == 0
    replica.close()
    with pytest.raises(outbox.OutboxError):
        outbox.open_outbox(unsent, ks, tenant)
    assert outbox.set_aside_unreadable(unsent, ks, tenant)
    assert list(unsent.root.glob("Neposlato/*-necitljivo-*/neposlato.db"))
    outbox.open_outbox(unsent, ks, tenant).close()
    assert len(list((tmp_path / "keys").glob("*.necitljiv-*"))) == 3
    with pytest.raises(KeyStoreError):  # čitljiv ključ se i dalje ne prepisuje
        ks.put(local.key_name, b"z" * 32)


@pytest.mark.skipif(sys.platform != "win32", reason="samo Windows (DPAPI)")
def test_windows_dpapi_roundtrip_and_datastore(app_paths):
    from reklamacije.infrastructure.database.datastore import DataState, DataStore
    from reklamacije.infrastructure.security.keystore import KeyStoreError, WindowsDpapiKeyStore

    ks = WindowsDpapiKeyStore(app_paths.config / "keys")
    ks.put("test", b"k" * 32)
    assert ks.get("test") == b"k" * 32
    assert b"k" * 32 not in (app_paths.config / "keys" / "test.dpapi").read_bytes()  # šifrovano
    with pytest.raises(KeyStoreError):  # postojeći ključ se nikad ne prepisuje
        ks.put("test", b"z" * 32)
    ks.delete("test")
    assert ks.get("test") is None
    # ceo tok: prvo pokretanje, pa ponovno otvaranje ključem iz DPAPI-ja (novi objekat skladišta)
    ds = DataStore(app_paths, ks)
    ds.create_new()
    ds.close()
    ds2 = DataStore(app_paths, WindowsDpapiKeyStore(app_paths.config / "keys"))
    assert ds2.state() is DataState.READY
    ds2.open()
    assert ds2.engine is not None
    ds2.close()


def test_unknown_username_costs_a_password_check(world, monkeypatch):
    """Nepoznato korisničko ime prolazi istu (sporu) proveru lozinke kao postojeće – iz vremena
    odgovora servera se ne vidi koja imena postoje (bezbednosni pregled Faze 7)."""
    from reklamacije.core.services import auth as auth_module

    calls = []
    real = auth_module.verify_password
    monkeypatch.setattr(auth_module, "verify_password", lambda p, h: calls.append(h) or real(p, h))
    with pytest.raises(AuthenticationError, match="Pogrešno"):
        world.svc["auth"].login("nepostoji", "nesto")
    assert len(calls) == 1 and calls[0].startswith("scrypt$")


def test_mail_sent_is_noted_without_recipient(world):
    """ADR-036: evidencija beleži samo vrstu poslatog mejla – bez adrese primaoca i sadržaja; samo administrator."""
    local = AuditService(world.store, world.clock)
    audit = world.svc.get("audit", local)
    audit.note_mail_sent(world.admin, "kod_racunara")
    entry = next(e for e in local.list_for_tenant(world.admin, world.tenant) if e.action == "mejl.poslat")
    assert entry.details == {"vrsta": "kod_racunara"} and entry.user_id == world.admin_id
    with pytest.raises(PermissionDenied):
        audit.note_mail_sent(world.admin, "bilo_sta")
    clerk = world.svc["users"].create_user(world.admin, "radnik", "Radnik", PASSWORD, Role.OPERATOR)
    clerk_ctx = world.svc["auth"].context(clerk, world.tenant)
    with pytest.raises(PermissionDenied):
        local.note_mail_sent(clerk_ctx, "kod_racunara")
    assert local.verify_chain() == []


def test_admin_cannot_limit_own_scope(world):
    users, auth = world.svc["users"], world.svc["auth"]
    with pytest.raises(PermissionDenied, match="Sopstveni opseg"):
        users.set_scopes(world.admin, world.admin_id, [Scope(business_entity_id=world.entity)])
    assert auth.context(world.admin_id, world.tenant).is_full_admin


def test_store_scoped_operator_sees_firm_structure_and_works_in_own_store(world):
    """Prijava vlasnika (14.12.2026): operater ograničen na jednu prodavnicu nije video pravna lica ni
    prodavnice („nema pristup ničemu“), ni šifarnik, ni obaveštenja, i nije mogao da izda (odštampa)
    dokument – opšta provera prava bez mesta odbijala je svakog korisnika sa opsegom."""
    users, auth = world.svc["users"], world.svc["auth"]
    op = users.create_user(world.admin, "operater1", "Operater", PASSWORD, Role.OPERATOR)
    users.set_scopes(world.admin, op, [Scope(business_entity_id=world.entity, store_id=world.store_a, module="B2C")])
    ctx = auth.context(op, world.tenant)
    org, cat, docs, st = world.svc["org"], world.svc["catalog"], world.svc["documents"], world.svc["settings"]
    # struktura firme (glavni prozor: izbor pravnog lica i prodavnice)
    assert [e.id for e in org.list_business_entities(ctx)] == [world.entity]
    assert {s.id for s in org.list_stores(ctx, world.entity)} == {world.store_a, world.store_b}
    assert org.get_store(ctx, world.store_a).id == world.store_a
    assert org.get_business_entity(ctx, world.entity).id == world.entity
    org.document_style(ctx, world.entity)
    # šifarnik je zajednički za firmu
    cat.create_product(ctx, "Usisivač X1", "U-1")
    assert cat.search_products(ctx, "Usis")
    # rad u svojoj prodavnici: unos, dokument (izdavanje = štampa), obaveštenja
    own = b2c(world, store=world.store_a)
    other = b2c(world, store=world.store_b)
    doc = docs.prepare(ctx, own.complaint_id, "potvrda_prijema")
    assert docs.issue(ctx, own.complaint_id, doc, docs.render(doc))
    with pytest.raises(PermissionDenied):  # tuđa prodavnica – i dalje odbijeno
        docs.prepare(ctx, other.complaint_id, "potvrda_prijema")
    today = world.clock().date()
    mine = st.notifications(ctx, today)
    assert mine and {n.complaint_id for n in mine} == {own.complaint_id}
    st.mark_read(ctx, mine[0].id)
    theirs = [n for n in st.notifications(world.admin, today) if n.complaint_id == other.complaint_id]
    with pytest.raises(NotFound):
        st.mark_read(ctx, theirs[0].id)
    # uprava firme ostaje samo administratoru
    with pytest.raises(PermissionDenied):
        org.create_store(ctx, world.entity, StoreData(name="Nova", code="P9"))


def test_admin_edits_and_deletes_users(world):
    """ADR-038: izmena imena i korisničkog imena; brisanje samo korisnika koji se nikad nije prijavio."""
    users, auth = world.svc["users"], world.svc["auth"]
    typo = users.create_user(world.admin, "prodavac1", "Prodavac Jedan", PASSWORD, Role.OPERATOR)
    worked = users.create_user(world.admin, "prodavac2", "Prodavac Dva", PASSWORD, Role.OPERATOR)
    users.update_user(world.admin, typo, "Marko.M", "  Marko Marković ")
    row = next(u for u in users.list_users(world.admin) if u.user_id == typo)
    assert (row.username, row.display_name) == ("marko.m", "Marko Marković")
    with pytest.raises(ConflictError):
        users.update_user(world.admin, worked, "marko.m", "Prodavac Dva")
    with pytest.raises(ValidationError):
        users.update_user(world.admin, worked, "prodavac2", "  ")
    # korisnik koji je radio se ne briše (samo deaktivira); nikad prijavljen – briše se sa opsegom
    assert auth.login("prodavac2", PASSWORD) == worked
    with pytest.raises(ValidationError, match="Deaktivirajte"):
        users.delete_user(world.admin, worked)
    users.set_scopes(world.admin, typo, [Scope(business_entity_id=world.entity, store_id=world.store_a,
                                               module="B2C")])
    users.delete_user(world.admin, typo)
    assert typo not in {u.user_id for u in users.list_users(world.admin)}
    with pytest.raises(AuthenticationError):
        auth.login("marko.m", PASSWORD)
    # korisničko ime je ponovo slobodno
    users.create_user(world.admin, "marko.m", "Marko Marković", PASSWORD, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        users.delete_user(world.admin, world.admin_id)
    # samo administrator
    op_ctx = auth.context(worked, world.tenant)
    with pytest.raises(PermissionDenied):
        users.update_user(op_ctx, worked, "prodavac2", "Hakovano")
    kinds = {e.action for e in AuditService(world.store, world.clock).list_for_tenant(world.admin, world.tenant)}
    assert {"korisnik.izmenjen", "korisnik.obrisan"} <= kinds


def test_only_store_without_complaints_can_be_deleted(world):
    """ADR-069: istorija, neposlate reklamacije i opseg korisnika se ne gube brisanjem prodavnice."""
    org, users = world.svc["org"], world.svc["users"]
    b2c(world)
    with pytest.raises(ValidationError, match="ima reklamacije"):
        org.delete_store(world.admin, world.store_a)
    wrong = org.create_store(world.admin, world.entity, StoreData(name="Greškom", code="X"))
    seller = users.create_user(world.admin, "greska", "Greška", PASSWORD, Role.OPERATOR)
    users.set_scopes(world.admin, seller, [Scope(business_entity_id=world.entity, store_id=wrong, module="B2C")])
    with pytest.raises(ValidationError, match="opsegu korisnika: greska"):
        org.delete_store(world.admin, wrong)
    users.set_scopes(world.admin, seller, [Scope(business_entity_id=world.entity, store_id=world.store_a, module="B2C")])
    had_computer = org.create_store(world.admin, world.entity, StoreData(name="Kasa", code="K"))
    for device in (new_id(), None):  # i posle uklanjanja na računaru mogu biti neposlate reklamacije
        org.assign_device(world.admin, had_computer, device, "Kasa")
        with pytest.raises(ValidationError, match="neposlate"):
            org.delete_store(world.admin, had_computer)
    oper = users.create_user(world.admin, "oper", "Oper", PASSWORD, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        org.delete_store(world.svc["auth"].context(oper, world.tenant), wrong)
    org.delete_store(world.admin, wrong)
    assert wrong not in {x.id for x in org.list_stores(world.admin, world.entity)}
    assert "prodavnica.obrisana" in {e.action for e in AuditService(world.store, world.clock).list_for_tenant(world.admin, world.tenant)}
    org.create_store(world.admin, world.entity, StoreData(name="Greškom", code="X"))  # naziv i oznaka su slobodni
