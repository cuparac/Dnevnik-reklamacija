# Dnevnik reklamacija 0.1.0 – tehnički izveštaj

Datum: 07.12.2026. Obuhvata stanje posle Faze 6 (završna provera). Detalji po fazama:
`FAZA-1…6-IZVESTAJ.md`; odluke: `ODLUKE.md` (ADR-001 – ADR-024); platforme:
`docs/installation/KOMPATIBILNOST.md`.

## 1. Šta program jeste

Desktop aplikacija (wxPython) za reklamacije u maloprodaji (B2C) i veleprodaji (B2B). Prva
verzija radi potpuno lokalno, bez servera i bez slanja podataka na internet (ADR-011). Šema je od
početka pripremljena za kasniji server (FastAPI + PostgreSQL) i mobilnu aplikaciju, ali oni
**nisu** implementirani – po specifikaciji (§19).

## 2. Arhitektura

```
src/reklamacije/core/            poslovna logika i servisi (bez wx) – ovlašćenja, rokovi, numeracija,
                                 statusi, dokumenti (model), izveštaji, izvoz/uvoz
src/reklamacije/infrastructure/  SQLCipher baza + Alembic, skladište priloga, ključevi (Keychain/DPAPI),
                                 rezervne kopije, PDF (ReportLab) i Excel (openpyxl), putanje, dijagnostika
src/reklamacije/apps/desktop/    wxPython: samo prikaz i pozivi servisa; formatiranje u presenters.py
tests/{unit,integration,platform}
installers/pyinstaller/          jedan spec, build nativno po arhitekturi, provera binarnih fajlova, licence
.github/workflows/portable.yml   Windows x86/x64/ARM64 (ručno pokretanje)
```

| Komponenta | Verzija |
|---|---|
| Python | 3.14.10 |
| wxPython | 4.3.1 |
| SQLAlchemy / Alembic | 2.1.10 / 1.20.1 |
| sqlcipher3-wheels (SQLCipher, SQLite 3.51.1) | 0.5.7 |
| ReportLab / openpyxl / pypdfium2 | 5.1.3 / 3.1.5 / 5.15.2 |
| PyInstaller / pytest / pyright | 6.22.3 / 9.2.0 / 1.1.414 |

Sve verzije su zaključane u `uv.lock`. Migracije šeme: `0001_pocetna_sema`, `0002_dokumenti`, `0003_sablon_dokumenata` (ADR-025), `0004_serijski_brojevi` (ADR-026). Nadogradnja programa iz ZIP-a: ADR-027.

## 3. Podaci, bezbednost, integritet

- **Lokacija:** `%LOCALAPPDATA%\MJ\DnevnikReklamacija` (Windows),
  `~/Library/Application Support/MJ/DnevnikReklamacija` (macOS, dozvole 700) – nikad pored
  programa; bez administratorskih prava; bez tihog premeštanja (ADR-003).
- **Šifrovanje:** glavna baza i zasebna baza priloga – SQLCipher; ključ u macOS Keychain-u /
  Windows DPAPI, odvojen od baze; ključ za oporavak se prikazuje jednom (ADR-006).
- **Multi-tenant:** svaka poslovna tabela ima `tenant_id`, složeni strani ključevi
  `(tenant_id, id)` sprečavaju mešanje firmi u samoj bazi; provera ovlašćenja u servisnom sloju.
- **Nalozi:** bez podrazumevanih lozinki i skrivenih naloga; lozinka bilo koja neprazna, najmanju
  dužinu bira administrator firme (ADR-025); scrypt heš; 5 neuspelih prijava =
  zaključavanje 15 min; zaključavanje posle neaktivnosti; vlasnik platforme nema podrazumevani
  pristup podacima firmi (ADR-008, ADR-018).
- **Audit:** append-only (trigeri zabranjuju izmenu i brisanje) + lanac heševa; bez ličnih
  podataka u audit-u i logovima.
