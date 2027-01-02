"""Slanje mejla iz programa (ADR-036): SMTP iz standardne biblioteke, šifrovana veza.

* podešavanje je po računaru: ``Config/mejl.json`` (server za slanje, port, adresa) – bez lozinke;
* lozinka (za Gmail: **lozinka za aplikacije**) je u sistemskom skladištu ključeva (Keychain/DPAPI),
  nikad u bazi, na serveru ili u dnevniku;
* veza: port 465 – SSL od početka, ostali (587) – STARTTLS; sertifikat mejl servera proverava se
  sertifikatima operativnog sistema (kao i veza sa serverom firme);
* program šalje samo ono što korisnik izričito pokrene (npr. kod za novi računar).
"""

from __future__ import annotations

import json
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr
from pathlib import Path

from reklamacije.core.errors import DomainError
from reklamacije.infrastructure.security.keystore import KeyStore

CONFIG_FILE = "mejl.json"
PASSWORD_KEY = "mejl-lozinka-za-slanje"
GMAIL = ("smtp.gmail.com", 587)
_ADDRESS = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


class MailError(DomainError):
    pass


@dataclass(frozen=True)
class MailSettings:
    host: str
    port: int
    address: str  # nalog za prijavu i pošiljalac
    sender_name: str = "Dnevnik reklamacija"

    def validated(self) -> MailSettings:
        host = self.host.strip().lower()
        if not host or any(c in host for c in " /:@"):
            raise MailError("Server za slanje nije ispravan (za Gmail: smtp.gmail.com).")
        if not 1 <= self.port <= 65535:
            raise MailError("Port mejl servera: od 1 do 65535 (za Gmail: 587).")
        check_address(self.address, "Mejl adresa za slanje")
        return MailSettings(host, self.port, self.address.strip(), self.sender_name.strip() or "Dnevnik reklamacija")


def check_address(address: str, field: str = "Adresa primaoca") -> str:
    a = address.strip()
    if not _ADDRESS.match(a):
        raise MailError(f"{field} nije ispravna (primer: ime@firma.rs).")
    return a


def suggest_server(address: str) -> tuple[str, int] | None:
    """Poznati servis po adresi (za sada Gmail)."""
    domain = address.strip().lower().rpartition("@")[2]
    return GMAIL if domain in ("gmail.com", "googlemail.com") else None


def config_file(config_dir: Path) -> Path:
    return config_dir / CONFIG_FILE


def load(config_dir: Path) -> MailSettings | None:
    try:
        d = json.loads(config_file(config_dir).read_text(encoding="utf-8"))
        return MailSettings(str(d["server"]), int(d["port"]), str(d["adresa"]), str(d.get("ime", "Dnevnik reklamacija")))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(config_dir: Path, settings: MailSettings, keystore: KeyStore, password: str | None) -> MailSettings:
    """``password`` None – lozinka ostaje ista (polje ostavljeno prazno)."""
    s = settings.validated()
    if password is not None:
        if not password.strip():
            raise MailError("Unesite lozinku (za Gmail: lozinku za aplikacije).")
        keystore.delete(PASSWORD_KEY)  # skladište ne prepisuje postojeći ključ
        keystore.put(PASSWORD_KEY, password.replace(" ", "").encode("utf-8") if s.host == GMAIL[0]
                     else password.encode("utf-8"))
    elif keystore.get(PASSWORD_KEY) is None:
        raise MailError("Unesite lozinku (za Gmail: lozinku za aplikacije).")
    config_dir.mkdir(parents=True, exist_ok=True)
    f = config_file(config_dir)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"server": s.host, "port": s.port, "adresa": s.address, "ime": s.sender_name},
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return s


def remove(config_dir: Path, keystore: KeyStore) -> None:
    config_file(config_dir).unlink(missing_ok=True)
    keystore.delete(PASSWORD_KEY)


def _context(trust: ssl.SSLContext | None) -> ssl.SSLContext:
    if trust is not None:
        return trust
    import truststore

    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def send(settings: MailSettings, keystore: KeyStore, to: str, subject: str, body: str,
         timeout: float = 20.0, ssl_context: ssl.SSLContext | None = None) -> None:
    """Šalje jednu poruku. ``ssl_context`` – samo za testove (lokalni probni server)."""
    s = settings.validated()
    raw = keystore.get(PASSWORD_KEY)
    if raw is None:
        raise MailError("Mejl nije podešen na ovom računaru (Podešavanja → Mejl).")
    msg = EmailMessage()
    msg["From"] = formataddr((s.sender_name, s.address))
    msg["To"] = check_address(to)
    msg["Subject"] = subject
    msg.set_content(body)
    ctx = _context(ssl_context)
    try:
        if s.port == 465:
            client: smtplib.SMTP = smtplib.SMTP_SSL(s.host, s.port, timeout=timeout, context=ctx)
        else:
            client = smtplib.SMTP(s.host, s.port, timeout=timeout)
        with client:
            if s.port != 465:
                client.starttls(context=ctx)  # lozinka i poruka nikad ne idu nešifrovano
            client.login(s.address, raw.decode("utf-8"))
            client.send_message(msg)
    except smtplib.SMTPAuthenticationError:
        raise MailError("Prijava na mejl server nije uspela. Za Gmail koristite lozinku za aplikacije (Google "
                        "nalog → Bezbednost → prijava u dva koraka → Lozinke za aplikacije), ne lozinku naloga."
                        ) from None
    except smtplib.SMTPNotSupportedError:
        raise MailError("Mejl server ne podržava šifrovanu vezu (STARTTLS) – slanje je odbijeno.") from None
    except smtplib.SMTPRecipientsRefused:
        raise MailError("Mejl server je odbio adresu primaoca.") from None
    except ssl.SSLCertVerificationError:
        raise MailError("Sertifikat mejl servera nije pouzdan – slanje je odbijeno.") from None
    except (smtplib.SMTPException, OSError, socket.timeout) as exc:
        raise MailError(f"Mejl nije poslat – mejl server nije dostupan ili je odbio poruku ({type(exc).__name__}).") from None
