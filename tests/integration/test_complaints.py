import threading
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import delete, func, select

from reklamacije.core.complaints.enums import ConsumerRequest, Decision, GoodsCategory
from reklamacije.core.complaints.status import Status
from reklamacije.core.errors import ConflictError, NotFound, ValidationError
from reklamacije.core.services import numbering
from reklamacije.core.services.catalog import PartnerData
from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.complaints import (
    AttachmentInput, B2BInput, B2CInput, ComplaintSaveError, ConsumerData, ItemInput, SearchFilter,
)
from reklamacije.core.services.org import NumberingSettings, StoreData
from reklamacije.infrastructure.database.models import Complaint, ComplaintStatusHistory, Notification

RECEIVED = datetime(2026, 12, 7, 10, 30)  # lokalno vreme prijema (unosi ga radnik)


def b2c(world, store=None, received=RECEIVED, **kw):
    kw.setdefault("proof_of_purchase", "Račun 1/2026")
    kw.setdefault("consumer_request", ConsumerRequest.OPRAVKA)
    kw.setdefault("defect_description", "Ne uključuje se.")
    kw.setdefault("purchase_date", min(date(2026, 11, 20), received.date()))
    kw.setdefault("items", [ItemInput(name="Usisivač X1", code="U-1", serial_number="SN123")])
    d = B2CInput(store_id=store or world.store_a, consumer=ConsumerData(name="Petar Petrović", phone="060111222"),
                 received_at=received, **kw)
    return world.svc["complaints"].create_b2c(world.admin, d)


def b2b(world, **kw):
    kw.setdefault("defect_description", "Oštećeno pri isporuci.")
    d = B2BInput(business_entity_id=world.entity, partner_id=world.partner,
                 items=[ItemInput(name="Paleta pločica", quantity=Decimal(10))], received_at=RECEIVED,
                 invoice_number="F-100", **kw)
    return world.svc["complaints"].create_b2b(world.admin, d)


def count(world, model):
    with world.store.session() as s:
        return s.scalar(select(func.count()).select_from(model))


# ------------------------------------------------------------ unos i snimak podataka
def test_b2c_create_with_store_snapshot_and_legal_deadlines(world):
    r = b2c(world)
    got = world.svc["complaints"].get(world.admin, r.complaint_id)
    c = got["complaint"]
    assert r.number == "1" and c.status == Status.PRIMLJENA
    assert c.store_snapshot["name"] == "Prodavnica Centar"
    assert c.entity_snapshot["pib"] == "123456789"
    assert got["deadlines"]["odgovor"].due_date == date(2026, 12, 15)
    assert got["deadlines"]["resavanje"].due_date == date(2026, 12, 22)
    assert got["deadlines"]["resavanje"].requires_legal_review
    assert len(got["history"]) == 1
    # izmena prodavnice ne menja već evidentiranu reklamaciju
    world.svc["org"].update_store(world.admin, world.store_a, StoreData(name="Novi naziv"))
    c2 = world.svc["complaints"].get(world.admin, r.complaint_id)["complaint"]
    assert c2.store_snapshot["name"] == "Prodavnica Centar"


def test_technical_goods_get_30_days(world):
    r = b2c(world, goods_category=GoodsCategory.TEHNICKA_ROBA)
    dl = world.svc["complaints"].get(world.admin, r.complaint_id)["deadlines"]
    assert dl["resavanje"].due_date == date(2027, 1, 6)


def test_b2b_uses_contract_days_not_consumer_law(world):
    r = b2b(world)
    got = world.svc["complaints"].get(world.admin, r.complaint_id)
    assert got["complaint"].store_id is None
    assert got["deadlines"]["odgovor"].due_date == date(2026, 12, 12)  # 5 ugovorenih dana
    assert got["deadlines"]["resavanje"].due_date == date(2026, 12, 27)  # 20 ugovorenih dana
    assert got["deadlines"]["resavanje"].rule_code == "UGOVOR"


