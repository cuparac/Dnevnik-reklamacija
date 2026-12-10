"""HTTPS veza programa sa serverom (ADR-028, 7.4): standardni ``urllib`` + ``truststore``.

``truststore`` proverava sertifikat servera sertifikatima operativnog sistema (Windows, macOS,
Linux) – firma može koristiti sertifikat koji je dodala u sistem, bez posebnih fajlova u programu.
Nešifrovan ``http://`` je dozvoljen samo za server na istom računaru (probe).
"""

from __future__ import annotations

import hashlib
import json
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from reklamacije import __version__
from reklamacije.core.errors import ValidationError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ConnectionLost(OSError):
    """Server nije dostupan (nema mreže, server ne radi, istek vremena)."""


class UntrustedCertificate(ConnectionLost):
    """Sertifikat servera nije potpisan od tela kome ovaj računar veruje (npr. sertifikat firme, ADR-030)."""


def fingerprint(der: bytes) -> str:
    """SHA-256 otisak sertifikata u obliku koji ispisuje ``dnevnik-server sertifikat`` (AB:CD:…)."""
    digest = hashlib.sha256(der).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def fetch_ca(base_url: str, timeout: float = 10.0) -> tuple[str, str]:
    """Poslednji sertifikat u lancu koji server šalje (CA firme) – PEM i otisak, za potvrdu korisnika.

    Veza se ovde NE smatra pouzdanom: ništa se ne šalje, samo se čita sertifikat; poverenje nastaje tek
    kada administrator potvrdi otisak."""
    parts = urlsplit(normalize_url(base_url))
    if parts.scheme != "https" or not parts.hostname:
        raise ValidationError("Sertifikat postoji samo za https:// adresu.")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    try:
        with socket.create_connection((parts.hostname, parts.port or 443), timeout=timeout) as raw, \
                ctx.wrap_socket(raw, server_hostname=parts.hostname) as tls:
            chain = tls.get_unverified_chain() or []
    except (OSError, ssl.SSLError) as exc:
        raise ConnectionLost("Server nije dostupan.") from exc
    if not chain:
        raise ConnectionLost("Server nije poslao sertifikat.")
    last = chain[-1]
    der = last if isinstance(last, bytes) else last.public_bytes(ssl._ssl.ENCODING_DER)  # type: ignore[attr-defined]
    return ssl.DER_cert_to_PEM_cert(der), fingerprint(der)


def normalize_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if "://" not in url:
        url = "https://" + url
    parts = urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise ValidationError("Adresa servera nije ispravna (primer: https://server.firma.rs).")
    if parts.scheme == "http" and parts.hostname not in LOCAL_HOSTS:
        raise ValidationError("Veza sa serverom mora biti šifrovana (https://). "
                              "Nešifrovano (http://) samo za server na ovom računaru.")
    if parts.path not in ("", "/") or parts.query or parts.fragment or parts.username:
        raise ValidationError("Unesite samo adresu servera, bez putanje (primer: https://server.firma.rs).")
    return f"{parts.scheme}://{parts.netloc}"


def _ssl_context(ca_pem: str | None) -> ssl.SSLContext:
    if ca_pem:  # sertifikat firme čiji je otisak potvrđen (ADR-030) – samo on, bez sistemskih
        return ssl.create_default_context(cadata=ca_pem)
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class HttpTransport:
    def __init__(self, base_url: str, timeout: float = 30.0, ca_pem: str | None = None) -> None:
        self.base_url = normalize_url(base_url)
        self.timeout = timeout
        self.ca_pem = ca_pem
        self._ctx = _ssl_context(ca_pem) if self.base_url.startswith("https://") else None

    def request(self, method: str, path: str, body: dict[str, Any] | None = None,
                token: str | None = None, timeout: float | None = None,
                raw: bytes | None = None) -> tuple[int, dict[str, Any] | list[Any]]:
        """JSON zahtev; ``raw`` – binarni sadržaj (delovi izvoza pri prelasku na server)."""
        data = raw if raw is not None else (
            json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        req.add_header("X-Dnevnik-Verzija", __version__)  # server odbija prestare verzije (ADR-031)
        if data is not None:
            req.add_header("Content-Type", "application/octet-stream" if raw is not None else "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout, context=self._ctx) as resp:
                return resp.status, _json(resp.read())
        except urllib.error.HTTPError as exc:
            with exc:
                return exc.code, _json(exc.read())
        except ssl.SSLCertVerificationError as exc:
            raise UntrustedCertificate("Sertifikat servera nije pouzdan (proverite adresu servera i sertifikat).") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise UntrustedCertificate(
                    "Sertifikat servera nije pouzdan (proverite adresu servera i sertifikat).") from exc
            raise ConnectionLost("Server nije dostupan.") from exc
        except (urllib.error.URLError, TimeoutError, socket.timeout, ConnectionError, ssl.SSLError) as exc:
            raise ConnectionLost("Server nije dostupan.") from exc

    def __call__(self, path: str, body: dict[str, Any], token: str) -> tuple[int, dict[str, Any]]:
        status, payload = self.request("POST", path, body, token)
        return status, payload if isinstance(payload, dict) else {"rezultat": payload}


def _json(raw: bytes) -> dict[str, Any] | list[Any]:
    try:
        value = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"greska": "Server je poslao neispravan odgovor."}
    return value if isinstance(value, (dict, list)) else {"greska": "Server je poslao neispravan odgovor."}
