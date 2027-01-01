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

import base64
import binascii
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from reklamacije.apps.server import video, web_reports
from reklamacije.apps.server.client_ip import client_ip
from reklamacije.core.complaints import lists
from reklamacije.core.complaints.activities import unpack
from reklamacije.core.complaints.enums import ConsumerRequest, Decision, DeliveryMethod, GoodsCategory, Module, ReceiptMethod
from reklamacije.core.complaints.labels import (
    CATEGORY_LABELS, DEADLINE_LABELS, DECISION_LABELS, DELIVERY_LABELS, RECEIPT_LABELS, REQUEST_LABELS, label,
)
from reklamacije.core.complaints.status import DECISIONS, FINAL, LABELS, TRANSITIONS, Status
from reklamacije.core.complaints import adr, checks, replies
from reklamacije.core.complaints.messages import DISPUTE_KINDS, EXTENSION, GOOD_PARTS, MAX_TEXT, reply_days, request_text, suggestions
from reklamacije.core.complaints.video import PART, is_video, video_type
from reklamacije.core.devices import DeviceKind
from reklamacije.core.errors import ConflictError, DeviceRevoked, DomainError, NotFound, SessionExpired, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.base import Clock
from reklamacije.core.services.complaints import (
    AttachmentInput, B2BInput, B2CInput, ConsumerData, ItemInput, SearchFilter, with_refund_receipt,
)
from reklamacije.core.services.catalog import PartnerData
from reklamacije.core.services.settings import PHOTO_MAX_KEY
from reklamacije.core.services.server_access import SESSION_TTL, DeviceInfo, ServerAccessService
from reklamacije.infrastructure.database.models import Tenant, User
from reklamacije.infrastructure.diagnostics import server_disk_warning
from reklamacije.infrastructure.server_db.store import request_context

PAGES = Path(__file__).parent / "telefon"
HEADER = "X-Dnevnik-Telefon"
DEVICE_COOKIE, SESSION_COOKIE = "__Secure-dnevnik-telefon", "__Secure-dnevnik-prijava"
DEVICE_COOKIE_AGE = 400 * 24 * 3600  # najduže što pregledači dozvoljavaju; obnavlja se pri svakoj prijavi
IDLE = timedelta(minutes=15)  # stranica se zaključava posle 10 minuta; ovo važi i kada je zatvorena
PAGE_SIZE = 30
SOON_DAYS = 3
MAX_BODY = 1024 * 1024                # običan zahtev; isto ograničenje ima i Caddy
MAX_PHOTO_BODY = 25 * 1024 * 1024     # unos sa slikama – samo za prijavljenog korisnika
MAX_PHOTOS = 10
MAX_FILE = 15 * 1024 * 1024           # dokument uz reklamaciju
MAX_PHOTO = 4 * 1024 * 1024           # pregledač ih pre slanja smanji (obično 300–600 KB)
FUTURE_TOLERANCE = timedelta(minutes=5)
IMAGES = (".jpg", ".jpeg", ".png", ".gif", ".webp")
INTERNAL = "interni"  # samo za štampu: ne izdaje se kupcu i ne čuva se uz reklamaciju
# dokumenti koji se dodaju iz pregledača (izvršni fajlovi ne mogu); kupčev telefon šalje i HEIC
FILES = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".odt", ".ods", ".txt", ".csv", ".heic", *IMAGES)
NOT_APPROVED = "Ovaj uređaj nije odobren ili mu je pristup ukinut. Zatražite novi kod od administratora."
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; media-src 'self'; connect-src 'self'; "
       "manifest-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
SECURITY = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "Permissions-Policy": "camera=(), microphone=(), geolocation=()"}
OPEN = [st for st in Status if st not in FINAL]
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


class Artikal(BaseModel):
    naziv: str = Field(max_length=200)
    sifra: str = Field(default="", max_length=60)
    serijski: str = Field(default="", max_length=500)
    kolicina: str = Field(default="1", max_length=20)
    cena: str = Field(default="", max_length=20)
    opis: str = Field(default="", max_length=2000)
    nabavna: str = Field(default="", max_length=20)  # samo B2B, kao u programu
    artikal_id: uuid.UUID | None = None

    def item(self) -> ItemInput:
        return ItemInput(name=self.naziv.strip(), code=self.sifra.strip(), serial_number=self.serijski,
                         quantity=_number(self.kolicina, "Količina") or Decimal(0), price=_number(self.cena, "Cena"),
                         purchase_price=_number(self.nabavna, "Nabavna cena"), defect_description=self.opis.strip(),
                         product_id=self.artikal_id)


