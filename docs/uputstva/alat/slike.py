"""Slike ekrana za uputstva po radnom mestu (docs/uputstva/slike).

Pokretanje (macOS):  uv run python docs/uputstva/alat/slike.py
Podaci su izmišljeni i u privremenom folderu – prava baza se ne otvara. Posle izmene ekrana pokrenuti
ponovo, pogledati slike, pa napraviti PDF-ove (pdf.py).
Sa ``--readme`` pravi samo slike za README.md (docs/readme), bez crvenih brojeva.
"""

from __future__ import annotations

import secrets
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import wx
from crtez import tire

from reklamacije.apps.desktop import admin_dialogs as ad
from reklamacije.apps.desktop import complaint_dialogs as cd
from reklamacije.apps.desktop import theme
from reklamacije.apps.desktop.bootstrap import bootstrap
from reklamacije.apps.desktop.main_frame import MainFrame
from reklamacije.apps.desktop.pdf_preview import PdfPreviewDialog
from reklamacije.apps.desktop.state import AppState
from reklamacije.apps.desktop.views.detail import ComplaintDetailDialog
from reklamacije.core.complaints.enums import ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, Module
from reklamacije.core.complaints.status import Status
from reklamacije.core.security.permissions import Role, Scope
from reklamacije.core.services.catalog import PartnerData, ProductRow
from reklamacije.core.services.complaints import AttachmentInput, B2BInput, B2CInput, ConsumerData, ItemInput
from reklamacije.core.services.org import EntityData, StoreData
from reklamacije.infrastructure.paths import AppPaths
from reklamacije.infrastructure.security.keystore import MemoryKeyStore

README = "--readme" in sys.argv
README_SHOTS = {"kontrolna-tabla", "nova-reklamacija", "detalj-rukovodilac", "izvestaji", "potvrda", "prilozi"}
OUT = Path(__file__).resolve().parents[2] / "readme" if README else Path(__file__).resolve().parents[1] / "slike"
SCALE = 2
RED = wx.Colour(200, 30, 45)


@dataclass
class Mark:
    """Broj u krugu na slici. ``at``: ``l`` ispred kontrole, ``r`` na njenom desnom kraju, ``t`` gornji levi
    ugao, ``b`` gornji desni ugao dugmeta, ``c`` ispred strelice ili kalendara, ``o`` iza kontrole."""
    win: wx.Window
    at: str = "r"


def shot(win: wx.Window, name: str, marks: list[Mark] | None = None, crop: tuple[int, int] | None = None) -> None:
    if README:
        if name not in README_SHOTS:
            return
        marks = None
    for _ in range(4):
        win.Update()
        wx.Yield()
        wx.MilliSleep(40)
    w, h = win.GetClientSize()
    bmp = wx.Bitmap()
    bmp.CreateWithDIPSize(wx.Size(w, h), SCALE)
    mem = wx.MemoryDC(bmp)
    mem.Blit(0, 0, w, h, wx.ClientDC(win), 0, 0)
    gc = wx.GraphicsContext.Create(mem)
    font = gc.CreateFont(wx.Font(13, wx.FONTFAMILY_SWISS, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD), wx.WHITE)
    for n, m in enumerate(marks or [], 1):
        x, y = win.ScreenToClient(m.win.ClientToScreen(wx.Point(0, 0)))
        mw, mh = m.win.GetSize()
        cx, cy = {"l": (x - 13, y + mh / 2), "r": (x + mw - 14, y + min(mh / 2, 14)), "t": (x + 2, y + 1),
                  "b": (x + mw - 1, y - 1), "c": (x + mw - 50, y + mh / 2),
                  "o": (x + mw + 14, y + mh / 2)}[m.at]
        cx, cy = max(12, min(w - 12, cx)), max(12, min(h - 12, cy))
        gc.SetBrush(wx.Brush(RED))
        gc.SetPen(wx.Pen(wx.WHITE, 2))
        gc.DrawEllipse(cx - 11, cy - 11, 22, 22)
        gc.SetFont(font)
        tw, th = gc.GetTextExtent(str(n))
        gc.DrawText(str(n), cx - tw / 2, cy - th / 2)
    del gc
    mem.SelectObject(wx.NullBitmap)
    img = bmp.ConvertToImage()
    if crop:
        img = img.GetSubImage(wx.Rect(0, 0, min(crop[0] * SCALE, img.Width), min(crop[1] * SCALE, img.Height)))
    img.SaveFile(str(OUT / f"{name}.png"), wx.BITMAP_TYPE_PNG)