def test_validation(world):
    with pytest.raises(ValidationError):
        b2c(world, consumer_request=ConsumerRequest.DRUGO)  # bez obrazloženja
    d = B2CInput(store_id=world.store_a, consumer=ConsumerData(name=""), items=[ItemInput(name="x")],
                 received_at=RECEIVED)
    with pytest.raises(ValidationError):
        world.svc["complaints"].create_b2c(world.admin, d)
    d.consumer.name, d.items = "Ana", []
    with pytest.raises(ValidationError):
        world.svc["complaints"].create_b2c(world.admin, d)
    assert count(world, Complaint) == 0


def test_required_fields(world):
    """ADR-025: bez obaveznih polja reklamacija se ne čuva; poruka navodi šta nedostaje."""
    from reklamacije.core.services.complaints import required_b2c

    empties: list[dict[str, object]] = [{"proof_of_purchase": ""}, {"purchase_date": None},
                                        {"consumer_request": None}, {"defect_description": "  "}]
    for kw in empties:
        with pytest.raises(ValidationError):
            b2c(world, **kw)  # type: ignore[arg-type]
    d = B2CInput(store_id=world.store_a, consumer=ConsumerData(name="Ana"), items=[ItemInput(name="x")],
                 received_at=RECEIVED, proof_of_purchase="R1", purchase_date=date(2026, 11, 1),
                 consumer_request=ConsumerRequest.ZAMENA, defect_description="Pukao")
    with pytest.raises(ValidationError, match="kontakt kupca"):
        required_b2c(d)
    d.consumer.email = "ana@example.com"  # dovoljan je telefon ILI e-mail
    required_b2c(d)
    with pytest.raises(ValidationError, match="opis nedostatka"):
        b2b(world, defect_description="")
    assert count(world, Complaint) == 0
    r = b2c(world)
    with pytest.raises(ValidationError):
        world.svc["complaints"].update_details(world.admin, r.complaint_id, expected_version=None,
                                               defect_description="", employee_note="")


def test_request_warning_does_not_block(world):
    r = b2c(world, consumer_request=ConsumerRequest.RASKID_UGOVORA,
            received=datetime(2027, 2, 1, 9, 0))
    assert any("čl. 56" in w for w in r.warnings)


# ------------------------------------------------------------ numeracija
def test_numbering_independent_per_store_and_b2b(world):
    assert [b2c(world).number for _ in range(3)] == ["1", "2", "3"]
    assert b2c(world, store=world.store_b).number == "1"
    assert b2b(world).number == "1"
    assert b2c(world).number == "4"


def test_numbering_format_and_no_reuse(world):
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    org.set_numbering(world.admin, seq.id, NumberingSettings(pattern="{prefix}{broj}/{godina}", prefix="P1-",
                                                            digits=4, next_number=100))
    r = b2c(world)
    assert r.number == "P1-0100/2026"
    with pytest.raises(ValidationError):
        org.set_numbering(world.admin, seq.id, NumberingSettings(next_number=100))
    # storno ne oslobađa broj
    world.svc["complaints"].change_status(world.admin, r.complaint_id, Status.STORNIRANA, "greška u unosu")
    assert b2c(world).number == "P1-0101/2026"


def test_yearly_reset_respects_manual_start(world):
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    org.set_numbering(world.admin, seq.id, NumberingSettings(pattern="{broj}/{godina}", yearly_reset=True,
                                                            next_number=50))
    assert b2c(world).number == "50/2026"
    assert b2c(world).number == "51/2026"
    assert b2c(world, received=datetime(2027, 1, 2, 8, 0)).number == "1/2027"
    assert b2c(world, received=datetime(2027, 1, 3, 8, 0)).number == "2/2027"


def test_new_computer_in_new_year_keeps_entered_number(world):
    """ADR-081: stari računar je bez veze dodelio 1–3 za 2027, a brojač na serveru je još u 2026."""
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    org.set_numbering(world.admin, seq.id, NumberingSettings(pattern="{broj}/{godina}", yearly_reset=True, next_number=99))
    assert b2c(world).number == "99/2026"
    world.clock.advance(days=28)  # 04.01.2027.
    org.assign_device(world.admin, world.store_a, uuid.uuid4(), "Nov", 4)
    with pytest.raises(ValidationError, match="manji od 4"):
        org.assign_device(world.admin, world.store_a, uuid.uuid4(), "Nov", 3)
    org.assign_device(world.admin, world.store_a, None, "")
    assert b2c(world, received=datetime(2027, 1, 4, 10)).number == "4/2027"
    assert b2c(world).number == "100/2026"  # naknadni unos iz prošle godine nastavlja njen niz


