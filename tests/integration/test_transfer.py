"""Izvoz i uvoz kompletnih podataka firme (verzionisan ZIP, bez dupliranja, bez prepisivanja)."""

import json
import uuid
import zipfile
import pytest
from sqlalchemy import func, select

from conftest import PASSWORD
from reklamacije.core.errors import ConflictError, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Role
from reklamacije.core.services.auth import AuthService
from reklamacije.core.services.complaints import AttachmentInput, ComplaintService, SearchFilter
from reklamacije.core.services.org import OrgService
from reklamacije.core.services.transfer import DataTransferService, describe
from reklamacije.infrastructure.database.datastore import DataStore
from reklamacije.infrastructure.database.models import Complaint, ComplaintDocument, NumberingSequence, Notification, Store
from reklamacije.infrastructure.paths import AppPaths, ensure_layout
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

from integration.test_complaints import b2b, b2c

PNG = b"\x89PNG\r\n\x1a\n" + b"\x01" * 200


def filled(world):
    r = b2c(world)
    b2b(world)
    world.svc["complaints"].add_attachment(world.admin, r.complaint_id, AttachmentInput(
        filename="racun.png", data=PNG, kind="racun", mime_type="image/png"))
    world.svc["org"].set_logo(world.admin, world.entity, PNG)
    return r


def new_store(tmp_path, clock):
    ds = DataStore(ensure_layout(AppPaths(tmp_path / "druga")), MemoryKeyStore())
    ds.create_new()
    return ds


def count(store, model):
    with store.session() as s:
        return s.scalar(select(func.count()).select_from(model))


def test_export_and_import_into_new_installation(world, tmp_path):
    filled(world)
    zip_path = tmp_path / "izvoz.zip"
    prev = DataTransferService(world.store, world.clock).export_tenant(world.admin, zip_path)
    assert prev.tenant_name == "Firma A" and prev.rows["complaints"] == 2 and prev.blobs == 2
    with zipfile.ZipFile(zip_path) as z:
        m = json.loads(z.read("manifest.json"))
        assert m["format_version"] == 1 and "data/audit_logs.json" in z.namelist()
        users = json.loads(z.read("data/users.json"))
        assert all(not u["is_platform_owner"] for u in users)  # vlasnik platforme nije deo izvoza firme
    other = new_store(tmp_path, world.clock)
    try:
        res = DataTransferService(other, world.clock).import_new(zip_path)
        assert res.inserted["complaints"] == 2 and not res.conflicts and not res.rejected
        assert res.blobs_added == 2
        assert count(other, Notification) == count(world.store, Notification) > 0  # podsetnici (ADR-082)
        auth = AuthService(other, world.clock)
        uid = auth.login("admin", PASSWORD)  # isti korisnik i lozinka
        ctx = auth.context(uid, res.tenant_id)
        cs = ComplaintService(other, world.clock)
        _rows, total = cs.search(ctx, SearchFilter())
        assert total == 2
        with other.session() as s:
            doc = s.scalars(select(ComplaintDocument)).one()
        assert cs.open_attachment(ctx, doc.id)[1] == PNG
        assert OrgService(other, world.clock).get_logo(ctx, world.entity) == PNG
        with pytest.raises(ConflictError):  # druga „nova instalacija“ nije moguća
            DataTransferService(other, world.clock).import_new(zip_path)
    finally:
        other.close()


def test_merge_adds_missing_skips_identical_never_overwrites(world, tmp_path):
    r = filled(world)
    svc = DataTransferService(world.store, world.clock)
    zip_path = tmp_path / "izvoz.zip"
    svc.export_tenant(world.admin, zip_path)
    # posle izvoza: jedna izmena lokalno, a jedna reklamacija „nestaje“ (simulacija drugog računara)
    world.svc["complaints"].update_details(world.admin, r.complaint_id, expected_version=None,
                                           defect_description="Novi opis", employee_note="")
    res = svc.import_merge(world.admin, zip_path)
    assert res.total_inserted == 0 and res.conflicts.get("complaints") == 1
    with world.store.session() as s:
        assert s.get(Complaint, r.complaint_id).defect_description == "Novi opis"  # novije nije prepisano
    assert "NISU menjani" in describe(res)