class Fajl(BaseModel):
    naziv: str = Field(min_length=1, max_length=255)
    sadrzaj: str  # base64


class NovaReklamacija(BaseModel):
    oznaka: uuid.UUID  # daje je pregledač; ponovljeno slanje ne pravi drugu reklamaciju
    prodavnica: uuid.UUID
    primljena: datetime
    ime: str = Field(max_length=200)
    telefon: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=200)
    adresa: str = Field(default="", max_length=200)
    mesto: str = Field(default="", max_length=100)
    postanski: str = Field(default="", max_length=20)
    vrsta_robe: GoodsCategory = GoodsCategory.OSTALO
    nacin_prijema: ReceiptMethod = ReceiptMethod.LICNO
    racun: str = Field(default="", max_length=200)
    kupljeno: date | None = None
    zahtev: ConsumerRequest | None = None
    zahtev_napomena: str = Field(default="", max_length=2000)
    opis: str = Field(default="", max_length=5000)
    izjava: str = Field(default="", max_length=5000)
    napomena: str = Field(default="", max_length=2000)
    artikli: list[Artikal] = Field(max_length=30)
    odmah: bool = False  # rešeno odmah pri prijemu
    slike: list[str] = Field(default=[], max_length=MAX_PHOTOS)  # base64
    fajlovi: list[Fajl] = Field(default=[], max_length=MAX_PHOTOS)


class NovaB2B(BaseModel):
    oznaka: uuid.UUID
    firma: uuid.UUID
    partner: uuid.UUID
    primljena: datetime
    vrsta_robe: GoodsCategory = GoodsCategory.OSTALO
    faktura: str = Field(default="", max_length=60)
    otpremnica: str = Field(default="", max_length=60)
    isporuceno: date | None = None
    rok_odgovor: int | None = Field(default=None, ge=1, le=365)
    rok_resavanje: int | None = Field(default=None, ge=1, le=365)
    opis: str = Field(default="", max_length=5000)
    napomena: str = Field(default="", max_length=2000)
    artikli: list[Artikal] = Field(max_length=30)
    slike: list[str] = Field(default=[], max_length=MAX_PHOTOS)
    fajlovi: list[Fajl] = Field(default=[], max_length=MAX_PHOTOS)


class PretragaArtikala(BaseModel):
    firma: uuid.UUID | None = None
    prodavnica: uuid.UUID | None = None  # stranica otvorena pre nadogradnje servera
    tekst: str = Field(max_length=100)


class PretragaPartnera(BaseModel):
    firma: uuid.UUID
    tekst: str = Field(default="", max_length=100)


class NoviPartner(BaseModel):
    firma: uuid.UUID
    naziv: str = Field(max_length=200)
    pib: str = Field(default="", max_length=20)
    maticni: str = Field(default="", max_length=20)
    adresa: str = Field(default="", max_length=200)
    mesto: str = Field(default="", max_length=100)
    postanski: str = Field(default="", max_length=20)
    osoba: str = Field(default="", max_length=200)
    telefon: str = Field(default="", max_length=60)
    email: str = Field(default="", max_length=200)
    rok_odgovor: int | None = Field(default=None, ge=1, le=365)
    rok_resavanje: int | None = Field(default=None, ge=1, le=365)
    dani: Literal["calendar", "working"] = "calendar"


class NoviFajlovi(BaseModel):
    fajlovi: list[Fajl] = Field(min_length=1, max_length=MAX_PHOTOS)


class Uklanjanje(BaseModel):
    prilog: uuid.UUID
    razlog: str = Field(max_length=500)


class Ispravka(BaseModel):
    verzija: int
    opis: str = Field(max_length=5000)
    napomena: str = Field(default="", max_length=10000)
    izjava: str = Field(default="", max_length=5000)
    racun: str = Field(default="", max_length=200)
    faktura: str = Field(default="", max_length=60)
    otpremnica: str = Field(default="", max_length=60)


class IzmenaArtikla(Artikal):
    verzija: int
    stavka: uuid.UUID | None = None  # prazno – dodaje se nov artikal


class BrisanjeArtikla(BaseModel):
    verzija: int
    stavka: uuid.UUID
    razlog: str = Field(default="", max_length=500)


class Izjasnjenje(BaseModel):
    verzija: int
    primljeno: date
    saglasan: bool


class Produzenje(BaseModel):
    verzija: int
    rok: date
    saglasnost: date
    razlog: str = Field(max_length=2000)


class Pregled(BaseModel):
    verzija: int
    datum: date
    kuda: str = Field(default="", max_length=200)
    napomena: str = Field(default="", max_length=1000)


