"""Podešavanja programa, praznici, pregled zakonskih pravila i obaveštenja (podsetnici)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.orm import Session

from reklamacije.core.complaints.status import FINAL
from reklamacije.core.complaints.video import HEIGHTS
from reklamacije.core.errors import NotFound, PermissionDenied, ValidationError
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit, deadlines
from reklamacije.core.services.base import ServiceBase, meta_key
from reklamacije.core.wire import ADDED
from reklamacije.infrastructure.database.models import (
    AppMeta, Complaint, Holiday, LegalRule, Notification, NotificationRead,
)


RULES_CHANGED_KEY = "pravila_rokova_promenjena"  # upisuje migracija 0011 / s0013


@dataclass(frozen=True)
class SettingDef:
    key: str
    label: str
    default: int
    minimum: int
    maximum: int
    choices: tuple[int, ...] = field(default=(), metadata=ADDED)  # samo ove vrednosti (izbor iz liste)


SETTINGS: dict[str, SettingDef] = {d.key: d for d in (
    SettingDef(deadlines.REMINDER_KEY, "Podsetnik pre isteka roka (dana)", deadlines.DEFAULT_DAYS_BEFORE, 0, 30),
    SettingDef("zakljucavanje_minuta", "Zaključavanje posle neaktivnosti (minuta)", 10, 1, 120),
    SettingDef("auto_kopija_sati", "Automatska rezervna kopija na svakih (sati, 0 = isključeno)", 24, 0, 720),
    SettingDef("auto_kopija_broj", "Broj automatskih rezervnih kopija koje se čuvaju", 10, 1, 100),
    SettingDef("lozinka_min_znakova", "Najmanja dužina lozinke (1 = bilo koja lozinka)", 1, 1, 30),
    SettingDef("fotografije_px", "Smanjivanje fotografija – duža strana (piksela, 0 = bez smanjivanja)", 1600, 0, 8000),
    SettingDef("snimci_visina", "Video snimci – rezolucija posle kompresije na serveru", 1080, 720, 1080, tuple(HEIGHTS)),
)}
VIDEO_HEIGHT_KEY = "snimci_visina"  # ADR-061
PHOTO_MAX_KEY = "fotografije_px"  # ADR-033
PASSWORD_MIN_KEY = "lozinka_min_znakova"
SESSION_TIMEOUT_KEY = "zakljucavanje_minuta"
AUTO_BACKUP_KEY = "auto_kopija_sati"
AUTO_BACKUP_KEEP_KEY = "auto_kopija_broj"  # ADR-034
LAST_AUTO_BACKUP_KEY = "poslednja_auto_kopija"
LAST_ATTACHMENT_CHECK_KEY = "poslednja_provera_priloga"  # godina i sedmica


def _read_by(user_id: uuid.UUID) -> ColumnElement[bool]:
    return and_(NotificationRead.user_id == user_id, NotificationRead.complaint_id == Notification.complaint_id,
                NotificationRead.kind == Notification.kind, NotificationRead.remind_on == Notification.remind_on)


def _group(kind: str) -> str:
    """odgovor_uskoro -> odgovor; prijem -> prijem."""
    return kind.split("_", 1)[0]


def _get(s: Session, key: str) -> str | None:
    row = s.get(AppMeta, meta_key(s, key))
    return row.value if row else None


def password_min_length(s: Session) -> int:
    """Pravilo lozinke koje je izabrao administrator (ADR-025)."""
    d = SETTINGS[PASSWORD_MIN_KEY]
    try:
        value = int(_get(s, PASSWORD_MIN_KEY) or d.default)
    except ValueError:
        value = d.default
    return min(max(value, d.minimum), d.maximum)


class SettingsService(ServiceBase):
    def _admin(self, ctx: AuthContext) -> uuid.UUID:
        if ctx.tenant_id is None or not ctx.can(Action.MANAGE_ORG):
            raise PermissionDenied("Podešavanja menja administrator firme.")
        return ctx.tenant_id

    # ---------------------------------------------------------------- brojčana podešavanja
    def get_int(self, key: str) -> int:
        d = SETTINGS[key]
        with self.store.session() as s:
            raw = _get(s, key)
        try:
            value = int(raw) if raw is not None else d.default
        except ValueError:
            value = d.default
        if d.choices and value not in d.choices:
            return d.default
        return min(max(value, d.minimum), d.maximum)

    def set_int(self, ctx: AuthContext, key: str, value: int) -> None:
        tid = self._admin(ctx)
        d = SETTINGS[key]
        if not d.minimum <= value <= d.maximum:
            raise ValidationError(f"{d.label}: dozvoljeno je od {d.minimum} do {d.maximum}.")
        if d.choices and value not in d.choices:
            raise ValidationError(f"{d.label}: izaberite jednu od ponuđenih vrednosti.")
        with self.store.session() as s, s.begin():
            mk = meta_key(s, key, tid)
            row = s.get(AppMeta, mk)
            if row is None:
                s.add(AppMeta(key=mk, value=str(value)))
            else:
                row.value = str(value)
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="podesavanje.izmenjeno",
                         object_type="setting", object_id=key, details={"vrednost": value})
            if key == deadlines.REMINDER_KEY:
                self._recompute_open(s, tid)

    def get_text(self, key: str) -> str | None:
        with self.store.session() as s:
            return _get(s, key)

    def set_system_text(self, key: str, value: str) -> None:
        """Tehnička vrednost koju upisuje sam program (npr. vreme poslednje kopije)."""
        with self.store.session() as s, s.begin():
            mk = meta_key(s, key)
            row = s.get(AppMeta, mk)
            if row is None:
                s.add(AppMeta(key=mk, value=value[:255]))
            else:
                row.value = value[:255]

    def _recompute_open(self, s: Session, tid: uuid.UUID | None) -> int:
        """Rokovi otvorenih reklamacija firme; ``None`` – svih firmi (praznici na serveru)."""
        q = select(Complaint).where(Complaint.status.not_in([f.value for f in FINAL]))
        if tid is not None:
            q = q.where(Complaint.tenant_id == tid)
        n = 0
        for c in s.scalars(q):
            deadlines.recompute(s, c)
            n += 1
        return n

    def add_state_holidays(self, today: date) -> int:
        """Zakonski neradni praznici tekuće i sledeće godine (ADR-058), jednom po godini: dan koji neko posle ukloni ne
        vraća se. Samo tamo gde su podaci izvorni, kao ``apply_changed_rules``. Vraća broj dodatih."""
        from reklamacije.core.deadlines.holidays import state_holidays

        n = 0
        with self.store.session() as s, s.begin():
            for year in (today.year, today.year + 1):
                if s.get(AppMeta, f"praznici_{year}") is not None:
                    continue
                for day, name in state_holidays(year).items():
                    if s.get(Holiday, day) is None:
                        s.add(Holiday(day=day, name=name[:100]))
                        n += 1
                s.add(AppMeta(key=f"praznici_{year}", value="1"))
            if n:
                s.flush()
                audit.record(s, self.clock(), user_id=None, tenant_id=None, action="praznik.dodat",
                             object_type="holiday", object_id=None, details={"broj": n})
                self._recompute_open(s, None)
        return n

    def apply_changed_rules(self) -> int:
        """Posle nadogradnje koja je promenila zakonska pravila (migracija ostavlja oznaku) preračunava rokove
        otvorenih reklamacija svih firmi. Poziva se samo tamo gde su podaci izvorni – u lokalnom radu i na serveru,
        nikad nad kopijom sa servera. Vraća broj preračunatih."""
        with self.store.session() as s, s.begin():
            flag = s.get(AppMeta, RULES_CHANGED_KEY)
            if flag is None:
                return 0
            n = self._recompute_open(s, None)
            s.delete(flag)
            return n

    # ---------------------------------------------------------------- praznici
    def list_holidays(self, year: int | None = None) -> list[Holiday]:
        with self.store.session() as s:
            q = select(Holiday).order_by(Holiday.day)
            if year is not None:
                q = q.where(Holiday.day >= date(year, 1, 1), Holiday.day <= date(year, 12, 31))
            return list(s.scalars(q))

    def _holiday_editor(self, ctx: AuthContext) -> uuid.UUID | None:
        """Ko menja praznike. Lokalno: administrator firme. Na serveru (ADR-029) su praznici zajednički
        za sve firme i vodi ih vlasnik platforme; rokovi se tada preračunavaju u svim firmama (None)."""
        with self.store.session() as s:
            server = s.get_bind().dialect.name == "postgresql"
        if not server:
            return self._admin(ctx)
        if not ctx.is_platform_owner:
            raise PermissionDenied("Na serveru praznike vodi vlasnik platforme, zajedno za sve firme.")
        return None

    def add_holiday(self, ctx: AuthContext, day: date, name: str) -> None:
        tid = self._holiday_editor(ctx)
        if not name.strip():
            raise ValidationError("Naziv praznika je obavezan.")
        with self.store.session() as s, s.begin():
            if s.get(Holiday, day) is not None:
                raise ValidationError(f"Za {day:%d.%m.%Y} već postoji unet praznik.")
            s.add(Holiday(day=day, name=name.strip()[:100]))
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="praznik.dodat",
                         object_type="holiday", object_id=day.isoformat())
            self._recompute_open(s, tid)

    def remove_holiday(self, ctx: AuthContext, day: date) -> None:
        tid = self._holiday_editor(ctx)
        with self.store.session() as s, s.begin():
            h = s.get(Holiday, day)
            if h is None:
                raise NotFound("Praznik nije pronađen.")
            s.delete(h)
            s.flush()
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=tid, action="praznik.uklonjen",
                         object_type="holiday", object_id=day.isoformat())
            self._recompute_open(s, tid)

    # ---------------------------------------------------------------- zakonska pravila (samo pregled, ADR-019)
    def legal_rules(self) -> list[LegalRule]:
        with self.store.session() as s:
            return list(s.scalars(select(LegalRule).order_by(LegalRule.valid_from.desc(), LegalRule.kind,
                                                             LegalRule.code)))

    # ---------------------------------------------------------------- obaveštenja
    def notifications(self, ctx: AuthContext, today: date, limit: int = 200) -> list[Notification]:
        """Aktivni podsetnici (dospeli, koje ovaj korisnik nije pročitao) za reklamacije koje sme da vidi."""
        if ctx.tenant_id is None or not ctx.can_any(Action.VIEW, now=self.clock()):
            return []
        q = (select(Notification).join(Complaint, Complaint.id == Notification.complaint_id)
             .outerjoin(NotificationRead, _read_by(ctx.user_id))
             .where(Notification.tenant_id == ctx.tenant_id, Notification.remind_on <= today,
                    NotificationRead.id.is_(None), Complaint.status.not_in([f.value for f in FINAL])))
        if ctx.scopes:
            conds = []
            for sc in ctx.scopes:
                parts = [c for c in (
                    Complaint.business_entity_id == sc.business_entity_id if sc.business_entity_id else None,
                    Complaint.store_id == sc.store_id if sc.store_id else None,
                    Complaint.module == sc.module if sc.module else None) if c is not None]
                conds.append(and_(*parts) if parts else Complaint.id.is_not(None))
            q = q.where(or_(*conds))
        with self.store.session() as s:
            rows = list(s.scalars(q.order_by(Notification.remind_on.desc())))
        # Za svaki rok reklamacije prikazuje se samo najnoviji podsetnik (npr. „istekao“ umesto
        # ranijeg „uskoro“); „primljena“ samo na dan prijema.
        latest: dict[tuple[uuid.UUID, str], Notification] = {}
        for n in rows:
            group = _group(n.kind)
            if group == "prijem" and n.remind_on != today:
                continue
            latest.setdefault((n.complaint_id, group), n)
        return sorted(latest.values(), key=lambda n: (n.due_date, n.remind_on))[:limit]

    def mark_read(self, ctx: AuthContext, notification_id: uuid.UUID) -> None:
        if ctx.tenant_id is None or not ctx.can_any(Action.VIEW, now=self.clock()):
            raise PermissionDenied("Nemate pristup podacima ove firme.")
        with self.store.session() as s, s.begin():
            n = s.get(Notification, notification_id, with_for_update=True)  # isti nalog na dva uređaja u isto vreme
            c = s.get(Complaint, n.complaint_id) if n is not None else None
            if (n is None or c is None or n.tenant_id != ctx.tenant_id
                    or not ctx.can(Action.VIEW, business_entity_id=c.business_entity_id, store_id=c.store_id,
                                   module=c.module, now=self.clock())):
                raise NotFound("Obaveštenje nije pronađeno.")
            # Pročitano važi i za ranije podsetnike istog roka (da se ne bi ponovo pojavili).
            # Važi samo za ovog korisnika – drugima obaveštenje ostaje (ADR-039).
            for other in s.scalars(select(Notification).outerjoin(NotificationRead, _read_by(ctx.user_id)).where(
                    Notification.complaint_id == n.complaint_id, NotificationRead.id.is_(None),
                    Notification.remind_on <= n.remind_on)).all():
                if _group(other.kind) == _group(n.kind):
                    s.add(NotificationRead(tenant_id=n.tenant_id, complaint_id=n.complaint_id, user_id=ctx.user_id,
                                           kind=other.kind, remind_on=other.remind_on, read_at=self.clock()))
