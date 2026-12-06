# Izveštaj – Faza 1 (tehnička provera i prototip)

## Urađeno
* Provera Python 3.13/3.14/3.15 i svih paketa za 5 arhitektura (PyPI, python.org).
* Projekat (`src/` raspored), `uv` okruženje, zaključane verzije (`pyproject.toml`, `uv.lock`).
* Minimalna wxPython aplikacija (prozor sa stanjem sistema; dugmad prave stvarni PDF,
  Excel i rezervnu kopiju).
* SQLite preko SQLAlchemy (strani ključevi, WAL), provera integriteta pri pokretanju.
* Lokacija podataka van foldera aplikacije (Windows/macOS putanje iz specifikacije).
* Backup preko SQLite Backup API-ja sa proverom i rotacijom.
* Probni PDF (latinica + ćirilica, ugrađen TTF) i Excel (DD.MM.YYYY, RSD).
* Provera slobodnog prostora na disku; logovi sa rotacijom, bez ličnih podataka.
* Probna enkripcija baze (SQLCipher) – van aplikacije.
* Portable build za macOS ARM64 i macOS Intel; CI workflow za svih 5 platformi.
* 15 pytest testova – **svi pokrenuti i prolaze** (macOS ARM64; 14 i pod x86_64/Rosetta).

## Nije urađeno / ograničenja
* Windows build-ovi (x86, x64, ARM64) nisu napravljeni ni testirani – potreban Windows
  računar ili pokretanje CI-ja.
* macOS Intel testiran samo pod Rosetta 2.
* Nema upakovanog slobodnog Unicode fonta (prototip koristi sistemski font).
* Aplikacije nisu potpisane.
* Istraživanje Zakona o zaštiti potrošača nije rađeno – deo je Faze 2 (pre modula rokova).

## Odluke koje čekaju vlasnika proizvoda
1. ADR-006 – način enkripcije priloga (predlog: zasebna SQLCipher baza priloga).
2. ADR-011 – lokalni režim prve verzije sa punim unosom (predlog) umesto "samo pregled".
3. Dozvola za preuzimanje slobodnog fonta (DejaVu Sans ili Noto Sans) radi pakovanja u
   aplikaciju.

## Plan Faze 2 – baza i poslovna logika
1. Istraživanje propisa (PIS, Zakon o zaštiti potrošača – rokovi, evidencija, produženja);
   dokument `docs/legal/` sa citiranim članovima i označenim nejasnoćama za pravnu proveru.
2. Alembic početna migracija; modeli: tenants, users, roles/permissions, business_entities,
   stores, customers, suppliers, products, complaints (+items, status_history, documents,
   deadlines), numbering_sequences, legal_rules, holidays, notifications, audit_logs,
   sync_state, pending_changes; licences/subscriptions/devices samo kao šema.
3. Servisi: tenant izolacija, ovlašćenja (uključujući Platform Owner), numeracija po
   prodavnici/pravnom licu (transakciono, bez ponovne upotrebe brojeva), statusi sa dozvoljenim
   prelazima i istorijom, kalkulator rokova iz `legal_rules` (kalendarski/radni dani, praznici),
   snimak podataka prodavnice u reklamaciji, append-only audit.
4. Enkripcija baze i priloga (po odluci ADR-006), lokalni vlasnički nalog i zaključavanje.
5. Backup/restore uključujući priloge; oporavak od oštećene baze; backup pre migracije.
6. Testovi za svaku stavku (lista iz specifikacije, tačke 1–14, 17–18, 21–22).
