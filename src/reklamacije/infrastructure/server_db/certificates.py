# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""HTTPS sertifikat servera u firmi (ADR-030): sopstveno sertifikaciono telo (CA) firme.

``dnevnik-server sertifikat`` pravi u folderu sertifikata:

* ``ca.crt`` / ``ca.key`` – sertifikaciono telo firme (10 godina; ključ samo za vlasnika fajla);
* ``server.crt`` / ``server.key`` – sertifikat servera za navedene adrese (825 dana), potpisan CA-om;
  ``server.crt`` sadrži i ``ca.crt`` (lanac), da bi program na računaru dobio CA pri povezivanju.

Program na računaru veruje **CA-u** (otisak potvrđuje administrator pri povezivanju), pa novi sertifikat
servera (obnova, nova adresa) ne traži ništa na računarima. Postojeći CA se nikad ne prepisuje.
"""

from __future__ import annotations

import ipaddress
import os
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from reklamacije.infrastructure.remote.http import fingerprint

CA_DAYS = 3650
SERVER_DAYS = 825  # najduže što prihvataju i strožiji sistemi (Apple)
WARN_DAYS = 60


class CertificateError(Exception):
    pass


def _write_private(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


def _key_pem(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


def split_names(names: list[str]) -> list[str]:
    """Adrese mogu biti navedene i zajedno, razdvojene zarezom ili razmakom („a.rs, 10.0.0.5“)."""
    return [n for raw in names for n in re.split(r"[,;\s]+", raw) if n]


def _san(names: list[str]) -> x509.SubjectAlternativeName:
    entries: list[x509.GeneralName] = []
    for name in split_names(names):
        try:
            entries.append(x509.IPAddress(ipaddress.ip_address(name)))
            continue
        except ValueError:
            pass
        host = name.lower().rstrip(".")
        if len(host) > 253 or not all(_LABEL.match(label) for label in host.split(".")):
            raise CertificateError(f"Adresa „{name}“ nije ispravno ime računara ni IP adresa "
                                   "(dozvoljena su slova a–z, cifre, crtica i tačka).")
        if x509.DNSName(host) not in entries:
            entries.append(x509.DNSName(host))
    if not entries:
        raise CertificateError("Navedite bar jednu adresu servera (ime računara ili IP adresu).")
    return x509.SubjectAlternativeName(entries)


def _new_ca(folder: Path, firm: str, now: datetime) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{firm or 'Dnevnik reklamacija'} – CA"[:64])])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(now + timedelta(days=CA_DAYS))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True,
                                         content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, encipher_only=False,
                                         decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
            .sign(key, hashes.SHA256()))
    _write_private(folder / "ca.key", _key_pem(key))
    (folder / "ca.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert, key


def _load_ca(folder: Path) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    try:
        cert = x509.load_pem_x509_certificate((folder / "ca.crt").read_bytes())
        key = serialization.load_pem_private_key((folder / "ca.key").read_bytes(), password=None)
    except (OSError, ValueError) as exc:
        raise CertificateError("Sertifikaciono telo (ca.crt / ca.key) nije ispravno ili nedostaje.") from exc
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise CertificateError("Ključ sertifikacionog tela nije očekivane vrste.")
    return cert, key


def create(folder: Path, names: list[str], firm: str = "", now: datetime | None = None) -> str:
    """Pravi (ili obnavlja) sertifikat servera; CA se pravi samo prvi put. Vraća otisak CA-a."""
    now = now or datetime.now(UTC)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    san = _san(names)
    if (folder / "ca.crt").exists() or (folder / "ca.key").exists():
        ca, ca_key = _load_ca(folder)
    else:
        ca, ca_key = _new_ca(folder, firm, now)
    key = ec.generate_private_key(ec.SECP256R1())
    first = san[0]
    cn = str(first.value) if isinstance(first, (x509.DNSName, x509.IPAddress)) else "server"
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn[:64])]))
            .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=SERVER_DAYS))
            .add_extension(san, critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))
    for name in ("server.key", "server.crt"):  # obnova: stari sertifikat servera se zamenjuje
        (folder / name).unlink(missing_ok=True)
    _write_private(folder / "server.key", _key_pem(key))
    (folder / "server.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM) +
                                       ca.public_bytes(serialization.Encoding.PEM))
    return fingerprint(ca.public_bytes(serialization.Encoding.DER))


def ca_fingerprint(folder: Path) -> str:
    ca, _key = _load_ca(folder)
    return fingerprint(ca.public_bytes(serialization.Encoding.DER))


def warning(pem: bytes, now: datetime | None = None) -> str:
    """Upozorenje administratoru pre isteka sertifikata (ADR-070); prazno – važi još dovoljno dugo. ``pem`` je ono sa čim je
    server pokrenut: posle obnove upozorenje ostaje dok se server ne pokrene ponovo, jer do tada koristi stari."""
    try:
        until, *chain = [c.not_valid_after_utc for c in x509.load_pem_x509_certificates(pem)]  # prvi je serverov
    except ValueError:
        return ""  # neispravan sertifikat server ionako ne prihvata pri pokretanju
    soon = (now or datetime.now(UTC)) + timedelta(days=WARN_DAYS)
    if chain and min(chain) < soon:
        return (f"Sertifikat firme, kojim je potpisan sertifikat servera, važi do {min(chain).astimezone():%d.%m.%Y}. Posle toga "
                "računari i telefoni ne mogu da se povežu. Javite onome ko održava server: posle zamene svi računari se ponovo povezuju.")
    if until >= soon:
        return ""
    return (f"Sertifikat servera važi do {until.astimezone():%d.%m.%Y}. Posle toga računari i telefoni ne mogu da se povežu. "
            "Obnovite ga na vreme i ponovo pokrenite server (uputstvo za server, odeljak 8).")
