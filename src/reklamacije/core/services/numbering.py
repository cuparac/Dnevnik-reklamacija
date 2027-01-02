"""Transakciona dodela broja reklamacije.

Broj se dodeljuje jednim atomičnim UPDATE ... RETURNING u istoj transakciji u kojoj se
upisuje reklamacija. Ako se transakcija poništi, ni broj se ne troši; jednom upisan broj
se nikada ne oslobađa (storno ne briše reklamaciju).
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from reklamacije.core.errors import NotFound, NumberTaken
from reklamacije.core.numbering.format import format_number
from reklamacije.infrastructure.database.models import Complaint, NumberingSequence

_ALLOCATE = text("""
UPDATE numbering_sequences SET
  next_number = CASE WHEN yearly_reset = :yes AND current_year IS NOT NULL AND current_year <> :y
                     THEN :first + 1 ELSE next_number + 1 END,
  current_year = :y,
  version = version + 1
WHERE id = :id
RETURNING next_number - 1, pattern, prefix, suffix, digits
""")


def allocate(s: Session, sequence_id: uuid.UUID, year: int) -> tuple[int, str]:
    seq = lock(s, sequence_id)
    if seq is not None and seq.yearly_reset and seq.current_year is not None and year < seq.current_year:
        # naknadni unos reklamacije iz prethodne godine: nastavlja se njen niz, brojač tekuće godine ostaje
        number = max(max_used(s, sequence_id, year), seq.start_number - 1) + 1
        return number, display_of(seq, number, year)
    # nova godina počinje posle brojeva koji su joj već dodeljeni dok godišnja numeracija nije bila uključena (ADR-086)
    first = next_for(s, seq, year) if seq is not None else 1
    # ``id`` kao tekst bez crtica: tako je UUID zapisan u SQLite-u; PostgreSQL ga pretvara u uuid
    row = s.execute(_ALLOCATE, {"id": sequence_id.hex, "y": year, "yes": True, "first": first}).first()
    if row is None:
        raise NotFound("Numeracija nije podešena.")
    number, pattern, prefix, suffix, digits = row
    return int(number), format_number(pattern, int(number), year, int(digits), prefix, suffix)


def display_of(seq: NumberingSequence, number: int, year: int) -> str:
    return format_number(seq.pattern, number, year, seq.digits, seq.prefix, seq.suffix)


def lock(s: Session, sequence_id: uuid.UUID) -> NumberingSequence | None:
    """Red numeracije zaključan do kraja transakcije: redosled dodele brojeva i određivanja računara."""
    return s.get(NumberingSequence, sequence_id, with_for_update=True, populate_existing=True)


def next_for(s: Session, seq: NumberingSequence, year: int) -> int:
    """Sledeći broj za godinu prijema (bez dodele)."""
    if not seq.yearly_reset or seq.current_year in (None, year):
        return seq.next_number
    return max(max_used(s, seq.id, year), seq.start_number - 1) + 1


def take(s: Session, sequence_id: uuid.UUID, year: int, number: int, *, fresh: bool,
         reserved_only: bool = False) -> NumberingSequence:
    """Zauzima broj koji je dodelio računar prodavnice (ADR-045).

    ``fresh`` – broj još nije saopšten kupcu: mora biti tekući ili veći (inače računar uzima novi).
    ``reserved_only`` – prodavnica sada ima drugi računar: prihvata se samo broj manji od sledećeg,
    jer veći može upravo da dodeli taj drugi računar.
    """
    seq = lock(s, sequence_id)
    if seq is None:
        raise NotFound("Numeracija nije podešena.")
    used = select(Complaint.id).where(Complaint.sequence_id == seq.id, Complaint.number == number)
    if seq.yearly_reset:
        used = used.where(Complaint.number_year == year)
    expected = next_for(s, seq, year)
    if s.scalar(used.limit(1)) is not None or (fresh and number < expected) or (reserved_only and number >= expected):
        raise NumberTaken(f"Broj {display_of(seq, number, year)} ne može da se upotrebi: već je iskorišćen ili ga "
                          "dodeljuje drugi računar.")
    current = seq.current_year or year
    if number >= expected and (year >= current or not seq.yearly_reset):  # bez godišnjeg početka niz je jedan (ADR-086)
        seq.next_number, seq.current_year, seq.version = number + 1, max(year, current), seq.version + 1
    return seq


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
