"""Transakciona dodela broja reklamacije.

Broj se dodeljuje jednim atomičnim UPDATE ... RETURNING u istoj transakciji u kojoj se
upisuje reklamacija. Ako se transakcija poništi, ni broj se ne troši; jednom upisan broj
se nikada ne oslobađa (storno ne briše reklamaciju).
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from reklamacije.core.errors import NotFound
from reklamacije.core.numbering.format import format_number
from reklamacije.infrastructure.database.models import Complaint, NumberingSequence

_ALLOCATE = text("""
UPDATE numbering_sequences SET
  next_number = CASE WHEN yearly_reset = :yes AND current_year IS NOT NULL AND current_year <> :y
                     THEN start_number + 1 ELSE next_number + 1 END,
  current_year = :y,
  version = version + 1
WHERE id = :id
RETURNING next_number - 1, pattern, prefix, suffix, digits
""")


def allocate(s: Session, sequence_id: uuid.UUID, year: int) -> tuple[int, str]:
    # ``id`` kao tekst bez crtica: tako je UUID zapisan u SQLite-u; PostgreSQL ga pretvara u uuid
    row = s.execute(_ALLOCATE, {"id": sequence_id.hex, "y": year, "yes": True}).first()
    if row is None:
        raise NotFound("Numeracija nije podešena.")
    number, pattern, prefix, suffix, digits = row
    return int(number), format_number(pattern, int(number), year, int(digits), prefix, suffix)


def max_used(s: Session, sequence_id: uuid.UUID, year: int | None) -> int:
    q = select(func.max(Complaint.number)).where(Complaint.sequence_id == sequence_id)
    if year is not None:
        q = q.where(Complaint.number_year == year)
    return int(s.scalar(q) or 0)


def sequence_for(s: Session, tenant_id: uuid.UUID, module: str, business_entity_id: uuid.UUID,
                 store_id: uuid.UUID | None) -> NumberingSequence:
    q = select(NumberingSequence).where(NumberingSequence.tenant_id == tenant_id,
                                        NumberingSequence.module == module)
    q = (q.where(NumberingSequence.store_id == store_id) if module == "B2C"
         else q.where(NumberingSequence.business_entity_id == business_entity_id))
    seq = s.scalar(q)
    if seq is None:
        raise NotFound("Numeracija za izabranu prodavnicu/pravno lice nije podešena.")
    return seq
