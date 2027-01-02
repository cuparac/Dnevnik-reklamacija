"""ADR-035: rezervne adrese servera – podešavanje i pravila prelaska (bez mreže)."""

from __future__ import annotations

import json
import urllib.error
import uuid

import pytest

from reklamacije.core.errors import ValidationError
from reklamacije.infrastructure.paths import AppPaths, DataLocationError, ensure_layout
from reklamacije.infrastructure.remote import config as remote_config
from reklamacije.infrastructure.remote import http
from reklamacije.infrastructure.remote.config import ServerConfig, parse_alternates


def test_parse_alternates():
    primary = "https://192.168.1.50:8443"
    text = "moj-server.duckdns.org:8443\n\nhttps://192.168.1.50:8443\nhttps://moj-server.duckdns.org:8443/, 10.0.0.5:8443"
    assert parse_alternates(primary, text) == ["https://moj-server.duckdns.org:8443", "https://10.0.0.5:8443"]
    assert parse_alternates(primary, "") == []
    with pytest.raises(ValidationError):
        parse_alternates(primary, "http://javna.adresa.rs:8443")  # samo šifrovano


def test_old_config_without_alternates_still_loads(tmp_path):
    paths = ensure_layout(AppPaths(tmp_path))
    remote_config.config_file(paths).write_text(json.dumps({
        "adresa": "https://192.168.1.50:8443", "uredjaj_id": str(uuid.uuid4()), "firma_id": str(uuid.uuid4())}))
    cfg = remote_config.load(paths)
    assert cfg is not None and cfg.alternates == [] and cfg.last_url is None
    t = cfg.transport()
    assert t.urls == ["https://192.168.1.50:8443"] and t.base_url == cfg.url


def test_damaged_config_gives_clear_message(tmp_path):
    """ADR-088: posle nestanka struje fajl može da bude pun nula."""
    paths = ensure_layout(AppPaths(tmp_path))
    for damaged in (b"", b"\0" * 200, b"[]", b'{"adresa": "https://a"}'):
        remote_config.config_file(paths).write_bytes(damaged)
        with pytest.raises(DataLocationError, match="oštećeno.*Računar za unos"):
            remote_config.load(paths)
        assert remote_config.config_file(paths).read_bytes() == damaged


def test_no_retry_on_other_address_after_request_was_sent(monkeypatch):
    """Ako je zahtev poslat, a odgovor nije stigao, ne ponavlja se na drugoj adresi (dupli upis)."""
    tried: list[str] = []
    monkeypatch.setattr(http, "_reachable", lambda url: True)

    def sent_then_timeout(req, timeout, context):  # noqa: ANN001, ARG001
        tried.append(req.full_url)
        raise TimeoutError

    monkeypatch.setattr(http.urllib.request, "urlopen", sent_then_timeout)
    t = http.HttpTransport("https://a.firma.rs", alternates=["https://b.firma.rs"])
    with pytest.raises(http.ConnectionLost):
        t.request("POST", "/api/v1/x", {"a": 1})
    assert tried == ["https://a.firma.rs/api/v1/x"]

    tried.clear()

    def not_connected(req, timeout, context):  # noqa: ANN001, ARG001
        tried.append(req.full_url)
        if "a.firma" in req.full_url:
            raise urllib.error.URLError(ConnectionRefusedError())
        raise TimeoutError

    monkeypatch.setattr(http.urllib.request, "urlopen", not_connected)
    with pytest.raises(http.ConnectionLost):
        http.HttpTransport("https://a.firma.rs", alternates=["https://b.firma.rs"]).request("GET", "/x")
    assert tried == ["https://a.firma.rs/x", "https://b.firma.rs/x"]


def test_unreachable_address_skipped_without_full_timeout(monkeypatch):
    tried: list[str] = []
    monkeypatch.setattr(http, "_reachable", lambda url: "b.firma" in url)

    class Resp:
        status = 200

        def __enter__(self):  # noqa: ANN204
            return self

        def __exit__(self, *a):  # noqa: ANN002, ANN204
            return False

        def read(self) -> bytes:
            return b'{"status": "ok"}'

    def ok(req, timeout, context):  # noqa: ANN001, ARG001
        tried.append(req.full_url)
        return Resp()

    monkeypatch.setattr(http.urllib.request, "urlopen", ok)
    t = http.HttpTransport("https://a.firma.rs", alternates=["https://b.firma.rs"])
    assert t.request("GET", "/z") == (200, {"status": "ok"}) and tried == ["https://b.firma.rs/z"]
    t.set_addresses(t.urls[0], [])
    assert t.urls == ["https://a.firma.rs"] and t.base_url == "https://a.firma.rs"


def test_token_stays_bound_to_primary_address():
    cfg = ServerConfig(url="https://192.168.1.50:8443", device_id=uuid.uuid4(), tenant_id=uuid.uuid4())
    key = cfg.token_key
    cfg.alternates, cfg.last_url = ["https://javna.rs:8443"], "https://javna.rs:8443"
    assert cfg.token_key == key and cfg.transport().base_url == "https://javna.rs:8443"


