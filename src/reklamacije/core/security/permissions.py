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
    TENANT_ADMIN = "tenant_admin"
    MANAGER = "manager"
    OPERATOR = "operator"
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


ROLE_LABELS = {
    Role.TENANT_ADMIN: "Administrator firme",
    Role.MANAGER: "Rukovodilac",
    Role.OPERATOR: "Operater",
    Role.READ_ONLY: "Samo pregled",
}

ROLE_ACTIONS: dict[Role, frozenset[Action]] = {
    Role.TENANT_ADMIN: frozenset(Action),
    Role.MANAGER: frozenset({Action.VIEW, Action.CREATE, Action.EDIT, Action.APPROVE,
                             Action.EXPORT, Action.DELETE}),
    Role.OPERATOR: frozenset({Action.VIEW, Action.CREATE, Action.EDIT}),
    Role.READ_ONLY: frozenset({Action.VIEW}),
}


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
    extra: dict[str, str] = field(default_factory=dict)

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
        if action not in ROLE_ACTIONS[self.role]:
            return False
        if not self.scopes:
            return True
        return any(s.covers(business_entity_id, store_id, module) for s in self.scopes)

    def require(self, action: Action, **kw: object) -> None:
        if not self.can(action, **kw):  # type: ignore[arg-type]
            raise PermissionDenied("Nemate ovlašćenje za ovu radnju.")