def test_yearly_reset_turned_off_does_not_repeat_numbers(world):
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    org.set_numbering(world.admin, seq.id, NumberingSettings(yearly_reset=True))
    assert [b2c(world).number for _ in range(3)] == ["1", "2", "3"]
    assert b2c(world, received=datetime(2027, 1, 2, 8)).number == "1"
    with pytest.raises(ValidationError, match="3"):
        org.set_numbering(world.admin, seq.id, NumberingSettings(next_number=3))
    org.set_numbering(world.admin, seq.id, NumberingSettings())
    assert b2c(world, received=datetime(2027, 1, 2, 9)).number == "4"


def test_yearly_reset_turned_on_after_late_entry(world):
    """ADR-086: naknadni unos iz 2026. vrati brojač u tu godinu, pa 2027. posle uključivanja ne sme da krene od 1."""
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    assert [b2c(world, received=datetime(2027, 1, d, 8)).number for d in (2, 3)] == ["1", "2"]
    assert b2c(world).number == "3"
    org.set_numbering(world.admin, seq.id, NumberingSettings(yearly_reset=True))
    assert [b2c(world, received=datetime(2027, 1, 4, h)).number for h in (8, 9)] == ["3", "4"]


def test_offline_number_from_last_year_is_not_repeated(world):
    org = world.svc["org"]
    seq = org.sequence_of(world.admin, "B2C", world.entity, world.store_a)
    assert b2c(world, received=datetime(2027, 1, 2, 8)).number == "1"
    with world.store.session() as s, s.begin():
        numbering.take(s, seq.id, 2026, 2, fresh=False)
    assert b2c(world, received=datetime(2027, 1, 2, 9)).number == "3"


def test_rolled_back_transaction_does_not_consume_number(world, monkeypatch):
    from reklamacije.core.services import deadlines

    def boom(*a, **k):
        raise RuntimeError("simulirana greška")

    monkeypatch.setattr(deadlines, "recompute", boom)
    with pytest.raises(ComplaintSaveError, match="NIJE sačuvana"):
        b2c(world)
    monkeypatch.undo()
    assert count(world, Complaint) == 0
    assert b2c(world).number == "1"


def test_concurrent_allocation_has_no_duplicates(world):
    numbers, errors = [], []

    def worker():
        try:
            for _ in range(5):
                numbers.append(b2c(world).number)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sorted(int(n) for n in numbers) == list(range(1, 21))


def test_allocate_direct(world):
    with world.store.session() as s, s.begin():
        seq = numbering.sequence_for(s, world.tenant, "B2B", world.entity, None)
        assert numbering.allocate(s, seq.id, 2026)[0] == 1
        assert numbering.allocate(s, seq.id, 2026)[0] == 2


# ------------------------------------------------------------ statusi i zakonski događaji
def test_status_flow_history_and_audit(world):
    svc = world.svc["complaints"]
    r = b2c(world)
    svc.change_status(world.admin, r.complaint_id, Status.U_OBRADI)
    svc.change_status(world.admin, r.complaint_id, Status.PRIHVACENA, "opravka")
    with pytest.raises(ValidationError):
        svc.change_status(world.admin, r.complaint_id, Status.PRIMLJENA)
    svc.change_status(world.admin, r.complaint_id, Status.REALIZOVANA)
    svc.resolve(world.admin, r.complaint_id, resolved_on=date(2026, 12, 7), method="Zamenjen deo")
    with pytest.raises(ValidationError, match="odgovor kupcu"):  # čl. 63: odgovor je obavezan (ADR-067)
        svc.change_status(world.admin, r.complaint_id, Status.ZATVORENA)
    svc.record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 7), delivered_on=None,
                        decision=Decision.PRIHVACENA, proposed_resolution="Opravka do 15.12.2026.")
    svc.change_status(world.admin, r.complaint_id, Status.ZATVORENA)
    with pytest.raises(ValidationError):
        svc.resolve(world.admin, r.complaint_id, resolved_on=date(2026, 12, 13), method="x")
    got = svc.get(world.admin, r.complaint_id)
    assert [h.to_status for h in got["history"]] == ["primljena", "u_obradi", "prihvacena", "realizovana",
                                                     "zatvorena"]
    assert got["complaint"].decision == Status.PRIHVACENA
    assert got["deadlines"]["resavanje"].fulfilled_at is not None
    assert AuditService(world.store).verify_chain() == []
    assert count(world, ComplaintStatusHistory) == 5


