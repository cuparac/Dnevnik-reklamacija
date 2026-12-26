# pyright: reportMissingImports=false
"""Reklamacije u pregledaču, na telefonu i računaru (ADR-048, ADR-050): veb stranica ``/telefon`` i JSON pristup ``/api/v1/telefon/…``.

Samo prikaz postojećih servisa – prava (radnja × pravno lice × prodavnica × B2B/B2C) proveravaju oni, isto kao za
računar. Spolja (Caddy) prolaze jedino ove dve grupe adresa, pa važe i dodatna pravila:

* lozinka se proverava tek kada je telefon odobren – neodobren uređaj ne može ni da pogađa lozinke ni da zaključa nalog;
* vlasnik platforme se ne može prijaviti;
* pregledač dobija tokene samo u HttpOnly kolačićima (skripte ih ne vide); aplikacija za Android ih šalje u zaglavljima;
* svaka izmena traži zaglavlje ``X-Dnevnik-Telefon`` – drugi sajt ga ne može poslati (CSRF);
* prijava prestaje posle ``IDLE`` bez zahteva, a sve odgovore pregledač odbacuje (``no-store``).
"""

import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from reklamacije.core.complaints.enums import ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, Module, ReceiptMethod
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, DEADLINE_LABELS, DECISION_LABELS, DELIVERY_LABELS, RECEIPT_LABELS, REQUEST_LABELS, label,
)
from reklamacije.core.complaints.status import DECISIONS, FINAL, LABELS, TRANSITIONS, Status
from reklamacije.core.devices import DeviceKind
from reklamacije.core.errors import ConflictError, DeviceRevoked, SessionExpired, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.base import Clock
from reklamacije.core.services.complaints import SearchFilter
from reklamacije.core.services.server_access import SESSION_TTL, DeviceInfo, ServerAccessService
from reklamacije.infrastructure.database.models import Tenant, User
from reklamacije.infrastructure.server_db.store import request_context

PAGES = Path(__file__).parent / "telefon"
HEADER = "X-Dnevnik-Telefon"
DEVICE_COOKIE, SESSION_COOKIE = "__Secure-dnevnik-telefon", "__Secure-dnevnik-prijava"
DEVICE_COOKIE_AGE = 400 * 24 * 3600  # najduže što pregledači dozvoljavaju; obnavlja se pri svakoj prijavi
IDLE = timedelta(minutes=15)  # stranica se zaključava posle 10 minuta; ovo važi i kada je zatvorena
PAGE_SIZE = 30
SOON_DAYS = 3
NOT_APPROVED = "Ovaj uređaj nije odobren ili mu je pristup ukinut. Zatražite novi kod od administratora."
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
SECURITY = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}
OPEN = [st for st in Status if st not in FINAL]
IMAGES = (".jpg", ".jpeg", ".png", ".gif", ".webp")
SHORT_DEADLINE = {"odgovor": "Odgovor", "resavanje": "Rešavanje"}  # mesta na spisku telefona je malo
GROUPS = ("otvorene", "istekao", "uskoro", "sve")


class Registracija(BaseModel):
    kod: str = Field(max_length=40)
    naziv: str = Field(max_length=150)
    sistem: str = Field(default="", max_length=40)
    kolacic: bool = False  # pregledač: token ide u kolačić, a ne u odgovor


class Prijava(BaseModel):
    korisnicko_ime: str = Field(max_length=80)
    lozinka: str = Field(max_length=200)
    kolacic: bool = False


class Prodavac(BaseModel):
    ime: str = Field(max_length=200)


class Pretraga(BaseModel):
    tekst: str = Field(default="", max_length=100)
    grupa: str = Field(default="otvorene", max_length=20)
    status: Status | None = None
    prodavnica: uuid.UUID | None = None
    modul: Module | None = None
    strana: int = Field(default=1, ge=1, le=10_000)


class NoviStatus(BaseModel):
    status: Status
    napomena: str = Field(default="", max_length=2000)
    verzija: int


