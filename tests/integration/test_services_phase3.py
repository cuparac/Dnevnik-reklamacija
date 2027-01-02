from datetime import date, datetime

import pytest
from sqlalchemy import select

from conftest import PASSWORD
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import AuthenticationError, ConflictError, NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.auth import MAX_FAILED, AuthService
from reklamacije.core.services.catalog import PartnerData
from reklamacije.core.services.complaints import SearchFilter
from reklamacije.core.services.settings import SESSION_TIMEOUT_KEY
from reklamacije.core.services.setup import SetupService

from integration.test_complaints import b2b, b2c

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 100


def test_local_installation_once(store, clock):
    setup = SetupService(store, clock)
    assert not setup.is_initialized()
    tid, uid = setup.create_local_installation("Moja firma", "Admin", "Administrator", PASSWORD)
    assert setup.is_initialized()
    auth = AuthService(store, clock)
    assert auth.login("admin", PASSWORD) == uid
    ctx = auth.context(uid, tid)
    assert ctx.role is Role.TENANT_ADMIN and not ctx.is_platform_owner
    assert auth.tenants_for(uid) == [(tid, "Moja firma")]
    with pytest.raises(ConflictError):
        setup.create_local_installation("Druga", "drugi", "Drugi", PASSWORD)


def test_local_installation_validation(store, clock):
    setup = SetupService(store, clock)
    with pytest.raises(ValidationError):
        setup.create_local_installation("", "admin", "A", PASSWORD)
    with pytest.raises(ValidationError):
        setup.create_local_installation("Firma", "admin", "A", "")  # prazna lozinka nikad
    assert not setup.is_initialized()


def test_password_rule_chosen_by_admin(world):
    """ADR-025: podrazumevano bilo koja neprazna lozinka; administrator može da traži dužu."""
    from reklamacije.core.services.settings import PASSWORD_MIN_KEY

    users, st = world.svc["users"], world.svc["settings"]
    uid = users.create_user(world.admin, "kratki", "Kratki", "1", Role.OPERATOR)
    assert world.svc["auth"].login("kratki", "1") == uid
    st.set_int(world.admin, PASSWORD_MIN_KEY, 6)
    with pytest.raises(ValidationError):
        users.create_user(world.admin, "drugi", "Drugi", "12345", Role.OPERATOR)
    users.create_user(world.admin, "drugi", "Drugi", "123456", Role.OPERATOR)
    with pytest.raises(ValidationError):
        users.reset_password(world.admin, uid, "abc")
    operator = world.svc["auth"].context(uid, world.tenant)
    with pytest.raises(PermissionDenied):  # pravilo menja samo administrator
        st.set_int(operator, PASSWORD_MIN_KEY, 1)