def test_items_added_and_corrected_after_save(world):
    """ADR-025: zaboravljen podatak artikla može se ispraviti i posle čuvanja (uz audit)."""
    from reklamacije.core.errors import NotFound

    svc = world.svc["complaints"]
    r = b2c(world)
    first = svc.get(world.admin, r.complaint_id)["items"][0]
    v = svc.get(world.admin, r.complaint_id)["complaint"].version
    fixed = ItemInput(name="Frižider X", code="F-1", serial_number="SN-123", quantity=Decimal(1))
    svc.save_item(world.admin, r.complaint_id, fixed, first.id, expected_version=v)
    with pytest.raises(ConflictError):  # stara verzija
        svc.save_item(world.admin, r.complaint_id, fixed, first.id, expected_version=v)
    svc.save_item(world.admin, r.complaint_id, ItemInput(name="Polica", quantity=Decimal(2)))
    items = svc.get(world.admin, r.complaint_id)["items"]
    assert sorted(i.name for i in items) == ["Frižider X", "Polica"]
    assert next(i for i in items if i.id == first.id).serial_number == "SN-123"
    with pytest.raises(ValidationError):
        svc.save_item(world.admin, r.complaint_id, ItemInput(name="x", quantity=Decimal(0)), first.id)
    other = b2c(world)
    with pytest.raises(NotFound):  # artikal druge reklamacije
        svc.save_item(world.admin, other.complaint_id, fixed, first.id)
    svc.change_status(world.admin, r.complaint_id, Status.STORNIRANA, "greška")
    with pytest.raises(ValidationError):
        svc.save_item(world.admin, r.complaint_id, fixed, first.id)
    assert AuditService(world.store).verify_chain() == []


def test_several_pieces_with_own_serials(world):
    """Kupac reklamira 4 iste gume – količina 4 i četiri serijska broja; pretraga nalazi svaki."""
    from reklamacije.core.services.complaints import SearchFilter

    svc = world.svc["complaints"]
    r = b2c(world, items=[ItemInput(name="Guma 205/55-16", quantity=Decimal(4),
                                    serial_number="DOT 2322, DOT 2422\nDOT 2522\nDOT 2622")])
    it = svc.get(world.admin, r.complaint_id)["items"][0]
    assert it.serial_number == "DOT 2322\nDOT 2422\nDOT 2522\nDOT 2622" and it.quantity == 4
    rows, total = svc.search(world.admin, SearchFilter(business_entity_id=world.entity, text="DOT 2522"))
    assert total == 1
    with pytest.raises(ValidationError, match="količina je 2"):
        svc.save_item(world.admin, r.complaint_id, ItemInput(name="x", quantity=Decimal(2),
                                                             serial_number="A\nB\nC"), it.id)


def test_storno_requires_reason(world):
    r = b2c(world)
    with pytest.raises(ValidationError):
        world.svc["complaints"].change_status(world.admin, r.complaint_id, Status.STORNIRANA, " ")


def test_optimistic_version_conflict(world):
    svc = world.svc["complaints"]
    r = b2c(world)
    v = svc.get(world.admin, r.complaint_id)["complaint"].version
    svc.change_status(world.admin, r.complaint_id, Status.U_OBRADI, expected_version=v)
    with pytest.raises(ConflictError):
        svc.change_status(world.admin, r.complaint_id, Status.CEKA_DOKUMENTACIJU, expected_version=v)


