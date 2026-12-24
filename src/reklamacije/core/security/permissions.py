"""Uloge, radnje i provera ovlašćenja (bez baze).

Provera se uvek radi u servisnom sloju; GUI samo prikazuje posledicu.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from reklamacije.core.errors import PermissionDenied


class Role(StrEnum):
    """Šablon prava (radno mesto). Administrator može korisniku da prilagodi pojedinačna prava
    (``CUSTOM_ACTIONS``) – osim šablonu „Administrator firme“, koji uvek ima sva prava (ADR-032)."""

    TENANT_ADMIN = "tenant_admin"
    MANAGER = "manager"
    STORE_MANAGER = "store_manager"
    COMPLAINTS_OFFICER = "complaints_officer"
    OPERATOR = "operator"
    SALES_REP = "sales_rep"
    SERVICE = "service"
    ACCOUNTING = "accounting"
    READ_ONLY = "read_only"


class Action(StrEnum):
    VIEW = "view"
    CREATE = "create"
    EDIT = "edit"
    APPROVE = "approve"
    EXPORT = "export"
    DELETE = "delete"
    MANAGE_USERS = "manage_users"
    MANAGE_ORG = "manage_org"
    CATALOG = "catalog"  # poslovni partneri i artikli – dodavanje i izmena (ADR-032)


ROLE_LABELS = {
    Role.TENANT_ADMIN: "Administrator firme",
    Role.MANAGER: "Rukovodilac (direktor, menadžer)",
    Role.STORE_MANAGER: "Poslovođa prodavnice",
    Role.COMPLAINTS_OFFICER: "Referent za reklamacije",
    Role.OPERATOR: "Prodavac / operater",
    Role.SALES_REP: "Komercijalista (veleprodaja)",
    Role.SERVICE: "Magacin / servis",
    Role.ACCOUNTING: "Knjigovodstvo / kontrola",
    Role.READ_ONLY: "Samo pregled",
}

# Kratak opis šablona (prikazuje se administratoru pri izboru) i preporučeni opseg.
ROLE_HINTS = {
    Role.TENANT_ADMIN: "Sva prava: korisnici, organizacija, podešavanja, kopije, izvoz firme.",
    Role.MANAGER: "Vodi reklamacije, donosi odluke, stornira, izveštaji. Obično bez opsega (cela firma).",
    Role.STORE_MANAGER: "Vodi reklamacije svoje prodavnice i donosi odluke. Opseg: njegova prodavnica.",
    Role.COMPLAINTS_OFFICER: "Služba za reklamacije: prijem, vođenje, odluke, izveštaji.",
    Role.OPERATOR: "Prima i vodi reklamacije, bez odluka. Izveštaji samo za prodavnicu iz opsega.",
    Role.SALES_REP: "Reklamacije poslovnih partnera, izveštaji. Opseg: B2B.",
    Role.SERVICE: "Ažurira reklamacije koje su mu predate (status, prilozi), bez unosa novih i odluka.",
    Role.ACCOUNTING: "Pregled i izvoz izveštaja, bez izmena.",
    Role.READ_ONLY: "Samo pregled.",
}

ROLE_ACTIONS: dict[Role, frozenset[Action]] = {
    Role.TENANT_ADMIN: frozenset(Action),
    Role.MANAGER: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE,
                             Action.EXPORT, Action.DELETE, Action.CATALOG}),
    Role.STORE_MANAGER: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE,
                                   Action.EXPORT, Action.CATALOG}),
    Role.COMPLAINTS_OFFICER: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE, Action.EXPORT}),
    Role.OPERATOR: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.EXPORT, Action.CATALOG}),
    Role.SALES_REP: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.EXPORT, Action.CATALOG}),
    Role.SERVICE: frozenset({Action.VIEW, Action.EDIT}),
    Role.ACCOUNTING: frozenset({Action.VIEW, Action.EXPORT}),
    Role.READ_ONLY: frozenset({Action.VIEW}),
}

# Prava koja administrator štiklira pojedinačno (pregled imaju svi; korisnici i organizacija
# pripadaju samo šablonu „Administrator firme“ – inače bi korisnik mogao sam sebi da proširi prava).
CUSTOM_ACTIONS: tuple[Action, ...] = (Action.CREATE, Action.EDIT, Action.APPROVE, Action.DELETE,
                                      Action.EXPORT, Action.CATALOG)
ACTION_LABELS = {
    Action.CREATE: "Unos novih reklamacija",
    Action.EDIT: "Vođenje reklamacija (statusi, odgovor, rokovi, rešeno, artikli, prilozi, dokumenti)",
    Action.APPROVE: "Odluka (prihvaćena / delimično prihvaćena / odbijena)",
    Action.DELETE: "Storno reklamacije",
    Action.EXPORT: "Izveštaji (pregled i izvoz u PDF / Excel)",
    Action.CATALOG: "Poslovni partneri i artikli (dodavanje i izmena)",
}


def effective_actions(role: Role | None, custom: frozenset[Action] | None) -> frozenset[Action]:
    """Prava korisnika: šablon, ili pojedinačno izabrana prava (+ pregled); administrator – sva."""
    if role is None:
        return frozenset()
    if custom is None or role is Role.TENANT_ADMIN:
        return ROLE_ACTIONS[role]
    return frozenset({Action.VIEW}) | (custom & frozenset(CUSTOM_ACTIONS))


def parse_actions(raw: str | None) -> frozenset[Action] | None:
    """Pojedinačna prava iz baze (``tenant_users.permissions``, npr. „create,edit“); None = šablon."""
    if raw is None:
        return None
    allowed = {a.value: a for a in CUSTOM_ACTIONS}
    return frozenset(allowed[x] for x in raw.split(",") if x in allowed)


def format_actions(actions: frozenset[Action] | None) -> str | None:
    if actions is None:
        return None
    return ",".join(a.value for a in CUSTOM_ACTIONS if a in actions)


@dataclass(frozen=True)
class Scope:
    """Ograničenje opsega. None u polju znači "sve" za to polje."""

    business_entity_id: UUID | None = None
    store_id: UUID | None = None
    module: str | None = None

    def covers(self, business_entity_id: UUID | None, store_id: UUID | None,
               module: str | None) -> bool:
        if self.business_entity_id and self.business_entity_id != business_entity_id:
            return False
        if self.store_id and self.store_id != store_id:
            return False
        if self.module and self.module != module:
            return False
        return True


@dataclass(frozen=True)
class AuthContext:
    user_id: UUID
    is_platform_owner: bool = False
    tenant_id: UUID | None = None
    role: Role | None = None
    scopes: tuple[Scope, ...] = ()  # prazno = cela firma
    support_access_until: datetime | None = None  # odobren pristup vlasnika platforme
    actions: frozenset[Action] | None = None  # pojedinačna prava (None = prava šablona)
    extra: dict[str, str] = field(default_factory=dict)

    @property
    def allowed(self) -> frozenset[Action]:
        """Radnje koje korisnik sme (bez obzira na opseg)."""
        actions = effective_actions(self.role, self.actions)
        if self.role is Role.OPERATOR and self.actions is None and not self._only_stores:
            return actions - {Action.EXPORT}
        return actions

    @property
    def _only_stores(self) -> bool:
        """Opseg su samo određene prodavnice. Prodavac po šablonu izvozi samo svoju prodavnicu, pa bez takvog
        opsega (cela firma) nema izveštaje (ADR-049)."""
        return bool(self.scopes) and all(s.store_id for s in self.scopes)

    @property
    def seller(self) -> str | None:
        """Izabrani prodavac pod nalogom prodavnice (ADR-038) – upisuje se uz reklamaciju i istoriju."""
        return self.extra.get("prodavac") or None

    @property
    def is_full_admin(self) -> bool:
        """Administrator firme bez ograničenja opsega (kopije, izvoz i uvoz cele firme)."""
        return self.role is Role.TENANT_ADMIN and not self.scopes

    def require_tenant(self, tenant_id: UUID) -> None:
        if self.tenant_id != tenant_id:
            raise PermissionDenied("Nemate pristup podacima ove firme.")

    def can(self, action: Action, *, business_entity_id: UUID | None = None,
            store_id: UUID | None = None, module: str | None = None,
            now: datetime | None = None) -> bool:
        if self.role is None:
            # Vlasnik platforme bez uloge u firmi: samo pregled uz važeće odobrenje.
            return (action is Action.VIEW and self.support_access_until is not None
                    and now is not None and now < self.support_access_until)
        if action not in self.allowed:
            return False
        if not self.scopes:
            return True
        return any(s.covers(business_entity_id, store_id, module) for s in self.scopes)

    def modules_in(self, business_entity_id: UUID | None) -> frozenset[str]:
        """Moduli (B2C/B2B) koje korisnik vidi u pravnom licu. Opseg jedne prodavnice je samo B2C –
        B2B reklamacije pripadaju pravnom licu, ne prodavnici."""
        if not self.scopes:
            return frozenset({"B2C", "B2B"})
        out: set[str] = set()
        for sc in self.scopes:
            if sc.business_entity_id in (None, business_entity_id):
                own = {"B2C"} if sc.store_id else {"B2C", "B2B"}
                out |= own & {sc.module} if sc.module else own
        return frozenset(out)

    def can_any(self, action: Action, *, now: datetime | None = None) -> bool:
        """Pravo bar u delu firme (opseg nije bitan) – za opšte podatke firme: pravna lica, prodavnice,
        podešavanja, spisak obaveštenja (koji se posle sužava po opsegu). Za podatke jedne reklamacije
        uvek ``can`` sa njenim mestom (pravno lice, prodavnica, B2B/B2C)."""
        if self.role is None or not self.scopes:
            return self.can(action, now=now)
        return action in self.allowed

    def require_any(self, action: Action, *, now: datetime | None = None) -> None:
        if not self.can_any(action, now=now):
            raise PermissionDenied("Nemate ovlašćenje za ovu radnju.")

    def require(self, action: Action, **kw: object) -> None:
        if not self.can(action, **kw):  # type: ignore[arg-type]
            raise PermissionDenied("Nemate ovlašćenje za ovu radnju.")
