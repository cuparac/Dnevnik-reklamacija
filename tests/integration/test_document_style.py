"""Šablon izgleda dokumenata po pravnom licu – uvoz/izvoz JSON-a i primena (ADR-025)."""

import json

import pytest

from conftest import PASSWORD
from reklamacije.core.documents.style import (
    DEFAULT_STYLE, EXAMPLE, DocumentStyle, KindTexts, parse_style, style_to_json,
)
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.org import EntityData

from integration.test_complaints import b2c
from integration.test_documents_phase4 import pdf_pages, text_of


def test_roundtrip_and_example():
    assert parse_style(style_to_json(EXAMPLE, all_kinds=True)) == EXAMPLE
    assert parse_style(style_to_json(DEFAULT_STYLE)).is_default
    minimal = parse_style('{"format": "dnevnik-reklamacija-sablon", "verzija": 1}')
    assert minimal.is_default


@pytest.mark.parametrize("change, message", [
    ({"format": "nesto"}, "format"),
    ({"verzija": 2}, "verzija"),
    ({"boja": "plava"}, "boja"),
    ({"velicina_slova": 30}, "velicina_slova"),
    ({"logo": {"polozaj": "gore"}}, "logo.polozaj"),
    ({"zaglavlje": {"prikazi_pib_mb": "da"}}, "prikazi_pib_mb"),
    ({"dokumenti": {"racun": {}}}, "racun"),
    ({"dokumenti": {"odgovor": {"uvod": "x" * 1501}}}, "uvod"),
    ({"skripta": "import os"}, "skripta"),
])
def test_strict_validation(change, message):
    data = json.loads(style_to_json(DEFAULT_STYLE)) | change
    with pytest.raises(ValidationError, match=message):
        parse_style(json.dumps(data))
    with pytest.raises(ValidationError, match="JSON"):
        parse_style(b"\xff\xfe not json")
    with pytest.raises(ValidationError, match="64 KB"):
        parse_style("{" + " " * 70_000 + "}")


def test_style_applied_to_documents_without_removing_legal_text(world):
    org, ds = world.svc["org"], DocumentService(world.store, world.clock)
    style = DocumentStyle(
        name="Firma", color="#14532D", font_size=11, logo_position="desno", show_ids=False,
        header_note="Radno vreme 8–16", footer_text="Hvala na poverenju",
        texts={"potvrda_prijema": KindTexts(title="Potvrda prijema", intro="Poštovani {kupac}, broj {broj}.",
                                            closing="Pozdrav, {nepoznato}")})
    org.set_document_style(world.admin, world.entity, style_to_json(style))
    assert org.document_style(world.admin, world.entity) == style
    r = b2c(world)
    doc = ds.prepare(world.admin, r.complaint_id, "potvrda_prijema")
    t = text_of(doc)
    assert doc.title == "POTVRDA PRIJEMA" and doc.accent == "#14532D" and doc.font_size == 11
    assert "PIB:" not in t and "Hvala na poverenju" in doc.footer and doc.header_note == "Radno vreme 8–16"
    assert "Poštovani Petar Petrović, broj " in t and "{nepoznato}" in t  # nepoznata oznaka ostaje doslovno
    assert "22.12.2026" in t  # zakonski rok i dalje u dokumentu
    page = pdf_pages(ds.render(doc))[0]
    assert "POTVRDA PRIJEMA" in page and "Radno vreme 8–16" in page
    # ćirilica: tekstovi se preslovljavaju, boja i položaj logotipa ne
    e = org.get_business_entity(world.admin, world.entity)
    org.update_business_entity(world.admin, world.entity, EntityData(
        name=e.name, pib=e.pib, maticni_broj=e.maticni_broj, address=e.address, city=e.city,
        document_script="cirilica"))
    cyr = ds.prepare(world.admin, r.complaint_id, "potvrda_prijema")
    assert cyr.title == "ПОТВРДА ПРИЈЕМА" and cyr.accent == "#14532D" and cyr.logo_position == "desno"
    preview = ds.preview_style(world.admin, world.entity, EXAMPLE)
    assert "ПРИМЕР" in preview.subtitle and pdf_pages(ds.render(preview))
    org.set_document_style(world.admin, world.entity, None)
    assert org.document_style(world.admin, world.entity).is_default


def test_only_admin_changes_style(world):
    uid = world.svc["users"].create_user(world.admin, "menadzer", "M", PASSWORD, Role.MANAGER)
    ctx = world.svc["auth"].context(uid, world.tenant)
    with pytest.raises(PermissionDenied):
        world.svc["org"].set_document_style(ctx, world.entity, style_to_json(EXAMPLE))
    with pytest.raises(ValidationError):
        world.svc["org"].set_document_style(world.admin, world.entity, '{"format": "x"}')
