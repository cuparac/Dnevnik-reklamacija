"""Održavanje instalacije: reset za probu i nadogradnja programa (ADR-027).

Samo administrator firme; svaka radnja se beleži u evidenciji aktivnosti pre izvršenja (zapis
ostaje i u rezervnoj kopiji koja se pravi pre reseta/nadogradnje). Sam rad sa fajlovima je u
``infrastructure/data_reset.py`` i ``infrastructure/update.py``.
"""

from __future__ import annotations

from reklamacije.core.errors import ValidationError
from reklamacije.core.security.permissions import Action
from reklamacije.core.services import audit
from reklamacije.core.services.base import ServiceBase
from reklamacije.core.security.permissions import AuthContext

# Reset je privremena funkcija za probu programa (zahtev vlasnika 08.12.2026). Isključuje se
# postavljanjem na False (dugme nestaje, servis odbija) – a kod se može i ukloniti.
TEST_RESET_ENABLED = True
RESET_CONFIRMATION = "RESETUJ"


class MaintenanceService(ServiceBase):
    def authorize_reset(self, ctx: AuthContext, confirmation: str) -> None:
        if not TEST_RESET_ENABLED:
            raise ValidationError("Reset programa nije dostupan u ovoj verziji.")
        ctx.require(Action.MANAGE_ORG)
        if confirmation.strip() != RESET_CONFIRMATION:
            raise ValidationError(f"Za reset upišite reč {RESET_CONFIRMATION} (velikim slovima).")
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id, action="program.reset",
                         object_type="instalacija", object_id=None, details={})

    def authorize_update(self, ctx: AuthContext, from_version: str, to_version: str) -> None:
        ctx.require(Action.MANAGE_ORG)
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id,
                         action="program.nadogradnja", object_type="instalacija", object_id=None,
                         details={"sa": from_version[:40], "na": to_version[:40]})
