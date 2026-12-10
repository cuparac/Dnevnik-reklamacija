# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Šifrovani prilozi na serveru (ADR-029).

Svaki blok priloga (1 MB) šifruje se posebno: AES-256-GCM, nasumičan nonce od 12 bajtova ispred
šifrata, a uz šifrat se vezuju ID priloga i redni broj bloka (blok ne može da se premesti u drugi
prilog ili na drugo mesto, a da se to ne otkrije). Ključ je u fajlu **van baze** (na disku servera,
dozvole samo za vlasnika); rezervna kopija baze bez ključa ne otkriva sadržaj priloga.
"""

from __future__ import annotations

import base64
import os
import secrets
import stat
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Engine

from reklamacije.infrastructure.database.attachments import AttachmentError, AttachmentStore

KEY_BYTES = 32
NONCE_BYTES = 12
KEY_CHECK_META = "prilozi_kljuc_provera"  # app_meta: šifrovana poznata vrednost – pogrešan ključ se otkriva pri pokretanju
_CHECK_PLAIN = b"dnevnik-reklamacija:prilozi"
_CHECK_AAD = b"provera-kljuca"


class AttachmentKeyError(RuntimeError):
    """Ključ priloga nedostaje, neispravan je ili ne odgovara bazi."""


def create_key_file(path: Path) -> None:
    """Novi ključ (32 nasumična bajta, base64). Postojeći fajl se nikad ne prepisuje."""
    path = path.expanduser()
    if path.exists():
        raise AttachmentKeyError(f"Fajl ključa već postoji: {path} – neće biti prepisan.")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(base64.b64encode(secrets.token_bytes(KEY_BYTES)).decode("ascii") + "\n")


def load_key_file(path: Path) -> bytes:
    path = path.expanduser()
    try:
        raw = path.read_text(encoding="ascii").strip()
        key = base64.b64decode(raw, validate=True)
    except FileNotFoundError as exc:
        raise AttachmentKeyError(f"Fajl ključa priloga ne postoji: {path}") from exc
    except (ValueError, UnicodeDecodeError) as exc:
        raise AttachmentKeyError(f"Fajl ključa priloga nije ispravan: {path}") from exc
    if len(key) != KEY_BYTES:
        raise AttachmentKeyError(f"Fajl ključa priloga nije ispravan: {path}")
    if os.name == "posix" and path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise AttachmentKeyError(f"Fajl ključa priloga sme da čita samo vlasnik (chmod 600): {path}")
    return key


def _aad(blob_id: uuid.UUID, index: int) -> bytes:
    return blob_id.bytes + index.to_bytes(4, "big")


class EncryptedAttachmentStore(AttachmentStore):
    def __init__(self, engine: Engine, key: bytes) -> None:
        if len(key) != KEY_BYTES:
            raise AttachmentKeyError("Ključ priloga mora imati 32 bajta.")
        super().__init__(engine)
        self._aead = AESGCM(key)

    def _seal(self, blob_id: uuid.UUID, index: int, chunk: bytes) -> bytes:
        nonce = secrets.token_bytes(NONCE_BYTES)
        return nonce + self._aead.encrypt(nonce, chunk, _aad(blob_id, index))

    def _unseal(self, blob_id: uuid.UUID, index: int, stored: bytes) -> bytes:
        try:
            return self._aead.decrypt(stored[:NONCE_BYTES], stored[NONCE_BYTES:], _aad(blob_id, index))
        except InvalidTag as exc:
            raise AttachmentError("Prilog je oštećen ili ne odgovara ključu priloga.") from exc

    # ---- provera ključa pri pokretanju
    def key_check_value(self) -> str:
        nonce = secrets.token_bytes(NONCE_BYTES)
        return base64.b64encode(nonce + self._aead.encrypt(nonce, _CHECK_PLAIN, _CHECK_AAD)).decode("ascii")

    def matches(self, check_value: str) -> bool:
        try:
            raw = base64.b64decode(check_value)
            return self._aead.decrypt(raw[:NONCE_BYTES], raw[NONCE_BYTES:], _CHECK_AAD) == _CHECK_PLAIN
        except (InvalidTag, ValueError):
            return False

    def verify_or_register_key(self) -> None:
        """Prvo pokretanje: upiše proveru ključa u bazu. Kasnije: ključ mora da odgovara bazi."""
        from sqlalchemy.orm import Session

        from reklamacije.infrastructure.database.models import AppMeta

        with Session(self.engine) as s, s.begin():
            row = s.get(AppMeta, KEY_CHECK_META)
            if row is None:
                s.add(AppMeta(key=KEY_CHECK_META, value=self.key_check_value()))
            elif not self.matches(row.value):
                raise AttachmentKeyError("Ključ priloga ne odgovara ovoj bazi – server neće raditi sa pogrešnim ključem.")
