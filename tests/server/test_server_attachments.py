# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""Šifrovani prilozi na serveru i ključ van baze (ADR-029)."""

from __future__ import annotations

import os
import stat
import uuid

import pytest
from sqlalchemy import select, text

from reklamacije.apps.server.app import create_app
from reklamacije.infrastructure.database.attachments import CHUNK, AttachmentError
from reklamacije.infrastructure.database.models import BlobChunk
from reklamacije.infrastructure.server_db.attachments import (
    AttachmentKeyError, EncryptedAttachmentStore, create_key_file, load_key_file,
)
from reklamacije.infrastructure.server_db.store import PostgresStore


def test_chunks_are_encrypted_and_bound_to_their_place(server_db):
    att = server_db.system.attachments
    assert isinstance(att, EncryptedAttachmentStore)
    secret = b"Petar Petrovic, JMBG 0101990710000 " * 40_000  # > 1 MB → više blokova
    blob_id, _digest, size = att.put(secret)
    assert size == len(secret) and att.get(blob_id) == secret
    with server_db.system.session() as s:
        chunks = s.scalars(select(BlobChunk.data).where(BlobChunk.blob_id == blob_id)
                           .order_by(BlobChunk.chunk_index)).all()
    assert len(chunks) == 2 and len(chunks[0]) == CHUNK + 12 + 16  # nonce + oznaka autentičnosti
    assert all(b"JMBG" not in c and b"Petar" not in c for c in chunks)
    # zamena redosleda blokova i izmena jednog bajta se otkrivaju
    with server_db.system.engine.begin() as c:
        c.execute(text("UPDATE blob_chunks SET chunk_index = 1 - chunk_index + 10 WHERE blob_id = :b"),
                  {"b": blob_id})
        c.execute(text("UPDATE blob_chunks SET chunk_index = chunk_index - 10 WHERE blob_id = :b"), {"b": blob_id})
    with pytest.raises(AttachmentError, match="ključu"):
        att.get(blob_id)
    other, _d, _s = att.put(b"drugi prilog")
    with server_db.system.engine.begin() as c:
        # bajt se uvek menja (XOR) – postavljanje na 0 ništa ne menja kad je slučajno već 0 (1 od 256)
        c.execute(text("UPDATE blob_chunks SET data = set_byte(data, 19, get_byte(data, 19) # 255) "
                       "WHERE blob_id = :b"), {"b": other})
    with pytest.raises(AttachmentError):
        att.get(other)


def test_wrong_key_is_refused_at_start(server_db):
    create_app(server_db.system, server_db.data)  # prvo pokretanje upisuje proveru ključa
    create_app(server_db.system, server_db.data)  # isti ključ – u redu
    wrong = PostgresStore(server_db.url, rls=False, attachment_key=os.urandom(32))
    try:
        with pytest.raises(AttachmentKeyError, match="ne odgovara"):
            create_app(wrong, server_db.data)
    finally:
        wrong.dispose()
    plain = PostgresStore(server_db.url, rls=False)  # bez ključa server ne radi
    try:
        with pytest.raises(RuntimeError, match="šifrovanim"):
            create_app(plain, server_db.data)
    finally:
        plain.dispose()
    # bez stalnog ključa: prilog upisan jednim ključem ne čita se drugim
    blob_id, _d, _s = server_db.system.attachments.put(b"tajna")
    other = EncryptedAttachmentStore(server_db.system.engine, os.urandom(32))
    with pytest.raises(AttachmentError):
        other.get(blob_id)


def test_key_file(tmp_path):
    path = tmp_path / "kljuc" / f"{uuid.uuid4().hex}.key"
    create_key_file(path)
    key = load_key_file(path)
    assert len(key) == 32
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        path.chmod(0o644)
        with pytest.raises(AttachmentKeyError, match="600"):
            load_key_file(path)
        path.chmod(0o600)
    with pytest.raises(AttachmentKeyError, match="neće biti prepisan"):
        create_key_file(path)
    assert load_key_file(path) == key
    with pytest.raises(AttachmentKeyError, match="ne postoji"):
        load_key_file(tmp_path / "nema.key")
    bad = tmp_path / "los.key"
    bad.write_text("nije-kljuc")
    bad.chmod(0o600)
    with pytest.raises(AttachmentKeyError, match="nije ispravan"):
        load_key_file(bad)