def dialog(dlg: wx.Dialog, name: str, marks: list[Mark] | None = None) -> None:
    dlg.Show()
    shot(dlg, name, marks)
    dlg.Destroy()


def data(st: AppState, pw: str, tid, admin) -> dict:  # noqa: ANN001
    u = st.user
    ent = st.org.create_business_entity(u, EntityData(name="Primer gume d.o.o.", pib="123456789", maticni_broj="12345678",
                                                      address="Ulica primera 1", city="Beograd", postal_code="11000"))
    st.org.set_activities(u, ent, ["gume", "akumulatori"])
    centar = st.org.create_store(u, ent, StoreData(name="Prodavnica Centar", code="P01", address="Glavna 10", city="Beograd",
                                                   postal_code="11000", phone="011 000 001"))
    sad = st.org.create_store(u, ent, StoreData(name="Prodavnica Novi Sad", code="P02", address="Glavna 20", city="Novi Sad",
                                                postal_code="21000", phone="021 000 002"))
    C = GoodsCategory
    st.catalog.import_products(u, [
        ProductRow("Guma 205/55-16 91V Primer Leto", "10001", C.GUMA_PUTNICKA.value),
        ProductRow("Guma 195/65-15 91T Primer Zima", "10002", C.GUMA_PUTNICKA.value),
        ProductRow("Guma 215/65-16C Primer Cargo", "10003", C.GUMA_POLUTERETNA.value),
        ProductRow("Guma 315/80-22.5 Primer Kamion", "10004", C.GUMA_TERETNA.value),
        ProductRow("Akumulator 60Ah D+ Primer", "10005", C.AKUMULATOR.value),
        ProductRow("Filter ulja Primer", "10006", C.OSTALO.value)])
    partner = st.catalog.create_partner(u, PartnerData(name="Primer servis d.o.o.", pib="987654321", city="Niš",
                                                       contact_person="Petar Primer", phone="018 000 003",
                                                       agreed_response_days=5, agreed_resolution_days=20))
    now = datetime.now().replace(hour=10, minute=15, second=0, microsecond=0)
    ids = {}
    samples = [  # kupac, artikal, vrsta, pre koliko dana, nedostatak, zahtev
        ("Milica Primer", "Akumulator 60Ah D+ Primer", C.AKUMULATOR, 12, "Akumulator ne drži napon.", ConsumerRequest.ZAMENA),
        ("Jovan Uzorak", "Guma 195/65-15 91T Primer Zima", C.GUMA_PUTNICKA, 7, "Guma ispušta vazduh.", ConsumerRequest.ZAMENA),
        ("Ivana Ogled", "Filter ulja Primer", C.OSTALO, 5, "Navoj je oštećen.", ConsumerRequest.RASKID_UGOVORA),
        ("Nikola Probni", "Guma 215/65-16C Primer Cargo", C.GUMA_POLUTERETNA, 3, "Vibracije pri vožnji.", ConsumerRequest.ZAMENA),
        ("Petar Petrović", "Guma 205/55-16 91V Primer Leto", C.GUMA_PUTNICKA, 1, "Izbočina na boku gume.", ConsumerRequest.ZAMENA)]
    for who, item, cat, days, defect, req in samples:
        r = st.complaints.create_b2c(u, B2CInput(
            store_id=centar, consumer=ConsumerData(name=who, phone="060 000 0000", city="Beograd"),
            items=[ItemInput(name=item, serial_number="SN-0001")], proof_of_purchase="Fiskalni račun 1234",
            purchase_date=(now - timedelta(days=days + 20)).date(), goods_category=cat, consumer_request=req,
            defect_description=defect, received_at=now - timedelta(days=days)))
        ids[who] = r.complaint_id
    for name, damaged in (("guma-ostecenje.jpg", True), ("guma-cela.jpg", False)):
        st.complaints.add_attachment(u, ids["Petar Petrović"], AttachmentInput(name, tire(damaged=damaged), "foto", "image/jpeg"))
    st.complaints.change_status(u, ids["Jovan Uzorak"], Status.U_OBRADI)
    st.complaints.change_status(u, ids["Ivana Ogled"], Status.PRIHVACENA)
    st.complaints.send_to_inspection(u, ids["Nikola Probni"], "Magacin", (now - timedelta(days=2)).date(), "")
    st.complaints.create_b2b(u, B2BInput(
        business_entity_id=ent, partner_id=partner, items=[ItemInput(name="Guma 315/80-22.5 Primer Kamion", quantity=Decimal(2))],
        received_at=now - timedelta(days=2), invoice_number="F-100/2026", goods_category=C.GUMA_TERETNA,
        defect_description="Oštećen gazeći sloj."))
    users = {}
    for key, name, role, scope in (
            ("prodavnica", "Prodavnica Centar", Role.OPERATOR, [Scope(ent, centar, "B2C")]),
            ("poslovodja", "Vesna Primer", Role.STORE_MANAGER, [Scope(ent, centar, "B2C")]),
            ("direktor", "Dragan Primer", Role.MANAGER, [])):
        users[key] = st.users.create_user(u, key, name, pw, role)
        if scope:
            st.users.set_scopes(u, users[key], scope)
    st.users.set_sellers(u, users["prodavnica"], ["Ana", "Marko", "Jelena"])
    return {"tid": tid, "admin": admin, "ent": ent, "centar": centar, "sad": sad, "partner": partner, "ids": ids,
            "users": users}