def test_settings_range_and_permissions(world):
    st = world.svc["settings"]
    assert st.get_int(SESSION_TIMEOUT_KEY) == 10
    st.set_int(world.admin, SESSION_TIMEOUT_KEY, 15)
    assert st.get_int(SESSION_TIMEOUT_KEY) == 15
    with pytest.raises(ValidationError):
        st.set_int(world.admin, SESSION_TIMEOUT_KEY, 0)
    op = world.svc["users"].create_user(world.admin, "operater2", "Op", PASSWORD, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        st.set_int(world.svc["auth"].context(op, world.tenant), SESSION_TIMEOUT_KEY, 20)


@pytest.mark.local_only  # na serveru praznike vodi vlasnik platforme (ADR-029; tests/server)
def test_holidays_and_legal_rules(world):
    st = world.svc["settings"]
    b2c(world)
    st.add_holiday(world.admin, date(2027, 1, 7), "Božić")
    with pytest.raises(ValidationError):
        st.add_holiday(world.admin, date(2027, 1, 7), "Duplikat")
    assert [h.name for h in st.list_holidays(2027)] == ["Božić"]
    st.remove_holiday(world.admin, date(2027, 1, 7))
    assert st.list_holidays() == []
    codes = {r.code for r in st.legal_rules()}
    assert "ZZP2026_RESAVANJE_TEHNICKA" in codes


def test_notifications_visible_and_mark_read_survives_recompute(world):
    st = world.svc["settings"]
    r = b2c(world)
    notes = st.notifications(world.admin, world.clock().date())
    assert [n.kind for n in notes] == ["prijem"]
    st.mark_read(world.admin, notes[0].id)
    assert st.notifications(world.admin, world.clock().date()) == []
    # preračunavanje rokova posle čitanja ne sme da padne ni da vrati pročitan podsetnik
    world.svc["complaints"].change_status(world.admin, r.complaint_id, Status.U_OBRADI)
    assert st.notifications(world.admin, world.clock().date()) == []
    world.clock.advance(days=8)  # 15.12. – rok za odgovor danas (raniji „uskoro“ se ne ponavlja)
    notes = st.notifications(world.admin, world.clock().date())
    assert [n.kind for n in notes] == ["odgovor_danas"]
    world.clock.advance(days=1)
    notes = st.notifications(world.admin, world.clock().date())
    assert [n.kind for n in notes] == ["odgovor_istekao"]
    st.mark_read(world.admin, notes[0].id)  # pročitano važi i za ranije podsetnike istog roka
    assert st.notifications(world.admin, world.clock().date()) == []


def test_notification_read_is_per_user(world):
    """ADR-039: kad administrator pročita obaveštenje, prodavcu ostaje – i obrnuto."""
    users, st, today = world.svc["users"], world.svc["settings"], world.clock().date()
    uid = users.create_user(world.admin, "prodavac1", "Prodavac", PASSWORD, Role.OPERATOR)
    op = world.svc["auth"].context(uid, world.tenant)
    r = b2c(world)
    note = st.notifications(world.admin, today)[0]
    st.mark_read(world.admin, note.id)
    st.mark_read(world.admin, note.id)  # ponovljeno označavanje ne pravi grešku
    assert st.notifications(world.admin, today) == []
    assert [n.complaint_id for n in st.notifications(op, today)] == [r.complaint_id]
    # promena (preračunavanje rokova) nikome ne menja šta je pročitao
    world.svc["complaints"].change_status(world.admin, r.complaint_id, Status.U_OBRADI)
    assert st.notifications(world.admin, today) == []
    theirs = st.notifications(op, today)
    assert len(theirs) == 1
    st.mark_read(op, theirs[0].id)
    assert st.notifications(op, today) == []


def test_store_name_cannot_be_removed(world):
    from reklamacije.core.services.org import StoreData

    with pytest.raises(ValidationError, match="Naziv prodavnice"):
        world.svc["org"].update_store(world.admin, world.store_a, StoreData(name="  ", code="A"))


def test_users_list_reset_and_own_password(world):
    users = world.svc["users"]
    uid = users.create_user(world.admin, "marko", "Marko", PASSWORD, Role.OPERATOR)
    rows = {r.username: r for r in users.list_users(world.admin)}
    assert rows["marko"].role is Role.OPERATOR and rows["admin"].role is Role.TENANT_ADMIN
    users.reset_password(world.admin, uid, "Nova-lozinka-2027")
    auth = world.svc["auth"]
    assert auth.login("marko", "Nova-lozinka-2027") == uid
    ctx = auth.context(uid, world.tenant)
    with pytest.raises(AuthenticationError):
        users.change_own_password(ctx, "pogresna-1234", "Treca-lozinka-2027")
    users.change_own_password(ctx, "Nova-lozinka-2027", "Treca-lozinka-2027")
    assert auth.login("marko", "Treca-lozinka-2027") == uid
    with pytest.raises(NotFound):  # vlasnik platforme nije član firme
        users.reset_password(world.admin, world.owner_id, "Nova-lozinka-2027")


def test_wrong_current_password_locks_the_account(world):
    users = world.svc["users"]
    ctx = world.svc["auth"].context(users.create_user(world.admin, "marko", "Marko", PASSWORD, Role.OPERATOR), world.tenant)
    for _ in range(MAX_FAILED):
        with pytest.raises(AuthenticationError, match="Trenutna lozinka"):
            users.change_own_password(ctx, "pogresna-1234", "Nova-lozinka-2027")
    with pytest.raises(AuthenticationError, match="privremeno zaključan"):
        users.change_own_password(ctx, PASSWORD, "Nova-lozinka-2027")
    world.clock.advance(minutes=16)
    users.change_own_password(ctx, PASSWORD, "Nova-lozinka-2027")


def test_partner_update_keeps_complaint_snapshot(world):
    cat = world.svc["catalog"]
    r = b2b(world)
    cat.update_partner(world.admin, world.partner, PartnerData(name="Kupac NOVO d.o.o.", agreed_resolution_days=10))
    assert cat.get_partner(world.admin, world.partner).name == "Kupac NOVO d.o.o."
    c = world.svc["complaints"].get(world.admin, r.complaint_id)["complaint"]
    assert c.customer_snapshot["name"] == "Kupac d.o.o."
    with pytest.raises(ValidationError):
        cat.update_partner(world.admin, world.partner, PartnerData(name="X", agreed_resolution_days=0))


def test_logo_is_stored_and_protected_from_orphan_cleanup(world):
    org = world.svc["org"]
    with pytest.raises(ValidationError):
        org.set_logo(world.admin, world.entity, b"nije slika")
    org.set_logo(world.admin, world.entity, PNG)
    assert org.get_logo(world.admin, world.entity) == PNG
    refs = world.svc["complaints"].referenced_blob_ids()
    later = datetime.now().astimezone().replace(year=2030)
    assert world.store.attachments.delete_orphans(refs, now=later) == 0
    org.set_logo(world.admin, world.entity, None)
    assert org.get_logo(world.admin, world.entity) is None


def test_rows_sorting_and_update_details(world):
    svc = world.svc["complaints"]
    first = b2c(world)
    b2c(world, received=datetime(2026, 12, 8, 9, 0))
    rows, total = svc.rows(world.admin, SearchFilter(sort="number_asc"))
    assert total == 2 and [r.number for r in rows] == ["1", "2"]
    assert rows[0].customer == "Petar Petrović" and rows[0].store == "Prodavnica Centar"
    assert rows[0].first_item == "Usisivač X1" and rows[0].resolution_due == date(2026, 12, 22)
    rows, _ = svc.rows(world.admin, SearchFilter(sort="received_desc"))
    assert rows[0].number == "2"
    v = rows[1].version
    svc.update_details(world.admin, first.complaint_id, expected_version=v, defect_description="Ne pali se",
                       employee_note="Proveriti kabl", consumer_statement="Kupljeno pre 2 nedelje")
    c = svc.get(world.admin, first.complaint_id)["complaint"]
    assert c.defect_description == "Ne pali se" and c.version == v + 1


def test_changed_rules_are_applied_once_to_open_complaints(world):
    """ADR-046: migracija menja pravila i ostavlja oznaku; program jednom preračuna otvorene reklamacije."""
    from reklamacije.core.services.settings import RULES_CHANGED_KEY
    from reklamacije.infrastructure.database.models import AppMeta, ComplaintDeadline, LegalRule

    r = b2c(world)
    with world.store.session() as s, s.begin():
        assert s.scalars(select(LegalRule.shift_if_nonworking)).all() == [True] * 5
        for d in s.scalars(select(ComplaintDeadline).where(ComplaintDeadline.complaint_id == r.complaint_id)):
            d.due_date = date(2020, 1, 1)
        s.add(AppMeta(key=RULES_CHANGED_KEY, value="1"))
    st = world.svc["settings"]
    assert st.apply_changed_rules() == 1 and st.apply_changed_rules() == 0
    with world.store.session() as s:
        due = s.scalars(select(ComplaintDeadline.due_date)).all()
        assert due and min(due) > date(2020, 1, 1) and all(d.weekday() != 6 for d in due)