def test_merge_restores_missing_and_fixes_numbering(world, tmp_path):
    filled(world)
    svc = DataTransferService(world.store, world.clock)
    zip_path = tmp_path / "izvoz.zip"
    svc.export_tenant(world.admin, zip_path)
    other = new_store(tmp_path, world.clock)
    try:
        DataTransferService(other, world.clock).import_new(zip_path)
        with other.session() as s, s.begin():
            for seq in s.scalars(select(NumberingSequence)):
                seq.next_number = 1  # namerno zastareo brojač
        res = DataTransferService(other, world.clock).import_merge(
            AuthService(other, world.clock).context(world.admin_id, world.tenant), zip_path)
        assert res.total_inserted == 0 and not res.rejected  # isti rokovi, pa nema odbijenih
        assert count(other, Notification) == count(world.store, Notification)
        with other.session() as s:
            assert all(seq.next_number >= 2 for seq in s.scalars(select(NumberingSequence))
                       if s.scalar(select(func.count()).where(Complaint.sequence_id == seq.id)))
    finally:
        other.close()


def test_merge_into_other_tenant_and_permissions(world, tmp_path):
    filled(world)
    svc = DataTransferService(world.store, world.clock)
    zip_path = tmp_path / "izvoz.zip"
    svc.export_tenant(world.admin, zip_path)
    t2 = world.svc["platform"].create_tenant(world.owner, "Firma B")
    a2 = world.svc["platform"].create_tenant_admin(world.owner, t2, "admin2", "Admin B", PASSWORD)
    with pytest.raises(ValidationError, match="drugoj firmi"):
        svc.import_merge(world.svc["auth"].context(a2, t2), zip_path)
    mgr = world.svc["users"].create_user(world.admin, "menadzer", "M", PASSWORD, Role.MANAGER)
    with pytest.raises(PermissionDenied):
        svc.export_tenant(world.svc["auth"].context(mgr, world.tenant), tmp_path / "x.zip")
    assert not (tmp_path / "x.zip").exists()


def test_corrupted_or_foreign_files_rejected(world, tmp_path):
    filled(world)
    svc = DataTransferService(world.store, world.clock)
    good = tmp_path / "izvoz.zip"
    svc.export_tenant(world.admin, good)
    bad = tmp_path / "losa.zip"
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(bad, "w") as dst:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "data/complaint_items.json":
                data = data.replace(b"Usisiva", b"Usisavx")
            dst.writestr(item, data)
    with pytest.raises(ValidationError, match="oštećen"):
        svc.inspect(bad)
    (tmp_path / "tekst.zip").write_text("nije zip")
    with pytest.raises(ValidationError):
        svc.inspect(tmp_path / "tekst.zip")
    before = count(world.store, Complaint)
    with pytest.raises(ValidationError):
        svc.import_merge(world.admin, bad)
    assert count(world.store, Complaint) == before
    assert svc.inspect(good).rows["complaints"] == 2


def test_store_computer_is_not_imported(world, tmp_path):
    """Računar prodavnice (ADR-045) važi samo na serveru na kome je registrovan."""
    with world.store.session() as s, s.begin():
        for st in s.scalars(select(Store)):
            st.device_id, st.device_name = uuid.uuid4(), "Centar-1"
    zip_path = tmp_path / "izvoz.zip"
    svc = DataTransferService(world.store, world.clock)
    svc.export_tenant(world.admin, zip_path)
    other = new_store(tmp_path, world.clock)
    try:
        DataTransferService(other, world.clock).import_new(zip_path)
        with other.session() as s:
            stores = s.scalars(select(Store)).all()
            assert stores and all(st.device_id is None and st.device_name is None for st in stores)
    finally:
        other.close()
    # dodela računara posle izvoza nije razlika u podacima
    assert not svc.import_merge(world.admin, zip_path).conflicts
