"""Brisanje svih probnih reklamacija firme pre zvaničnog rada (ADR-058).

Ostaju firma, prodavnice, korisnici, artikli, poslovni partneri, uređaji i podešavanja. Evidencija aktivnosti se ne briše –
i samo brisanje se u nju upisuje. Istorija statusa je inače nepromenljiva; okidači se isključuju samo za ovu transakciju.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text

from reklamacije.core.services import audit
from reklamacije.core.services.maintenance import TEST_RESET_ENABLED
from reklamacije.infrastructure.server_db.store import PostgresStore

# Od ovog dana su reklamacije zvanične i ne mogu se obrisati iz programa (vlasnik, 30.12.2026: prvi radni dan).
LIVE_FROM = date(2027, 1, 4)
COPY_KEY = "oznaka_kopije"  # promena oznake: računari prave lokalnu kopiju iznova
AUDIT_LOCK = 7245_0001  # isto kao core/services/audit.py i okidač sync_log
CHILDREN = ("notification_reads", "notifications", "complaint_items", "complaint_documents", "complaint_deadlines",
            "complaint_status_history")


def available(now: datetime) -> bool:
    return TEST_RESET_ENABLED and now.astimezone(timezone(timedelta(hours=1))).date() < LIVE_FROM


def clear_complaints(store: PostgresStore, tenant_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> int:
    """Sve u jednoj transakciji; vraća broj obrisanih reklamacija. Kopiju baze pravi pozivalac, pre ovoga."""
    tables = (*CHILDREN, "complaints", "customers")
    p = {"t": tenant_id}
    with store.session() as s, s.begin():
        s.execute(text("SET LOCAL lock_timeout = '30s'"))
        s.execute(text(f"LOCK TABLE complaints, {', '.join(CHILDREN)}, customers IN ACCESS EXCLUSIVE MODE"))
        s.execute(text(f"SELECT pg_advisory_xact_lock({AUDIT_LOCK})"))
        n = int(s.scalar(text("SELECT count(*) FROM complaints WHERE tenant_id = :t"), p) or 0)
        s.execute(text("CREATE TEMP TABLE reset_prilozi ON COMMIT DROP AS SELECT blob_id FROM complaint_documents "
                       "WHERE tenant_id = :t"), p)
        for table in tables:
            s.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER USER"))
        for table in (*CHILDREN, "complaints"):
            s.execute(text(f"DELETE FROM {table} WHERE tenant_id = :t"), p)
        s.execute(text("DELETE FROM customers WHERE tenant_id = :t AND kind = 'person'"), p)
        for table in tables:
            s.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER USER"))
        s.execute(text("DELETE FROM blob_chunks WHERE blob_id IN (SELECT blob_id FROM reset_prilozi)"))
        s.execute(text("DELETE FROM blobs WHERE id IN (SELECT blob_id FROM reset_prilozi)"))
        # dnevnik izmena bez obrisanih zapisa: nov računar ih ne dobija ni kao brisanje
        s.execute(text("DELETE FROM sync_changes WHERE tenant_id = :t AND (table_name = ANY(:names) OR "
                       "(table_name = 'customers' AND NOT EXISTS (SELECT 1 FROM customers c WHERE c.id = row_id)))"),
                  {**p, "names": [*CHILDREN, "complaints"]})
        s.execute(text("UPDATE numbering_sequences SET next_number = start_number, current_year = NULL, "
                       "version = version + 1 WHERE tenant_id = :t"), p)
        mark_new_copy(s, tenant_id, "reset")
        audit.record(s, now, user_id=user_id, tenant_id=tenant_id, action="program.reset", object_type="server",
                     object_id=None, details={"reklamacija": n})
    return n


def mark_new_copy(s, tenant_id: uuid.UUID, reason: str) -> None:  # noqa: ANN001 – Session ili Connection
    """``reason``: ``reset`` – brojevi kreću iznova; ``vracena`` – baza je vraćena iz rezervne kopije."""
    s.execute(text("INSERT INTO app_meta (key, value) VALUES (:k, :v) ON CONFLICT (key) DO UPDATE SET value = :v"),
              {"k": f"{tenant_id.hex}:{COPY_KEY}", "v": f"{reason}-{uuid.uuid4().hex}"})
