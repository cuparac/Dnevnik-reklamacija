# Faza 7 – server i rad na više računara: izveštaj

Plan i odluke: `FAZA-7-PLAN-SERVER.md`, ADR-028.

## Podfaza 7.2 – osnova servera (10.12.2026)

### Urađeno
- **Serverske zavisnosti** u posebnim grupama (`server`: FastAPI 0.166, Uvicorn 0.56, psycopg 3.3;
  `server-dev`: pgembed 0.2.0 = PostgreSQL 17.9, httpx). Nisu podrazumevane – desktop paketi i CI
  za 5 platformi se ne menjaju. Licence u `docs/legal/LICENCE-ZAVISNOSTI.md`.
- **PostgreSQL šema** (`infrastructure/server_db`, Alembic grana `s0001`, tabela verzija
  `alembic_version_server`): iste tabele kao lokalno (isti modeli) + serverske tabele
  `server_devices`, `one_time_codes`, `api_sessions` (tajne samo kao SHA-256 heš); isti početni
  podaci (uloge, ovlašćenja, zakonski rokovi – učitavaju se iz lokalne migracije 0001, nema dva
  izvora).
- **Row-Level Security** na svim tabelama sa `tenant_id`: veza aplikacije (uloga `dnevnik_app`, bez
  prava zaobilaženja RLS-a) vidi i menja samo redove firme iz `app.tenant_id`, koji se postavlja na
  početku svake transakcije. Uloga aplikacije nema pristup tabelama sesija, uređaja i kodova.
- **Nepromenljive tabele** (`audit_logs`, `complaint_status_history`): trigeri zabranjuju UPDATE,
  DELETE i TRUNCATE; uloga aplikacije ima samo SELECT/INSERT.
- **Evidencija aktivnosti na serveru**: jedan heš lanac za ceo server i pri istovremenom upisu sa više
  računara (savetodavno zaključavanje u transakciji + funkcija `audit_last_hash()`); proverava se
  postojećim `AuditService.verify_chain`.
- **Pristup serveru** (`core/services/server_access.py`):
  - vlasnik platforme pravi firmu i **jednokratni poziv** (7 dana); administrator firme ga prihvata sa
    prvog računara firme – time nastaju njegov nalog i registracija tog računara;
  - administrator izdaje **kod za uređaj** (24 h, jednokratan) za ostale računare;
  - **prijava** korisnika firme samo sa registrovanog, aktivnog računara svoje firme (firma prijave =
    firma računara); vlasnik platforme bez računara i bez firme; postojeće zaključavanje naloga posle
    5 pogrešnih lozinki važi i ovde;
  - **token sesije** važi 12 sati, prava se ponovo proveravaju na svaki zahtev; odjava i **opoziv
    računara** odmah poništavaju sesije; obustavljena firma ne može da se prijavi.
- **API** (`apps/server/app.py`, `/api/v1/…`): zdravlje, prijava, odjava, „ja“, prihvatanje poziva,
  kod i registracija uređaja, spisak i opoziv uređaja, firme vlasnika platforme (spisak, nova, status,
  poziv). Greške kao `{"greska": "<poruka na srpskom>"}` sa odgovarajućim HTTP kodom; bez javne
  dokumentacije API-ja na serveru.
- **Komande** `dnevnik-server migriraj | vlasnik | pokreni`; adresa baze i lozinka uloge aplikacije
  samo iz promenljivih okruženja; bez HTTPS sertifikata server sluša samo na 127.0.0.1.
- Izmene postojećeg koda (rade i lokalno): `audit.record` na PostgreSQL-u koristi zaključavanje i
  funkciju baze; numeracija koristi parametar umesto `= 1` za logičku vrednost (PostgreSQL to traži).

### Provereno
- `tests/server`: 14 testova na pravom PostgreSQL 17.9 (pgembed, macOS ARM64) – migracija i početni
  podaci, RLS (svoja firma, tuđa firma, bez firme, upis u tuđu firmu odbijen u bazi), uloga
  aplikacije nema pristup serverskim tabelama i nema superuser/bypass, nepromenljive tabele, lanac
  evidencije preko više firmi, ceo tok API-ja (firma → poziv → prvi računar → kod → drugi računar →
  opoziv), istek koda i sesije, odjava, ovlašćenja (administrator ne pravi firme, vlasnik ne izdaje
  kodove firme), obustavljena firma, zaključavanje naloga, 6 istovremenih niti – lanac neprekinut.
- Ceo skup sa serverskim grupama: 200 testova prošlo, 2 preskočena; Pyright 0 grešaka. Bez serverskih
  grupa (kao u CI-ju za desktop, `uv sync --locked`): 186 prošlo, serverski testovi preskočeni,
  Pyright 0 grešaka (serverski fajlovi imaju `reportMissingImports=false`).
- Ručno: `dnevnik-server migriraj` na praznoj bazi, `pokreni` + zahtevi `zdravlje` i `prijava`
  preko HTTP-a; odbijeno slušanje na 0.0.0.0 bez sertifikata.

### Nije urađeno (sledeće podfaze) / ograničenja
- Podaci firme preko API-ja (reklamacije, prilozi, šifarnici, numeracija na serveru) – **7.3**.
  Napomena: RLS kontekst se u 7.3 postavlja u telu obrade zahteva (FastAPI zavisnosti mogu da rade u
  drugoj niti).
- Pravilo minimalne dužine lozinke je na serveru za sada jedno za ceo server (čuva se u `app_meta`);
  po firmi – 7.3.
- Tabela `users` nema `tenant_id`, pa nije pod RLS-om (zaštita u servisnom sloju, kao lokalno).
- Zaštita od pogađanja kodova/tokena po IP adresi nije urađena (kodovi: 12 znakova, ~59 bita,
  jednokratni, sa rokom; tokeni: 256 bita).
- Postojeća tabela `devices` (priprema iz Faze 2, vezana za korisnika) se ne koristi – uređaj na
  serveru pripada firmi (`server_devices`).
- Testovi servera se ne pokreću u CI-ju (posebne grupe, štedi minute); mogu se dodati kao poseban
  posao po potrebi.
- Starlette prijavljuje upozorenje da `httpx` uz TestClient zastareva – samo testovi, bez uticaja.