class Resavanje(BaseModel):
    verzija: int
    datum: date
    nacin: str = Field(max_length=2000)
    refundacija: str = Field(default="", max_length=100)


class Poruka(BaseModel):
    verzija: int
    tekst: str = Field(max_length=MAX_TEXT)


class NoveSlike(BaseModel):
    slike: list[str] = Field(min_length=1, max_length=MAX_PHOTOS)


class Dokument(BaseModel):
    vrsta: str = Field(max_length=30)
    tekst: str = Field(default="", max_length=3000)  # zahtev za dokumentaciju: šta se traži i do kada
    do: date | None = None


def _wall(value: datetime) -> str:
    """Vreme prijema je upisano kao sat u prodavnici (bez zone), pa se ne preračunava."""
    return value.replace(tzinfo=None).isoformat()


def _number(text: str, field: str) -> Decimal | None:
    """1.234,50 ili 1234.5 – kao u programu."""
    t = text.strip().replace(" ", "")
    if not t:
        return None
    try:
        v = Decimal(t.replace(".", "").replace(",", ".") if "," in t else t)
    except InvalidOperation:
        raise ValidationError(f"{field}: neispravan broj.") from None
    if not v.is_finite():
        raise ValidationError(f"{field}: neispravan broj.")
    return v


def _photos(items: list[str], now: datetime) -> list[AttachmentInput]:
    """Slike iz zahteva; vrsta po sadržaju, a naziv daje server."""
    out = []
    for n, raw in enumerate(items, 1):
        try:
            data = base64.b64decode(raw, validate=True)
        except (binascii.Error, ValueError):
            raise ValidationError(f"Slika {n} nije ispravna. Izaberite je ponovo.") from None
        mime = _image_type(data)
        if mime is None:
            raise ValidationError(f"Slika {n} nije ispravna. Izaberite je ponovo.")
        if len(data) > MAX_PHOTO:
            raise ValidationError(f"Slika {n} je prevelika.")
        name = f"fotografija-{now:%Y%m%d-%H%M%S}-{n}.{mime.removeprefix('image/').replace('jpeg', 'jpg')}"
        out.append(AttachmentInput(name, data, "foto", mime))
    return out


def _files(items: list[Fajl]) -> list[AttachmentInput]:
    """Dokumenti iz zahteva: samo poznate vrste, naziv bez putanje i kontrolnih znakova."""
    out = []
    for f in items:
        name = "".join(ch for ch in f.naziv.replace("\\", "/").rsplit("/", 1)[-1] if ch.isprintable() and ch not in '<>:"|?*').strip()
        if not name.lower().endswith(FILES):
            raise ValidationError(f"Prilog „{name}“ nije podržan. Dodajte PDF, Word, Excel, tekst ili sliku.")
        try:
            data = base64.b64decode(f.sadrzaj, validate=True)
        except (binascii.Error, ValueError):
            raise ValidationError(f"Prilog „{name}“ nije ispravan. Izaberite ga ponovo.") from None
        if len(data) > MAX_FILE:
            raise ValidationError(f"Prilog „{name}“ je veći od 15 MB. Dodajte ga u programu na računaru.")
        kind = _image_type(data)
        mime = kind or ("application/pdf" if data.startswith(b"%PDF") else "application/octet-stream")
        out.append(AttachmentInput(name, data, "foto" if kind else "dokument", mime))
    return out


