# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""HTTP API servera (ADR-028, podfaza 7.2): prijava, uređaji, firme vlasnika platforme.

Samo prikaz servisa preko HTTP-a – sva pravila i provere prava su u ``core/services`` (isto kao
desktop). Greške poslovne logike vraćaju se kao JSON ``{"greska": "<poruka na srpskom>"}``.
Token prijave stiže u zaglavlju ``Authorization: Bearer <token>``.
"""


import hashlib
import hmac
import inspect
import ipaddress
import logging
import os
import re
import secrets
import tempfile
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import DBAPIError

from reklamacije.apps.server import heic, video
from reklamacije.apps.server.client_ip import client_ip
from reklamacije.core.complaints.video import PART
from reklamacije.core.devices import DeviceKind, display_name
from reklamacije.core.errors import (
    AuthenticationError, ConflictError, DomainError, NotFound, PermissionDenied, SessionExpired, ValidationError,
)
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services.base import Clock, utc_clock
from reklamacije.core.services.complaints import MAX_ATTACHMENT
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.settings import PHOTO_MAX_KEY, SettingsService
from reklamacije.core.services.users import UserService
from reklamacije.core.services.server_access import DeviceInfo, ServerAccessService
from reklamacije.core.services.server_migration import ServerMigrationService
from reklamacije.infrastructure.server_db.store import PostgresStore

API = "/api/v1"
log = logging.getLogger("reklamacije.server")
MAX_REQUEST_BYTES = 72 * 1024 * 1024
STATUS = {ValidationError: 400, AuthenticationError: 401, PermissionDenied: 403, NotFound: 404, ConflictError: 409}


# Najstarija verzija programa na računaru koju server prihvata (ADR-031). Podiže se kada promena API-ja
# ne radi sa starijim programima; stariji program dobija UpdateRequired i nudi nadogradnju.
MIN_CLIENT_VERSION = "0.1.0"
CLIENT_VERSION_HEADER = "X-Dnevnik-Verzija"
CLIENT_REVISION_HEADER = "X-Dnevnik-Izmena"  # od izmene 25
LOCAL_HOSTS = ("127.0.0.1", "::1")
# programi pre ADR-031 ne šalju verziju – svi su 0.1.0
UNKNOWN_CLIENT_VERSION = "0.1.0"


def _app_version() -> str:
    from reklamacije import __version__

    return __version__


def _program_version(request: Request) -> str:
    """Verzija programa za spisak računara, npr. „0.9.0 (izmena 25)“; prazno ako je program ne šalje."""
    version, revision = (request.headers.get(h, "") for h in (CLIENT_VERSION_HEADER, CLIENT_REVISION_HEADER))
    if not re.fullmatch(r"[0-9]{1,4}(\.[0-9]{1,4}){1,3}", version):
        return ""
    return f"{version} (izmena {revision})" if re.fullmatch(r"[0-9]{1,5}", revision) else version


def _version_tuple(v: str) -> tuple[int, ...]:
    from reklamacije.infrastructure.update import _version_tuple as parse

    return parse(v)


UPLOAD_PART = 32 * 1024 * 1024        # deo izvoza po zahtevu (ispod MAX_REQUEST_BYTES)
UPLOAD_MAX = 8 * 1024 * 1024 * 1024   # najveći izvoz firme (sa prilozima)
UPLOAD_TTL = timedelta(hours=6)


@dataclass
class Upload:
    code: str
    path: Path
    size: int
    sha256: str
    secret_hash: str
    started: datetime
    received: int = 0


class Uploads:
    """Izvozi firmi koji pristižu u delovima (samo dok traje prelazak; posle uvoza ili greške se brišu).

    Pristup delovima ima samo onaj ko je počeo slanje (tajna iz odgovora na početak – u bazi i na disku
    se ne čuva). Nedovršena slanja se brišu posle ``UPLOAD_TTL``.
    """

    def __init__(self, folder: Path, clock: Clock) -> None:
        self.folder, self.clock = folder, clock
        self._items: dict[str, Upload] = {}
        self._lock = threading.Lock()
        # slanja iz ranijeg rada servera ne mogu da se nastave (spisak je samo u memoriji) – brišu se
        for old in folder.glob("*-*.zip") if folder.is_dir() else ():
            if len(old.name.split("-", 1)[0]) == 32:
                old.unlink(missing_ok=True)

    def _expire(self) -> None:
        now = self.clock()
        for key in [k for k, u in self._items.items() if now - u.started > UPLOAD_TTL]:
            self._items.pop(key).path.unlink(missing_ok=True)

    def start(self, code: str, size: int, sha256: str) -> tuple[str, str]:
        if size > UPLOAD_MAX:
            raise ValidationError("Izvoz firme je prevelik za prelazak preko mreže (najviše 8 GB).")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        upload_id, secret = uuid.uuid4().hex, secrets.token_urlsafe(32)
        fd, name = tempfile.mkstemp(prefix=f"{upload_id}-", suffix=".zip", dir=self.folder)
        os.close(fd)
        with self._lock:
            self._expire()
            self._items[upload_id] = Upload(code, Path(name), size, sha256.lower(),
                                            hashlib.sha256(secret.encode()).hexdigest(), self.clock())
        return upload_id, secret

    def _get(self, upload_id: str, secret: str) -> Upload:
        up = self._items.get(upload_id)
        if up is None or not hmac.compare_digest(up.secret_hash, hashlib.sha256(secret.encode()).hexdigest()):
            raise AuthenticationError("Slanje nije pronađeno ili je isteklo – počnite prelazak ponovo.")
        return up

    def append(self, upload_id: str, secret: str, offset: int, data: bytes) -> int:
        with self._lock:
            up = self._get(upload_id, secret)
            if offset != up.received:  # ponovljen ili preskočen deo – program nastavlja od primljenog
                raise ConflictError(f"Očekivan je deo od bajta {up.received}.")
            if not data or len(data) > UPLOAD_PART or up.received + len(data) > up.size:
                raise ValidationError("Neispravan deo izvoza.")
            with up.path.open("ab") as f:
                f.write(data)
            up.received += len(data)
            return up.received

    def finished(self, upload_id: str, secret: str) -> Upload:
        with self._lock:
            up = self._get(upload_id, secret)
        if up.received != up.size:
            raise ValidationError("Izvoz nije stigao ceo – pokušajte ponovo.")
        digest = hashlib.sha256()
        with up.path.open("rb") as f:
            for block in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest() != up.sha256:
            self.drop(upload_id)
            raise ValidationError("Izvoz je oštećen u prenosu – pokušajte ponovo.")
        return up

    def drop(self, upload_id: str) -> None:
        with self._lock:
            up = self._items.pop(upload_id, None)
        if up is not None:
            up.path.unlink(missing_ok=True)


# ---------------------------------------------------------------------- oblici zahteva i odgovora
class Uredjaj(BaseModel):
    naziv: str = Field(max_length=200)
    os: str = Field(default="", max_length=100)
    verzija: str = Field(default="", max_length=40)

    def info(self) -> DeviceInfo:
        return DeviceInfo(self.naziv, self.os, self.verzija)


class ProdavacZahtev(BaseModel):
    ime: str = Field(default="", max_length=200)


class PrijavaZahtev(BaseModel):
    korisnicko_ime: str = Field(max_length=80)
    lozinka: str = Field(max_length=200)
    token_uredjaja: str | None = Field(default=None, max_length=200)


class PrijavaOdgovor(BaseModel):
    token: str
    istice: datetime
    korisnik_id: uuid.UUID
    firma_id: uuid.UUID | None


class RegistracijaZahtev(BaseModel):
    kod: str = Field(max_length=40)
    uredjaj: Uredjaj


class PozivZahtev(BaseModel):
    kod: str = Field(max_length=40)
    korisnicko_ime: str = Field(max_length=80)
    ime: str = Field(default="", max_length=200)
    lozinka: str = Field(max_length=200)
    uredjaj: Uredjaj


class RegistracijaOdgovor(BaseModel):
    uredjaj_id: uuid.UUID
    token_uredjaja: str
    firma_id: uuid.UUID
    korisnik_id: uuid.UUID | None = None
    naziv: str = ""  # izmena 14: isti naziv u firmi dobija broj


class KodZahtev(BaseModel):
    vrsta: DeviceKind = DeviceKind.RACUNAR


class KodOdgovor(BaseModel):
    kod: str
    adresa: str = ""  # stranica za telefon, ako je pristup uključen


class FirmaZahtev(BaseModel):
    naziv: str = Field(max_length=200)


class StatusFirmeZahtev(BaseModel):
    status: str = Field(max_length=20)


class FirmaOdgovor(BaseModel):
    id: uuid.UUID
    naziv: str
    status: str


class UredjajOdgovor(BaseModel):
    id: uuid.UUID
    naziv: str
    vrsta: str
    ime: str  # bez vrste, za kartice u programu
    os: str
    verzija: str
    status: str
    registrovan: datetime
    poslednji_put: datetime | None


class PrelazakPocetak(BaseModel):
    kod: str = Field(max_length=40)
    velicina: int = Field(gt=0)
    sha256: str = Field(min_length=64, max_length=64)


class PrelazakKraj(BaseModel):
    korisnicko_ime: str = Field(max_length=80)
    lozinka: str = Field(max_length=200)
    uredjaj: Uredjaj


class PozivServisa(BaseModel):
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)


class PraznikZahtev(BaseModel):
    dan: date
    naziv: str = Field(max_length=100)


class PraznikOdgovor(BaseModel):
    dan: date
    naziv: str


class ResetZahtev(BaseModel):
    potvrda: str = Field(max_length=20)
    lozinka: str = Field(max_length=200)


class RacunarProdavnice(BaseModel):
    uredjaj_id: uuid.UUID | None = None
    sledeci_broj: int | None = Field(default=None, ge=1, le=999_999_999)


class JaOdgovor(BaseModel):
    korisnik_id: uuid.UUID
    vlasnik_platforme: bool
    firma_id: uuid.UUID | None
    uloga: str | None
    opsezi: list[dict[str, str | None]]


# ---------------------------------------------------------------------- aplikacija
def owner_networks(raw: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    """Odobrene adrese za prijavu vlasnika platforme: ``192.168.1.10, 10.0.0.0/24`` (prazno – nijedna)."""
    out = []
    for part in raw.replace(";", ",").split(","):
        if part.strip():
            try:
                out.append(ipaddress.ip_network(part.strip(), strict=False))
            except ValueError as exc:
                raise ValueError(f"Neispravna adresa za prijavu vlasnika: {part.strip()}") from exc
    return tuple(out)


def create_app(system: PostgresStore, data: PostgresStore | None = None, clock: Clock = utc_clock,
               upload_dir: Path | None = None, min_client_version: str = MIN_CLIENT_VERSION,
               owner_from: tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...] = (),
               make_backup: Callable[[], str] | None = None, video_dir: Path | None = None,
               backup_warning: Callable[[], str] | None = None) -> FastAPI:
    """``system`` – sistemska veza (prijava, uređaji, firme); ``data`` – veza sa RLS-om (podaci firme, 7.3);
    ``upload_dir`` – folder za izvoz firme koji stiže pri prelasku na server (7.5); ``owner_from`` –
    adrese (osim samog servera) sa kojih se vlasnik platforme sme prijaviti; ``make_backup`` – pravi kopiju baze i vraća njeno ime
    (bez nje nema brisanja probnih podataka, ADR-058); ``video_dir`` – snimci koji stižu i čekaju obradu (ADR-061);
    ``backup_warning`` – upozorenje za administratora: rezervne kopije (ADR-068) i sertifikat (ADR-070)."""
    app = FastAPI(title="Dnevnik reklamacija – server", version=_app_version(), docs_url=None, redoc_url=None,
                  openapi_url=None)
    access = ServerAccessService(system, clock)
    platform = PlatformService(system, clock)
    app.state.data_store = data

    @app.middleware("http")
    async def _body_limit(request: Request, call_next):  # noqa: ANN001, ANN202
        # Prilog do 50 MB u JSON-u (base64) je ~67 MB; veći zahtev se odbija pre čitanja.
        # Zahtev bez dužine (chunked) se ne prima.
        if request.method in ("POST", "PUT", "PATCH"):
            length = request.headers.get("content-length")
            if length is None or not length.isdigit():
                return JSONResponse({"greska": "Zahtev mora imati navedenu dužinu."}, status_code=411)
            if int(length) > MAX_REQUEST_BYTES:
                return JSONResponse({"greska": "Zahtev je prevelik (prilog može imati najviše 50 MB)."},
                                    status_code=413)
        return await call_next(request)

    @app.middleware("http")
    async def _client_version(request: Request, call_next):  # noqa: ANN001, ANN202
        # sve osim provere dostupnosti (koja javlja najstariju podržanu verziju)
        # i sve osim telefona, koji dobija stranicu sa samog servera (ADR-048)
        path = request.url.path
        if path.startswith(API) and path != f"{API}/zdravlje" and not path.startswith(f"{API}/telefon/"):
            client = request.headers.get(CLIENT_VERSION_HEADER) or UNKNOWN_CLIENT_VERSION
            if _version_tuple(client) < _version_tuple(min_client_version):
                return JSONResponse({"greska": f"Server traži noviju verziju programa (najmanje {min_client_version}; "
                                              f"na ovom računaru je {client[:20]}). Nadogradite program: "
                                              "Podešavanja → Program → Proveri nadogradnju.",
                                     "vrsta": "UpdateRequired", "min_verzija_programa": min_client_version},
                                    status_code=426)
        return await call_next(request)

    @app.exception_handler(Exception)
    async def _unexpected(_req: Request, exc: Exception) -> JSONResponse:
        # Tehnički detalji samo u dnevnik servera (bez ličnih podataka – samo tip i mesto greške)
        # (poruka greške se ne upisuje: npr. greške baze sadrže vrednosti iz upita)
        import traceback

        log.error("Neočekivana greška na serveru: %s\n%s", type(exc).__name__,
                  "".join(traceback.format_tb(exc.__traceback__)))
        return JSONResponse({"greska": "Greška na serveru. Pokušajte ponovo; ako se ponavlja, javite administratoru."},
                            status_code=500)

    @app.exception_handler(DomainError)
    async def _domain_error(_req: Request, exc: DomainError) -> JSONResponse:
        code = next((c for t, c in STATUS.items() if isinstance(exc, t)), 400)
        # "vrsta" – da program podigne istu vrstu greške kao lokalno (npr. sukob izmena)
        return JSONResponse({"greska": str(exc), "vrsta": type(exc).__name__}, status_code=code)

    @app.exception_handler(DBAPIError)
    async def _simultaneous(req: Request, exc: DBAPIError) -> JSONResponse:
        """Dva korisnika su u isto vreme upisala isto (23505), obrisala ono na šta drugi pokazuje (23503) ili se uzajamno
        čekala (40P01): baza je drugi upis poništila, pa je dovoljno ponoviti ga."""
        if getattr(exc.orig, "sqlstate", None) not in ("23505", "23503", "40P01"):
            return await _unexpected(req, exc)
        log.warning("Istovremena izmena je odbijena: %s", type(exc.orig).__name__)
        return await _domain_error(req, ConflictError("Neko je u isto vreme menjao iste podatke, pa izmena nije sačuvana. "
                                                      "Osvežite prikaz i pokušajte ponovo."))

    def _owner_may(request: Request) -> bool:
        host = request.client.host if request.client is not None else ""
        if host in LOCAL_HOSTS:
            return True
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        return any(ip in net for net in owner_from if net.version == ip.version)

    def token_of(authorization: Annotated[str | None, Header()] = None) -> str:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise SessionExpired("Niste prijavljeni.")
        return authorization[7:].strip()

    def user(token: Annotated[str, Depends(token_of)], request: Request) -> AuthContext:
        # Napomena za podatke firme (7.3): RLS kontekst se postavlja U telu obrade zahteva
        # (``with request_context(ctx.tenant_id, ctx.user_id)``) – FastAPI zavisnosti i obrada mogu da
        # rade u različitim nitima, pa vrednost postavljena ovde ne bi stigla do upita.
        return access.authenticate(token, version=_program_version(request))


    @app.get(f"{API}/zdravlje")
    def zdravlje() -> dict[str, str]:
        return {"status": "ok", "program": "Dnevnik reklamacija – server", "verzija": _app_version(),
                "min_verzija_programa": min_client_version}

    @app.post(f"{API}/prijava")
    def prijava(z: PrijavaZahtev, request: Request) -> PrijavaOdgovor:
        # vlasnik platforme samo sa samog servera ili odobrenih adresa (bezbednosni pregled Faze 7)
        r = access.login(z.korisnicko_ime, z.lozinka, z.token_uredjaja, owner_allowed=_owner_may(request),
                         ip=client_ip(request))
        return PrijavaOdgovor(token=r.token, istice=r.expires_at, korisnik_id=r.user_id, firma_id=r.tenant_id)

    @app.post(f"{API}/odjava")
    def odjava(token: Annotated[str, Depends(token_of)]) -> dict[str, bool]:
        access.logout(token)
        return {"ok": True}

    @app.get(f"{API}/ja")
    def ja(ctx: Annotated[AuthContext, Depends(user)]) -> JaOdgovor:
        return JaOdgovor(korisnik_id=ctx.user_id, vlasnik_platforme=ctx.is_platform_owner, firma_id=ctx.tenant_id,
                         uloga=ctx.role.value if ctx.role else None,
                         opsezi=[{"pravno_lice": str(s.business_entity_id) if s.business_entity_id else None,
                                  "prodavnica": str(s.store_id) if s.store_id else None, "modul": s.module}
                                 for s in ctx.scopes])

    # ---- uređaji
    @app.post(f"{API}/pozivi/prihvati")
    def prihvati_poziv(z: PozivZahtev, request: Request) -> RegistracijaOdgovor:
        r = access.accept_invite(z.kod, z.korisnicko_ime, z.ime, z.lozinka, z.uredjaj.info(), ip=client_ip(request))
        return RegistracijaOdgovor(uredjaj_id=r.device_id, token_uredjaja=r.device_token, firma_id=r.tenant_id,
                                   korisnik_id=r.user_id)

    @app.post(f"{API}/uredjaji/registracija")
    def registruj_uredjaj(z: RegistracijaZahtev, request: Request) -> RegistracijaOdgovor:
        r = access.register_device(z.kod, z.uredjaj.info(), ip=client_ip(request))
        return RegistracijaOdgovor(uredjaj_id=r.device_id, token_uredjaja=r.device_token, firma_id=r.tenant_id,
                                   naziv=r.name)

    @app.post(f"{API}/uredjaji/kod")
    def kod_uredjaja(ctx: Annotated[AuthContext, Depends(user)], z: KodZahtev | None = None) -> KodOdgovor:
        kind = z.vrsta if z else DeviceKind.RACUNAR  # stariji program ne šalje vrstu
        host = os.environ.get("DNEVNIK_TELEFON_DOMEN", "").strip()
        return KodOdgovor(kod=access.create_device_code(ctx, kind),
                          adresa=f"https://{host}" if host and kind.is_web else "")

    @app.get(f"{API}/uredjaji")
    def uredjaji(ctx: Annotated[AuthContext, Depends(user)]) -> list[UredjajOdgovor]:
        # „naziv“ telefona sadrži vrstu, da se i u starijem programu razlikuje od računara
        return [UredjajOdgovor(id=d.id, naziv=display_name(k, d.name) if (k := DeviceKind(d.kind)).is_web else d.name,
                               vrsta=d.kind, ime=d.name, os=d.os, verzija=d.app_version, status=d.status,
                               registrovan=d.registered_at, poslednji_put=d.last_seen_at)
                for d in access.list_devices(ctx)]

    @app.post(f"{API}/uredjaji/{{uredjaj_id}}/opoziv")
    def opozovi_uredjaj(uredjaj_id: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        access.revoke_device(ctx, uredjaj_id)
        return {"ok": True}

    # ---- vlasnik platforme
    @app.get(f"{API}/platforma/firme")
    def firme(ctx: Annotated[AuthContext, Depends(user)]) -> list[FirmaOdgovor]:
        return [FirmaOdgovor(id=t.id, naziv=t.name, status=t.status) for t in platform.list_tenants(ctx)]

    @app.post(f"{API}/platforma/firme")
    def nova_firma(z: FirmaZahtev, ctx: Annotated[AuthContext, Depends(user)]) -> FirmaOdgovor:
        tid = platform.create_tenant(ctx, z.naziv)
        return FirmaOdgovor(id=tid, naziv=z.naziv.strip(), status="active")

    @app.post(f"{API}/platforma/firme/{{firma_id}}/status")
    def status_firme(firma_id: uuid.UUID, z: StatusFirmeZahtev, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        platform.set_tenant_status(ctx, firma_id, z.status)
        return {"ok": True}

    # ---- praznici: zajednički za sve firme, vodi ih vlasnik platforme (ADR-029)
    holidays = SettingsService(system, clock)

    @app.get(f"{API}/platforma/praznici")
    def praznici(ctx: Annotated[AuthContext, Depends(user)], godina: int | None = None) -> list[PraznikOdgovor]:
        if not ctx.is_platform_owner:
            raise PermissionDenied("Ovu radnju može da izvrši samo vlasnik platforme.")
        return [PraznikOdgovor(dan=h.day, naziv=h.name) for h in holidays.list_holidays(godina)]

    @app.post(f"{API}/platforma/praznici")
    def novi_praznik(z: PraznikZahtev, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        holidays.add_holiday(ctx, z.dan, z.naziv)
        return {"ok": True}

    @app.post(f"{API}/platforma/praznici/{{dan}}/uklanjanje")
    def ukloni_praznik(dan: date, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
        holidays.remove_holiday(ctx, dan)
        return {"ok": True}

    @app.post(f"{API}/platforma/firme/{{firma_id}}/poziv")
    def poziv(firma_id: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> KodOdgovor:
        return KodOdgovor(kod=access.create_invite(ctx, firma_id))

    # ---- prelazak firme sa lokalnog rada na server (7.5): izvoz stiže u delovima, pa se uvozi odjednom
    migration = ServerMigrationService(system, clock)
    uploads = Uploads(upload_dir or Path(tempfile.gettempdir()) / "dnevnik-server-prelazak", clock)

    @app.post(f"{API}/platforma/prelazak/kod")
    def kod_prelaska(ctx: Annotated[AuthContext, Depends(user)]) -> KodOdgovor:
        return KodOdgovor(kod=migration.create_code(ctx))

    @app.post(f"{API}/prelazak/pocetak")
    def prelazak_pocetak(z: PrelazakPocetak) -> dict[str, Any]:
        if data is None:  # server bez podataka firmi (i bez šifrovanih priloga) ne prima prelazak
            raise NotFound("Server ne prima podatke firmi.")
        migration.check_code(z.kod)
        upload_id, secret = uploads.start(z.kod, z.velicina, z.sha256)
        return {"id": upload_id, "tajna": secret, "deo": UPLOAD_PART}

    @app.put(f"{API}/prelazak/{{upload_id}}/deo")
    async def prelazak_deo(upload_id: str, od: int, request: Request,
                           token: Annotated[str, Depends(token_of)]) -> dict[str, int]:
        body = await request.body()
        return {"primljeno": uploads.append(upload_id, token, od, body)}

    @app.post(f"{API}/prelazak/{{upload_id}}/kraj")
    def prelazak_kraj(upload_id: str, z: PrelazakKraj,
                      token: Annotated[str, Depends(token_of)]) -> RegistracijaOdgovor:
        up = uploads.finished(upload_id, token)
        try:
            r = migration.migrate(up.code, up.path, z.korisnicko_ime, z.lozinka, z.uredjaj.info())
        finally:
            uploads.drop(upload_id)  # izvoz sadrži lične podatke – ne ostaje na serveru ni posle greške
        return RegistracijaOdgovor(uredjaj_id=r.device_id, token_uredjaja=r.device_token, firma_id=r.tenant_id,
                                   korisnik_id=r.user_id)

    # ---- servisi firme (7.3): isti servisi kao u desktop programu, pod RLS-om
    if data is not None:
        from reklamacije.infrastructure.remote import codec
        from reklamacije.infrastructure.remote.services import SERVICES, bind
        from reklamacije.apps.server import phone
        from reklamacije.infrastructure.server_db import trial_reset
        from reklamacije.infrastructure.server_db.store import request_context

        from reklamacije.infrastructure.server_db.attachments import EncryptedAttachmentStore

        if not isinstance(system.attachments, EncryptedAttachmentStore):
            raise RuntimeError("Server radi samo sa šifrovanim prilozima (ključ priloga, ADR-029).")
        system.attachments.verify_or_register_key()
        data.attachments = system.attachments  # prilozi uvek preko sistemske veze
        store = system.attachments
        services = {name: cls(data, clock) for name, cls in SERVICES.items()}
        services["audit"].chain_store = system
        services["users"].password_changed = access.end_sessions

        def copies_warning(ctx: AuthContext) -> str:
            return backup_warning() if backup_warning is not None and ctx.can(Action.MANAGE_ORG) else ""

        services["complaints"].prepare = lambda a: heic.to_jpeg(a, services["settings"].get_int(PHOTO_MAX_KEY)) if heic.is_heic(a.data) else a

        @app.post(f"{API}/servis/{{servis}}/{{metoda}}")
        def poziv_servisa(servis: str, metoda: str, z: PozivServisa,
                          ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
            if servis not in services:
                raise NotFound("Nepoznata radnja.")
            fn, takes_ctx = bind(services[servis], servis, metoda)
            try:
                args = codec.decode(z.args, allow_orm=False)
                kwargs = codec.decode(z.kwargs, allow_orm=False)
            except (codec.CodecError, ValueError, TypeError) as exc:
                raise ValidationError("Neispravan zahtev.") from exc
            if "ctx" in kwargs:
                raise ValidationError("Neispravan zahtev.")
            try:  # broj i imena argumenata proveravaju se pre poziva
                inspect.signature(fn).bind(*(([ctx] if takes_ctx else []) + list(args)), **kwargs)
            except TypeError as exc:
                raise ValidationError("Neispravan zahtev.") from exc
            if (servis, metoda) == ("complaints", "open_attachment") and len(args) == 1 and isinstance(args[0], uuid.UUID):
                # program do izmene 22 preuzima svaki prilog odjednom – veliki snimak bi mu zauzeo memoriju
                with request_context(ctx.tenant_id, ctx.user_id):
                    name, _blob, size = fn.__self__.attachment_info(ctx, args[0])
                if size > MAX_ATTACHMENT:
                    return {"rezultat": codec.encode((name, video.FOR_OLD_PROGRAM))}
            # RLS: firma i korisnik za SVE upite ove radnje (postavlja se ovde, u niti obrade)
            with request_context(ctx.tenant_id, ctx.user_id):
                result = fn(ctx, *args, **kwargs) if takes_ctx else fn(*args, **kwargs)
            return {"rezultat": codec.encode(result)}

        @app.post(f"{API}/prodavac")
        def prodavac(z: ProdavacZahtev, token: Annotated[str, Depends(token_of)],
                     ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
            """Nalog prodavnice (ADR-038): prodavac koji radi – važi za ovu prijavu, server ga upisuje uz
            reklamacije i istoriju. Ime mora biti sa spiska naloga; prazno – bez prodavca."""
            name = ""
            if z.ime.strip():
                with request_context(ctx.tenant_id, ctx.user_id):
                    name = UserService(data, clock).check_seller(ctx, z.ime)
            access.set_seller(token, name)
            return {"ok": True}

        @app.post(f"{API}/prodavnice/{{prodavnica_id}}/racunar")
        def racunar_prodavnice(prodavnica_id: uuid.UUID, z: RacunarProdavnice,
                               ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, bool]:
            """Računar koji unosi nove reklamacije prodavnice, i bez veze (ADR-045); samo aktivan računar firme."""
            name = ""
            devices = access.list_devices(ctx)  # samo administrator firme
            if z.uredjaj_id is not None:
                found = next((x for x in devices if x.id == z.uredjaj_id and x.status == "active"
                              and x.kind == DeviceKind.RACUNAR.value), None)
                if found is None:
                    raise NotFound("Računar nije pronađen ili mu je pristup opozvan.")
                name = found.name
            with request_context(ctx.tenant_id, ctx.user_id):
                services["org"].assign_device(ctx, prodavnica_id, z.uredjaj_id, name, z.sledeci_broj)
            return {"ok": True}

        @app.get(f"{API}/mogucnosti")
        def mogucnosti(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
            """Verzija, radnje i liste za izbor – program po njima prikazuje ekrane (ADR-040)."""
            from reklamacije.infrastructure.remote.info import payload

            return payload() | {"reset_probe": make_backup is not None and trial_reset.available(clock()),
                                "slobodno_na_disku": videos.free_space(ctx), "upozorenje_kopije": copies_warning(ctx)}

        @app.post(f"{API}/firma/reset-probe")
        def reset_probe(z: ResetZahtev, ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
            """Briše sve reklamacije firme pre zvaničnog rada (ADR-058): administrator bez ograničenja, uz lozinku i
            upisanu reč, posle uspešne rezervne kopije."""
            from reklamacije.core.services.auth import AuthService
            from reklamacije.core.services.maintenance import RESET_CONFIRMATION
            from reklamacije.infrastructure.database.models import User
            from reklamacije.infrastructure.server_db.backup import BackupError

            if ctx.tenant_id is None or not ctx.is_full_admin:
                raise PermissionDenied("Probne podatke može da obriše samo administrator firme.")
            if make_backup is None or not trial_reset.available(clock()):
                raise ValidationError("Brisanje probnih podataka više nije dostupno.")
            if z.potvrda.strip() != RESET_CONFIRMATION:
                raise ValidationError(f"Za brisanje upišite reč {RESET_CONFIRMATION} (velikim slovima).")
            with system.session() as s:
                me = s.get(User, ctx.user_id)
            try:
                AuthService(system, clock).login(me.username if me else "", z.lozinka)
            except AuthenticationError as exc:
                raise ValidationError("Lozinka nije ispravna. Ništa nije obrisano.") from exc
            try:
                copy = make_backup()
            except BackupError as exc:
                log.error("Reset: rezervna kopija nije uspela: %s", exc)
                raise ValidationError("Rezervna kopija na serveru nije uspela, pa ništa nije obrisano.") from exc
            n = trial_reset.clear_complaints(system, ctx.tenant_id, ctx.user_id, clock())
            return {"obrisano": n, "kopija": copy}

        @app.get(f"{API}/ja/kontekst")
        def kontekst(ctx: Annotated[AuthContext, Depends(user)]) -> dict[str, Any]:
            """Prava prijavljenog korisnika – program po njima prikazuje menije (proverava ih server)."""
            return {"kontekst": codec.encode(ctx)}

        @app.get(f"{API}/sinhronizacija")
        def sinhronizacija(ctx: Annotated[AuthContext, Depends(user)], od: int = 0,
                           najvise: int = 500) -> dict[str, Any]:
            from reklamacije.infrastructure.remote.sync_server import changes

            with request_context(ctx.tenant_id, ctx.user_id), data.session() as s:
                return changes(s, services["complaints"], ctx, od, najvise)

        videos = video.VideoJobs(video_dir, clock, services["complaints"], services["settings"], store)
        app.state.videos = videos
        phone.register(app, API, access, services, clock, videos, copies_warning)
        desktop = APIRouter(prefix=API)
        video.add_routes(desktop, videos, user, phone=False)

        @desktop.get("/prilozi/{doc_id}/deo")
        def deo_priloga(doc_id: uuid.UUID, od: int, ctx: Annotated[AuthContext, Depends(user)]) -> Response:
            """Snimak se na računar preuzima u delovima (ADR-061)."""
            with request_context(ctx.tenant_id, ctx.user_id):
                _name, blob_id, size = services["complaints"].attachment_info(ctx, doc_id)
            if not 0 <= od < size:
                raise ValidationError("Neispravan zahtev.")
            return Response(b"".join(store.read(blob_id, od, PART)), media_type="application/octet-stream",
                            headers={"X-Dnevnik-Velicina": str(size)})

        app.include_router(desktop)

    return app
