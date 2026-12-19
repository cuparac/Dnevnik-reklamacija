"""Artikli i poslovni partneri pripadaju pravnom licu (ADR-042)."""

from dataclasses import replace
from datetime import datetime

import pytest
from sqlalchemy import select, update

from reklamacije.core.errors import NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.catalog import PartnerData, ProductRow
from reklamacije.core.services.complaints import B2BInput, ItemInput
from reklamacije.core.services.org import EntityData, StoreData
from reklamacije.infrastructure.database.models import AuditLog, Customer, Product

from conftest import PASSWORD


@pytest.fixture
def other(world):
    return world.svc["org"].create_business_entity(world.admin, EntityData(name="Druga firma d.o.o."))


def b2b(world, entity, partner, product=None):
    return world.svc["complaints"].create_b2b(world.admin, B2BInput(
        business_entity_id=entity, partner_id=partner, received_at=datetime(2026, 12, 7, 9),
        items=[ItemInput(name="Artikal", code="1", product_id=product)], defect_description="Ne radi."))


def share(world, model, row_id):
    """Zapis kakav pravi stariji program (bez firme)."""
    with world.store.session() as s, s.begin():
        s.execute(update(model).where(model.id == row_id).values(business_entity_id=None))


def test_each_firm_has_its_own_products_and_partners(world, other):
    cat, admin = world.svc["catalog"], world.admin
    cat.import_products(admin, [ProductRow("Guma A", "100"), ProductRow("Samo A", "101")], entity_id=world.entity)
    res = cat.import_products(admin, [ProductRow("Cipela B", "100")], entity_id=other)
    assert (res.added, res.updated) == (1, 0)  # ista šifra u drugoj firmi je drugi artikal
    assert [p.name for p in cat.search_products(admin, "100", entity_id=world.entity)] == ["Guma A"]
    assert [p.name for p in cat.suggest_products(admin, "100", entity_id=other)] == ["Cipela B"]
    assert cat.count_products(admin, entity_id=world.entity) == 2 and cat.count_products(admin, entity_id=other) == 1
    cat.import_partners(admin, [PartnerData(name="Kupac za B", pib="987654321")], entity_id=other)
    assert [p.name for p in cat.search_partners(admin, "", entity_id=world.entity)] == ["Kupac d.o.o."]
    assert [p.name for p in cat.search_partners(admin, "", entity_id=other)] == ["Kupac za B"]
    assert cat.count_partners(admin, entity_id=other) == 1 and cat.count_partners(admin) == 2
    assert cat.count_shared(admin, "products") == cat.count_shared(admin, "partners") == 0


def test_user_of_one_firm_does_not_see_or_change_the_other(world, other):
    cat, users = world.svc["catalog"], world.svc["users"]
    store_b = world.svc["org"].create_store(world.admin, other, StoreData(name="Prodavnica B", code="B1"))
    mine = cat.create_product(world.admin, "Artikal B", "7", entity_id=other)
    foreign = cat.create_product(world.admin, "Artikal A", "7", entity_id=world.entity)
    for name, scope in (("prodavac.b", Scope(other, store_b, "B2C")), ("samo.prodavnica", Scope(None, store_b, None))):
        uid = users.create_user(world.admin, name, name, PASSWORD, Role.OPERATOR)
        users.set_scopes(world.admin, uid, [scope])
        ctx = world.svc["auth"].context(uid, world.tenant)
        # i bez navedene firme (stariji program) vidi samo svoje
        assert [p.id for p in cat.search_products(ctx, "")] == [mine] and cat.count_products(ctx) == 1
        assert cat.search_partners(ctx, "") == []
        with pytest.raises(PermissionDenied):
            cat.search_products(ctx, "", entity_id=world.entity)
        with pytest.raises(PermissionDenied):
            cat.create_product(ctx, "X", "8", entity_id=world.entity)
        with pytest.raises(NotFound):
            cat.update_product(ctx, foreign, ProductRow("Promena", "7"))
        with pytest.raises(NotFound):
            cat.get_partner(ctx, world.partner)
        with pytest.raises(PermissionDenied):
            cat.assign_to_entity(ctx, "products", other)
    uid = users.create_user(world.admin, "novi.b", "Novi", PASSWORD, Role.OPERATOR)
    users.set_scopes(world.admin, uid, [Scope(other, store_b, "B2C")])
    ctx = world.svc["auth"].context(uid, world.tenant)
    cat.create_product(ctx, "Uneo stariji program", "9")  # jedina firma korisnika
    assert {p.name for p in cat.search_products(world.admin, "", entity_id=other)} == {"Artikal B", "Uneo stariji program"}