def test_consumer_reply_stall_and_single_extension(world):
    svc = world.svc["complaints"]
    r = b2c(world)
    world.clock.advance(days=7)  # 14.12. – odgovor, izjašnjenje i saglasnost ne mogu biti u budućnosti
    with pytest.raises(ValidationError):  # izjašnjenje pre evidentiranog odgovora
        svc.record_consumer_reply(world.admin, r.complaint_id, received_on=date(2026, 12, 11), agreed=True)
    svc.record_response(world.admin, r.complaint_id, sent_on=date(2026, 12, 9), delivered_on=date(2026, 12, 10),
                        decision=Decision.PRIHVACENA, proposed_resolution="Opravka do 20.12.2026.")
    svc.record_consumer_reply(world.admin, r.complaint_id, received_on=date(2026, 12, 12), agreed=True)
    dl = svc.get(world.admin, r.complaint_id)["deadlines"]
    assert dl["izjasnjenje"].due_date == date(2026, 12, 14)
    assert dl["resavanje"].due_date == date(2026, 12, 24)  # 15 dana + 2 dana zastoja
    assert dl["odgovor"].fulfilled_at is not None
    with pytest.raises(ValidationError):
        svc.extend_deadline(world.admin, r.complaint_id, new_due=date(2026, 12, 20), reason="čeka se deo",
                            consent_on=date(2026, 12, 14))
    svc.extend_deadline(world.admin, r.complaint_id, new_due=date(2027, 1, 10), reason="čeka se deo",
                        consent_on=date(2026, 12, 14))
    assert svc.get(world.admin, r.complaint_id)["deadlines"]["resavanje"].due_date == date(2027, 1, 10)
    with pytest.raises(ValidationError, match="samo jednom"):
        svc.extend_deadline(world.admin, r.complaint_id, new_due=date(2027, 1, 20), reason="opet",
                            consent_on=date(2026, 12, 20))


def test_reminders_created(world):
    r = b2c(world)
    with world.store.session() as s:
        kinds = set(s.scalars(select(Notification.kind).where(Notification.complaint_id == r.complaint_id)))
    assert {"prijem", "odgovor_uskoro", "odgovor_danas", "odgovor_istekao", "resavanje_istekao"} <= kinds


# ------------------------------------------------------------ prilozi
def test_attachments_saved_verified_and_logically_removed(world):
    svc = world.svc["complaints"]
    data = b"%PDF-1.4 racun" * 1000
    r = b2c(world, attachments=[AttachmentInput("racun.pdf", data, "racun", "application/pdf")])
    docs = svc.get(world.admin, r.complaint_id)["documents"]
    assert len(docs) == 1
    assert svc.open_attachment(world.admin, docs[0].id) == ("racun.pdf", data)
    big = bytes(range(256)) * 9000  # > 1 MB, više delova
    doc2 = svc.add_attachment(world.admin, r.complaint_id, AttachmentInput("foto.jpg", big, "foto"))
    assert svc.open_attachment(world.admin, doc2)[1] == big
    assert svc.verify_attachment_links() == []
    svc.remove_attachment(world.admin, doc2, "pogrešna fotografija")
    assert len(svc.get(world.admin, r.complaint_id)["documents"]) == 1
    assert doc2 and svc.referenced_blob_ids() >= world.store.attachments.ids()


def test_failed_save_leaves_only_orphan_blob_that_is_cleaned_later(world, monkeypatch):
    svc = world.svc["complaints"]

    def boom(*a, **k):
        raise RuntimeError("disk")

    monkeypatch.setattr(numbering, "allocate", boom)
    with pytest.raises(ComplaintSaveError):
        b2c(world, attachments=[AttachmentInput("a.jpg", b"slika")])
    monkeypatch.undo()
    assert count(world, Complaint) == 0
    store = world.store.attachments
    assert len(store.ids()) == 1
    ref = svc.referenced_blob_ids()
    assert store.delete_orphans(ref) == 0  # mlađi od 24 h – ne briše se
    assert store.delete_orphans(ref, now=datetime.now().astimezone() + timedelta(hours=25)) == 1


