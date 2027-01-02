"""HTTPS veza programa sa serverom (ADR-028, 7.4): standardni ``urllib`` + ``truststore``.

``truststore`` proverava sertifikat servera sertifikatima operativnog sistema (Windows, macOS,
Linux) – firma može koristiti sertifikat koji je dodala u sistem, bez posebnih fajlova u programu.
Nešifrovan ``http://`` je dozvoljen samo za server na istom računaru (probe).
"""

from __future__ import annotations

import hashlib
import http.client
import json
import socket
import ssl
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import urlsplit

from reklamacije import __revision__, __version__
from reklamacije.core.errors import ValidationError

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
DEFAULT_PORT = "8443"  # port servera iz instalacije
PROBE_TIMEOUT = 4.0  # brza provera da li adresa uopšte odgovara, pre prelaska na nju (ADR-035)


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


def server_url(address: str, port: str = DEFAULT_PORT) -> str:
    """Adresa iz posebnih polja: IP adresa, ime ili link (``192.168.1.50``, ``server.firma.rs``,
    ``https://server.firma.rs``) i port. Port napisan u samoj adresi (``…:9000``) ima prednost;
    prazan port – standardni HTTPS (443)."""
    text = address.strip().rstrip("/")
    if not text:
        raise ValidationError("Unesite adresu servera (IP adresu ili ime, npr. 192.168.1.50).")
    port = port.strip()
    if port and not (port.isdigit() and 1 <= int(port) <= 65535):
        raise ValidationError("Port mora biti broj od 1 do 65535 (podrazumevano 8443).")
    url = text if "://" in text else "https://" + text
    parts = urlsplit(url)
    try:
        explicit = parts.port
    except ValueError:
        raise ValidationError("Adresa servera nije ispravna (primer: 192.168.1.50).") from None
    if explicit is None and port and parts.hostname:
        netloc = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
        url = f"{parts.scheme}://{netloc}:{port}{parts.path}"
    return normalize_url(url)


def server_urls(text: str, port: str = DEFAULT_PORT) -> list[str]:
    """Više adresa (jedna po redu ili zarezom), svaka sa istim portom ako ga nema u adresi."""
    out: list[str] = []
    for line in text.replace(",", "\n").splitlines():
        if line.strip():
            u = server_url(line, port)
            if u not in out:
                out.append(u)
    return out


def split_url(url: str) -> tuple[str, str]:
    """Za prikaz u poljima: adresa bez ``https://`` i porta, i port (prazno – 443)."""
    parts = urlsplit(normalize_url(url))
    host = parts.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    if parts.scheme == "http":
        host = "http://" + host
    return host, str(parts.port) if parts.port else ""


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


class _NotReached(Exception):
    """Zahtev nije stigao do servera (veza nije uspostavljena) – bezbedno je probati drugu adresu."""

    def __init__(self, error: ConnectionLost) -> None:
        super().__init__(str(error))
        self.error = error


