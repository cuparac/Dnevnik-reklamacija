"""Stariji program uz noviji server: odgovor servera sme da sadrži samo ono što starija verzija poznaje.

``polja_izmena_3.json`` – polja klasa koje putuju, kakva su bila u programu izmene 3 (a73a5d7). Ta verzija odbija ceo
odgovor ako naiđe na nepoznato polje, pa nijedan dokument ne bi mogao da se napravi.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from reklamacije.core.documents.model import Paragraph
from reklamacije.core.wire import ADDED_KEY
from reklamacije.infrastructure.remote import codec

OLD = json.loads((Path(__file__).parent / "polja_izmena_3.json").read_text(encoding="utf-8"))


def test_new_fields_are_marked_so_older_programs_ignore_them():
    for name, old in OLD.items():
        cls = codec.registry().get(name)
        if cls is None:
            continue  # klasa uklonjena: server je više ne šalje
        for f in dataclasses.fields(cls):
            if f.name not in old:
                assert f.metadata.get(ADDED_KEY) and f.default is not dataclasses.MISSING, (
                    f"{name}.{f.name}: novo polje mora imati metadata=ADDED i podrazumevanu vrednost")


def test_added_field_travels_outside_known_fields():
    small = Paragraph("tekst", small=True)
    wire = codec.encode(small)
    assert "small" not in wire["f"] and wire["x"] == {"small": True}
    assert codec.decode(wire, allow_orm=True) == small == codec.decode(wire, allow_orm=False)
    assert "x" not in codec.encode(Paragraph("tekst"))


def test_unknown_field_is_skipped_only_by_the_program():
    wire = codec.encode(Paragraph("tekst"))
    wire["f"]["buduce_polje"] = 1
    assert codec.decode(wire, allow_orm=True) == Paragraph("tekst")  # program uz noviji server
    with pytest.raises(codec.CodecError):  # server uz noviji program: podatak se ne gubi tiho
        codec.decode(wire, allow_orm=False)