def test_address_and_port_in_separate_fields():
    """Vlasnik: adresa i port u posebnim poljima – ne kuca se 192.168.1.50:8443."""
    from reklamacije.infrastructure.remote.http import server_url, server_urls, split_url

    assert server_url("192.168.1.50", "8443") == "https://192.168.1.50:8443"
    assert server_url(" 192.168.1.50/ ", "8443") == "https://192.168.1.50:8443"
    assert server_url("https://server.firma.rs", "8443") == "https://server.firma.rs:8443"
    assert server_url("server.firma.rs:9000", "8443") == "https://server.firma.rs:9000"  # port u adresi ima prednost
    assert server_url("server.firma.rs", "") == "https://server.firma.rs"  # prazan port – 443
    for bad_port in ("abc", "0", "70000"):
        with pytest.raises(ValidationError, match="Port"):
            server_url("192.168.1.50", bad_port)
    with pytest.raises(ValidationError, match="Unesite adresu"):
        server_url("  ", "8443")
    with pytest.raises(ValidationError):
        server_url("http://javna.rs", "8443")  # samo šifrovano
    assert server_urls("moj.duckdns.org\n10.0.0.5:9000, moj.duckdns.org", "8443") == [
        "https://moj.duckdns.org:8443", "https://10.0.0.5:9000"]
    assert split_url("https://192.168.1.50:8443") == ("192.168.1.50", "8443")
    assert split_url("https://server.firma.rs") == ("server.firma.rs", "")
    primary = "https://192.168.1.50:8443"
    assert parse_alternates(primary, "192.168.1.50\nmoj.duckdns.org", "8443") == ["https://moj.duckdns.org:8443"]
    cfg = ServerConfig(url=primary, device_id=uuid.uuid4(), tenant_id=uuid.uuid4(),
                       alternates=["https://moj.duckdns.org:8443", "https://10.0.0.5:9000"])
    assert remote_config.alternates_text(cfg, "8443") == "moj.duckdns.org\n10.0.0.5:9000"
    assert parse_alternates(primary, remote_config.alternates_text(cfg, "8443"), "8443") == cfg.alternates


def test_device_code_message_and_mail_link():
    """Kod se šalje bez prepisivanja: poruka sa adresom i portom, bez otiska sertifikata."""
    from urllib.parse import parse_qs, urlsplit

    from reklamacije.apps.desktop.presenters import device_code_message, mailto_link

    subject, body = device_code_message("ABCD-EFGH-JKLM", ["https://192.168.1.50:8443", "https://moj.duckdns.org:8443"])
    assert "ABCD-EFGH-JKLM" in body and "Adresa servera: 192.168.1.50   Port: 8443" in body
    assert "Rezervna adresa: moj.duckdns.org   Port: 8443" in body and "24 sata" in body
    assert "otisak" in body.lower() and ":" not in body.split("Otisak")[1].split("proverite")[0]  # otisak nije u poruci
    link = mailto_link(subject, body)
    assert link.startswith("mailto:?subject=")
    q = parse_qs(urlsplit(link).query)
    assert q["subject"] == [subject] and q["body"] == [body.replace("\n", "\r\n")]


def test_phone_code_message_and_device_groups():
    from reklamacije.apps.desktop.presenters import audit_detail, phone_code_message
    from reklamacije.core.devices import DeviceKind, kind_of, unique_name

    _subject, body = phone_code_message("ABCD-EFGH-JKLM", "https://telefon.example")
    assert "ABCD-EFGH-JKLM" in body and "otvorite: https://telefon.example" in body and "Port" not in body
    assert "administratora" in phone_code_message("X", "")[1]
    _subject, body = phone_code_message("ABCD-EFGH-JKLM", "https://telefon.example/telefon/", app=True)
    assert "ABCD-EFGH-JKLM" in body and "adresu servera: https://telefon.example\n" in body and "pregledač" not in body
    # server pre izmene 14 ne šalje vrstu
    assert [kind_of(None, o) for o in ("Windows 11", "Android (pregledač)", "Android (aplikacija)")] == list(DeviceKind)
    assert kind_of("veb") is DeviceKind.VEB and kind_of("novo") is DeviceKind.RACUNAR
    assert unique_name("Kasa", {"kasa", "Kasa (2)"}) == "Kasa (3)" and unique_name("Kasa", set()) == "Kasa"
    assert audit_detail("server.uredjaj_opozvan", {"vrsta": "veb"}) == "Veb"
    assert audit_detail("server.uredjaj_opozvan", {}) == ""


@pytest.mark.parametrize("status", [200, 400])
def test_answer_cut_in_the_middle_is_a_lost_connection(status):
    """Prekid dok odgovor stiže (A1): radnja je možda izvršena, pa program ne sme da javi da nije."""
    import socket
    import threading

    srv = socket.create_server(("127.0.0.1", 0))

    def half() -> None:
        c, _ = srv.accept()
        with c:
            c.recv(65536)
            c.sendall(f"HTTP/1.1 {status} X\r\nContent-Length: 500\r\n\r\n{{\"a\":".encode())

    t = threading.Thread(target=half)
    t.start()
    transport = http.HttpTransport(f"http://127.0.0.1:{srv.getsockname()[1]}")
    with pytest.raises(http.ConnectionLost):
        transport.request("POST", "/api/v1/servis/x/y", {})
    t.join()
    srv.close()
