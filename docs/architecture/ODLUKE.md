# Arhitektonske odluke (ADR)

Status: **P** = prihvaćeno i primenjeno, **K** = korišćeno u Fazi 1, **O** = otvoreno, čeka odluku vlasnika.

## ADR-001 Python 3.14 i zaključane verzije – P
Python 3.14.10; wxPython 4.3.1, SQLAlchemy 2.1.10, Alembic 1.20.1, ReportLab 5.1.3,
openpyxl 3.1.5, PyInstaller 6.22.3, pytest 9.2.0. Sve platforme imaju binarne pakete
(`docs/installation/KOMPATIBILNOST.md`). Python 3.13 nije bio potreban.
Upravljanje zavisnostima: `uv` + `uv.lock` (univerzalni lock za sve platforme, sa heševima).

## ADR-002 Struktura projekta – P (izmena u odnosu na predlog; odobrio vlasnik 06.12.2026)
`src/`-raspored sa jednim Python paketom `reklamacije`:

```
src/reklamacije/
  core/            poslovna logika (bez wx i bez SQLAlchemy sesija u domenu)
  infrastructure/  baza, putanje, backup, dokumenti, (kasnije) bezbednost, sinhronizacija
  apps/desktop/    wxPython (samo prikaz i pozivi servisa)
  apps/api/        (Faza API – FastAPI)
tests/{unit,integration,platform}
installers/pyinstaller/    jedan spec za svih 5 platformi
.github/workflows/         nativni build za svaku arhitekturu
docs/{architecture,database,legal,installation}
```
Razlog: `src/` raspored sprečava slučajno korišćenje neinstaliranog koda u testovima, a jedan
spec umesto pet foldera `installers/<platforma>` izbegava dupliranje. Folder `apps/mobile`
nije napravljen – Flutter aplikacija biće zaseban repozitorijum/projekat.

## ADR-003 Lokacija podataka – P (rešava kontradikciju u specifikaciji)
Glavna specifikacija (pogl. 16.1–16.2) predviđa `Data/` pored EXE fajla u Portable režimu;
kasniji dodatni zahtevi to izričito zabranjuju. **Primenjen je kasniji zahtev**:

* Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija\`
* macOS: `~/Library/Application Support/MJ/DnevnikReklamacija/`

sa podfolderima `Data/database`, `Data/attachments`, `Data/documents`, `Backups`, `Config`,
`Logs`. Rezervne kopije su van `Data/` (odvojene od aktivne baze). Na macOS-u folder ima
dozvole `700`. Ako folder nije upisiv, aplikacija prikazuje grešku i **ne** prebacuje podatke
tiho na drugo mesto. Portable folder ne sadrži nikakve korisničke podatke – njegovo
premeštanje, zamena ili brisanje ne utiče na podatke (testirano na macOS).

## ADR-004 SQLite podešavanja – P
`foreign_keys=ON`, `journal_mode=WAL`, `synchronous=NORMAL`, `busy_timeout=5000`.
Backup isključivo preko SQLite Backup API-ja (testirano: podaci koji su samo u WAL fajlu
ulaze u kopiju), provera `integrity_check` nad svakom kopijom, rotacija po pravilu "zadrži N".

## ADR-005 Šema baze i migracije – P (za Fazu 2)
U Fazi 1 postoji samo tabela `app_meta` (verzija kojom je baza kreirana / poslednji put
otvorena). Od Faze 2 šemu vodi isključivo Alembic; pre svake migracije obavezan backup;
neuspela migracija vraća original, a oštećena baza se čuva za dijagnostiku.

## ADR-006 Enkripcija lokalnih podataka – P (odobrio vlasnik 06.12.2026; implementacija u Fazi 2)
* **Baza**: SQLCipher preko `sqlcipher3-wheels` – binarni paketi za svih 5 arhitektura,
  radi sa SQLAlchemy (`sqlite+pysqlcipher`), backup API radi. Testirano na macOS ARM64.
  Rizik: paket održava zajednica.
* **Prilozi**: `cryptography` otpada (nema Win x86 i macOS Intel). Predlog: prilozi se čuvaju
  u **zasebnoj SQLCipher bazi priloga** (`attachments.db`, podeljeno na blokove) – dobijamo
  enkripciju, proveru integriteta i transakciono čuvanje (reklamacija se ne prijavljuje kao
  sačuvana dok prilog nije zaista upisan) bez dodatne biblioteke. Alternativa: fajlovi na disku
  šifrovani čistim Python AES-om (sporije za velike fotografije).
* **Ključ**: nasumičan ključ baze, zaštićen sistemskim skladištem – Windows DPAPI (ctypes,
  bez zavisnosti) i macOS Keychain; nikada pored baze u čitljivom obliku. Lokalna lozinka
  korisnika otključava aplikaciju (zaključavanje posle neaktivnosti).
* Posledica: ako korisnik izgubi pristup Windows/macOS nalogu, a nema izvezenu rezervnu kopiju
  sa ključem za oporavak, podaci se ne mogu povratiti → potreban "ključ za oporavak" pri
  prvom pokretanju.

## ADR-007 Tenant model i UUID – P (za Fazu 2)
Hijerarhija Platforma → Tenant → Pravno lice → Prodavnica → Reklamacija. Svaka poslovna
tabela ima `tenant_id`; složeni strani ključevi `(tenant_id, id)` sprečavaju povezivanje
zapisa različitih tenanata već na nivou baze. UUID (v7 – vremenski sortirani, pogodni za
indekse i sinhronizaciju) kao primarni ključevi. Provera tenanta u servisnom sloju; u budućoj
PostgreSQL verziji i Row-Level Security.

## ADR-008 Uloge i ovlašćenja – P (za Fazu 2)
Uloge: **Platform Owner**, Tenant Administrator, Manager, Operator, Read Only.
* Ovlašćenja = (radnja: pregled/unos/izmena/odobravanje/izvoz/brisanje) × opseg
  (tenant / pravno lice / prodavnica / B2B ili B2C). Provera u servisima, ne samo u GUI-ju.
* Platform Owner je **van** tenanata i nema podrazumevani pristup sadržaju reklamacija;
  pristup radi podrške zahteva vremenski ograničeno odobrenje i upisuje se u audit.
* **Nema podrazumevanih lozinki, ugrađenih naloga ni backdoor pristupa.** Vlasnički nalog se
  kreira kroz postupak prvog pokretanja; ne može se obrisati/deaktivirati običnom
  administracijom. MFA, oporavak naloga, opoziv sesija i zaštita od brute-force napada –
  serverska verzija; lokalna verzija ima lozinku sa sporim hešom (scrypt iz `hashlib`,
  dostupan na svim platformama bez dodatne biblioteke).

## ADR-009 Audit evidencija – P (za Fazu 2)
Tabela `audit_logs` je samo za dodavanje (append-only): SQLite trigeri zabranjuju UPDATE i
DELETE; svaki zapis sadrži heš prethodnog (lanac) radi otkrivanja izmena. Sadrži korisnika,
vreme (UTC), vrstu aktivnosti, tip i ID objekta – bez ličnih podataka u opisu.

## ADR-010 Priprema za sinhronizaciju – P (za Fazu 2), implementacija kasnije
Svaki sinhronizovani zapis: UUID, `created_at`, `updated_at`, `version` (brojač), `updated_by`,
`deleted_at` (meko brisanje). Tabele `sync_state` (poslednja uspešna sinhronizacija, kursor)
i `pending_changes` (izlazni red za buduće offline izmene). Numeracija: broj dodeljuje vlasnik
sekvence (lokalna baza sada, server kasnije) – nikad dva izvora za istu sekvencu.

## ADR-011 Režim rada u prvoj verziji – P (odobrio vlasnik 06.12.2026)
Specifikacija kaže da offline režim u prvoj verziji može biti samo za pregled. Pošto prva
verzija **nema server**, predlog je: *lokalni režim* = pun rad (unos i izmene) nad lokalnom
bazom; ograničenje "offline = samo pregled" važi tek kada se uređaj poveže sa serverom.
Status na ekranu u prvoj verziji: "Lokalni režim – server nije podešen".

## ADR-012 Build i distribucija – P
PyInstaller `onedir` (brže pokretanje i manje lažnih uzbuna antivirusa od `onefile`), macOS
`.app` u ZIP-u napravljen sa `ditto`. Build isključivo nativno po arhitekturi; ne zavisi od
jednog računara – GitHub Actions matrica za svih 5 platformi.

## Mapiranje dodatnih zahteva na faze
| Zahtev | Faza |
|---|---|
| Lokacija podataka van foldera aplikacije, provera upisa | 1 ✅ |
| Provera integriteta pri pokretanju, slobodan prostor | 1 ✅ (osnovno), 2–3 (upozorenja u GUI-ju, prilozi) |
| Backup preko Backup API-ja, rotacija, provera | 1 ✅ (baza), 2 (prilozi, vraćanje, izvoz na USB) |
| Enkripcija baze i priloga, ključevi, zaključavanje | 2 (posle odluke ADR-006) |
| Tenant/uloge/Platform Owner/vlasnički nalog | 2 |
| Audit log (append-only) | 2 |
| Izvoz/uvoz kompletnih podataka firme (verzionisan format) | 4 |
| Oporavak od oštećenja (čuvanje oštećene baze) | 2 |
| Status Online/Offline/Sinhronizacija | 3 (prikaz), server kasnije |
| Uređaji, opoziv, ograničen offline pristup, licence, MFA | Serverska faza (priprema šeme u 2) |

## ADR-013 Font za dokumente – P (odobrio vlasnik 06.12.2026)
Noto Sans (Regular, Bold; statični TTF iz zvanične distribucije notofonts), licenca SIL Open
Font License 1.1 – dozvoljava ugrađivanje i distribuciju u komercijalnom proizvodu. Fajlovi i
licenca u `src/reklamacije/assets/fonts/`. Sistemski fontovi se više ne koriste.

## ADR-014 Pyright – P (odobrio vlasnik 06.12.2026)
`pyright[nodejs]` (Node dolazi kao Python paket, bez globalne instalacije) u `dev` grupi za
proveru tipova u CI-ju i lokalno kao alat za pyright-lsp plugin. Ne povećava trošak.