def complaint(st: AppState, cid):  # noqa: ANN001, ANN201
    return st.complaints.get(st.user, cid)["complaint"]


def seller_shots(st: AppState, d: dict, tmp: Path) -> None:
    st.sign_in(d["users"]["prodavnica"], "prodavnica", d["tid"])
    real, MainFrame.choose_seller = MainFrame.choose_seller, lambda self, first=False: self.state.choose_seller("Ana")
    f = MainFrame(st, tmp)
    MainFrame.choose_seller = real  # type: ignore[method-assign]
    f._show_seller()
    f.SetSize(wx.Size(1340, 800))
    f.Show()
    board = f.pages["dashboard"]
    shot(f, "kontrolna-tabla", [Mark(board.new_btn, "l"), Mark(board.search), Mark(board.cards["overdue"])
                                if "overdue" in board.cards else Mark(list(board.cards.values())[5]),
                                Mark(board.table, "t"), Mark(f.seller_btn, "o")])
    dlg = wx.SingleChoiceDialog(f, "Izaberite svoje ime:", "Ko radi?", f.sellers)
    dialog(dlg, "ko-radi")

    form = cd.ComplaintFormDialog(f, st, Module.B2C, store_id=d["centar"], entity_id=d["ent"])
    c, g = form.consumer.fields, form.form.fields
    c["name"].SetValue("Petar Petrović")
    c["phone"].SetValue("060 000 0000")
    g["category"].SetStringSelection("Guma – putnička")
    g["proof"].SetValue("Fiskalni račun 1234")
    g["purchase"].SetValue((datetime.now() - timedelta(days=21)).strftime("%d.%m.%Y"))
    g["request"].SetStringSelection("Zamena")
    g["defect"].SetValue("Izbočina na boku gume.")
    form.lists.items.append(ItemInput(name="Guma 205/55-16 91V Primer Leto", code="10001", serial_number="SN-0001"))
    form.lists._refresh()
    add = [b for b in form.panel.GetChildren() if isinstance(b, wx.Button)]
    by = {b.GetLabel(): b for b in add}
    ok = next(b for b in form.GetChildren() if isinstance(b, wx.Button) and b.GetId() == wx.ID_OK)
    dialog(form, "nova-reklamacija", [Mark(c["name"]), Mark(g["category"], "c"), Mark(g["proof"]), Mark(g["request"], "c"),
                                      Mark(g["defect"]), Mark(by["Dodaj artikal…"], "b"), Mark(by["Dodaj fajlove…"], "b"),
                                      Mark(ok, "b")])

    item = cd.ItemDialog(f, Module.B2C, state=st)
    item.Show()
    item.lookup.SetValue("205")
    for _ in range(12):
        wx.Yield()
        wx.MilliSleep(60)
    shot(item, "artikal", [Mark(item.lookup)])
    item.Destroy()

    det = ComplaintDetailDialog(f, st, d["ids"]["Petar Petrović"], tmp)
    det.SetSize(wx.Size(1020, 640))
    det.Show()
    shot(det, "detalj-prodavac", [Mark(det.btn[k], "b") for k in ("status", "inspection", "edit", "attach", "documents")])
    det.nb.SetSelection(det.nb.FindPage(det.att))
    for _ in range(6):
        wx.Yield()
        wx.MilliSleep(60)
    shot(det, "prilozi")
    det.Destroy()
    dlg2 = cd.InspectionDialog(f, st, complaint(st, d["ids"]["Petar Petrović"]))
    dlg2.form.fields["place"].SetValue("Magacin")
    dlg2.form.fields["note"].SetValue("Guma bez felne, račun u prilogu.")
    dialog(dlg2, "slanje-na-pregled")
    doc = st.documents.prepare(st.user, d["ids"]["Petar Petrović"], "potvrda_prijema")
    pv = PdfPreviewDialog(f, st.documents.render(doc), doc.title, doc.filename)
    pv.SetSize(wx.Size(900, 900))
    dialog(pv, "potvrda", [Mark(pv.print_btn, "b"), Mark(pv.save_btn, "b")])
    f.Destroy()


