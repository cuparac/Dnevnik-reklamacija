"""HTTPS veza programa sa serverom (ADR-028, 7.4): standardni ``urllib`` + ``truststore``.

``truststore`` proverava sertifikat servera sertifikatima operativnog sistema (Windows, macOS,
Linux) – firma može koristiti sertifikat koji je dodala u sistem, bez posebnih fajlova u programu.
Nešifrovan ``http://`` je dozvoljen samo za server na istom računaru (probe).
"""

from __future__ import annotations

import json
import socket
import ssl
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from reklamacije.core.errors import ValidationError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class ConnectionLost(OSError):
    """Server nije dostupan (nema mreže, server ne radi, istek vremena)."""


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


def _ssl_context() -> ssl.SSLContext:
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


class HttpTransport:
    def __init__(self, base_url: str, timeout: float = 30.0) -> None:
        self.base_url = normalize_url(base_url)
        self.timeout = timeout
        self._ctx = _ssl_context() if self.base_url.startswith("https://") else None

    def request(self, method: str, path: str, body: dict[str, Any] | None = None,
                token: str | None = None, timeout: float | None = None,
                raw: bytes | None = None) -> tuple[int, dict[str, Any] | list[Any]]:
        """JSON zahtev; ``raw`` – binarni sadržaj (delovi izvoza pri prelasku na server)."""
        data = raw if raw is not None else (
            json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
        req = urllib.request.Request(self.base_url + path, data=data, method=method)
        req.add_header("Accept", "application/json")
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
            raise ConnectionLost("Sertifikat servera nije pouzdan (proverite adresu servera i sertifikat).") from exc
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
