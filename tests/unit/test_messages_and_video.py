"""Poruka kupcu (ADR-059), promena glavne adrese servera (ADR-060) i prepoznavanje video snimka (ADR-061)."""

from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

import pytest

from reklamacije.core.complaints import messages as m
from reklamacije.core.complaints.video import is_video, video_type
from reklamacije.core.errors import ValidationError
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote.config import ServerConfig, change_addresses
from reklamacije.infrastructure.remote.http import HttpTransport
from reklamacije.infrastructure.security.keystore import MemoryKeyStore


def complaint(**kw):
    base = {"store_snapshot": {"name": "Prodavnica Centar", "phone": "011 123"}, "entity_snapshot": {"name": "Firma"},
            "customer_snapshot": {}, "number_display": "P1-7/2027", "decision": None, "decision_reason": "",
            "proposed_resolution": "", "inspection_place": None, "inspection_sent_on": None, "inspection_returned_on": None}
    return SimpleNamespace(**{**base, **kw})


def test_message_follows_the_complaint():
    first = m.suggestions(complaint(decision="prihvacena", proposed_resolution="Zamena  robe do 15.01"))[0]
    assert (first.kind, first.warning) == (m.ACCEPTED, "")
    assert first.text == "Poštovani, reklamacija P1-7/2027 je prihvaćena. Zamena robe do 15.01. Prodavnica Centar 011 123"
    assert m.suggestions(complaint(decision="delimicno_prihvacena"))[0].warning == ""  # odluka upisana kroz status
    away = {"inspection_place": "Servis Elektro", "inspection_sent_on": date(2027, 1, 5)}
    rejected = m.suggestions(complaint(decision="odbijena", decision_reason="Mehaničko oštećenje", **away))[0]
    assert rejected.kind == m.REJECTED_SERVICE and rejected.warning == ""
    assert "nije prihvaćena. Obrazloženje: Mehaničko oštećenje. Roba je poslata na pregled: Servis Elektro." in rejected.text
    service = m.suggestions(complaint(**away))[0]
    assert service.kind == m.SERVICE and "P1-7/2027: roba je poslata na pregled: Servis Elektro." in service.text
    fresh = m.suggestions(complaint())
    assert len(fresh) == 5 and all(x.warning for x in fresh)  # ništa još nije upisano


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