class HttpTransport:
    """Veza sa serverom. Više adresa istog servera (ADR-035): npr. lokalna IP adresa u firmi i javna
    adresa spolja. Koristi se adresa koja je poslednja radila; ako server na njoj **ne odgovara** (veza se
    ne uspostavi ili sertifikat nije za tu adresu), probaju se ostale. Kada je zahtev već poslat, ne
    ponavlja se na drugoj adresi (izmena bi mogla biti upisana dvaput). Sve adrese proveravaju se istim
    potvrđenim sertifikatom firme."""

    def __init__(self, base_url: str, timeout: float = 30.0, ca_pem: str | None = None,
                 alternates: Sequence[str] = (), current: str | None = None,
                 on_switch: Callable[[str], None] | None = None) -> None:
        self.urls: list[str] = []
        for u in (base_url, *alternates):
            n = normalize_url(u)
            if n not in self.urls:
                self.urls.append(n)
        self.base_url = current if current in self.urls else self.urls[0]
        self.timeout = timeout
        self.ca_pem = ca_pem
        self.on_switch = on_switch
        self._verified = False  # trenutna adresa je u ovom pokretanju već odgovorila
        self._ctxs = {u: (_ssl_context(ca_pem) if u.startswith("https://") else None) for u in self.urls}

    @property
    def primary_url(self) -> str:
        return self.urls[0]

    def set_alternates(self, alternates: Sequence[str]) -> None:
        """Nove rezervne adrese (Podešavanja → Server); glavna ostaje ista."""
        self.set_addresses(self.urls[0], alternates)

    def set_addresses(self, primary: str, alternates: Sequence[str], current: str | None = None) -> None:
        """Nova glavna i rezervne adrese (ADR-060); ``current`` – adresa od koje se kreće."""
        urls = [normalize_url(primary)]
        for u in alternates:
            n = normalize_url(u)
            if n not in urls:
                urls.append(n)
        self.urls = urls
        self._ctxs = {u: self._ctxs.get(u) or (_ssl_context(self.ca_pem) if u.startswith("https://") else None)
                      for u in urls}
        if current in urls and current != self.base_url:
            self.base_url, self._verified = current, False
        if self.base_url not in urls:
            self.base_url, self._verified = urls[0], False

    def request(self, method: str, path: str, body: dict[str, Any] | None = None,
                token: str | None = None, timeout: float | None = None,
                raw: bytes | None = None) -> tuple[int, dict[str, Any] | list[Any]]:
        """JSON zahtev; ``raw`` – binarni sadržaj (delovi izvoza pri prelasku na server, delovi snimka)."""
        status, content = self._request(method, path, body, token, timeout, raw)
        return status, _json(content)

    def download(self, path: str, token: str, timeout: float | None = None) -> tuple[int, bytes | dict[str, Any]]:
        """Binarni odgovor (deo snimka, ADR-061); uz grešku JSON kao kod ``request``."""
        status, content = self._request("GET", path, None, token, timeout, None)
        if status == 200:
            return status, content
        problem = _json(content)
        return status, problem if isinstance(problem, dict) else {}

    def _request(self, method: str, path: str, body: dict[str, Any] | None, token: str | None, timeout: float | None,
                 raw: bytes | None) -> tuple[int, bytes]:
        data = raw if raw is not None else (
            json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None)
        order = [self.base_url, *[u for u in self.urls if u != self.base_url]]
        errors: list[ConnectionLost] = []
        for url in order:
            if len(order) > 1 and not (url == self.base_url and self._verified) and not _reachable(url):
                errors.append(ConnectionLost("Server nije dostupan."))
                continue
            try:
                result = self._send(url, method, path, data, raw is not None, token, timeout)
            except _NotReached as exc:
                errors.append(exc.error)
                if url == self.base_url:
                    self._verified = False
                continue
            if url != self.base_url:
                self.base_url = url
                if self.on_switch is not None:
                    self.on_switch(url)
            self._verified = True
            return result
        self._verified = False
        untrusted = [e for e in errors if isinstance(e, UntrustedCertificate)]
        raise (untrusted[0] if untrusted and len(untrusted) == len(errors) else
               errors[0] if len(errors) == 1 else ConnectionLost("Server nije dostupan ni na jednoj adresi."))

    def _send(self, url: str, method: str, path: str, data: bytes | None, binary: bool, token: str | None,
              timeout: float | None) -> tuple[int, bytes]:
        req = urllib.request.Request(url + path, data=data, method=method)
        req.add_header("Accept", "application/json")
        req.add_header("X-Dnevnik-Verzija", __version__)  # server odbija prestare verzije (ADR-031)
        req.add_header("X-Dnevnik-Izmena", str(__revision__))  # vidi se u spisku računara firme
        if data is not None:
            req.add_header("Content-Type", "application/octet-stream" if binary else "application/json")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        untrusted = "Sertifikat servera nije pouzdan (proverite adresu servera i sertifikat)."
        try:
            with urllib.request.urlopen(req, timeout=timeout or self.timeout, context=self._ctxs[url]) as resp:
                return resp.status, resp.read()
        except urllib.error.HTTPError as exc:
            try:
                with exc:
                    return exc.code, exc.read()
            except (OSError, http.client.HTTPException) as cut:
                raise ConnectionLost("Server nije dostupan.") from cut
        except ssl.SSLCertVerificationError as exc:
            raise _NotReached(UntrustedCertificate(untrusted)) from exc
        except urllib.error.URLError as exc:
            # urllib vraća URLError samo dok uspostavlja vezu i šalje zahtev – server ga nije obradio
            if isinstance(exc.reason, ssl.SSLCertVerificationError):
                raise _NotReached(UntrustedCertificate(untrusted)) from exc
            raise _NotReached(ConnectionLost("Server nije dostupan.")) from exc
        except (TimeoutError, socket.timeout, ConnectionError, ssl.SSLError, http.client.HTTPException) as exc:
            # odgovor nije stigao posle poslatog zahteva – ne ponavlja se na drugoj adresi
            raise ConnectionLost("Server nije dostupan.") from exc

    def __call__(self, path: str, body: dict[str, Any], token: str) -> tuple[int, dict[str, Any]]:
        status, payload = self.request("POST", path, body, token)
        return status, payload if isinstance(payload, dict) else {"rezultat": payload}


def _reachable(url: str) -> bool:
    """Brza provera (TCP veza, ništa se ne šalje) – da adresa koja ne radi ne čeka puno vreme zahteva."""
    parts = urlsplit(url)
    try:
        with socket.create_connection((parts.hostname or "", parts.port or (443 if parts.scheme == "https" else 80)),
                                      timeout=PROBE_TIMEOUT):
            return True
    except OSError:
        return False


def _json(raw: bytes) -> dict[str, Any] | list[Any]:
    try:
        value = json.loads(raw.decode("utf-8")) if raw else {}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"greska": "Server je poslao neispravan odgovor."}
    return value if isinstance(value, (dict, list)) else {"greska": "Server je poslao neispravan odgovor."}
