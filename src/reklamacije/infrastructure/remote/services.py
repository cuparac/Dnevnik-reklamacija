"""Spisak servisa i metoda koje desktop sme da poziva na serveru (ADR-028, podfaza 7.3).

Pravilo: dozvoljena je javna metoda servisa čiji je prvi parametar ``ctx`` (metoda sama proverava
prava korisnika) – osim izričitih izuzetaka; od metoda bez ``ctx`` samo one sa spiska
``NO_CTX_ALLOWED`` (čitanje opštih podataka, čisto računanje bez baze). Isti spisak koristi i program
(da zna koje metode šalju ``ctx``) i server (koje metode prihvata).
"""

from __future__ import annotations

import inspect
from functools import cache
from typing import Any

from reklamacije.core.services.audit import AuditService
from reklamacije.core.services.catalog import CatalogService
from reklamacije.core.services.complaints import ComplaintService
from reklamacije.core.services.documents import DocumentService
from reklamacije.core.services.org import OrgService
from reklamacije.core.services.reports import ReportService
from reklamacije.core.services.settings import SettingsService
from reklamacije.core.services.users import UserService

UNKNOWN_ACTION = "Nepoznata radnja."  # isti tekst šalju i stariji serveri – program ga prepoznaje (ADR-040)
SERVICES: dict[str, type] = {
    "complaints": ComplaintService, "catalog": CatalogService, "org": OrgService, "users": UserService,
    "settings": SettingsService, "documents": DocumentService, "reports": ReportService,
    "audit": AuditService,
}
# Namerno NIJE ovde: izvoz/uvoz firme (DataTransferService) – radi sa putanjama fajlova, a preko
# servera bi to bile putanje na disku servera. Preko servera dolazi u 7.5, sa prenosom sadržaja.
# Javne metode sa ``ctx`` koje se NE izlažu (interne ili samo lokalne)
EXCLUDED = {("complaints", "scoped"), ("complaints", "show_unsent"), ("complaints", "create_from_web"),
            ("complaints", "create_b2b_from_web"), ("complaints", "check_can_attach"),
            ("complaints", "add_stored_attachment"), ("complaints", "add_attachments"), ("complaints", "attachment_info"),
            ("org", "assign_device")}  # poseban put na serveru – prvo se proverava računar (ADR-045)
# Metode bez ``ctx`` koje prijavljen korisnik sme da pozove
NO_CTX_ALLOWED = {
    ("settings", "get_int"), ("settings", "get_text"), ("settings", "legal_rules"),
    ("settings", "list_holidays"), ("documents", "kinds"), ("documents", "render"),
    ("documents", "with_name"), ("reports", "kinds"),
}


@cache
def methods() -> dict[tuple[str, str], bool]:
    """(servis, metoda) → da li prima ``ctx`` kao prvi parametar."""
    out: dict[tuple[str, str], bool] = {}
    for sname, cls in SERVICES.items():
        for mname, fn in inspect.getmembers(cls, inspect.isfunction):
            if mname.startswith("_") or (sname, mname) in EXCLUDED:
                continue
            params = list(inspect.signature(fn).parameters)
            takes_ctx = len(params) > 1 and params[1] == "ctx"
            if takes_ctx or (sname, mname) in NO_CTX_ALLOWED:
                out[(sname, mname)] = takes_ctx
    return out


def bind(service: Any, name: str, method: str) -> tuple[Any, bool]:
    key = (name, method)
    if key not in methods():
        from reklamacije.core.errors import NotFound

        raise NotFound(UNKNOWN_ACTION)
    return getattr(service, method), methods()[key]
