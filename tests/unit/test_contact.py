"""Telefon i e-mail na pravom mestu (prijava vlasnika 11.12.2026)."""

import pytest

from reklamacije.core.contact import looks_like_email, looks_like_phone, sort_contact
from reklamacije.core.services.catalog import PartnerData
from reklamacije.core.services.complaints import ConsumerData
from reklamacije.core.services.org import EntityData, StoreData


@pytest.mark.parametrize(("phone", "email", "expected"), [
    ("petar@mail.rs", "", ("", "petar@mail.rs")),                       # e-mail u polju za telefon
    ("", "060 123 4567", ("060 123 4567", "")),                         # telefon u polju za e-mail
    ("ana@firma.rs", "+381 (11) 123-456", ("+381 (11) 123-456", "ana@firma.rs")),  # zamenjeni
    (" petar@mail.rs ", "  ", ("", "petar@mail.rs")),
    ("060123456", "petar@mail.rs", ("060123456", "petar@mail.rs")),     # ispravno – ne dira se
    ("a@b.rs", "c@d.rs", ("a@b.rs", "c@d.rs")),                         # dva e-maila – ne pogađa se
    ("061111222", "062333444", ("061111222", "062333444")),             # dva telefona – ne dira se
    ("", "12345", ("", "12345")),                                       # premalo cifara – nije telefon
    ("", "zovi posle 5", ("", "zovi posle 5")),                         # tekst – ne dira se
    ("", "", ("", "")),
])
def test_sort_contact(phone, email, expected):
    assert sort_contact(phone, email) == expected


def test_detection():
    assert looks_like_email("ime.prezime@firma.co.rs") and not looks_like_email("ime @ firma")
    assert looks_like_phone("011/123-456") and looks_like_phone("+381 64 1234567")
    assert not looks_like_phone("064 abc 123") and not looks_like_phone("")


def test_applied_when_data_is_saved():
    """Pravilo važi za svaki unos: ekran, uvoz iz Excel-a, rad preko servera."""
    assert (ConsumerData(name="Kupac", phone="k@mail.rs").phone, ConsumerData(name="Kupac", phone="k@mail.rs").email) \
        == ("", "k@mail.rs")
    p = PartnerData(name="Partner", phone="office@partner.rs", email="011 222 333")
    assert (p.phone, p.email) == ("011 222 333", "office@partner.rs")
    e = EntityData(name="Firma", email="011 222 333")
    assert (e.phone, e.email) == ("011 222 333", "")
    s = StoreData(name="Prodavnica", phone="prodavnica@firma.rs")
    assert (s.phone, s.email) == ("", "prodavnica@firma.rs")