def test_complaint_uses_partner_and_product_of_its_firm(world, other):
    cat = world.svc["catalog"]
    with pytest.raises(ValidationError, match="drugoj firmi"):
        b2b(world, other, world.partner)
    partner = cat.create_partner(world.admin, PartnerData(name="Kupac B"), entity_id=other)
    foreign = cat.create_product(world.admin, "Artikal A", "1", entity_id=world.entity)
    own = cat.create_product(world.admin, "Artikal B", "1", entity_id=other)
    for product, linked in ((foreign, None), (own, own)):  # tuđ artikal: naziv ostaje, veza se ne pravi
        r = b2b(world, other, partner, product)
        item = world.svc["complaints"].get(world.admin, r.complaint_id)["items"][0]
        assert (item.name, item.product_id) == ("Artikal", linked)
    world.svc["complaints"].save_item(world.admin, r.complaint_id, ItemInput(name="Ispravljen", product_id=foreign), item.id)
    item = world.svc["complaints"].get(world.admin, r.complaint_id)["items"][0]
    assert (item.name, item.product_id) == ("Ispravljen", None)


def test_shared_records_are_seen_by_all_until_assigned(world, other):
    cat, admin = world.svc["catalog"], world.admin
    used = cat.create_product(admin, "Korišćen u A", "1", entity_id=world.entity)
    free = cat.create_product(admin, "Slobodan", "2", entity_id=world.entity)
    third = cat.create_product(admin, "Treći", "3", entity_id=world.entity)
    b2b(world, world.entity, world.partner, used)
    for model, row in ((Product, used), (Product, free), (Product, third), (Customer, world.partner)):
        share(world, model, row)
    assert cat.count_products(admin, entity_id=other) == cat.count_products(admin, entity_id=world.entity) == 3
    assert cat.import_products(admin, [ProductRow("Slobodan", "2")], entity_id=other).unchanged == 1  # nema duplikata
    res = cat.assign_to_entity(admin, "products", other, [third])
    assert (res.assigned, res.kept) == (1, 0) and cat.count_shared(admin, "products") == 2
    res = cat.assign_to_entity(admin, "products", other)
    assert (res.assigned, res.kept) == (1, 1)  # korišćen u reklamaciji firme A ostaje zajednički
    assert {p.id for p in cat.search_products(admin, "", entity_id=world.entity)} == {used}
    assert cat.assign_to_entity(admin, "partners", other).kept == 1
    assert cat.assign_to_entity(admin, "partners", world.entity).assigned == 1
    assert cat.search_partners(admin, "", entity_id=other) == []
    with pytest.raises(ValidationError):
        cat.assign_to_entity(admin, "users", other)
    with world.store.session() as s:
        actions = list(s.scalars(select(AuditLog.action).where(AuditLog.action.like("%.dodeljeni"))))
    assert sorted(actions) == ["artikli.dodeljeni"] * 2 + ["partneri.dodeljeni"] * 2


def test_editing_keeps_owner(world, other):
    cat = world.svc["catalog"]
    p = cat.get_partner(world.admin, world.partner)
    assert p.business_entity_id == world.entity  # jedina firma u trenutku unosa
    cat.update_partner(world.admin, world.partner, replace(PartnerData(name="Novo ime"), city="Niš"))
    assert cat.get_partner(world.admin, world.partner).business_entity_id == world.entity