def _price(v: Decimal | None) -> str:
    return "" if v is None else f"{v:.2f}".replace(".", ",")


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
             clock: Clock, videos: video.VideoJobs) -> None:
    prefix = f"{api_prefix}/telefon"
    api = APIRouter(prefix=prefix)
    complaints, org, users = services["complaints"], services["org"], services["users"]
    catalog, documents, settings = services["catalog"], services["documents"], services["settings"]

    @app.middleware("http")
    async def _phone_rules(request: Request, call_next):  # noqa: ANN001, ANN202
        path = request.url.path
        if path != "/telefon" and not path.startswith(("/telefon/", f"{prefix}/")):
            return await call_next(request)
        if request.method not in ("GET", "HEAD") and request.headers.get(HEADER) != "1":
            return JSONResponse({"greska": "Zahtev nije dozvoljen."}, status_code=403)
        size = int(request.headers.get("content-length") or 0)  # dužinu je već proverio _body_limit
        if size > MAX_BODY:
            limit = PART if path.startswith(f"{prefix}/snimci/") else \
                MAX_PHOTO_BODY if path.startswith(f"{prefix}/reklamacije") else MAX_BODY
            if size > limit:
                return JSONResponse({"greska": "Zahtev je prevelik. Pošaljite manje priloga odjednom."}, status_code=413)
            try:  # veliki zahtev se čita tek kada se zna da je korisnik prijavljen
                token = session_token(request, request.headers.get("authorization"))
                await run_in_threadpool(access.authenticate, token, IDLE, True)
            except DomainError as exc:
                return JSONResponse({"greska": str(exc), "vrsta": type(exc).__name__}, status_code=401)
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
    def registracija(z: Registracija, request: Request, response: Response) -> dict[str, Any]:
        r = access.register_device(z.kod, DeviceInfo(z.naziv, z.sistem.strip() or "Telefon"),
                                   DeviceKind.VEB if z.kolacic else DeviceKind.APLIKACIJA, ip=client_ip(request))
        if z.kolacic:
            cookie(response, DEVICE_COOKIE, r.device_token, DEVICE_COOKIE_AGE)
            return {"ok": True, "naziv": r.name}
        return {"ok": True, "naziv": r.name, "token_uredjaja": r.device_token}

    @api.post("/prijava")
    def prijava(z: Prijava, request: Request, response: Response,
                device: Annotated[str, Depends(device_token)]) -> dict[str, Any]:
        if not access.device_active(device):  # pre lozinke: spolja se nalozi ne mogu ni pogađati ni zaključati
            access.note(client_ip(request), "prijava_odbijena", "uredjaj", username=z.korisnicko_ime, device_token=device)
            raise DeviceRevoked(NOT_APPROVED)
        r = access.login(z.korisnicko_ime, z.lozinka, device, owner_allowed=False, phone=True,
                         ip=client_ip(request))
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

    def creatable(ctx: AuthContext) -> list[tuple[Any, Any]]:
        """Aktivne prodavnice u kojima korisnik sme da unese novu B2C reklamaciju."""
        return [(e, x) for e in org.list_business_entities(ctx) for x in org.list_stores(ctx, e.id)
                if x.is_active and ctx.can(Action.CREATE, business_entity_id=e.id, store_id=x.id, module="B2C")]

    def creatable_b2b(ctx: AuthContext) -> list[Any]:
        return [e for e in org.list_business_entities(ctx)
                if ctx.can(Action.CREATE, business_entity_id=e.id, module="B2B")]

    def unchanged(ctx: AuthContext, cid: uuid.UUID, version: int) -> Any:
        """Radnje koje u servisu nemaju proveru verzije: korisnik ne sme da radi po zastarelom prikazu."""
        c = complaints.get(ctx, cid)["complaint"]
        if c.version != version:
            raise ConflictError("Reklamacija je u međuvremenu izmenjena. Osvežite podatke i pokušajte ponovo.")
        return c

    def received_at(value: datetime) -> datetime:
        out = value if value.tzinfo is None else _local(value).replace(tzinfo=None)
        if out > _local(clock()).replace(tzinfo=None) + FUTURE_TOLERANCE:
            raise ValidationError("Datum prijema ne može biti u budućnosti.")
        return out

    def saved(r: Any) -> dict[str, Any]:
        return {"id": str(r.complaint_id), "broj": r.number,
                "napomene": [w for w in r.warnings if "čeka pravnu proveru" not in w and not w.startswith("N4")]}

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
            return {"unos": bool(creatable(ctx)), "unos_b2b": bool(creatable_b2b(ctx)),
                    "izvestaji": bool(web_reports.exportable(ctx, org)), "prodavnice": stores, "moduli": sorted(modules, reverse=True), "prodavci": users.my_sellers(ctx)}

        return {"ime": name, "firma": firm, "upozorenje": server_disk_warning(videos.free_space(ctx)), "uredjaj": access.device_name(uuid.UUID(ctx.extra["uredjaj"])), "prodavac": ctx.seller, **run(ctx, load),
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
            {"id": str(r.id), "broj": r.number, "modul": r.module, "status": r.status, "primljena": _wall(r.received_at),
             "kupac": r.customer, "prodavnica": r.store, "artikal": r.first_item, "rok": due(r)} for r in rows]}

    @api.get("/reklamacije/{cid}")
    def detalj(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        d, removed = run(ctx, lambda: (complaints.get(ctx, cid), complaints.deleted_items(ctx, cid)))
        c, today = d["complaint"], _local(clock()).date()
        customer, store, entity = c.customer_snapshot or {}, c.store_snapshot or {}, c.entity_snapshot or {}
        final = Status(c.status) in FINAL
        b2c = c.module == Module.B2C.value
        may_edit = not final and ctx.can(Action.EDIT, business_entity_id=c.business_entity_id, store_id=c.store_id,
                                         module=c.module)
        return {
            "id": str(c.id), "broj": c.number_display, "modul": c.module, "firma": str(c.business_entity_id), "status": c.status, "verzija": c.version,
            "primljena": _wall(c.received_at), "nacin_prijema": label(RECEIPT_LABELS, ReceiptMethod, c.receipt_method),
            "pravno_lice": entity.get("name", ""), "prodavnica": store.get("name", ""),
            "kupac": {k: customer.get(k) or "" for k in ("name", "phone", "email", "address", "city")},
            "otpremnica": c.delivery_note_number, "isporuceno": _iso(c.delivery_date),
            "vrsta_robe": label(CATEGORY_LABELS, GoodsCategory, c.goods_category),
            "racun": c.proof_of_purchase if b2c else c.invoice_number, "kupljeno": _iso(c.purchase_date),
            "opis": c.defect_description, "izjava": c.consumer_statement, "napomena": c.employee_note,
            "zahtev": label(REQUEST_LABELS, ConsumerRequest, c.consumer_request),
            "zahtev_napomena": c.consumer_request_note,
            "artikli": [{"naziv": i.name, "sifra": i.code, "serijski": i.serial_number,
                         "kolicina": f"{i.quantity.normalize():f}".replace(".", ","), "opis": i.defect_description,
                         "id": str(i.id), "cena": _price(i.price), "nabavna": "" if b2c else _price(i.purchase_price),
                         "artikal_id": str(i.product_id) if i.product_id else None} for i in d["items"]],
            "obrisani": [{"id": str(x.item.id), "naziv": x.item.name, "kada": _iso(x.item.deleted_at), "ko": x.deleted_by,
                          "razlog": x.reason} for x in removed],
            "pregled": {"kuda": c.inspection_place, "poslato": _iso(c.inspection_sent_on),
                        "vraceno": _iso(c.inspection_returned_on)} if c.inspection_sent_on else None,
            "izjasnjenje": {"primljeno": _iso(c.consumer_reply_received_at), "saglasan": c.consumer_agreed}
            if c.consumer_reply_received_at else None,
            "produzenje": {"rok": _iso(c.extension_until), "saglasnost": _iso(c.extension_consent_at),
                           "razlog": c.extension_reason} if c.extension_until else None,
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
            "upozorenje_resavanja": checks.resolve_warning(c),
            "istorija": [{"kada": _iso(h.changed_at), "iz": h.from_status, "u": h.to_status, "napomena": h.note,
                          "ko": " – ".join(x for x in (d["users"].get(h.user_id, ""), h.seller_name) if x)}
                         for h in reversed(d["history"])],
            "prilozi": [{"id": str(x.id), "naziv": x.filename, "velicina": x.size,
                         "slika": x.filename.lower().endswith(IMAGES), "pdf": x.filename.lower().endswith(".pdf"),
                         "video": is_video(x.filename),
                         "generisan": x.kind == "generisan"}
                        for x in d["documents"]],
            "snimci_u_obradi": videos.pending(ctx, c.id),
            "potvrda": _iso(c.receipt_confirmation_at),
            "sme": {"izmena": may_edit, "vracanje": may_edit and ctx.can(Action.MANAGE_ORG), "statusi": [st.value for st in allowed_statuses(ctx, c)]},
        }

    @api.get("/prilozi/{doc_id}")
    def prilog(doc_id: uuid.UUID, request: Request, ctx: Annotated[AuthContext, Depends(user)]) -> Response:
        """Slike i PDF se prikazuju; ostalo se samo preuzima, nikad ne otvara kao stranica (vrsta je po sadržaju)."""
        name, blob_id, size = run(ctx, lambda: complaints.attachment_info(ctx, doc_id))  # proverava prava
        if is_video(name) and size and (kind := video_type(next(complaints.blobs.read(blob_id, 0, 64)))):
            return video.stream(complaints.blobs, blob_id, size, kind[0], name, request.headers.get("range", ""))
        name, data = run(ctx, lambda: complaints.open_attachment(ctx, doc_id))
        if data.startswith(b"%PDF"):  # „sandbox“ bi sprečio pregledač da prikaže PDF
            return Response(data, media_type="application/pdf", headers={
                "Content-Disposition": f"inline; filename*=UTF-8''{quote(name, safe='')}",
                "Content-Security-Policy": web_reports.PDF_CSP})
        kind = _image_type(data)
        if kind is None:
            return Response(data, media_type="application/octet-stream", headers={
                "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}",
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; sandbox"})
        return Response(data, media_type=kind, headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(name, safe='')}",
            "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; sandbox"})

    # ---------------------------------------------------------------- nova reklamacija, slike i dokumenta (ADR-051)
    @api.get("/unos")
    def unos(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        """Šta treba obrascu: prodavnice sa vrstama robe po delatnosti, načini prijema i zahtevi kao u programu."""
        def load() -> dict[str, Any]:
            now = lists.current()
            return {"prodavnice": [{"id": str(x.id), "naziv": x.name, "firma": e.name,
                                    "firma_id": str(e.id), "vrste": lists.categories_for(unpack(e.activities))}
                                   for e, x in creatable(ctx)],
                    "firme": [{"id": str(e.id), "naziv": e.name, "vrste": lists.categories_for(unpack(e.activities))}
                              for e in creatable_b2b(ctx)], "novi_partner": ctx.can_any(Action.CATALOG),
                    "fajlovi": list(FILES), "fajl_najvise": MAX_FILE, "video": True,
                    "mesta": adr.CITIES, "prijemi": now.receipts, "zahtevi": now.requests,
                    "slika_px": settings.get_int(PHOTO_MAX_KEY), "slika_najvise": MAX_PHOTOS,
                    "sada": _local(clock()).strftime("%Y-%m-%dT%H:%M")}
        return run(ctx, load)

    @api.post("/artikli")
    def artikli(z: PretragaArtikala, ctx: Annotated[AuthContext, Depends(user)]) -> list[dict[str, str]]:
        def load() -> list[dict[str, str]]:
            entity = z.firma or next((e.id for e, x in creatable(ctx) if x.id == z.prodavnica), None)
            if entity is None:
                raise NotFound("Prodavnica nije pronađena.")
            return [{"id": str(p.id), "naziv": p.name, "sifra": p.code}
                    for p in catalog.suggest_products(ctx, z.tekst, 8, entity_id=entity)]
        return run(ctx, load)

    @api.post("/reklamacije")
    def nova(z: NovaReklamacija, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        d = B2CInput(
            store_id=z.prodavnica, received_at=received_at(z.primljena), receipt_method=z.nacin_prijema, proof_of_purchase=z.racun.strip(),
            consumer=ConsumerData(name=z.ime.strip(), address=z.adresa.strip(), city=z.mesto.strip(),
                                  postal_code=z.postanski.strip(), phone=z.telefon.strip(), email=z.email.strip()),
            purchase_date=z.kupljeno, goods_category=z.vrsta_robe, defect_description=z.opis.strip(),
            consumer_statement=z.izjava.strip(), consumer_request=z.zahtev, consumer_request_note=z.zahtev_napomena.strip(),
            employee_note=z.napomena.strip(), resolved_on_receipt=z.odmah,
            attachments=_photos(z.slike, _local(clock())) + _files(z.fajlovi), items=[a.item() for a in z.artikli])
        return saved(run(ctx, lambda: complaints.create_from_web(ctx, d, z.oznaka)))

    # ---- B2B, prilozi, ispravke i događaji (ADR-052)
    @api.post("/reklamacije/b2b")
    def nova_b2b(z: NovaB2B, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        d = B2BInput(
            business_entity_id=z.firma, partner_id=z.partner, received_at=received_at(z.primljena),
            invoice_number=z.faktura.strip(), delivery_note_number=z.otpremnica.strip(), delivery_date=z.isporuceno,
            defect_description=z.opis.strip(), employee_note=z.napomena.strip(), goods_category=z.vrsta_robe,
            agreed_response_days=z.rok_odgovor, agreed_resolution_days=z.rok_resavanje,
            attachments=_photos(z.slike, _local(clock())) + _files(z.fajlovi), items=[a.item() for a in z.artikli])
        return saved(run(ctx, lambda: complaints.create_b2b_from_web(ctx, d, z.oznaka)))

    @api.post("/partneri")
    def partneri(z: PretragaPartnera, ctx: Annotated[AuthContext, Depends(user)]) -> list[dict[str, Any]]:
        def load() -> list[dict[str, Any]]:
            if z.firma not in {e.id for e in creatable_b2b(ctx)}:
                raise NotFound("Pravno lice nije pronađeno.")
            return [{"id": str(p.id), "naziv": p.name, "pib": p.pib, "mesto": p.city, "odgovor": p.agreed_response_days,
                     "resavanje": p.agreed_resolution_days, "radni": p.agreed_day_type == "working"}
                    for p in catalog.search_partners(ctx, z.tekst, 10, entity_id=z.firma)]
        return run(ctx, load)

    @api.post("/partneri/novi")
    def novi_partner(z: NoviPartner, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, str]:
        d = PartnerData(name=z.naziv.strip(), pib=z.pib.strip(), maticni_broj=z.maticni.strip(), address=z.adresa.strip(),
                        city=z.mesto.strip(), postal_code=z.postanski.strip(), contact_person=z.osoba.strip(),
                        phone=z.telefon.strip(), email=z.email.strip(), agreed_response_days=z.rok_odgovor,
                        agreed_resolution_days=z.rok_resavanje, agreed_day_type=z.dani)
        return {"id": str(run(ctx, lambda: catalog.create_partner(ctx, d, entity_id=z.firma)))}

    @api.post("/reklamacije/{cid}/prilozi")
    def novi_fajlovi(cid: uuid.UUID, z: NoviFajlovi, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, int]:
        return {"dodato": attach(ctx, cid, _files(z.fajlovi))}

    @api.post("/reklamacije/{cid}/prilozi/uklanjanje")
    def ukloni_prilog(cid: uuid.UUID, z: Uklanjanje, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def remove() -> None:
            d = complaints.get(ctx, cid)
            if Status(d["complaint"].status) in FINAL or z.prilog not in {x.id for x in d["documents"]}:
                raise ValidationError("Prilog ne može da se ukloni. Osvežite prikaz.")
            complaints.remove_attachment(ctx, z.prilog, z.razlog.strip())
        run(ctx, remove)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/ispravka")
    def ispravka(cid: uuid.UUID, z: Ispravka, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def save() -> None:
            b2c = complaints.get(ctx, cid)["complaint"].module == Module.B2C.value
            complaints.update_details(
                ctx, cid, expected_version=z.verzija, defect_description=z.opis.strip(), employee_note=z.napomena.strip(),
                consumer_statement=z.izjava.strip() if b2c else "", proof_of_purchase=z.racun.strip() if b2c else None,
                invoice_number=None if b2c else z.faktura.strip(), delivery_note_number=None if b2c else z.otpremnica.strip())
        run(ctx, save)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/artikal")
    def artikal(cid: uuid.UUID, z: IzmenaArtikla, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, str]:
        def save() -> uuid.UUID:
            d, item = complaints.get(ctx, cid), z.item()
            if d["complaint"].module == Module.B2C.value:  # nabavna cena se ovde ne prikazuje, pa ne sme ni da se izgubi
                item.purchase_price = next((i.purchase_price for i in d["items"] if i.id == z.stavka), None)
            return complaints.save_item(ctx, cid, item, z.stavka, expected_version=z.verzija)
        return {"id": str(run(ctx, save))}

    @api.post("/reklamacije/{cid}/artikal/brisanje")
    def obrisi_artikal(cid: uuid.UUID, z: BrisanjeArtikla, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        run(ctx, lambda: complaints.remove_item(ctx, cid, z.stavka, z.razlog, expected_version=z.verzija))
        return {"ok": True}

    @api.post("/reklamacije/{cid}/artikal/vracanje")
    def vrati_artikal(cid: uuid.UUID, z: BrisanjeArtikla, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        run(ctx, lambda: complaints.restore_item(ctx, cid, z.stavka, expected_version=z.verzija))
        return {"ok": True}

    @api.post("/reklamacije/{cid}/izjasnjenje")
    def izjasnjenje(cid: uuid.UUID, z: Izjasnjenje, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def save() -> None:
            if unchanged(ctx, cid, z.verzija).module != Module.B2C.value:
                raise ValidationError("Izjašnjenje se upisuje samo kod reklamacija potrošača.")
            complaints.record_consumer_reply(ctx, cid, received_on=z.primljeno, agreed=z.saglasan)
        run(ctx, save)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/produzenje")
    def produzenje(cid: uuid.UUID, z: Produzenje, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def save() -> None:
            unchanged(ctx, cid, z.verzija)
            complaints.extend_deadline(ctx, cid, new_due=z.rok, reason=z.razlog.strip(), consent_on=z.saglasnost)
        run(ctx, save)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/pregled")
    def pregled_robe(cid: uuid.UUID, z: Pregled, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        """Roba na pregledu: dok je tamo upisuje se povratak, inače slanje."""
        def save() -> None:
            c = unchanged(ctx, cid, z.verzija)
            if c.inspection_sent_on is not None and c.inspection_returned_on is None:
                complaints.inspection_returned(ctx, cid, z.datum, z.napomena)
            else:
                complaints.send_to_inspection(ctx, cid, z.kuda, z.datum, z.napomena)
        run(ctx, save)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/resavanje")
    def resavanje(cid: uuid.UUID, z: Resavanje, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def save() -> None:
            b2c = unchanged(ctx, cid, z.verzija).module == Module.B2C.value
            complaints.resolve(ctx, cid, resolved_on=z.datum,
                               method=with_refund_receipt(z.nacin, z.refundacija if b2c else ""))
        run(ctx, save)
        return {"ok": True}

    def attach(ctx: AuthContext, cid: uuid.UUID, files: list[AttachmentInput]) -> int:
        def save() -> None:
            if Status(complaints.get(ctx, cid)["complaint"].status) in FINAL:
                raise ValidationError("Reklamacija je završena, pa se prilozi ne mogu dodati.")
            for f in files:
                complaints.add_attachment(ctx, cid, f)
        run(ctx, save)
        return len(files)

    @api.post("/reklamacije/{cid}/slike")
    def nove_slike(cid: uuid.UUID, z: NoveSlike, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, int]:
        return {"dodato": attach(ctx, cid, _photos(z.slike, _local(clock())))}

    video.add_routes(api, videos, user, phone=True)  # ADR-061

    @api.get("/reklamacije/{cid}/gotovi-tekstovi")
    def gotovi_tekstovi(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
        """ADR-066: obrazloženja i predlozi za odgovor; ``{rok}`` u predlogu menja pregledač izabranim datumom."""
        d = run(ctx, lambda: complaints.get(ctx, cid))
        c, due, wanted = d["complaint"], d["deadlines"].get("resavanje"), replies.requested_proposal(d["complaint"])
        return {"trazio": request_text(c), "teret": replies.burden_note(c), "raniji_zakon": checks.old_law_note(c), "rok": _iso(due.due_date) if due else "",
                "zahtev": wanted.key if wanted else "", "crte": replies.BLANK,
                "obrazlozenja": [{"id": x.key, "naziv": x.title, "tekst": x.text} for x in replies.reasons(c)],
                "predlozi": [{"id": x.key, "naziv": x.title, "tekst": x.text} for x in replies.proposals(c)]}

    # ---- poruka kupcu (ADR-059)
    @api.get("/reklamacije/{cid}/poruke")
    def poruke(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)], telo: str | None = None,
               rok: date | None = None) -> dict[str, Any]:
        """``telo``: izabrano telo za vansudsko rešavanje; prazno = samo adresa liste, bez parametra = prema mestu kupca."""
        found = run(ctx, lambda: complaints.get(ctx, cid))
        c, due, reply = found["complaint"], found["deadlines"].get("resavanje"), found["deadlines"].get("odgovor")
        days = reply_days(settings.legal_rules(), c)
        body = adr.default_body(c) if telo is None else adr.by_name(telo)
        bodies = [{"id": b.name, "naziv": f"{b.city}: {b.name}"} for b in adr.choices(c)] if c.module == Module.B2C.value else []
        return {"tela": bodies, "telo": body.name if body else "", "telefon": (c.customer_snapshot or {}).get("phone") or "", "najvise": MAX_TEXT, "delova": GOOD_PARTS,
                "poruke": [{"vrsta": m.kind, "naziv": m.title, "tekst": m.text, "upozorenje": m.warning,
                            "spor": m.kind in DISPUTE_KINDS, "novi_rok": m.kind == EXTENSION and c.extension_until is None}
                           for m in suggestions(c, days, body, rok, due.due_date if due else None,
                                                reply.due_date if reply else None)]}

    @api.post("/reklamacije/{cid}/poruka")
    def poruka(cid: uuid.UUID, z: Poruka, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        def save() -> None:
            unchanged(ctx, cid, z.verzija)
            complaints.record_message(ctx, cid, z.tekst)
        run(ctx, save)
        return {"ok": True}

    @api.post("/reklamacije/{cid}/dokument")
    def dokument(cid: uuid.UUID, z: Dokument, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, str]:
        """Pravi PDF, čuva ga uz reklamaciju i beleži izdavanje – isto kao štampa iz programa."""
        if z.vrsta == INTERNAL:
            raise ValidationError("Interni list se ne izdaje kupcu.")

        def make() -> uuid.UUID:
            doc = documents.prepare(ctx, cid, z.vrsta, extra_text=z.tekst, extra_due=z.do)
            return documents.issue(ctx, cid, doc, documents.render(doc))
        return {"id": str(run(ctx, make))}

    @api.get("/reklamacije/{cid}/interni")
    def interni(cid: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> Response:
        doc = run(ctx, lambda: documents.prepare(ctx, cid, INTERNAL))
        return Response(documents.render(doc), media_type="application/pdf", headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{quote(doc.filename, safe='')}",
            "Content-Security-Policy": web_reports.PDF_CSP})

    web_reports.register(api, user, run, services["reports"], org)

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