def manager_shots(st: AppState, d: dict, tmp: Path) -> None:
    st.sign_in(d["users"]["direktor"], "direktor", d["tid"])
    f = MainFrame(st, tmp)
    f.SetSize(wx.Size(1340, 800))
    f.Show()
    det = ComplaintDetailDialog(f, st, d["ids"]["Jovan Uzorak"], tmp)
    det.SetSize(wx.Size(1020, 640))
    det.Show()
    shot(det, "detalj-rukovodilac", [Mark(det.btn[k], "b") for k in ("status", "response", "reply", "extend", "resolve",
                                                                     "documents")])
    nb = det.info.GetParent()
    assert isinstance(nb, wx.Notebook)
    nb.SetSelection(2)
    shot(det, "rokovi", crop=(1020, 400))
    det.Destroy()
    c = complaint(st, d["ids"]["Jovan Uzorak"])
    s = cd.StatusDialog(f, st, c)
    s.form.fields["new"].SetStringSelection("Odbijena")
    dialog(s, "promena-statusa")
    r = cd.ResponseDialog(f, st, c)
    g = r.form.fields
    g["decision"].SetSelection(list(Decision).index(Decision.ODBIJENA) + 1)
    g["delivery"].SetSelection(list(DeliveryMethod).index(DeliveryMethod.LICNO) + 1)
    g["reason"].SetValue("Oštećenje je nastalo udarom, što je potvrđeno pregledom gume.")
    g["proposal"].SetValue("Popravka gume uz naknadu, ako kupac želi.")
    dialog(r, "odgovor", [Mark(g["sent"], "c"), Mark(g["delivered"], "c"), Mark(g["decision"], "c"), Mark(g["reason"]),
                          Mark(g["proposal"])])
    f.sidebar.select("notifications")
    shot(f, "obavestenja")
    rep = f.pages["reports"]
    f.sidebar.select("reports")
    rep.kind.SetSelection(0)
    rep.show()
    shot(f, "izvestaji", [Mark(rep.kind, "c"), Mark(rep.preset, "c"), Mark(rep.pdf_btn, "b"), Mark(rep.xlsx_btn, "b")])
    st.selection.module = Module.B2B
    f.reload_selection()
    f.sidebar.select("dashboard")
    shot(f, "b2b", [Mark(f.b2b, "o"), Mark(f.pages["dashboard"].new_btn, "l")])
    form = cd.ComplaintFormDialog(f, st, Module.B2B, store_id=None, entity_id=d["ent"])
    g = form.form.fields
    g["category"].SetStringSelection("Guma – teretna")
    g["invoice"].SetValue("F-101/2026")
    g["defect"].SetValue("Oštećen gazeći sloj.")
    form.lists.items.append(ItemInput(name="Guma 315/80-22.5 Primer Kamion", code="10004", quantity=Decimal(2)))
    form.lists._refresh()
    form.SetSize(wx.Size(1010, 640))
    dialog(form, "nova-b2b", [Mark(form.partner_choice, "c"), Mark(g["invoice"]), Mark(g["resp_days"]), Mark(g["defect"])])
    back = cd.InspectionDialog(f, st, complaint(st, d["ids"]["Nikola Probni"]))
    back.form.fields["note"].SetValue("Pregledano: guma nije ispravno balansirana.")
    dialog(back, "povratak-sa-pregleda")
    f.Destroy()