class Odgovor(BaseModel):
    poslat: date
    primljen: date | None = None
    odluka: Decision | None = None
    dostava: DeliveryMethod | None = None
    obrazlozenje: str = Field(default="", max_length=5000)
    predlog: str = Field(default="", max_length=5000)
    verzija: int


class Napomena(BaseModel):
    tekst: str = Field(max_length=2000)
    verzija: int


def _iso(value: date | datetime | None) -> str | None:
    if isinstance(value, datetime):
        return _local(value).isoformat()
    return value.isoformat() if value else None


def _local(value: datetime) -> datetime:
    """Vreme u Srbiji – kontejner servera radi po UTC (Windows bez baze zona koristi sat računara)."""
    try:
        return value.astimezone(ZoneInfo("Europe/Belgrade"))
    except ZoneInfoNotFoundError:
        return value.astimezone()


def _image_type(data: bytes) -> str | None:
    """Vrsta slike po sadržaju – nazivu fajla se ne veruje (zlonamerna stranica sa nazivom slike)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def allowed_statuses(ctx: AuthContext, c: Any) -> list[Status]:
    """Prelazi koje korisnik sme da izvrši (servis to ponovo proverava)."""
    kw = {"business_entity_id": c.business_entity_id, "store_id": c.store_id, "module": c.module}
    out = []
    for st in sorted(TRANSITIONS[Status(c.status)], key=list(Status).index):
        action = Action.APPROVE if st in DECISIONS else Action.DELETE if st is Status.STORNIRANA else Action.EDIT
        if ctx.can(action, **kw):
            out.append(st)
    return out


def register(app: FastAPI, api_prefix: str, access: ServerAccessService, services: dict[str, Any],
             clock: Clock) -> None:
    prefix = f"{api_prefix}/telefon"
    api = APIRouter(prefix=prefix)
    complaints, org, users = services["complaints"], services["org"], services["users"]

    @app.middleware("http")
    async def _phone_rules(request: Request, call_next):  # noqa: ANN001, ANN202
        path = request.url.path
        if path != "/telefon" and not path.startswith(("/telefon/", f"{prefix}/")):
            return await call_next(request)
        if request.method not in ("GET", "HEAD") and request.headers.get(HEADER) != "1":
            return JSONResponse({"greska": "Zahtev nije dozvoljen."}, status_code=403)
        response = await call_next(request)
        for k, v in SECURITY.items():
            response.headers[k] = v
        response.headers.setdefault("Content-Security-Policy", CSP)
        response.headers["Cache-Control"] = "no-store" if path.startswith(prefix) else "no-cache"
        return response

    def device_token(request: Request, x_dnevnik_uredjaj: Annotated[str | None, Header()] = None) -> str:
        return x_dnevnik_uredjaj or request.cookies.get(DEVICE_COOKIE, "")

    def session_token(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
        if authorization and authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        token = request.cookies.get(SESSION_COOKIE, "")
        if not token:
            raise SessionExpired("Niste prijavljeni.")
        return token

    def user(token: Annotated[str, Depends(session_token)]) -> AuthContext:
        try:
            ctx = access.authenticate(token, idle=IDLE, phone=True)
        except DeviceRevoked as exc:
            raise DeviceRevoked(NOT_APPROVED) from exc
        if ctx.tenant_id is None or "uredjaj" not in ctx.extra:
            raise SessionExpired("Niste prijavljeni.")
        return ctx

    def cookie(response: Response, name: str, value: str, age: int) -> None:
        response.set_cookie(name, value, max_age=age, path=prefix, secure=True, httponly=True, samesite="strict")

    def run(ctx: AuthContext, fn: Callable[[], Any]) -> Any:
        """RLS (firma i korisnik) za sve upite radnje, u niti obrade zahteva."""
        with request_context(ctx.tenant_id, ctx.user_id):
            return fn()

    # ---------------------------------------------------------------- telefon i prijava
    @api.get("/stanje")
    def stanje(device: Annotated[str, Depends(device_token)]) -> dict[str, bool]:
        return {"odobren": access.device_active(device)}

    @api.post("/registracija")
    def registracija(z: Registracija, response: Response) -> dict[str, Any]:
        r = access.register_device(z.kod, DeviceInfo(z.naziv, z.sistem.strip() or "Telefon"),
                                   DeviceKind.VEB if z.kolacic else DeviceKind.APLIKACIJA)
        if z.kolacic:
            cookie(response, DEVICE_COOKIE, r.device_token, DEVICE_COOKIE_AGE)
            return {"ok": True, "naziv": r.name}
        return {"ok": True, "naziv": r.name, "token_uredjaja": r.device_token}

    @api.post("/prijava")
    def prijava(z: Prijava, response: Response, device: Annotated[str, Depends(device_token)]) -> dict[str, Any]:
        if not access.device_active(device):  # pre lozinke: spolja se nalozi ne mogu ni pogađati ni zaključati
            raise DeviceRevoked(NOT_APPROVED)
        r = access.login(z.korisnicko_ime, z.lozinka, device, owner_allowed=False, phone=True)
        if z.kolacic:
            cookie(response, SESSION_COOKIE, r.token, int(SESSION_TTL.total_seconds()))
            cookie(response, DEVICE_COOKIE, device, DEVICE_COOKIE_AGE)
            return {"ok": True}
        return {"ok": True, "token": r.token, "istice": _iso(r.expires_at)}

    @api.post("/odjava")
    def odjava(request: Request, response: Response,
               authorization: Annotated[str | None, Header()] = None) -> dict[str, bool]:
        try:
            access.logout(session_token(request, authorization))
        except SessionExpired:
            pass  # već odjavljen
        response.delete_cookie(SESSION_COOKIE, path=prefix, secure=True, httponly=True, samesite="strict")
        return {"ok": True}

    @api.get("/ja")
    def ja(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        with access.store.session() as s:
            u, t = s.get(User, ctx.user_id), s.get(Tenant, ctx.tenant_id)
            name, firm = (u.display_name if u else ""), (t.name if t else "")

        def load() -> dict[str, Any]:
            stores, modules = [], set()
            for e in org.list_business_entities(ctx):
                modules |= ctx.modules_in(e.id)
                stores += [{"id": str(x.id), "naziv": x.name} for x in org.list_stores(ctx, e.id)
                           if ctx.can(Action.VIEW, business_entity_id=e.id, store_id=x.id, module="B2C")]
            return {"prodavnice": stores, "moduli": sorted(modules, reverse=True), "prodavci": users.my_sellers(ctx)}

        return {"ime": name, "firma": firm, "uredjaj": access.device_name(uuid.UUID(ctx.extra["uredjaj"])), "prodavac": ctx.seller, **run(ctx, load),
                "statusi": {st.value: LABELS[st] for st in Status},
                "odluke": {d.value: DECISION_LABELS[d] for d in Decision},
                "dostave": {d.value: DELIVERY_LABELS[d] for d in DeliveryMethod}}

    @api.post("/prodavac")
    def prodavac(z: Prodavac, ctx: Annotated[AuthContext, Depends(user)], token: Annotated[str, Depends(session_token)]) -> dict[str, bool]:
        """Nalog prodavnice (ADR-038): ko radi – ime mora biti sa spiska naloga."""
        access.set_seller(token, run(ctx, lambda: users.check_seller(ctx, z.ime)))
        return {"ok": True}

    # ---------------------------------------------------------------- pregled
    def group_filter(group: str) -> dict[str, Any]:
        if group not in GROUPS:
            raise ValidationError("Nepoznat izbor reklamacija.")
        return {"otvorene": {"statuses": OPEN}, "istekao": {"overdue_only": True},
                "uskoro": {"due_within_days": SOON_DAYS}, "sve": {}}[group]

    @api.get("/pregled")
    def pregled(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, int]:
        return run(ctx, lambda: {g: complaints.search(ctx, SearchFilter(page_size=1, **group_filter(g)))[1]
                                 for g in GROUPS})

    @api.post("/pretraga")
    def pretraga(z: Pretraga, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        kw = group_filter(z.grupa)
        if z.status is not None:
            kw["statuses"] = [z.status]
        f = SearchFilter(text=z.tekst, store_id=z.prodavnica, module=z.modul, page=z.strana, page_size=PAGE_SIZE, **kw)
        rows, total = run(ctx, lambda: complaints.rows(ctx, f))
        today = _local(clock()).date()

        def due(r: Any) -> dict[str, Any] | None:
            final = Status(r.status) in FINAL
            dates = [(r.response_due, "odgovor", r.response_done), (r.resolution_due, "resavanje", r.resolution_done)]
            left = sorted((d, k) for d, k, done in dates if d and not done and not final)
            if not left:
                return None
            d, kind = left[0]
            return {"datum": d.isoformat(), "vrsta": SHORT_DEADLINE[kind], "dana": (d - today).days}

        return {"ukupno": total, "ima_jos": z.strana * PAGE_SIZE < total, "redovi": [
            {"id": str(r.id), "broj": r.number, "modul": r.module, "status": r.status, "primljena": _iso(r.received_at),
             "kupac": r.customer, "prodavnica": r.store, "artikal": r.first_item, "rok": due(r)} for r in rows]}

    @api.get("/reklamacije/{cid}")
    def detalj(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        d = run(ctx, lambda: complaints.get(ctx, cid))
        c, today = d["complaint"], _local(clock()).date()
        customer, store, entity = c.customer_snapshot or {}, c.store_snapshot or {}, c.entity_snapshot or {}
        final = Status(c.status) in FINAL
        b2c = c.module == Module.B2C.value
        may_edit = not final and ctx.can(Action.EDIT, business_entity_id=c.business_entity_id, store_id=c.store_id,
                                         module=c.module)
        return {
            "id": str(c.id), "broj": c.number_display, "modul": c.module, "status": c.status, "verzija": c.version,
            "primljena": _iso(c.received_at), "nacin_prijema": label(RECEIPT_LABELS, ReceiptMethod, c.receipt_method),
            "pravno_lice": entity.get("name", ""), "prodavnica": store.get("name", ""),
            "kupac": {k: customer.get(k) or "" for k in ("name", "phone", "email", "address", "city")},
            "vrsta_robe": label(CATEGORY_LABELS, GoodsCategory, c.goods_category),
            "racun": c.proof_of_purchase if b2c else c.invoice_number, "kupljeno": _iso(c.purchase_date),
            "opis": c.defect_description, "izjava": c.consumer_statement, "napomena": c.employee_note,
            "zahtev": label(REQUEST_LABELS, ConsumerRequest, c.consumer_request),
            "zahtev_napomena": c.consumer_request_note,
            "artikli": [{"naziv": i.name, "sifra": i.code, "serijski": i.serial_number,
                         "kolicina": f"{i.quantity.normalize():f}".replace(".", ","), "opis": i.defect_description}
                        for i in d["items"]],
            "rokovi": [{"vrsta": DEADLINE_LABELS.get(k, k), "datum": x.due_date.isoformat(),
                        "ispunjen": _iso(x.fulfilled_at),
                        "dana": None if x.fulfilled_at or final else (x.due_date - today).days}
                       for k, x in d["deadlines"].items()],
            "odgovor": {"poslat": _iso(c.response_sent_at), "primljen": _iso(c.response_delivered_at),
                        "odluka": c.decision if c.decision in set(Decision) else
                        ("delimicno" if c.decision == Status.DELIMICNO_PRIHVACENA else None),
                        "dostava": c.response_delivery_method, "obrazlozenje": c.decision_reason,
                        "predlog": c.proposed_resolution},
            "resena": _iso(c.resolved_at), "nacin_resavanja": c.resolution_method,
            "istorija": [{"kada": _iso(h.changed_at), "iz": h.from_status, "u": h.to_status, "napomena": h.note,
                          "ko": " – ".join(x for x in (d["users"].get(h.user_id, ""), h.seller_name) if x)}
                         for h in reversed(d["history"])],
            "prilozi": [{"id": str(x.id), "naziv": x.filename, "velicina": x.size,
                         "slika": x.filename.lower().endswith(IMAGES)}
                        for x in d["documents"]],
            "sme": {"izmena": may_edit, "statusi": [st.value for st in allowed_statuses(ctx, c)]},
        }

    @api.get("/prilozi/{doc_id}")
    def prilog(doc_id: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> Response:
        """Samo slike: ostali fajlovi bi se preuzeli i ostali na uređaju."""
        name, data = run(ctx, lambda: complaints.open_attachment(ctx, doc_id))
        kind = _image_type(data)
        if kind is None:
            raise ValidationError("Ovde se otvaraju samo slike. Ovaj prilog otvorite u programu na računaru.")
        return Response(data, media_type=kind, headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(name, safe='')}",
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; sandbox"})

    # ---------------------------------------------------------------- izmene
    @api.post("/reklamacije/{cid}/status")
    def novi_status(cid: uuid.UUID, z: NoviStatus, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        run(ctx, lambda: complaints.change_status(ctx, cid, z.status, z.napomena, expected_version=z.verzija))
        return {"ok": True}

    @api.post("/reklamacije/{cid}/odgovor")
    def odgovor(cid: uuid.UUID, z: Odgovor, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        run(ctx, lambda: complaints.record_response(
            ctx, cid, sent_on=z.poslat, delivered_on=z.primljen, decision=z.odluka, delivery_method=z.dostava,
            decision_reason=z.obrazlozenje, proposed_resolution=z.predlog, expected_version=z.verzija))
        return {"ok": True}

    @api.post("/reklamacije/{cid}/napomena")
    def napomena(cid: uuid.UUID, z: Napomena, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        """Dopisuje se na postojeću napomenu zaposlenog, sa vremenom i imenom; ranije se ne briše."""
        if not z.tekst.strip():
            raise ValidationError("Upišite napomenu.")
        with access.store.session() as s:
            u = s.get(User, ctx.user_id)
            who = ctx.seller or (u.display_name if u else "")

        def save() -> None:
            c = complaints.get(ctx, cid)["complaint"]
            if c.version != z.verzija:
                raise ConflictError("Reklamacija je u međuvremenu izmenjena. Osvežite podatke i pokušajte ponovo.")
            line = f"[{_local(clock()):%d.%m.%Y %H:%M}, {who}] {z.tekst.strip()}"
            complaints.update_details(ctx, cid, expected_version=z.verzija, defect_description=c.defect_description,
                                      employee_note="\n".join(x for x in (c.employee_note, line) if x),
                                      consumer_statement=c.consumer_statement)
        run(ctx, save)
        return {"ok": True}

    app.include_router(api)

    # ---------------------------------------------------------------- stranica
    files = {f.name: f for f in PAGES.iterdir() if f.is_file()}
    types = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".css": "text/css; charset=utf-8", ".webmanifest": "application/manifest+json", ".png": "image/png"}

    @app.get("/telefon", include_in_schema=False)
    def bez_kose_crte() -> Response:
        return RedirectResponse("/telefon/", status_code=308)

    @app.get("/telefon/{name:path}", include_in_schema=False)
    def stranica(name: str) -> Response:
        f = files.get(name or "index.html")  # samo poznati fajlovi – putanja iz zahteva se ne otvara
        if f is None:
            return JSONResponse({"greska": "Stranica nije pronađena."}, status_code=404)
        return FileResponse(f, media_type=types.get(f.suffix, "application/octet-stream"))
