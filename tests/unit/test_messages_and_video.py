"""Poruka kupcu (ADR-059), promena glavne adrese servera (ADR-060) i prepoznavanje video snimka (ADR-061)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from reklamacije.core.complaints import adr, replies
from reklamacije.core.complaints import messages as m
from reklamacije.core.complaints.enums import Decision
from reklamacije.core.complaints.video import is_video, video_type
from reklamacije.core.errors import ValidationError
from reklamacije.core.services.complaints import required_response
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote.config import ServerConfig, change_addresses
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.security.keystore import MemoryKeyStore


def complaint(**kw):
    base = {"store_snapshot": {"name": "Prodavnica Centar", "phone": "011 123"}, "entity_snapshot": {"name": "Firma"},
            "customer_snapshot": {}, "module": "B2B", "consumer_request": None, "consumer_request_note": "", "extension_until": None,
            "extension_consent_at": None, "extension_reason": "", "goods_category": "ostalo", "purchase_date": None,
            "received_at": datetime(2027, 1, 4, 10), "number_display": "P1-7/2027", "decision": None, "decision_reason": "",
            "proposed_resolution": "", "inspection_place": None, "inspection_sent_on": None, "inspection_returned_on": None}
    return SimpleNamespace(**{**base, **kw})


def test_message_follows_the_complaint():
    first = m.suggestions(complaint(decision="prihvacena", proposed_resolution="Zamena  robe do 15.01"))[0]
    assert (first.kind, first.warning) == (m.ACCEPTED, "")
    assert first.text == "Poštovani, reklamacija P1-7/2027 je prihvaćena. Predlog: Zamena robe do 15.01. Firma"
    assert m.suggestions(complaint(decision="delimicno_prihvacena"))[0].warning == ""  # odluka upisana kroz status
    away = {"inspection_place": "Servis Elektro", "inspection_sent_on": date(2027, 1, 5)}
    rejected = m.suggestions(complaint(decision="odbijena", decision_reason="Mehaničko oštećenje", **away))[0]
    assert rejected.kind == m.REJECTED_SERVICE and rejected.warning == "Ne odbijajte reklamaciju dok pregled ne pokaže uzrok."
    assert "nije prihvaćena. Obrazloženje: Mehaničko oštećenje. Roba je poslata na pregled: Servis Elektro." in rejected.text
    service = m.suggestions(complaint(**away))[0]
    assert service.kind == m.SERVICE and "P1-7/2027: roba je poslata na pregled: Servis Elektro." in service.text
    fresh = m.suggestions(complaint())
    assert all(x.text.endswith(" Firma") and "Prodavnica" not in x.text and "011" not in x.text for x in fresh)
    assert len(fresh) == 6 and all(x.warning for x in fresh)  # ništa još nije upisano


def test_consumer_message_has_what_the_law_requires():
    """Čl. 63 st. 9, 10 i 13: odluka o zahtevu, obrazloženje, predlog, izjašnjenje, posledice, zastoj, vansudsko rešavanje."""
    rules = [SimpleNamespace(kind="izjasnjenje", module="B2C", valid_from=date(2026, 8, 2), days=3),
             SimpleNamespace(kind="odgovor", module="B2C", valid_from=date(2026, 8, 2), days=8)]
    c = complaint(module="B2C", consumer_request="zamena", decision="prihvacena", proposed_resolution="Zamena robe do 15.01.2027")
    days = m.reply_days(rules, c)
    assert days == 3 and m.reply_days(rules, complaint(received_at=datetime(2026, 7, 1))) is None
    ok = m.suggestions(c, days)[0]
    for part in ("(zahtev: zamena) je prihvaćena.", "Predlog: Zamena robe do 15.01.2027.", "u roku od 3 dana", "niste saglasni",
                 "Rok za rešavanje zastaje"):
        assert part in ok.text
    assert ok.warning == "" and "vansudski" not in ok.text and m.sms_parts(m.without_diacritics(ok.text)) == 2
    c = complaint(module="B2C", consumer_request="raskid_ugovora", decision="odbijena",
                  decision_reason="Oštećenje je nastalo udarcem, a ne greškom u izradi")
    no = m.suggestions(c, days)[0]
    assert "Obrazloženje: Oštećenje" in no.text and "vansudski" in no.text and "vansudsko.must.gov.rs/adrbodies" in no.text
    assert m.sms_parts(m.without_diacritics(no.text)) == 3 and "u roku od 3 dana" in no.text
    assert "predlog" in m.suggestions(complaint(module="B2C", decision="prihvacena"), days)[0].warning
    assert "obrazloženje" in m.suggestions(complaint(module="B2C", decision="odbijena"), days)[0].warning
    firm = m.suggestions(complaint(decision="odbijena", decision_reason="Udarac"), days)[0].text  # za firme ne važi ZZP
    assert "vansudski" not in firm and "izjasnite" not in firm
    assert "skratite" in m.length_note("a" * 460) and "skratite" not in m.length_note("a" * 459)


def test_extension_asks_for_consent():
    """Čl. 63: razlog, novi rok i saglasnost kupca, samo jednom. Poruka o servisu sama ne produžava rok."""
    away = {"module": "B2C", "inspection_place": "Servis Elektro", "inspection_sent_on": date(2027, 1, 5)}

    def text(c, *a):
        return next(x for x in m.suggestions(c, 3, None, *a) if x.kind == m.EXTENSION)
    due = date(2027, 1, 19)
    ask = text(complaint(**away), date(2027, 2, 1), due)
    for part in ("objektivnih razloga", "roba je na pregledu: Servis Elektro.", "novi rok: 01.02.2027.", "da li ste saglasni", "samo jednom"):
        assert part in ask.text
    assert "tek kada se kupac saglasi" in ask.warning and m.sms_parts(m.without_diacritics(ask.text)) == 2
    assert "Izaberite" in text(complaint(**away), None, due).warning and replies.BLANK in text(complaint(**away), None, due).text
    assert "19.01.2027" in text(complaint(**away), due, due).warning
    done = text(complaint(**away, extension_until=date(2027, 2, 1), extension_consent_at=date(2027, 1, 10), extension_reason="Čeka se deo"))
    assert "uz vašu saglasnost od 10.01.2027, produžen do 01.02.2027. Razlog: Čeka se deo." in done.text and done.warning == ""
    service = m.suggestions(complaint(**away), 3)[0]
    assert service.kind == m.SERVICE and "ne produžava rok" in service.warning


def test_inspection_message_says_until_when():
    """Rok za odgovor (8 dana) teče i dok je roba na pregledu: kupac dobija datum, a istekao rok se ne obećava."""
    away = {"module": "B2C", "inspection_place": "Servis Elektro", "inspection_sent_on": date(2027, 1, 5)}
    due, reply_due, today = date(2027, 1, 19), date(2027, 1, 12), date(2027, 1, 6)

    def message(on=today, **kw):
        found = m.suggestions(complaint(**{**away, **kw}), 3, None, None, due, reply_due, on)
        return next(x for x in found if x.kind == m.SERVICE)
    assert "Servis Elektro. Odgovor ćete dobiti najkasnije do 12.01.2027." in message().text
    assert "najkasnije do 12.01.2027." in message(on=reply_due).text
    late = message(on=date(2027, 1, 13))
    assert "12.01.2027" not in late.text and "istekao 12.01.2027" in late.warning
    assert "rešiti najkasnije do 19.01.2027." in message(decision="prihvacena").text
    assert "Javićemo vam ishod." in message(decision="prihvacena", on=date(2027, 1, 20)).text
    assert "Javićemo vam ishod." in message(decision="odbijena").text and "Javićemo vam ishod." in message(module="B2B").text
    assert "roba se šalje na pregled. Odgovor" in message(inspection_sent_on=None).text


def test_ready_texts():
    """ADR-066: gotovi tekstovi prema robi i zahtevu kupca; nedopunjen tekst ne može da se sačuva."""
    c = complaint(module="B2C", consumer_request="zamena", goods_category="guma_putnicka", purchase_date=date(2026, 6, 1))
    assert replies.reasons(c)[0].key == "guma_udar" and replies.proposals(c)[0].key == "zamena" and "godinu dana" in replies.burden_note(c)
    wanted = replies.requested_proposal(c)
    assert wanted and replies.with_date(wanted.text, date(2027, 1, 19)) == "Robu ćemo besplatno zameniti ispravnom najkasnije do 19.01.2027."
    assert replies.BLANK in replies.with_date(wanted.text, None)
    firm = complaint(consumer_request=None, purchase_date=date(2026, 6, 1))
    assert replies.requested_proposal(firm) is None and replies.burden_note(firm) == ""
    assert not any("zakon" in x.text for x in replies.reasons(firm))
    assert replies.burden_note(complaint(module="B2C", purchase_date=date(2025, 6, 1))) == ""
    first = replies.swap("Moja rečenica.", "", "Gotov tekst.")
    assert replies.swap(first, "Gotov tekst.", "Drugi.") == "Moja rečenica.\nDrugi." and replies.swap(first, "Gotov tekst.", "") == "Moja rečenica."
    with pytest.raises(ValidationError, match="crtama"):
        required_response("B2C", Decision.PRIHVACENA, "", f"Umanjenje {replies.BLANK} dinara")
    keys = [x.key for x in (*replies.reasons(c), *replies.proposals(c))]
    assert len(keys) == len(set(keys))


def test_dispute_body_follows_the_city():
    """ADR-065: telo prema mestu kupca, izabranom ili ručno upisanom; bez njega prema mestu prodavnice."""
    for typed, city in {"Leskovac": "Leskovac", "16000 leskovac": "Leskovac", "Nis": "Niš", "НИШ": "Niš", "Niška Banja": "Niš",
                        "Novi Beograd": "Beograd", "Beograd-Zemun": "Beograd", "zemun": "Beograd", "Cacak": "Čačak", "Чачак": "Čačak",
                        "Врање": "Vranje", "Novi Sad": "Novi Sad", "Smed. Palanka": None, "Bačka Palanka": None, "Subotica": None,
                        "Nišavac": None, "": None}.items():
        assert adr.city_of(typed) == city, typed
    assert len(adr.BODIES) == 36 and len({b.name for b in adr.BODIES}) == 36 and all(adr.city_of(c) == c for c in adr.CITIES)

    def at(customer: str, store: str = "Niš", **kw):
        return complaint(id=kw.pop("id", uuid.uuid4()), module="B2C", customer_snapshot={"city": customer},
                         store_snapshot={"name": "Prodavnica Centar", "phone": "011 123", "city": store}, **kw)
    assert {b.city for b in adr.bodies_for(at("Leskovac"))} == {"Leskovac"}
    assert {b.city for b in adr.bodies_for(at("Subotica"))} == {b.city for b in adr.bodies_for(at(""))} == {"Niš"}
    assert adr.default_body(at("Subotica", "Subotica")) is None and len(adr.choices(at("Leskovac"))) == 36
    assert {adr.default_body(at("Leskovac", id=uuid.UUID(int=n))) for n in range(2)} == set(adr.bodies_for(at("Leskovac")))
    c = at("Vranje", decision="odbijena", decision_reason="Oštećenje je nastalo udarcem")
    text = m.suggestions(c, 3, adr.default_body(c))[0].text
    assert "Telo za vansudsko rešavanje: Tamara Dojčinović, Partizanski put 7, Vranje, ili drugo sa liste" in text
    assert {x.kind for x in m.suggestions(c, 3) if "vansudsko rešavanje" in x.text} == m.DISPUTE_KINDS
    longest = max(adr.BODIES, key=lambda b: len(b.text))
    assert m.sms_parts(m.without_diacritics(m.suggestions(c, 3, longest)[0].text)) == 3


def test_sms_length():
    assert m.without_diacritics("Čačak, Đorđe – „šiš“ žad") == 'Cacak, Djordje - "sis" zad'
    assert [m.sms_parts(t) for t in ("", "a" * 160, "a" * 161, "č" * 70, "č" * 71)] == [0, 1, 2, 1, 2]


def test_video_type_by_content():
    def box(brand: bytes) -> bytes:
        return b"\0\0\0\x18ftyp" + brand + b"\0" * 40
    assert video_type(box(b"isom")) == ("video/mp4", ".mp4") and video_type(box(b"qt  ")) == ("video/quicktime", ".mov")
    assert video_type(box(b"3gp5")) == ("video/3gpp", ".3gp") and video_type(box(b"heic")) is None
    assert video_type(b"\x1a\x45\xdf\xa3....B\x82\x84webm") == ("video/webm", ".webm")
    assert video_type(b"<html>") is None and is_video("IMG.MOV") and not is_video("a.heic")


def test_change_primary_address_keeps_device_token(tmp_path):
    paths, keys = ensure_layout(AppPaths(tmp_path)), MemoryKeyStore()
    old, new, public = "https://192.168.1.50:8443", "https://192.168.1.60:8443", "https://firma.duckdns.org"
    cfg = ServerConfig(old, uuid.uuid4(), uuid.uuid4(), alternates=[public], last_url=public)
    remote_config.save(paths, cfg, keys, "token")
    old_key = cfg.token_key
    change_addresses(paths, keys, cfg, new, [public])
    loaded = remote_config.load(paths)
    assert loaded is not None and (loaded.url, loaded.alternates, loaded.last_url) == (new, [public, old], None)
    assert loaded.device_token(keys) == "token" == cfg.device_token(keys) and keys.get(old_key) is None
    change_addresses(paths, keys, cfg, new, [public])  # stara se posle toga može i izbaciti
    assert cfg.alternates == [public] and cfg.device_token(keys) == "token"
    change_addresses(paths, keys, cfg, public, [new])  # zamena mesta
    assert (cfg.url, cfg.alternates) == (public, [new]) and cfg.device_token(keys) == "token"
    with pytest.raises(ValidationError, match="Token"):
        change_addresses(paths, MemoryKeyStore(), cfg, old, [])
    assert cfg.url == public and cfg.device_token(keys) == "token"  # neuspeh ništa ne menja

    t = HttpTransport(old, alternates=[public], current=public)
    t.set_addresses(new, [public, old], new)
    assert t.urls == [new, public, old] and t.base_url == new == t.primary_url