def admin_shots(st: AppState, d: dict, tmp: Path) -> None:
    st.selection.module = Module.B2C
    st.sign_in(d["admin"], "admin", d["tid"])
    f = MainFrame(st, tmp)
    f.SetSize(wx.Size(1340, 800))
    f.Show()
    f.sidebar.select("organization")
    shot(f, "organizacija")
    e = ad.EntityDialog(f, st, st.org.list_business_entities(st.user)[0])
    assert e.activities is not None
    e.activities.SetSelection(0)
    e._show_activity(0)
    dialog(e, "delatnost", [Mark(e.activities, "r")])
    f.sidebar.select("users")
    page = f.pages["users"]
    by = {b.GetLabel(): b for b in page.GetChildren() if isinstance(b, wx.Button)}
    shot(f, "korisnici", [Mark(by[k], "b") for k in ("Novi korisnik…", "Opseg…", "Nova lozinka…", "Prodavci…",
                                                     "Aktiviraj / deaktiviraj")])
    f.sidebar.select("products")
    shot(f, "artikli")
    f.sidebar.select("help")
    shot(f, "pomoc", [Mark(f.pages["help"].mine, "b"), Mark(f.pages["help"].news, "t")])
    u = ad.UserDialog(f, st)
    for key, value in (("display", "Marko Primer"), ("display_name", "Marko Primer"), ("name", "Marko Primer"),
                       ("username", "marko")):
        if key in u.form.fields:
            u.form.fields[key].SetValue(value)
    dialog(u, "novi-korisnik")
    dialog(ad.ScopeDialog(f, st), "opseg")
    row = next(r for r in st.users.list_users(st.user) if r.sellers)
    dialog(ad.SellersDialog(f, st, row), "prodavci")
    f.Destroy()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    app = wx.App(False)
    app.SetAppearance(wx.App.Appearance.Light)  # i kada je sistem u tamnom režimu
    theme.apply(False)
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t) / "privremeno"
        ctx = bootstrap(AppPaths(Path(t)), MemoryKeyStore())
        ctx.store.create_new()
        st = AppState(ctx.store)
        pw = secrets.token_urlsafe(16) + "-1a"
        tid, admin = st.setup.create_local_installation("Primer gume", "admin", "Administrator", pw)
        st.sign_in(admin, "admin", tid)
        d = data(st, pw, tid, admin)
        for part in (seller_shots, manager_shots, admin_shots):
            part(st, d, tmp)
    del app


if __name__ == "__main__":
    main()