def test_empty_attachment_rejected(world):
    with pytest.raises(ValidationError):
        b2c(world, attachments=[AttachmentInput("prazan.pdf", b"")])


# ------------------------------------------------------------ pretraga i pregled
def test_search_ignores_case_of_our_letters(world):
    """ADR-087: i u bazi na računaru, kao na serveru."""
    a = b2c(world, items=[ItemInput(name="Šporet Čelik", code="Đ-1")])
    for q in ("šporet", "ŠPORET", "čelik", "đ-1", "PETROVIĆ"):
        assert [c.id for c in world.svc["complaints"].search(world.admin, SearchFilter(text=q))[0]] == [a.complaint_id], q
    partner = world.svc["catalog"].create_partner(world.admin, PartnerData(name="Žica Šabac"))
    assert [p.id for p in world.svc["catalog"].search_partners(world.admin, "žica šabac")] == [partner]


def test_search_and_dashboard(world):
    svc = world.svc["complaints"]
    a = b2c(world)
    b2c(world, store=world.store_b)
    b2b(world)
    rows, total = svc.search(world.admin, SearchFilter(text="SN123"))
    assert total == 2 and len(rows) == 2
    rows, total = svc.search(world.admin, SearchFilter(store_id=world.store_a))
    assert total == 1 and rows[0].id == a.complaint_id
    _, total = svc.search(world.admin, SearchFilter(text="Petrović"))
    assert total == 2
    _, total = svc.search(world.admin, SearchFilter(page=2, page_size=2))
    assert total == 3
    world.clock.advance(days=20)  # 27.12. – rokovi za odgovor istekli
    _, overdue = svc.search(world.admin, SearchFilter(overdue_only=True))
    assert overdue == 3
    d = svc.dashboard(world.admin, world.entity, "B2C")
    assert d["ukupno"] == 2 and d["nove"] == 2 and d["istekao_rok"] == 2


def test_remove_item_is_logged_and_cannot_be_hidden(world):
    """Pogrešno unet artikal se briše uz razlog; brisanje trajno ostaje u istoriji i evidenciji."""
    from reklamacije.core.services.complaints import SearchFilter

    svc = world.svc["complaints"]
    r = b2c(world, items=[ItemInput(name="Usisivač X1", code="U-1", serial_number="SN123"),
                          ItemInput(name="Pogrešan artikal", code="P-9", serial_number="ZZ777")])
    items = svc.get(world.admin, r.complaint_id)["items"]
    wrong = next(i for i in items if i.code == "P-9")
    with pytest.raises(ValidationError, match="Razlog"):
        svc.remove_item(world.admin, r.complaint_id, wrong.id, "  ")
    svc.remove_item(world.admin, r.complaint_id, wrong.id, "Prodavac izabrao pogrešan artikal")
    d = svc.get(world.admin, r.complaint_id)
    assert [i.code for i in d["items"]] == ["U-1"]
    note = d["history"][-1].note
    assert "Obrisan artikal: Pogrešan artikal, šifra P-9" in note and "ZZ777" in note and "pogrešan" in note
    assert svc.search(world.admin, SearchFilter(business_entity_id=world.entity, text="ZZ777"))[1] == 0
    with world.store.session() as s:  # istorija se ne može izmeniti ni obrisati (triger)
        with pytest.raises(Exception, match="ne sme"):
            s.execute(delete(ComplaintStatusHistory))
            s.commit()
    with pytest.raises(ValidationError, match="najmanje jedan"):
        svc.remove_item(world.admin, r.complaint_id, d["items"][0].id, "greška")
    with pytest.raises(NotFound):
        svc.save_item(world.admin, r.complaint_id, ItemInput(name="x"), wrong.id)
    assert AuditService(world.store).verify_chain() == []