- **Integritet:** `PRAGMA integrity_check` i provera stranih ključeva pri svakom otvaranju;
  oštećena baza se ne prepisuje – kopija u `dijagnostika/`, a od Faze 6 program odmah nudi
  vraćanje iz proverene kopije (samo administrator, ADR-024). Reklamacija se ne prijavljuje kao
  sačuvana dok podaci i prilozi nisu upisani.
- **Kopije:** SQLite Backup API (bezbedno uz WAL), kontrolni zbirovi, provera integriteta,
  rotacija automatskih, izvoz na spoljni disk, vraćanje (stari fajlovi se premeštaju, ne brišu).
  Automatski pre migracije, pre vraćanja i pre uvoza.
- **Nadogradnja:** novija šema se migrira tek posle kopije; neuspela migracija ostavlja original;
  starija verzija odbija noviju bazu; nova verzija nikad ne pravi praznu bazu preko postojeće.

## 4. Testiranje

### 4.1 Automatski testovi

| Platforma | Rezultat | Kako |
|---|---|---|
| macOS ARM64 | 140 prošlo, 2 preskočena | fizički računar (razvojni) |
| macOS Intel | 140 prošlo, 1 preskočen (pre dodavanja Windows DPAPI testa) | x86_64 Python pod Rosetta 2 |
| Windows x64 / x86 / ARM64 | 139 prošlo, 3 preskočena (CI #3, commit 74d8d28) | GitHub Actions, virtuelne mašine |

Preskočeni: Windows DPAPI na macOS-u (pokreće se samo na Windows-u – na CI-ju prošao na sve tri arhitekture), macOS Keychain (samo uz `DNEVNIK_TEST_KEYCHAIN=1`; uz tu oznaku pokrenut i prošao u Fazi 2) i na
Windows-u dva testa POSIX dozvola. pyright: 0 grešaka. Testovi zakonskih rokova imaju unapred
izračunate očekivane datume iz dokumentovanih pravila (`docs/legal/ZAKONSKI-ROKOVI.md`).

### 4.2 Obavezni testovi iz specifikacije (§20)

| # | Zahtev | Test(ovi) |
|---|---|---|
| 1 | Kreiranje firme | `test_services_phase3::test_local_installation_once`, `test_datastore::test_first_run_creates_encrypted_db_and_seeds` |
| 2 | Više prodavnica | `test_complaints::test_numbering_independent_per_store_and_b2b` (dve prodavnice), fixture `world` |
| 3 | Kreiranje reklamacije | `test_complaints::test_b2c_create_with_store_snapshot_and_legal_deadlines` |
| 4 | B2B reklamacija | `test_complaints::test_b2b_uses_contract_days_not_consumer_law` |
| 5 | B2C reklamacija | `test_complaints::test_b2c_create_with_store_snapshot_and_legal_deadlines`, `test_technical_goods_get_30_days` |
| 6 | Automatsko popunjavanje podataka prodavnice | isto kao 3 (snimak prodavnice i pravnog lica, nepromenjen posle izmene prodavnice) |
| 7 | Numeracija po prodavnici | `test_complaints::test_numbering_independent_per_store_and_b2b`, `test_numbering_format_and_no_reuse`, `test_yearly_reset_respects_manual_start` |
| 8 | Nezavisna numeracija po firmi | isto kao 7 (B2B po pravnom licu) + `test_transfer::test_merge_restores_missing_and_fixes_numbering` |
| 9 | Istovremena dodela broja | `test_complaints::test_concurrent_allocation_has_no_duplicates`, `test_rolled_back_transaction_does_not_consume_number` |
| 10 | Zakonski rokovi | `test_deadlines` (9 testova), `test_complaints::test_b2c_create…` |
| 11 | Produženje rokova | `test_deadlines::test_extension_overrides_resolution_due`, `test_complaints::test_consumer_reply_stall_and_single_extension` |
| 12 | Praznici i neradni dani | `test_deadlines::test_working_days_skip_weekend_and_holidays`, `test_shift_if_nonworking_only_when_rule_says_so`, `test_services_phase3::test_holidays_and_legal_rules` |
| 13 | Izmena statusa | `test_complaints::test_status_flow_history_and_audit`, `test_storno_requires_reason`, `test_rules::test_forbidden_transition` |
| 14 | Audit log | `test_datastore::test_audit_and_history_are_append_only`, `test_security::test_audit_chain_detects_tampering`, `test_no_personal_data_in_audit_or_logs` |
| 15 | PDF | `test_documents`, `test_documents_phase4` (8), `test_reports::test_pdf_and_excel_output` |
| 16 | Excel | `test_documents::test_excel_formats_and_cyrillic`, `test_reports::test_pdf_and_excel_output` |
| 17 | Backup i restore | `test_backup` (9, uključujući oporavak oštećene baze), `test_transfer` |
| 18 | Migracije baze | `test_datastore::test_upgrade_0001_to_head_keeps_data`, `test_failed_migration_keeps_original`, `test_newer_db_revision_is_refused` |
| 19 | Portable režim | `test_paths` (lokacija, nikad pored exe-a, neupisiva lokacija), `platform/test_smoke` |
| 20 | Očuvanje podataka posle nadogradnje | `test_upgrade_0001_to_head_keeps_data` + ručna provera 4.3 |
| 21 | Tenant izolacija | `test_security::test_tenant_isolation_in_services`, `test_composite_fk_rejects_mixing_tenants_in_db` |
| 22 | Prava pristupa | `test_security::test_roles_and_store_scope`, `test_rules::test_roles`, `test_scope_limits_store_and_module`, `test_reports::test_permissions_validation_and_audit`, `test_documents_phase4::test_read_only_can_view_but_not_issue` |

### 4.3 Ručne provere u Fazi 6
- **Nadogradnja sa verzije iz Faze 3 (commit 6fb049e) na trenutnu:** kod iz Faze 3 je napravio
  firmu, dve prodavnice, partnera, tri reklamacije (B2C u dve prodavnice, B2B) i prilog; trenutni
  kod je otvorio te podatke: migracija 0001 → 0002, kopija `pre-migracije-0001-…` napravljena,
  prijava starom lozinkom, sve 3 reklamacije i prilog čitljivi, novi dokument (Faza 4) izdat za
  staru reklamaciju, veze priloga i audit lanac ispravni. Provera na nivou servisa (isti podaci i
  isti format kao u aplikaciji), ne klikom kroz dve zamrznute verzije.
- **Oporavak oštećene baze pri pokretanju:** tok programa (`open_data` → izbor kopije → pogrešna
  lozinka odbijena → ispravna → vraćanje → baza otvorena) proveren skriptom koja simulira odgovore
  u dijalozima; dijalozi nisu klikani ručno.
- macOS ARM64 i Intel paketi ponovo napravljeni i provereni iz raspakovanog ZIP-a.
- **Vlasnik na fizičkom Windows 11 ARM64** (paket CI #3): spisak `docs/testiranje/WINDOWS-RUCNA-PROVERA.md`
  – sve celine rade (štampa i PDF, rezervne kopije, DPAPI posle ponovnog pokretanja i restarta,
  premeštanje foldera); ćirilica nije probana na Windows-u. Tražene izmene urađene po ADR-025
  (posle njih: 162 testa prošla na macOS ARM64, GUI pregledan snimcima ekrana; Windows paket sa
  izmenama još nije napravljen).

## 5. Isporuka (specifikacija §23)

| Traženo | Gde |
|---|---|
| Izvorni kod, SQLite baza, migracije, testovi | repozitorijum (`src/`, `migrations/`, `tests/`) |
| Funkcionalna desktop aplikacija | `uv run dnevnik-reklamacija` / Portable paketi |
| Portable ZIP za potvrđene platforme | macOS: `dist/`; Windows: artefakti CI-ja (14 dana; ponovo: Actions → portable) |
| Uputstvo za pokretanje, backup/restore, nadogradnju | `docs/KORISNICKO-UPUTSTVO.md` (u paketu `UPUTSTVO.txt`), odeljci 1, 8, 9 |
| Izveštaj o kompatibilnosti | `docs/installation/KOMPATIBILNOST.md` |
| Spisak poznatih ograničenja | odeljak 6 ispod |
| Dokumentacija | `README.md`, `docs/` |

## 6. Poznata ograničenja

**Testiranje i platforme**
1. Windows (x64, x86, ARM64) izgrađen i testiran samo na GitHub Actions virtuelnim mašinama
   (Windows Server 2025, Windows 11 ARM64). Nije pokrenut na fizičkom računaru; Windows 10 nije
   isproban, a 32-bitni paket nije isproban na pravom 32-bitnom Windows-u.
2. macOS Intel testiran samo pod Rosetta 2 na Apple Silicon računaru.
3. Čuvanje ključa u Windows DPAPI testirano je samo automatskim testom na CI-ju (x64, x86,
   ARM64); smoke test i GUI provera koriste skladište u memoriji, pa ceo tok prvog pokretanja sa
   DPAPI-jem nije prošao kroz pravi prozor programa.
4. Štampa na fizičkom štampaču nije isprobana (proveren sistemski dijalog i PDF).
5. Tamni izgled na Windows-u je eksperimentalan (podrška wxPython-a); na CI-ju je samo otvoren.
6. Ručni rad korisnika (unos, dokumenti, izveštaji) proveren na macOS-u; na Windows-u samo
   automatski testovi i otvaranje prozora.

**Distribucija**
7. Paketi nisu potpisani (Apple Developer ID / Windows sertifikat) – Gatekeeper i SmartScreen
   upozoravaju; potrebna kupovina sertifikata.
8. macOS minimum je 13 (Ventura) zbog PDFium-a (ADR-022).
9. Nema klasičnih instalera (MSI/DMG) – po specifikaciji, kasnije.
10. macOS ZIP sadrži i skrivene `._*` fajlove (atributi koje dodaje `ditto`); Finder ih pri
    raspakivanju spaja i ne prikazuje, na Windows-u bi bili vidljivi.

**Funkcionalnost i pravo**
11. Pravna pitanja N1–N7 o računanju rokova (`docs/legal/ZAKONSKI-ROKOVI.md`) i tekstovi
    dokumenata čekaju pravnu proveru; pravila su označena „čeka pravnu proveru“.
12. Usklađenost sa Zakonom o zaštiti podataka o ličnosti nije pravno potvrđena; licence su
    proverene tehnički, ne pravno.
13. Server, sinhronizacija, Online/Offline status, upravljanje uređajima, MFA, licenciranje i
    mobilna aplikacija – samo priprema šeme (po specifikaciji, kasnije faze).
14. Fajl izvoza podataka firme nije šifrovan (namerno, otvoren format) – korisnik je upozoren.
15. Oporavak oštećene baze pri pokretanju nudi samo kopije iz foldera `Backups`; kopija sa
    spoljnog diska se prvo ručno kopira u taj folder.
16. Pravi višekorisnički rad (više računara nad istim podacima) nije podržan – SQLite se ne
    deli preko mrežnog diska (specifikacija §17); za to je predviđen server.

## 7. Odluke koje čekaju vlasnika
- Kupovina sertifikata za potpisivanje (pre prodaje).
- Pravna provera rokova (N1–N7), tekstova dokumenata i obrade ličnih podataka.
- Ručna provera na bar jednom fizičkom Windows računaru (po mogućstvu i 32-bitnom Windows 10).
