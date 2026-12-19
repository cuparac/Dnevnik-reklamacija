"""Delatnosti pravnog lica i vrste robe koje se po njima nude (ADR-041)."""

import io

import pytest
from openpyxl import Workbook
from sqlalchemy import select

from reklamacije.core.complaints import lists
from reklamacije.core.complaints.activities import ACTIVITIES, unpack
from reklamacije.core.complaints.enums import GoodsCategory as C
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.org import EntityData
from reklamacije.infrastructure.database.models import AuditLog
from reklamacije.infrastructure.documents.product_excel import read_products

from conftest import PASSWORD
from test_complaints import b2c

BASIC = {"ostalo", "tehnicka_roba", "namestaj", "usluga"}


def offered(world, entity) -> set[str]:
    e = world.svc["org"].get_business_entity(world.admin, entity)
    return {v for v, _name in lists.categories_for(unpack(e.activities))}


def test_activity_belongs_to_one_legal_entity(world):
    org = world.svc["org"]
    other = org.create_business_entity(world.admin, EntityData(name="Druga firma d.o.o."))
    assert offered(world, world.entity) == offered(world, other) == BASIC
    org.set_activities(world.admin, world.entity, ["akumulatori", "gume"])
    org.set_activities(world.admin, other, ["odeca_obuca"])
    assert offered(world, world.entity) == BASIC | {c.value for c in C if c.name.startswith("GUMA")} | {"akumulator"}
    assert offered(world, other) == BASIC | {"odeca", "obuca", "torba"}
    # izmena ostalih podataka firme ne dira delatnosti; mogu i da se isključe
    org.update_business_entity(world.admin, world.entity, EntityData(name="Novi naziv"))
    assert "guma_moto" in offered(world, world.entity)
    org.set_activities(world.admin, world.entity, [])
    assert offered(world, world.entity) == BASIC
    with world.store.session() as s:
        details = [a.details for a in s.scalars(select(AuditLog).where(
            AuditLog.action == "pravno_lice.delatnosti", AuditLog.object_id == str(world.entity)))]
    assert len(details) == 2


def test_only_admin_sets_known_activities(world):
    org, users = world.svc["org"], world.svc["users"]
    uid = users.create_user(world.admin, "prodavac", "Prodavac", PASSWORD, Role.OPERATOR)
    with pytest.raises(PermissionDenied):
        org.set_activities(world.svc["auth"].context(uid, world.tenant), world.entity, ["gume"])
    with pytest.raises(ValidationError, match="delatnost"):
        org.set_activities(world.admin, world.entity, ["svemirski_brodovi"])


@pytest.mark.parametrize(("category", "rule"), [
    (C.BELA_TEHNIKA, "ZZP2026_RESAVANJE_TEHNICKA"), (C.TELEFON, "ZZP2026_RESAVANJE_TEHNICKA"),
    (C.OBUCA, "ZZP2026_RESAVANJE"), (C.USLUGA_MONTAZA, "ZZP2026_RESAVANJE")])
def test_deadline_follows_legal_category_even_when_activity_is_off(world, category, rule):
    r = b2c(world, goods_category=category)
    got = world.svc["complaints"].get(world.admin, r.complaint_id)
    assert got["complaint"].goods_category == category.value and got["deadlines"]["resavanje"].rule_code == rule


def test_every_category_is_basic_or_in_one_activity():
    cats = [c.value for _v, _name, cs in ACTIVITIES for c in cs]
    assert len(cats) == len(set(cats)) and set(cats) | BASIC == {c.value for c in C}
    assert len(dict(lists.BUILTIN.categories)) == len(C) == len(set(dict(lists.BUILTIN.categories).values()))
    assert all(len(c.value) <= 20 for c in C)  # dužina kolone u bazi


def test_kept_category_stays_in_choice():
    assert "guma_moto" not in dict(lists.categories_for([]))
    assert dict(lists.categories_for([], keep="guma_moto"))["guma_moto"] == "Guma – moto"


def test_import_explains_activity_that_is_off():
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    for row in (["Šifra", "Naziv", "Vrsta robe"], ["1", "Primer gume", "Guma – moto"], ["2", "Cipela", "Obuća"]):
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    got = read_products(buf.getvalue(), categories=lists.categories_for(["gume"]))
    assert [r.category for r in got.rows] == ["guma_moto", "ostalo"]
    assert len(got.warnings) == 1 and "Odeća i obuća" in got.warnings[0]
