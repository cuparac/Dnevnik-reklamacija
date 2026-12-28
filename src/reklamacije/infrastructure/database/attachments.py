"""Skladište priloga u zasebnoj šifrovanoj bazi (ADR-006)."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, delete, insert, select
from sqlalchemy.orm import Session

from reklamacije.infrastructure.database.models import AttachmentBase, Blob, BlobChunk

CHUNK = 1024 * 1024
SCHEMA_VERSION = 1
MAX_BLOB = 2**31 - 1  # koliko staje u kolonu „size“


class AttachmentError(RuntimeError):
    pass


class AttachmentStore:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def initialize(self) -> None:
        AttachmentBase.metadata.create_all(self.engine)
        with self.engine.begin() as conn:
            if conn.exec_driver_sql("PRAGMA user_version").scalar() == 0:
                conn.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def put(self, data: bytes) -> tuple[uuid.UUID, str, int]:
        """Upiše prilog i proveri ga ponovnim čitanjem. Tek tada vraća ID."""
        return self.put_with_id(uuid.uuid7(), data)

    def put_with_id(self, blob_id: uuid.UUID, data: bytes) -> tuple[uuid.UUID, str, int]:
        """Upis sa zadatim ID-jem (uvoz podataka firme – veze iz izvoza ostaju iste)."""
        digest = hashlib.sha256(data).hexdigest()
        n = max(1, -(-len(data) // CHUNK))
        try:
            with Session(self.engine) as s, s.begin():
                s.add(Blob(id=blob_id, sha256=digest, size=len(data), chunks=n))
                for i in range(n):
                    s.add(BlobChunk(blob_id=blob_id, chunk_index=i,
                                    data=self._seal(blob_id, i, data[i * CHUNK:(i + 1) * CHUNK])))
        except Exception as exc:
            raise AttachmentError(f"Prilog nije sačuvan: {exc}") from exc
        if self.get(blob_id) != data:
            raise AttachmentError("Prilog je upisan, ali provera sadržaja nije uspela.")
        return blob_id, digest, len(data)

    # ---- veliki fajlovi (video snimci, ADR-061): u memoriji je uvek samo jedan blok
    def put_file(self, blob_id: uuid.UUID, path: Path) -> tuple[uuid.UUID, str, int]:
        """Upiše fajl blok po blok i proveri ga ponovnim čitanjem, kao ``put``."""
        size = path.stat().st_size
        if not 0 < size <= MAX_BLOB:
            raise AttachmentError("Fajl je prazan ili veći od 2 GB.")
        digest = hashlib.sha256()
        try:
            with path.open("rb") as f:
                for block in iter(lambda: f.read(CHUNK), b""):
                    digest.update(block)
                f.seek(0)
                with Session(self.engine) as s, s.begin():
                    s.add(Blob(id=blob_id, sha256=digest.hexdigest(), size=size, chunks=-(-size // CHUNK)))
                    s.flush()
                    for i, block in enumerate(iter(lambda: f.read(CHUNK), b"")):
                        s.execute(insert(BlobChunk).values(blob_id=blob_id, chunk_index=i, data=self._seal(blob_id, i, block)))
            check = hashlib.sha256()
            for block in self.read(blob_id):
                check.update(block)
        except AttachmentError:
            raise
        except Exception as exc:
            raise AttachmentError(f"Prilog nije sačuvan: {type(exc).__name__}") from exc
        if check.digest() != digest.digest():
            self.delete(blob_id)
            raise AttachmentError("Prilog je upisan, ali provera sadržaja nije uspela.")
        return blob_id, digest.hexdigest(), size

    def read(self, blob_id: uuid.UUID, start: int = 0, length: int | None = None) -> Iterator[bytes]:
        """Deo priloga, blok po blok – server ne čita ceo snimak zbog jednog dela."""
        with Session(self.engine) as s:
            blob = s.get(Blob, blob_id)
            if blob is None:
                raise AttachmentError("Prilog nije pronađen u skladištu priloga.")
            size = blob.size
        end = size if length is None else min(size, start + length)
        while start < end:
            i = start // CHUNK
            with Session(self.engine) as s:
                stored = s.scalar(select(BlobChunk.data).where(BlobChunk.blob_id == blob_id, BlobChunk.chunk_index == i))
            block = self._unseal(blob_id, i, stored) if stored is not None else b""
            part = block[start - i * CHUNK:end - i * CHUNK]
            if not part:
                raise AttachmentError("Prilog je oštećen (nedostaje deo sadržaja).")
            yield part
            start += len(part)

    def delete(self, blob_id: uuid.UUID) -> None:
        """Samo za sadržaj koji nijedan zapis još ne koristi (upis priloga nije uspeo)."""
        with Session(self.engine) as s, s.begin():
            s.execute(delete(BlobChunk).where(BlobChunk.blob_id == blob_id))
            s.execute(delete(Blob).where(Blob.id == blob_id))

    # Lokalno je cela baza priloga šifrovana (SQLCipher), pa se blok upisuje kakav jeste;
    # na serveru se svaki blok posebno šifruje (EncryptedAttachmentStore, ADR-029).
    def _seal(self, blob_id: uuid.UUID, index: int, chunk: bytes) -> bytes:
        return chunk

    def _unseal(self, blob_id: uuid.UUID, index: int, stored: bytes) -> bytes:
        return stored

    def get(self, blob_id: uuid.UUID) -> bytes:
        with Session(self.engine) as s:
            blob = s.get(Blob, blob_id)
            if blob is None:
                raise AttachmentError("Prilog nije pronađen u skladištu priloga.")
            rows = s.execute(select(BlobChunk.chunk_index, BlobChunk.data).where(BlobChunk.blob_id == blob_id)
                             .order_by(BlobChunk.chunk_index)).all()
        parts = [self._unseal(blob_id, i, chunk) for i, chunk in rows]
        data = b"".join(parts)
        if hashlib.sha256(data).hexdigest() != blob.sha256 or len(parts) != blob.chunks:
            raise AttachmentError("Prilog je oštećen (kontrolni zbir se ne poklapa).")
        return data

    def ids(self) -> set[uuid.UUID]:
        with Session(self.engine) as s:
            return set(s.scalars(select(Blob.id)))

    def verify_all(self) -> list[str]:
        problems = []
        for blob_id in self.ids():
            try:
                self.get(blob_id)
            except AttachmentError as exc:
                problems.append(f"{blob_id}: {exc}")
        return problems

    def delete_orphans(self, referenced: set[uuid.UUID], *, min_age: timedelta = timedelta(hours=24),
                       now: datetime | None = None) -> int:
        """Pravilo: briše se samo prilog koji nijedan zapis u glavnoj bazi ne koristi
        (nedovršeno čuvanje) i koji je stariji od ``min_age``."""
        cutoff = (now or datetime.now(UTC)) - min_age
        removed = 0
        with Session(self.engine) as s, s.begin():
            for blob in s.scalars(select(Blob)):
                created = blob.created_at if blob.created_at.tzinfo else blob.created_at.replace(tzinfo=UTC)
                if blob.id not in referenced and created < cutoff:
                    s.execute(delete(BlobChunk).where(BlobChunk.blob_id == blob.id))
                    s.delete(blob)
                    removed += 1
        return removed
