"""Izveštaji i evidencija reklamacija (spec §14, ADR-022).

Izveštaji poštuju isti opseg kao pretraga (firma, pravno lice, prodavnica, B2B/B2C) i traže
pravo izvoza (rukovodilac, administrator firme). Svaki izvoz (PDF, Excel, štampa) beleži se u auditu.
Stornirane reklamacije ne ulaze u zbirne pokazatelje, ali su u izveštaju po statusu i u evidenciji.
"""

from __future__ import annotations

import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select

from reklamacije.core.complaints.enums import ConsumerRequest, DeliveryMethod, Module
from reklamacije.core.complaints.labels import DEADLINE_LABELS, DELIVERY_LABELS, REQUEST_LABELS, label
from reklamacije.core.complaints.status import FINAL, LABELS, Status
from reklamacije.core.documents.model import Document, Party
from reklamacije.core.documents.templates import issuer_party
from reklamacije.core.errors import PermissionDenied, ValidationError
from reklamacije.core.reports.model import (
    KIND_DATE, KIND_DEC, KIND_INT, KIND_PCT, Cell, Column, Report, in_script_report, to_document,
)
from reklamacije.core.script import Raw
from reklamacije.core.security.permissions import Action, AuthContext
from reklamacije.core.services import audit
from reklamacije.core.services.base import Clock, ServiceBase, Store, utc_clock
from reklamacije.core.services.complaints import SNAP_ENTITY, ComplaintService
from reklamacije.core.text import local_time, natural_key
from reklamacije.core.wire import ADDED
from reklamacije.infrastructure.database.models import (
    BusinessEntity, Complaint, ComplaintDeadline, ComplaintItem, User,
)
from reklamacije.infrastructure.database.models import Store as StoreModel

REPORTS: dict[str, str] = {
    "period": "Reklamacije po periodu (mesečno)",
    "prodavnica": "Reklamacije po prodavnici",
    "artikal": "Reklamacije po artiklu",
    "kupac": "Reklamacije po kupcu",
    "status": "Reklamacije po statusu",
    "odluke": "Prihvaćene i odbijene reklamacije",
    "rokovi": "Istekli rokovi",
    "vreme": "Prosečno vreme rešavanja",
    "zaposleni": "Reklamacije po zaposlenom",
    "godine": "Poređenje poslovnih godina",
    "evidencija": "Evidencija reklamacija",
}
MAX_PERIOD_DAYS = 3 * 366 + 1  # najviše tri godine u jednom izveštaju (veličina PDF-a)
MONTHS = ("januar", "februar", "mart", "april", "maj", "jun", "jul", "avgust", "septembar", "oktobar",
          "novembar", "decembar")
MAX_NAMES = 6  # toliko naziva prodavnica staje u podnaslov; duži spisak ide u napomenu ispod tabele
DECIDED = {"prihvacena": "Prihvaćene", "delimicno": "Delimično prihvaćene", "odbijena": "Odbijene"}


@dataclass(frozen=True)
class ReportFilter:
    business_entity_id: uuid.UUID
    module: Module
    date_from: date
    date_to: date
    store_id: uuid.UUID | None = None
    # više izabranih prodavnica (ADR-049); šalje se samo kroz ``build_selected`` – stariji server bi polje preskočio
    store_ids: tuple[uuid.UUID, ...] = field(default=(), metadata=ADDED)


@dataclass
class _Row:
    """Reklamacija u izveštaju – samo kolone koje izveštaji koriste."""

    id: uuid.UUID
    number: str
    status: str
    received_at: datetime
    decision: str | None
    resolved_at: date | None
    store: str
    customer: str
    created_by: uuid.UUID | None

    @property
    def counted(self) -> bool:
        return self.status != Status.STORNIRANA.value

    @property
    def days(self) -> int | None:
        return (self.resolved_at - self.received_at.date()).days if self.resolved_at else None