def test_deleted_items_list_and_admin_restore(world):
    """Obrisani artikli se vide (ko, kada, zašto); vratiti može samo administrator, uz upis u istoriju."""
    from reklamacije.core.errors import PermissionDenied
    from reklamacije.core.security.permissions import Role

    svc = world.svc["complaints"]
    r = b2c(world, items=[ItemInput(name="Usisivač X1", code="U-1"), ItemInput(name="Pogrešan", code="P-9")])
    wrong = next(i for i in svc.get(world.admin, r.complaint_id)["items"] if i.code == "P-9")
    svc.remove_item(world.admin, r.complaint_id, wrong.id, "Pogrešna šifra")
    deleted = svc.deleted_items(world.admin, r.complaint_id)
    assert [(d.item.code, d.deleted_by, d.reason) for d in deleted] == [("P-9", "Admin A", "Pogrešna šifra")]
    uid = world.svc["users"].create_user(world.admin, "operater2", "Operater", "lozinka-123", Role.OPERATOR)
    op = world.svc["auth"].context(uid, world.tenant)
    assert len(svc.deleted_items(op, r.complaint_id)) == 1  # vidi i operater – brisanje se ne sakriva
    with pytest.raises(PermissionDenied):
        svc.restore_item(op, r.complaint_id, wrong.id)
    svc.restore_item(world.admin, r.complaint_id, wrong.id)
    d = svc.get(world.admin, r.complaint_id)
    assert sorted(i.code for i in d["items"]) == ["P-9", "U-1"] and svc.deleted_items(world.admin, r.complaint_id) == []
    assert d["history"][-1].note.startswith("Vraćen obrisan artikal: Pogrešan")
    with pytest.raises(NotFound):
        svc.restore_item(world.admin, r.complaint_id, wrong.id)
    assert AuditService(world.store).verify_chain() == []


def test_year_filter_and_other_years_warning(world):
    """Izbor godine: spisak i kartice po godini broja; otvorene iz drugih godina se posebno javljaju."""
    from reklamacije.core.complaints.enums import Module

    svc = world.svc["complaints"]
    old = b2c(world, received=datetime(2025, 11, 3, 9), purchase_date=date(2025, 10, 1))
    old_closed = b2c(world, received=datetime(2025, 6, 3, 9), purchase_date=date(2025, 5, 1))
    svc.change_status(world.admin, old_closed.complaint_id, Status.STORNIRANA, "Greška u unosu.")
    new = b2c(world)
    assert svc.years(world.admin, world.entity, Module.B2C) == [2026, 2025]
    f = SearchFilter(year=2026)
    assert [c.id for c in svc.search(world.admin, f)[0]] == [new.complaint_id]
    assert svc.search(world.admin, SearchFilter(year=2025))[1] == 2
    assert svc.search(world.admin, SearchFilter())[1] == 3
    cards = svc.dashboard(world.admin, world.entity, Module.B2C, year=2026)
    assert cards["ukupno"] == 1 and svc.dashboard(world.admin, world.entity, Module.B2C)["ukupno"] == 3
    # u 2026: jedna otvorena iz 2025 (stornirana se ne računa); u 2025: jedna iz 2026
    assert svc.open_in_other_years(world.admin, world.entity, Module.B2C, None, 2026) == 1
    assert svc.open_in_other_years(world.admin, world.entity, Module.B2C, None, 2025) == 1
    assert old.complaint_id


