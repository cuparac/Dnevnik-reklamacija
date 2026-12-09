# pyright: reportMissingImports=false
# (serverski paketi su u posebnoj grupi – CI za desktop ih ne instalira; vidi ADR-028)
"""HTTP API servera (ADR-028, podfaza 7.2): prijava, uređaji, firme vlasnika platforme.

Samo prikaz servisa preko HTTP-a – sva pravila i provere prava su u ``core/services`` (isto kao
desktop). Greške poslovne logike vraćaju se kao JSON ``{"greska": "<poruka na srpskom>"}``.
Token prijave stiže u zaglavlju ``Authorization: Bearer <token>``.
"""


import uuid
from datetime import datetime
from importlib.metadata import PackageNotFoundError, version
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from reklamacije.core.errors import (
    AuthenticationError, ConflictError, DomainError, NotFound, PermissionDenied, ValidationError,
)
from reklamacije.core.security.permissions import AuthContext
from reklamacije.core.services.base import Clock, utc_clock
from reklamacije.core.services.platform import PlatformService
from reklamacije.core.services.server_access import DeviceInfo, ServerAccessService
from reklamacije.infrastructure.server_db.store import PostgresStore

API = "/api/v1"
STATUS = {ValidationError: 400, AuthenticationError: 401, PermissionDenied: 403, NotFound: 404, ConflictError: 409}


def _app_version() -> str:
    try:
        return version("dnevnik-reklamacija")
    except PackageNotFoundError:
        return "razvoj"


# ---------------------------------------------------------------------- oblici zahteva i odgovora
class Uredjaj(BaseModel):
    naziv: str = Field(max_length=200)
    os: str = Field(default="", max_length=100)
    verzija: str = Field(default="", max_length=40)

    def info(self) -> DeviceInfo:
        return DeviceInfo(self.naziv, self.os, self.verzija)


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


class KodOdgovor(BaseModel):
    kod: str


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
    os: str
    verzija: str
    status: str
    registrovan: datetime
    poslednji_put: datetime | None


class JaOdgovor(BaseModel):
    korisnik_id: uuid.UUID
    vlasnik_platforme: bool
    firma_id: uuid.UUID | None
    uloga: str | None
    opsezi: list[dict[str, str | None]]


# ---------------------------------------------------------------------- aplikacija
def create_app(system: PostgresStore, data: PostgresStore | None = None, clock: Clock = utc_clock) -> FastAPI:
    """``system`` – sistemska veza (prijava, uređaji, firme); ``data`` – veza sa RLS-om (podaci firme, 7.3)."""
    app = FastAPI(title="Dnevnik reklamacija – server", version=_app_version(), docs_url=None, redoc_url=None,
                  openapi_url=None)
    access = ServerAccessService(system, clock)
    platform = PlatformService(system, clock)
    app.state.data_store = data

    @app.exception_handler(DomainError)
    async def _domain_error(_req: Request, exc: DomainError) -> JSONResponse:
        code = next((c for t, c in STATUS.items() if isinstance(exc, t)), 400)
        return JSONResponse({"greska": str(exc)}, status_code=code)

    def token_of(authorization: Annotated[str | None, Header()] = None) -> str:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise AuthenticationError("Niste prijavljeni.")
        return authorization[7:].strip()

    def user(token: Annotated[str, Depends(token_of)]) -> AuthContext:
        # Napomena za podatke firme (7.3): RLS kontekst se postavlja U telu obrade zahteva
        # (``with request_context(ctx.tenant_id, ctx.user_id)``) – FastAPI zavisnosti i obrada mogu da
        # rade u različitim nitima, pa vrednost postavljena ovde ne bi stigla do upita.
        return access.authenticate(token)


    @app.get(f"{API}/zdravlje")
    def zdravlje() -> dict[str, str]:
        return {"status": "ok", "program": "Dnevnik reklamacija – server", "verzija": _app_version()}

    @app.post(f"{API}/prijava")
    def prijava(z: PrijavaZahtev) -> PrijavaOdgovor:
        r = access.login(z.korisnicko_ime, z.lozinka, z.token_uredjaja)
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
    def prihvati_poziv(z: PozivZahtev) -> RegistracijaOdgovor:
        r = access.accept_invite(z.kod, z.korisnicko_ime, z.ime, z.lozinka, z.uredjaj.info())
        return RegistracijaOdgovor(uredjaj_id=r.device_id, token_uredjaja=r.device_token, firma_id=r.tenant_id,
                                   korisnik_id=r.user_id)

    @app.post(f"{API}/uredjaji/registracija")
    def registruj_uredjaj(z: RegistracijaZahtev) -> RegistracijaOdgovor:
        r = access.register_device(z.kod, z.uredjaj.info())
        return RegistracijaOdgovor(uredjaj_id=r.device_id, token_uredjaja=r.device_token, firma_id=r.tenant_id)

    @app.post(f"{API}/uredjaji/kod")
    def kod_uredjaja(ctx: Annotated[AuthContext, Depends(user)]) -> KodOdgovor:
        return KodOdgovor(kod=access.create_device_code(ctx))

    @app.get(f"{API}/uredjaji")
    def uredjaji(ctx: Annotated[AuthContext, Depends(user)]) -> list[UredjajOdgovor]:
        return [UredjajOdgovor(id=d.id, naziv=d.name, os=d.os, verzija=d.app_version, status=d.status,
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

    @app.post(f"{API}/platforma/firme/{{firma_id}}/poziv")
    def poziv(firma_id: uuid.UUID, ctx: Annotated[AuthContext, Depends(user)]) -> KodOdgovor:
        return KodOdgovor(kod=access.create_invite(ctx, firma_id))

    return app