def _avg(values: Iterable[int | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


def _pct(part: int, total: int) -> float:
    return 100.0 * part / total if total else 0.0


GROUP_COLUMNS = (Column("Ukupno", KIND_INT, 0.8), Column("Prihvaćene", KIND_INT, 0.9),
                 Column("Delimično", KIND_INT, 0.9), Column("Odbijene", KIND_INT, 0.8),
                 Column("Rešene", KIND_INT, 0.8), Column("U toku", KIND_INT, 0.8),
                 Column("Prosečno dana do rešenja", KIND_DEC, 1.2))


def _group_values(rows: list[_Row]) -> tuple[Cell, ...]:
    n = len(rows)
    dec = defaultdict(int)
    for r in rows:
        if r.decision:
            dec[r.decision] += 1
    resolved = sum(1 for r in rows if r.resolved_at)
    open_ = sum(1 for r in rows if not r.resolved_at and Status(r.status) not in FINAL)
    return (n, dec["prihvacena"], dec["delimicno"], dec["odbijena"], resolved, open_,
            _avg(r.days for r in rows))


def _extension(c: Complaint) -> str:
    """Podaci o produženju koje evidencija mora da sadrži (čl. 63): novi rok, saglasnost i razlog."""
    if c.extension_until is None:
        return ""
    consent = f", saglasnost {c.extension_consent_at:%d.%m.%Y}" if c.extension_consent_at else ""
    return f"do {c.extension_until:%d.%m.%Y}{consent}: {c.extension_reason.strip()}".rstrip(": ")


class ReportService(ServiceBase):
    def __init__(self, store: Store, clock: Clock = utc_clock) -> None:
        super().__init__(store, clock)
        self.complaints = ComplaintService(store, clock)

    @staticmethod
    def kinds(module: Module) -> dict[str, str]:
        out = dict(REPORTS)
        if module is Module.B2B:
            out.pop("prodavnica")
            out["kupac"] = "Reklamacije po poslovnom partneru"
        return out

    # ---------------------------------------------------------------- prava
    @staticmethod
    def _require_export(ctx: AuthContext, f: ReportFilter) -> None:
        kw = {"business_entity_id": f.business_entity_id, "module": f.module.value}
        if f.store_ids:
            if all(ctx.can(Action.EXPORT, store_id=i, **kw) for i in f.store_ids):  # type: ignore[arg-type]
                return
            raise PermissionDenied("Nemate pravo na izveštaje za sve izabrane prodavnice.")
        if ctx.can(Action.EXPORT, store_id=f.store_id, **kw):  # type: ignore[arg-type]
            return
        # „sve prodavnice“ za korisnika ograničenog na prodavnice: podaci se ionako filtriraju opsegom
        if (f.store_id is None and Action.EXPORT in ctx.allowed
                and any((not s.business_entity_id or s.business_entity_id == f.business_entity_id)
                        and (not s.module or s.module == f.module.value) for s in ctx.scopes)):
            return
        raise PermissionDenied("Nemate pravo na izveštaje.")

    # ---------------------------------------------------------------- podaci
    def _base(self, ctx: AuthContext, f: ReportFilter, *, period: bool = True):  # noqa: ANN202
        q = self.complaints.scoped(ctx, select(Complaint)).where(
            Complaint.business_entity_id == f.business_entity_id, Complaint.module == f.module.value,
            Complaint.deleted_at.is_(None))
        if f.store_id:
            q = q.where(Complaint.store_id == f.store_id)
        if f.store_ids:
            q = q.where(Complaint.store_id.in_(f.store_ids))
        if period:
            q = q.where(Complaint.received_at >= datetime.combine(f.date_from, datetime.min.time()),
                        Complaint.received_at < datetime.combine(f.date_to + timedelta(days=1),
                                                                 datetime.min.time()))
        return q

    def _rows(self, ctx: AuthContext, f: ReportFilter, *, period: bool = True) -> list[_Row]:
        q = self._base(ctx, f, period=period).with_only_columns(
            Complaint.id, Complaint.number_display, Complaint.status, Complaint.received_at,
            Complaint.decision, Complaint.resolved_at, Complaint.store_id, Complaint.customer_snapshot,
            Complaint.created_by).order_by(Complaint.received_at, Complaint.number)
        with self.store.session() as s:
            # sadašnji naziv: preimenovana prodavnica je i dalje jedna, a dve istog naziva se razlikuju po oznaci i adresi
            stores = s.execute(select(StoreModel.id, StoreModel.name, StoreModel.code, StoreModel.city, StoreModel.address)
                               .where(StoreModel.tenant_id == ctx.tenant_id,
                                      StoreModel.business_entity_id == f.business_entity_id)).all()
            count = Counter(x.name for x in stores)
            names = {x.id: x.name if count[x.name] == 1 or not any(x[2:]) else f"{x.name} ({', '.join(filter(None, x[2:]))})"
                     for x in stores}
            return [_Row(i, n, st, rec, dec, res, names.get(sid, ""), str((cs or {}).get("name", "")), cb)
                    for i, n, st, rec, dec, res, sid, cs, cb in s.execute(q)]

    # ---------------------------------------------------------------- izveštaji
    def build_selected(self, ctx: AuthContext, kind: str, f: ReportFilter) -> Report:
        """Izveštaj za više izabranih prodavnica. Zasebna radnja: server koji je ne zna odbija zahtev, umesto da
        tiho vrati podatke svih prodavnica (ADR-049)."""
        if f.module is not Module.B2C or f.store_id or not f.store_ids:
            raise ValidationError("Izaberite bar jednu prodavnicu.")
        return self.build(ctx, kind, f)

    def build(self, ctx: AuthContext, kind: str, f: ReportFilter) -> Report:
        if kind not in self.kinds(f.module):
            raise ValidationError("Nepoznata vrsta izveštaja.")
        if f.date_to < f.date_from:
            raise ValidationError("Datum „do“ ne može biti pre datuma „od“.")
        if (f.date_to - f.date_from).days > MAX_PERIOD_DAYS:
            raise ValidationError("Period izveštaja može biti najviše tri godine.")
        self._require_export(ctx, f)
        builder: Callable[[AuthContext, ReportFilter], Report] = getattr(self, f"_r_{kind}")
        rep = builder(ctx, f)
        title = self.kinds(f.module)[kind]
        scope = "B2C – maloprodaja" if f.module is Module.B2C else "B2B – veleprodaja"
        store, store_notes = self._store_scope(ctx, f)
        period = (f"Stanje na dan {self.today():%d.%m.%Y}" if kind == "rokovi"
                  else f"Period: {f.date_from:%d.%m.%Y} – {f.date_to:%d.%m.%Y}")
        sub = " · ".join(x for x in (period, scope, store) if x)
        name = f"{kind}-{f.date_from:%Y%m%d}-{f.date_to:%Y%m%d}" if kind != "rokovi" else f"rokovi-{self.today():%Y%m%d}"
        return Report(kind=kind, title=title, subtitle=sub, columns=rep.columns, rows=rep.rows, totals=rep.totals,
                      notes=(*store_notes, *rep.notes), landscape=rep.landscape, filename=name, summary=rep.summary)

    def _store_scope(self, ctx: AuthContext, f: ReportFilter) -> tuple[str, tuple[str, ...]]:
        """Koje su prodavnice u izveštaju: tekst za podnaslov i, za duži spisak, napomena sa nazivima."""
        if f.module is Module.B2B:
            return "", ()
        with self.store.session() as s:
            stores = sorted(s.execute(select(StoreModel.id, StoreModel.name).where(
                StoreModel.tenant_id == ctx.tenant_id, StoreModel.business_entity_id == f.business_entity_id)).all(),
                key=lambda x: natural_key(x[1]))
        mine = [(i, n) for i, n in stores if ctx.can(Action.EXPORT, business_entity_id=f.business_entity_id,
                                                     store_id=i, module=f.module.value)]
        chosen = {f.store_id} if f.store_id else set(f.store_ids) or {i for i, _n in mine}
        names = [n for i, n in mine if i in chosen]
        if len(names) == len(stores) or not names:
            return "Sve prodavnice", ()
        if len(names) == 1:
            return f"Prodavnica: {names[0]}", ()
        rest = [n for i, n in mine if i not in chosen]
        if rest and len(rest) < len(names) and len(rest) <= MAX_NAMES and len(mine) == len(stores):
            return f"Sve prodavnice osim: {', '.join(rest)}", ()
        if len(names) <= MAX_NAMES:
            return f"Prodavnice: {', '.join(names)}", ()
        return f"Prodavnice: {len(names)} od {len(stores)}", (f"Prodavnice u izveštaju: {', '.join(names)}.",)

    def _grouped(self, rows: list[_Row], key: Callable[[_Row], str], first: Column,
                 order: Callable[[str], Any] | None = None) -> Report:
        rows = [r for r in rows if r.counted]
        groups: dict[str, list[_Row]] = defaultdict(list)
        for r in rows:
            groups[key(r) or "—"].append(r)
        keys = sorted(groups, key=order) if order else sorted(groups, key=lambda k: (-len(groups[k]), k))
        return Report(kind="", title="", subtitle="", columns=(first, *GROUP_COLUMNS),
                      rows=tuple((k, *_group_values(groups[k])) for k in keys),
                      totals=("Ukupno", *_group_values(rows)) if rows else None,
                      notes=("Stornirane reklamacije nisu uključene. „Rešene“ – evidentiran datum rešavanja.",))

    def _r_period(self, ctx: AuthContext, f: ReportFilter) -> Report:
        return self._grouped(self._rows(ctx, f), lambda r: f"{r.received_at:%Y-%m}",
                             Column("Mesec", width=1.3), order=lambda k: k)

    def _r_prodavnica(self, ctx: AuthContext, f: ReportFilter) -> Report:
        return self._grouped(self._rows(ctx, f), lambda r: r.store, Column("Prodavnica", width=2.2))

    def _r_kupac(self, ctx: AuthContext, f: ReportFilter) -> Report:
        title = "Potrošač" if f.module is Module.B2C else "Poslovni partner"
        return self._grouped(self._rows(ctx, f), lambda r: r.customer, Column(title, width=2.2))

    def _r_zaposleni(self, ctx: AuthContext, f: ReportFilter) -> Report:
        rows = self._rows(ctx, f)
        with self.store.session() as s:
            names = dict(s.execute(select(User.id, User.display_name).where(
                User.id.in_({r.created_by for r in rows if r.created_by}))).all())
        rep = self._grouped(rows, lambda r: str(names.get(r.created_by, "")) if r.created_by else "",
                            Column("Primio reklamaciju", width=2.2))
        return Report(**{**rep.__dict__, "notes": ("Zaposleni koji je evidentirao prijem reklamacije.", *rep.notes)})

    def _r_vreme(self, ctx: AuthContext, f: ReportFilter) -> Report:
        rows = [r for r in self._rows(ctx, f) if r.counted and r.days is not None]
        by: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            by[r.store if f.module is Module.B2C else f"{r.received_at:%Y-%m}"].append(r.days or 0)
        first = Column("Prodavnica" if f.module is Module.B2C else "Mesec prijema", width=2.2)
        cols = (first, Column("Rešeno reklamacija", KIND_INT), Column("Prosečno dana", KIND_DEC),
                Column("Najkraće", KIND_INT), Column("Najduže", KIND_INT))
        out = tuple((k, len(v), sum(v) / len(v), min(v), max(v)) for k, v in sorted(by.items()))
        allv = [r.days or 0 for r in rows]
        totals = ("Ukupno", len(allv), sum(allv) / len(allv), min(allv), max(allv)) if allv else None
        return Report(kind="", title="", subtitle="", columns=cols, rows=out, totals=totals,
                      notes=("Kalendarski dani od prijema do evidentiranog datuma rešavanja.",))

    def _r_status(self, ctx: AuthContext, f: ReportFilter) -> Report:
        rows = self._rows(ctx, f)
        count: dict[str, int] = defaultdict(int)
        for r in rows:
            count[r.status] += 1
        order = list(Status)
        out = tuple((LABELS.get(st, st.value), count[st.value], _pct(count[st.value], len(rows)))
                    for st in order if count[st.value])
        return Report(kind="", title="", subtitle="",
                      columns=(Column("Status", width=2.5), Column("Broj", KIND_INT), Column("Udeo", KIND_PCT)),
                      rows=out, totals=("Ukupno", len(rows), 100.0 if rows else 0.0))

    def _r_odluke(self, ctx: AuthContext, f: ReportFilter) -> Report:
        rows = [r for r in self._rows(ctx, f) if r.counted]
        decided = [r for r in rows if r.decision]
        counts = {code: sum(1 for r in decided if r.decision == code) for code in DECIDED}
        out = tuple((title, counts[code], _pct(counts[code], len(decided))) for code, title in DECIDED.items())
        return Report(kind="", title="", subtitle="",
                      columns=(Column("Odluka", width=2.5), Column("Broj", KIND_INT), Column("Udeo u odlukama", KIND_PCT)),
                      rows=out, totals=("Ukupno sa odlukom", len(decided), 100.0 if decided else 0.0),
                      summary=(("Primljeno", str(len(rows))), ("Bez odluke", str(len(rows) - len(decided)))),
                      notes=("Odluka iz odgovora na reklamaciju. Stornirane reklamacije nisu uključene.",))

    def _r_artikal(self, ctx: AuthContext, f: ReportFilter) -> Report:
        decisions = {r.id: r.decision for r in self._rows(ctx, f) if r.counted}
        sub = self._base(ctx, f).with_only_columns(Complaint.id).where(
            Complaint.status != Status.STORNIRANA.value)
        q = select(ComplaintItem.complaint_id, ComplaintItem.name, ComplaintItem.code,
                   ComplaintItem.quantity).where(ComplaintItem.complaint_id.in_(sub),
                                                 ComplaintItem.deleted_at.is_(None))
        agg: dict[tuple[str, str], tuple[set[uuid.UUID], list[Any]]] = {}
        with self.store.session() as s:
            for cid, name, code, qty in s.execute(q):
                ids, quantities = agg.setdefault((name.strip(), (code or "").strip()), (set(), []))
                ids.add(cid)
                quantities.append(qty)

        def values(ids: set[uuid.UUID], quantities: list[Any]) -> tuple[Cell, ...]:
            got = [decisions.get(i) for i in ids]
            counts = [got.count(code) for code in DECIDED]
            decided = sum(counts)
            justified = _pct(counts[0] + counts[1], decided) if decided else None
            return (len(ids), float(sum(quantities)), *counts, len(ids) - decided, justified)

        keys = sorted(agg, key=lambda k: (-len(agg[k][0]), k))
        everything: set[uuid.UUID] = set().union(*(ids for ids, _q in agg.values()))
        totals = (("Ukupno", "", *values(everything, [x for _i, qs in agg.values() for x in qs])) if agg else None)
        return Report(kind="", title="", subtitle="",
                      columns=(Column("Artikal", width=2.6), Column("Šifra", width=1.1),
                               Column("Reklamacija", KIND_INT, 1.1), Column("Količina", KIND_DEC, 0.9),
                               Column("Prihvaćene", KIND_INT), Column("Delimično", KIND_INT),
                               Column("Odbijene", KIND_INT, 0.9), Column("Bez odluke", KIND_INT, 0.8),
                               Column("Opravdane", KIND_PCT)),
                      rows=tuple((k[0], Raw(k[1]), *values(*agg[k])) for k in keys), totals=totals, landscape=True,
                      notes=("Artikli su poređani od najviše reklamiranog. Stornirane reklamacije nisu uključene.",
                             "„Opravdane“ – udeo prihvaćenih i delimično prihvaćenih među reklamacijama sa odlukom.",
                             "Odluka važi za celu reklamaciju. Reklamacija sa više artikala broji se kod svakog od njih, "
                             "a u redu „Ukupno“ jednom."))

    def _r_rokovi(self, ctx: AuthContext, f: ReportFilter) -> Report:
        today = self.today()
        sub = self._base(ctx, f, period=False).with_only_columns(Complaint.id).where(
            Complaint.status.not_in([st.value for st in FINAL]))
        q = (select(Complaint.number_display, Complaint.received_at, Complaint.customer_snapshot,
                    Complaint.store_snapshot, ComplaintDeadline.kind, ComplaintDeadline.due_date, Complaint.status)
             .join(ComplaintDeadline, ComplaintDeadline.complaint_id == Complaint.id)
             .where(Complaint.id.in_(sub), ComplaintDeadline.fulfilled_at.is_(None),
                    ComplaintDeadline.kind.in_(["odgovor", "resavanje"]), ComplaintDeadline.due_date < today)
             .order_by(ComplaintDeadline.due_date, Complaint.number))
        with self.store.session() as s:
            data = list(s.execute(q))
        b2c = f.module is Module.B2C
        cols = [Column("Broj", width=0.9), Column("Primljena", KIND_DATE, 1.0),
                Column("Potrošač" if b2c else "Partner", width=1.8)]
        if b2c:
            cols.append(Column("Prodavnica", width=1.5))
        cols += [Column("Rok", width=1.4), Column("Ističe", KIND_DATE, 1.0),
                 Column("Kasni dana", KIND_INT, 0.8), Column("Status", width=1.4)]
        rows = []
        for num, rec, cust, store, kind, due, st in data:
            row: list[Cell] = [Raw(num), rec.date(), str((cust or {}).get("name", ""))]
            if b2c:
                row.append(str((store or {}).get("name", "")))
            row += [DEADLINE_LABELS.get(kind, kind), due, (today - due).days, LABELS.get(Status(st), st)]
            rows.append(tuple(row))
        return Report(kind="", title="", subtitle="", columns=tuple(cols), rows=tuple(rows),
                      landscape=True, summary=(("Isteklih rokova", str(len(rows))),),
                      notes=("Neispunjeni rokovi za odgovor i rešavanje kod reklamacija koje nisu zatvorene "
                             "ni stornirane, bez obzira na datum prijema.",))

    def _r_godine(self, ctx: AuthContext, f: ReportFilter) -> Report:
        years = list(range(min(f.date_from.year, f.date_to.year - 1), f.date_to.year + 1))
        wide = replace(f, date_from=date(years[0], 1, 1), date_to=date(years[-1], 12, 31))
        counts: dict[tuple[int, int], int] = defaultdict(int)
        for r in self._rows(ctx, wide):
            if r.counted:
                counts[(r.received_at.year, r.received_at.month)] += 1
        cols = (Column("Mesec", width=1.4), *(Column(str(y), KIND_INT) for y in years))
        rows = tuple((MONTHS[m - 1], *(counts[(y, m)] for y in years)) for m in range(1, 13))
        totals = ("Ukupno", *(sum(counts[(y, m)] for m in range(1, 13)) for y in years))
        notes = ["Broj primljenih reklamacija po mesecu prijema. Stornirane nisu uključene."]
        if len(years) >= 2 and totals[-2]:
            prev, cur = totals[-2], totals[-1]
            assert isinstance(prev, int) and isinstance(cur, int)
            notes.append(f"{years[-1]} u odnosu na {years[-2]}: {_pct(cur - prev, prev):+.1f} %".replace(".", ","))
        return Report(kind="", title="", subtitle="", columns=cols, rows=rows, totals=totals, notes=tuple(notes))

    def _r_evidencija(self, ctx: AuthContext, f: ReportFilter) -> Report:
        q = self._base(ctx, f).order_by(Complaint.received_at, Complaint.number)
        with self.store.session() as s:
            cs = list(s.scalars(q))
            items: dict[uuid.UUID, list[str]] = defaultdict(list)
            if cs:
                for cid, name in s.execute(select(ComplaintItem.complaint_id, ComplaintItem.name).where(
                        ComplaintItem.complaint_id.in_([c.id for c in cs]), ComplaintItem.deleted_at.is_(None))
                        .order_by(ComplaintItem.created_at)):
                    items[cid].append(name)
        b2c = f.module is Module.B2C
        all_stores = b2c and f.store_id is None
        cols = [Column("Broj", width=0.7), Column("Primljena", KIND_DATE, 1.0)]
        if all_stores:
            cols.append(Column("Prodavnica", width=1.2))
        cols += [Column("Podnosilac" if b2c else "Partner", width=1.4), Column("Roba", width=1.5),
                 Column("Opis nedostatka", width=1.6)]
        if b2c:
            cols += [Column("Zahtev", width=1.0), Column("Potvrda", KIND_DATE, 1.0)]
        cols += [Column("Odluka", width=1.0), Column("Predlog i rok", width=1.4),
                 Column("Odgovor poslat", KIND_DATE, 1.0), Column("Odgovor primljen", KIND_DATE, 1.0),
                 Column("Dostava", width=0.9)]
        if b2c:
            cols.append(Column("Izjašnjenje", width=0.95))
        cols.append(Column("Produženje roka", width=1.3))
        cols += [Column("Rešena", KIND_DATE, 1.0), Column("Način rešavanja", width=1.5), Column("Status", width=1.0)]
        rows = []
        for c in cs:
            row: list[Cell] = [Raw(c.number_display), c.received_at.date()]
            if all_stores:
                row.append(str((c.store_snapshot or {}).get("name", "")))
            row += [str((c.customer_snapshot or {}).get("name", "")), ", ".join(items[c.id]), c.defect_description.strip()]
            if b2c:
                rcpt = c.receipt_confirmation_at
                row += [label(REQUEST_LABELS, ConsumerRequest, c.consumer_request),
                        local_time(rcpt).date() if rcpt else None]
            row += [_decision_short(c.decision), c.proposed_resolution.strip(), c.response_sent_at,
                    c.response_delivered_at,
                    label(DELIVERY_LABELS, DeliveryMethod, c.response_delivery_method)]
            if b2c:
                reply = ("" if c.consumer_reply_received_at is None else
                         f"{'saglasan' if c.consumer_agreed else 'nije saglasan'} {c.consumer_reply_received_at:%d.%m.%Y}")
                row.append(reply)
            row += [_extension(c), c.resolved_at, c.resolution_method, LABELS.get(Status(c.status), c.status)]
            rows.append(tuple(row))
        note = ("Evidencija primljenih reklamacija (čl. 63 Zakona o zaštiti potrošača) za izabrani period."
                if b2c else "Evidencija primljenih reklamacija poslovnih partnera za izabrani period.")
        return Report(kind="", title="", subtitle="", columns=tuple(cols), rows=tuple(rows), landscape=True,
                      summary=(("Ukupno upisa", str(len(rows))), *_decision_summary(cs)), notes=(note,))

    # ---------------------------------------------------------------- izlaz
    def document(self, ctx: AuthContext, report: Report, f: ReportFilter) -> Document:
        issuer, logo, script = self._issuer(ctx, f.business_entity_id)
        return to_document(report, issuer, logo=logo, script=script,
                           place_date=f"{self.today():%d.%m.%Y}")

    def excel_report(self, ctx: AuthContext, report: Report, f: ReportFilter) -> tuple[Report, str]:
        """Izveštaj u pismu pravnog lica i naziv pravnog lica (zaglavlje Excel lista)."""
        issuer, _logo, script = self._issuer(ctx, f.business_entity_id)
        rep = in_script_report(report, script)
        return rep, in_script_report(Report("", issuer.title if issuer else "", "", (), ()), script).title

    def _issuer(self, ctx: AuthContext, entity_id: uuid.UUID) -> tuple[Party | None, bytes | None, str]:
        with self.store.session() as s:
            e = s.get(BusinessEntity, entity_id)
            if e is None or e.tenant_id != ctx.tenant_id:
                return None, None, "latinica"
            snap = {k: getattr(e, k) for k in SNAP_ENTITY}
            logo_ref, script = e.logo_ref, e.document_script
        logo = self.blobs.get(uuid.UUID(logo_ref)) if logo_ref else None
        return issuer_party(snap), logo, script

    def record_export(self, ctx: AuthContext, report: Report, f: ReportFilter, fmt: str) -> None:
        """Audit izvoza izveštaja (bez ličnih podataka – samo vrsta, period i format)."""
        self._require_export(ctx, f)
        with self.store.session() as s, s.begin():
            audit.record(s, self.clock(), user_id=ctx.user_id, tenant_id=ctx.tenant_id, action="izvestaj.izvezen",
                         object_type="business_entity", object_id=f.business_entity_id,
                         details={"vrsta": report.kind, "format": fmt, "od": f.date_from.isoformat(),
                                  "do": f.date_to.isoformat(), "modul": f.module.value,
                                  "prodavnica": str(f.store_id) if f.store_id else None, "redova": len(report.rows),
                                  **({"prodavnice": [str(i) for i in f.store_ids]} if f.store_ids else {})})


def _decision_summary(cs: list[Complaint]) -> tuple[tuple[str, str], ...]:
    """Koliko je prihvaćeno i odbijeno – iznad evidencije (stornirane se broje posebno)."""
    valid = [c for c in cs if c.status != Status.STORNIRANA.value]
    counts = {code: sum(1 for c in valid if c.decision == code) for code in DECIDED}
    out = [(title, str(counts[code])) for code, title in DECIDED.items()]
    out.append(("Bez odluke", str(len(valid) - sum(counts.values()))))
    if len(valid) != len(cs):
        out.append(("Stornirane", str(len(cs) - len(valid))))
    return tuple(out)


def _decision_short(value: str | None) -> str:
    return {"prihvacena": "Prihvaćena", "delimicno": "Delimično prihvaćena", "odbijena": "Odbijena"}.get(value or "", "")