def test_store_account_sellers_and_inspection(world):
    """ADR-038: nalog prodavnice – prodavac se bira, upisuje uz reklamaciju i istoriju; bez izbora nema
    unosa. Slanje robe na pregled i povratak."""
    from dataclasses import replace

    from reklamacije.core.complaints.status import Status
    from reklamacije.core.errors import ValidationError
    from reklamacije.core.security.permissions import Role, Scope

    users, auth, cs = world.svc["users"], world.svc["auth"], world.svc["complaints"]
    uid = users.create_user(world.admin, "prodavnica1", "Prodavnica 1", "Probna-lozinka-2026", Role.OPERATOR)
    users.set_scopes(world.admin, uid, [Scope(business_entity_id=world.entity, store_id=world.store_a,
                                              module="B2C")])
    users.set_sellers(world.admin, uid, [" Marko  Marković", "Ana Anić", "marko marković", ""])
    row = next(u for u in users.list_users(world.admin) if u.user_id == uid)
    assert row.sellers == ("Marko Marković", "Ana Anić")
    ctx = auth.context(uid, world.tenant)
    assert users.my_sellers(ctx) == ["Marko Marković", "Ana Anić"]
    assert users.my_sellers(world.admin) == []  # lični nalog
    with pytest.raises(ValidationError):
        users.check_seller(ctx, "Neko Treći")

    def create(c):  # noqa: ANN001, ANN202
        return cs.create_b2c(c, B2CInput(
            store_id=world.store_a, consumer=ConsumerData(name="Petar Petrović", phone="060111222"),
            received_at=RECEIVED, proof_of_purchase="Račun 1", purchase_date=date(2026, 11, 20),
            consumer_request=ConsumerRequest.OPRAVKA, defect_description="Ne radi.",
            items=[ItemInput(name="Usisivač")]))

    with pytest.raises(ValidationError, match="prodavca"):
        create(ctx)
    marko = replace(ctx, extra={"prodavac": users.check_seller(ctx, "Marko Marković")})
    r = create(marko)
    ana = replace(ctx, extra={"prodavac": "Ana Anić"})
    cs.change_status(ana, r.complaint_id, Status.U_OBRADI)
    # roba na pregled pa nazad
    world.clock.advance(days=1)
    today = world.clock().date()
    with pytest.raises(ValidationError):
        cs.inspection_returned(ana, r.complaint_id, today)
    cs.send_to_inspection(ana, r.complaint_id, "Servis Elektro", today, "kutija oštećena")
    with pytest.raises(ValidationError, match="već na pregledu"):
        cs.send_to_inspection(ana, r.complaint_id, "Magacin", today)
    with pytest.raises(ValidationError):
        cs.send_to_inspection(marko, r.complaint_id, "", today)
    cs.inspection_returned(marko, r.complaint_id, today)
    got = cs.get(world.admin, r.complaint_id)
    c = got["complaint"]
    assert c.seller_name == "Marko Marković"
    assert (c.inspection_place, c.inspection_sent_on, c.inspection_returned_on) == ("Servis Elektro", today, today)
    hist = [(h.seller_name, h.note) for h in got["history"]]
    assert ("Marko Marković", "") in hist and ("Ana Anić", "") in hist
    assert ("Ana Anić", f"Roba poslata na pregled: Servis Elektro ({today:%d.%m.%Y}). kutija oštećena") in hist
    assert any(s == "Marko Marković" and n.startswith("Roba vraćena sa pregleda") for s, n in hist)
    # bez prodavaca – lični nalog radi kao i do sada
    users.set_sellers(world.admin, uid, [])
    assert users.my_sellers(ctx) == []
    create(ctx)


@pytest.mark.parametrize("category", [GoodsCategory.GUMA_PUTNICKA, GoodsCategory.GUMA_POLUTERETNA,
                                      GoodsCategory.GUMA_TERETNA, GoodsCategory.GUMA_TRAKTORSKA,
                                      GoodsCategory.GUMA_MOTO, GoodsCategory.GUMA_UNUTRASNJA,
                                      GoodsCategory.GUMA_BICIKL, GoodsCategory.GUMA_VILJUSKAR,
                                      GoodsCategory.AKUMULATOR])
def test_tyres_and_batteries_follow_legal_category(world, category):
    """ADR-039: prodavac bira gumu/akumulator, a rok i dokument za kupca idu po zakonskoj vrsti (ostala roba)."""
    from reklamacije.core.documents.model import Fields

    svc = world.svc["complaints"]
    plain, tyre = b2c(world), b2c(world, goods_category=category)
    due = [{k: (d.due_date, d.rule_code) for k, d in svc.get(world.admin, r.complaint_id)["deadlines"].items()}
           for r in (plain, tyre)]
    assert due[0] == due[1] and due[1]["resavanje"][1] == "ZZP2026_RESAVANJE"
    assert svc.get(world.admin, tyre.complaint_id)["complaint"].goods_category == category.value
    doc = world.svc["documents"].prepare(world.admin, tyre.complaint_id, "potvrda_prijema")
    rows = [row for b in doc.blocks if isinstance(b, Fields) for row in b.rows]
    assert ("Vrsta robe", "Ostala roba") in rows
