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

## Podfaza 7.3 – podaci firme preko API-ja

### Urađeno
- **Jedan opšti ulaz za servise firme**: `POST /api/v1/servis/<servis>/<metoda>`. Server poziva **iste
  servise** kao desktop program (reklamacije, artikli, statusi, rokovi, prilozi, šifarnici i uvoz,
  pravna lica i prodavnice, numeracija, korisnici, podešavanja, dokumenti, izveštaji, evidencija),
  preko veze sa ulogom aplikacije i RLS-om; firma i korisnik se postavljaju u telu obrade zahteva.
  Nema dupliranja poslovne logike – prava proverava servis, kao lokalno.
- **Spisak dozvoljenih radnji** (`infrastructure/remote/services.py`): javne metode servisa koje primaju
  `ctx`, osim internih; od metoda bez `ctx` samo čitanje opštih podataka i računanje (spisak).
  `ctx` program **ne šalje** – server ga određuje iz tokena prijave na svaki zahtev.
- **Prenos podataka** (`infrastructure/remote/codec.py`): JSON sa oznakama za UUID, datume, decimalne
  brojeve, bajtove, n-torke, skupove, enum, dataclass i zapise baze. Server prima samo klase sa spiska
  programa; od programa **ne prima** zapise baze ni `AuthContext`; proverava broj i imena argumenata.
- **Klijent** (`infrastructure/remote/client.py`): `RemoteService` ima iste metode kao lokalni servis i
  podiže istu vrstu greške (npr. sukob izmena) sa porukom servera. HTTP deo (urllib + truststore)
  dolazi u 7.4.
- **Prilozi na serveru**: iste tabele i isti postupak kao lokalna baza priloga (blokovi od 1 MB,
  SHA-256, provera ponovnim čitanjem), u bazi servera (migracija `s0002`). Pristupa im **samo
  sistemska veza** – uloga aplikacije nema prava; servis pre čitanja pod RLS-om proveri da dokument
  pripada firmi. Prilog do 50 MB (provereno, sa šifrovanjem iz ADR-029: 50 MB upis ~3,0 s, čitanje ~0,3 s;
  50 MB + 1 bajt odbijen).
- **Ograničenje zahteva**: najviše 72 MB (prilog od 50 MB u base64); zahtev bez navedene dužine se ne
  prima. Neočekivana greška vraća opštu poruku; u dnevnik servera ide samo vrsta i mesto greške (bez
  poruke, jer greške baze mogu sadržati podatke).
- **Podešavanja po firmi** (zaključavanje, podsetnik, dužina lozinke, auto-kopija): na serveru se čuvaju
  posebno za svaku firmu (lokalno bez promene).
- Izmena postojećeg koda (radi i lokalno): izvoz/uvoz firme na PostgreSQL-u uzima reviziju šeme iz
  lokalne grane migracija.

### Namerno NIJE preko API-ja
- **Izvoz/uvoz firme** (`DataTransferService`) radi sa putanjama fajlova – preko servera bi to bile
  putanje na disku servera. Dolazi u 7.5 (prelazak firme na server) sa prenosom samog sadržaja.
- Održavanje bez korisnika (provera i čišćenje priloga bez veze) – posao samog servera, ne programa.

### Provereno
- **Postojeći integracioni testovi preko API-ja** (`pytest --api tests/integration`): 87 prošlo,
  23 preskočena (rezervne kopije, fajl baze, održavanje lokalne baze, SQLite trigeri i unos
  praznika iz firme – samo lokalno). Isti testovi direktno nad PostgreSQL-om (`--pg`): 87 prošlo.
- `tests/server`: 18 testova – novo: rad dve firme preko API-ja (tuđa reklamacija, prilog i
  prodavnica nedostupni; numeracija po prodavnici), uloga aplikacije ne može da čita priloge,
  podešavanja po firmi, odbijanje: nepoznate/interne radnje, izvoza preko servera, `ctx`-a od programa,
  `AuthContext`-a i zapisa baze od programa, nepoznatih klasa, pogrešnog broja argumenata, prevelikog
  zahteva; neočekivana greška bez detalja.
- Ceo skup: sa serverskim grupama 204 prošlo; bez njih (kao CI) 186 prošlo; Pyright 0 grešaka u oba
  slučaja; `--smoke-test` OK.

### Odluke vlasnika posle izveštaja (ADR-029, odobreno 10.12.2026) – urađeno
- **Šifrovani prilozi**: `cryptography` samo u serverskoj grupi; AES-256-GCM po bloku, ID priloga i
  redni broj bloka vezani uz šifrat; ključ u fajlu van baze (`dnevnik-server kljuc-priloga`,
  `DNEVNIK_SERVER_KLJUC_PRILOGA`, dozvole 600, nikad se ne prepisuje); server ne radi bez ključa ni
  sa pogrešnim ključem (provera ključa u bazi). Lokalna baza priloga se ne menja (SQLCipher).
  Šifrovan disk servera – u pripremi servera (7.6).
- **Praznici**: vodi ih vlasnik platforme za sve firme (`GET/POST /api/v1/platforma/praznici`,
  `POST …/praznici/<dan>/uklanjanje`); firme ih vide, ne menjaju; rokovi se preračunavaju u svim
  firmama, svaka sa svojim podešavanjem podsetnika.
- Provereno: `tests/server` 22 testa – novo: blokovi u bazi ne sadrže tekst priloga, zamena redosleda
  blokova i izmena bajta se otkrivaju, pogrešan ključ i rad bez ključa odbijeni, fajl ključa (dozvole,
  bez prepisivanja, neispravan fajl), praznike menja samo vlasnik platforme (firma dobija 403), firma ih
  vidi, evidencija, podsetnik po firmi pri preračunu bez konteksta firme. Ceo skup sa serverskim
  grupama 208 prošlo; bez njih (kao CI) 186; Pyright 0; `--api` i `--pg`: po 87 prošlo.
  Ručno: `kljuc-priloga` (drugi put odbijeno), `migriraj`, `pokreni` + `zdravlje`; pokretanje sa
  drugim ključem i bez fajla ključa odbijeno sa porukom.

### Ograničenja (za kasnije)
- Pravilo dužine lozinke se proverava po firmi korisnika koji menja lozinku; prihvatanje poziva
  (prvi administrator) koristi opšte pravilo servera.
- Pozivi servisa su jedan po jedan (bez paketnog slanja); dovoljno za rad jednog računara po prodavnici,
  meri se u 7.4.

## Podfaza 7.4 – program na računaru radi sa serverom (10.12.2026)

### Urađeno
- **Prvo pokretanje**: izbor „Samo na ovom računaru“ (kao do sada) ili „Sa serverom firme…“. Kod
  servera se lokalna baza ne pravi; podešavanje je u `Config/server.json` (adresa, ID računara, firma,
  naziv računara), a token računara u Keychain/DPAPI.
- **Povezivanje računara**: kod računara (izdaje administrator firme) ili poziv vlasnika platforme za
  prvi računar firme (pravi se i administrator firme). Adresa mora biti `https://` (`http://` samo za
  ovaj računar – razvoj); sertifikati se proveravaju preko sistema (`truststore`).
- **Prijava**: uz vezu – na serveru; bez veze – samo korisnik koji se na tom računaru već prijavio uz
  vezu, istom lozinkom (scrypt provera, lozinka se ne čuva). Ponovna prijava/promena korisnika i
  otključavanje rade preko servera.
- **Rad preko API-ja**: svi ekrani koriste iste servise; uz vezu sve ide na server (broj dodeljuje
  server). Bez veze rade samo čitanja iz lokalne kopije; upis se odbija porukom „Nema veze sa serverom –
  sada je moguć samo pregled. Izmena NIJE sačuvana.“ Ako veza pukne usred upisa: „nije potvrđeno da je
  izmena sačuvana“ (proveriti posle povratka veze).
- **Lokalna kopija** (šifrovana, po korisniku): delta-sinhronizacija po stranama (`GET
  /api/v1/sinhronizacija`) sa nastavkom posle prekida, uključujući priloge i logotipe; samo podaci iz
  opsega korisnika (prodavac vidi samo svoju prodavnicu). Server: migracija `s0003` (dnevnik izmena,
  trigeri, RLS), `GET /api/v1/ja/kontekst`.
- **Statusna linija**: „Na vezi sa serverom / Sinhronizacija u toku / Potrebna sinhronizacija / Bez
  veze – samo pregled“ + vreme poslednje sinhronizacije, korisnik, računar. Osvežavanje u pozadini na
  60 s; bez veze provera povratka veze na 30 s.
- **Podešavanja → Server**: adresa, računar, stanje, „Sinhronizuj sada“; administrator: „Kod za novi
  računar…“, „Računari firme…“ (spisak i opoziv). U serverskom režimu nema lokalnih rezervnih kopija,
  izvoza/uvoza firme ni reseta (to je stvar servera); praznike vodi vlasnik platforme (samo pregled).

### Provereno
- `tests/server/test_desktop_server_mode.py` (pravi HTTP: uvicorn na ovom računaru + urllib u
  programu): **dva računara iste firme** – administrator i prodavac sa opsegom prodavnice; brojevi
  reklamacija od servera; kopija prodavca sadrži samo njegovu prodavnicu; **prekid veze → samo
  pregled** (čitanje iz kopije radi, upis odbijen), povratak veze i nastavak; prekinuta
  sinhronizacija se nastavlja od kursora; prijava bez veze samo ispravnom lozinkom.
- Ceo skup sa serverskim grupama **210 prošlo**; bez njih (kao CI) **186**; Pyright 0 u oba slučaja;
  `--api` i `--pg`: po 87 prošlo; `--smoke-test` OK; `--gui-smoke` OK.
- Ekrani u serverskom režimu (macOS ARM64, privremeni server i podaci): Podešavanja → Server, kontrolna
  tabla uz vezu, pa posle gašenja servera „Bez veze – samo pregled“ sa podacima iz kopije, detalj
  reklamacije bez veze, odbijen upis.

### Nije probano (ručno, pre 7.5)
- Ceo tok prvog pokretanja kroz dijaloge (izbor načina rada → povezivanje → prijava) klikom – dijalozi
  su napravljeni i provereni kodom, ali nisu prođeni ručno. Windows nije probao niko.
- Rad sa pravim HTTPS sertifikatom (biće u 7.6, uz server u firmi).

### Ograničenja (za kasnije)
- Dnevnik izmena na serveru raste bez sažimanja (biće potrebno čišćenje posle dužeg rada).
- Šifarnici (artikli) i poslovni partneri idu u kopiju cele firme, bez filtera po opsegu.
- Istekla sesija (12 h) usred rada daje poruku o prijavi – treba ponovo se prijaviti (Odjava).
  *(rešeno u 7.5: program sam nudi ponovnu prijavu)*
- Bez veze nema izvoza izveštaja (izvoz se beleži u evidenciju na serveru) ni pregleda evidencije.
- Opoziv računara: server ga odmah odbija, ali lokalna kopija na tom računaru ostaje do 7.5 (ograničeno
  trajanje rada bez veze i brisanje kopije posle opoziva). *(rešeno u 7.5)*
- Verzija programa u spisku računara u paketu (PyInstaller) može da piše „razvoj“ – proveriti pri buildu.
- Brzina poziva jedan po jedan nije merena na pravoj mreži (biće u 7.6).

## Podfaza 7.5 – prelazak firme na server, ograničen rad bez veze, opoziv računara (10.12.2026)

### Urađeno
- **Prelazak firme sa lokalnog rada na server**: Podešavanja → Rezervne kopije → „Prebaci firmu na
  server…“ (administrator firme bez ograničenja opsega). Unosi se adresa servera, **kod za prelazak**
  (izdaje vlasnik platforme komandom `dnevnik-server kod-prelaska`, važi 7 dana, jednokratan), naziv
  računara i svoja lozinka. Program napravi rezervnu kopiju („pre prelaska na server“), izvoz firme,
  pošalje ga u delovima od 32 MB (sa prikazom napretka) i obriše izvoz sa diska.
  - Server proverava izvoz (format, verzija baze, kontrolni zbirovi), lozinku administratora prema hešu
    iz izvoza, da firma i korisnička imena već ne postoje, i odbija izvoz sa nalogom vlasnika platforme.
    Uvoz je **sve ili ništa**; firma zadržava ID-jeve, korisnike i lozinke; brojevi reklamacija se
    nastavljaju; prilozi se šifruju ključem servera. Ovaj računar postaje prvi računar firme.
  - Program se zatim zatvara (u paketu se ponovo pokreće) i radi sa serverom. Lokalna baza ostaje kao
    arhiva: ako računar kasnije nije povezan (npr. opoziv), pri pokretanju piše da su podaci na serveru i
    nudi povezivanje kodom računara – lokalna baza se više ne koristi za rad.
- **Ograničen rad bez veze**: 7 dana od poslednje prijave ili sinhronizacije uz vezu. Posle toga je
  pregled kopije zaključan (i prijava bez veze), statusna linija: „Bez veze duže od 7 dana – pregled
  zaključan“; nova prijava uz vezu otključava.
- **Opoziv računara**: server odgovara posebnom vrstom greške (`DeviceRevoked`), i za prijavu i za
  prijavljene korisnike. Program tada briše **sve lokalne kopije** sa tog računara (sa ključevima),
  token računara i podešavanje servera, prikaže poruku i zatvori se. Računar koji se više ne poveže
  ostaje sa zaključanom kopijom (pravilo od 7 dana).
- **Ponovna prijava** (popravka iz 7.4): posle prijave bez veze, kada se veza vrati, i kada istekne
  prijava od 12 h, program to prepozna („Server je dostupan – prijavite se ponovo“) i ponudi prijavu.
- Server: migracija `s0004` (kod za prelazak nema firmu dok se ne iskoristi), `POST
  /api/v1/platforma/prelazak/kod`, `POST /api/v1/prelazak/pocetak`, `PUT …/{id}/deo`, `POST
  …/{id}/kraj`.

### Provereno
- `tests/server/test_server_migration.py` (pravi HTTP + prava lokalna SQLCipher baza): prelazak u više
  delova; pogrešna lozinka i prodavac umesto administratora odbijeni bez upisa (kod ostaje važeći);
  isti kod drugi put i ista firma drugi put odbijeni; na serveru iste reklamacije, prilog, sledeći broj 4;
  drugi korisnik se prijavljuje svojom starom lozinkom; zauzeto korisničko ime i nalog vlasnika
  platforme u izvozu odbijeni; oštećen prenos i tuđa tajna slanja odbijeni; kod izdaje samo vlasnik
  platforme; opoziv → greška opoziva i za čitanje iz kopije, brisanje kopija, ključeva, tokena i
  podešavanja; posle 8 dana bez veze pregled i prijava bez veze zaključani; „prijavite se ponovo“.
- Ceo skup sa serverskim grupama **215 prošlo**; bez njih (kao CI) **186**; Pyright 0 u oba slučaja;
  `--api` i `--pg` po 87; `--smoke-test` i `--gui-smoke` OK.
- **Proba sa probnim podacima** (šifarnici iz `Gumapromet doc/za-uvoz`: 12.266 artikala, 6.276 partnera,
  plus 300 izmišljenih reklamacija i 30 priloga po 400 KB; sve u privremenim folderima, obrisano):
  izvoz 12,3 MB za 0,4 s; prelazak (slanje + uvoz na serveru) **5,7 s**; na serveru isti brojevi
  zapisa; nova reklamacija u prodavnici dobija broj 101 (lokalno ih je bilo 100); prva sinhronizacija
  lokalne kopije 20.396 izmena i 30 priloga za 3,8 s. Server na istom računaru (bez prave mreže).
- Ekran (macOS ARM64): dugme „Prebaci firmu na server…“, dijalog, prelazak iz dijaloga do kraja
  (podešavanje servera i token sačuvani, lokalna baza označena).

### Nije probano (ručno)
- Poruka pri pokretanju posle opoziva/prelaska i zatvaranje programa posle opoziva tokom rada – kod je
  proveren testovima servisa, ekrani nisu prođeni klikom. Windows nije probao niko.
- Ponovno pokretanje posle prelaska radi samo u paketu (PyInstaller); u razvoju program kaže da se
  zatvara, pa se pokreće ručno.

### Ograničenja (za kasnije)
- Izvoz firme na serveru stoji nešifrovan u privremenom folderu dok traje prelazak (briše se posle
  uvoza ili greške; posle 6 h nedovršeno slanje). Šifrovan disk servera – 7.6.
- Prekinuto slanje se ponavlja od početka (kod se ne troši dok uvoz ne uspe).
- Rok od 7 dana bez veze je u kodu (nije podešavanje firme).

## Podfaza 7.6 – instalacija servera u firmi (10.12.2026)

Vlasnik: server „na oba“ (Windows i Linux); predlog odobren → **ADR-030**.

### Urađeno
- **HTTPS sa sertifikatom firme** (`infrastructure/server_db/certificates.py`, komanda
  `dnevnik-server sertifikat --ime … [--otisak]`): sopstveno sertifikaciono telo firme (EC P-256,
  10 godina; nikad se ne prepisuje) i sertifikat servera (825 dana, lanac sa CA); ključevi 0600.
  Obnova/nova adresa – isti otisak. `pokreni` sam uzima sertifikat iz foldera sertifikata.
- **Program na računaru**: ako sistem ne veruje sertifikatu (`UntrustedCertificate`), program uzme
  CA iz lanca (`fetch_ca`, ništa se ne šalje), prikaže **SHA-256 otisak** i traži potvrdu
  („Ne poklapa se“ je podrazumevano). Potvrđen CA se čuva u `Config/server.json`
  (`sertifikat_firme`) i odatle se veruje **samo njemu** (i dalje se proverava ime servera).
  Sertifikat firme od izdavaoca radi kao ranije preko `truststore`.
- **Rezervne kopije servera** (`infrastructure/server_db/backup.py`, `dnevnik-server kopija [--auto]`,
  `vrati <fajl>`): `pg_dump -Fc` u privremeni fajl → provera (`pg_restore --list`) → pravo ime +
  `.sha256`; automatske: čuva se 14, ručne se ne brišu; vraćanje proverava kontrolni zbir, traži
  upis „VRATI“, pravi kopiju trenutnog stanja i vraća u jednoj transakciji. Lozinka baze ide alatima
  kroz okruženje (ne komandnu liniju).
- **Kopija pre nadogradnje šeme**: `migriraj` na postojećoj bazi starije šeme ne počinje bez
  uspešne kopije.
- **Podešavanja u fajlu** (`dnevnik-server.env`, `--podesavanja`, `DNEVNIK_SERVER_PODESAVANJA`);
  `--log` (dopisivanje, preko 10 MB → `.1`).
- **Linux**: `installers/server/linux/` – `Dockerfile` (samo grupa `server`, `postgresql-client-17`,
  nalog bez root-a), `compose.yaml` (baza bez otvorenog porta, server sa nadogradnjom šeme pri
  pokretanju, servis dnevnih kopija), `instaliraj.sh` (nasumične lozinke u `.env`, ključ,
  sertifikat, pokretanje, nalog vlasnika, otisak).
- **Windows x64**: `installers/server/dnevnik-server.spec` (PyInstaller, konzolni), `windows/instaliraj.ps1`
  (provera x64/admin, PostgreSQL 17, posebna uloga `dnevnik_vlasnik` bez superuser prava, folderi u
  ProgramData sa pravima SYSTEM/Administratori po SID-u, program u Program Files, pravilo zaštitnog
  zida Domen/Privatna, dva zadatka u Planeru zadataka, nadogradnja ponovnim pokretanjem),
  `windows/zadatak.ps1` (server sa ponovnim pokretanjem posle pada; dnevna kopija u 02:00).
- `installers/server/build_server.py`: `DnevnikServer-Windows-x64.zip` i `DnevnikServer-Linux.tar.gz`
  (izvorni kod + `uv.lock`; slika se gradi kod firme). Grupa `server` u `pyproject.toml` sada navodi i
  SQLAlchemy/Alembic/ReportLab/openpyxl (iste verzije) – server se instalira bez desktop paketa.
- CI `.github/workflows/server.yml` (samo ručno): Linux – testovi servera, Docker paket, instalacija
  skriptom, HTTPS sa CA, kopija, restart, nadogradnja; Windows x64 – exe, arhitektura binarnih fajlova,
  instalacija sa PostgreSQL-om sa runner-a, zadatak kopije iz Planera, ponovna instalacija (nadogradnja).
- Uputstva: `docs/installation/UPUTSTVO-SERVER.md` (u paketima kao `UPUTSTVO-SERVER.txt`), odeljak
  9a u korisničkom uputstvu.

### Provereno (macOS ARM64)
- 223 testa (sa serverskim grupama), `--api` 87, `--pg` 87, kao CI za desktop 186; pyright 0 grešaka
  sa i bez serverskih grupa; `--smoke-test` OK, `--gui-smoke` 0.
- Novi testovi (`tests/server/test_server_install.py`, 8): sertifikat i obnova; prava HTTPS veza
  (uvicorn) – sistem ne veruje, potvrđen CA radi, prijava, tuđi CA odbijen, pogrešno ime odbijeno,
  čuvanje u `server.json`; kopija → izmena → vraćanje (ista RLS pravila, prava, okidači), izmenjena
  kopija odbijena; čuvanje 14 automatskih; kopija pre nadogradnje šeme (s0003 → s0004); fajl
  podešavanja; log i rotacija.
- **Zamrznut server** (PyInstaller na macOS-u, isti spec) protiv PostgreSQL-a sa ulogom bez superuser
  prava (kao na Windows-u): ključ, šema, sertifikat, kopija, HTTPS + prijava, vraćanje i otkazano
  vraćanje; prava 0600/0700.
- Prozor potvrde otiska (slika ekrana): isti otisak kao ispis komande.

### Nije probano
- **Docker i Windows**: ovde nema ni Docker-a ni Windows-a – `Dockerfile`, `compose.yaml`,
  `instaliraj.sh`, `instaliraj.ps1` i `zadatak.ps1` su **pripremljeni, nisu pokretani**. Prva provera
  je novi CI posao `server` (ručno pokretanje); prava provera – vlasnik po uputstvu, sa 2 računara.
- Povezivanje računara sa otiskom kroz ceo prozor „Sa serverom firme…“ klikom (proverena funkcija
  `connect` i prozor otiska).

### CI run #1 posla `server` (10.12.2026) – oba dela pala, ispravljeno
- **Linux**: `uv sync` je pokušao da gradi wxPython (nema paket za Linux) → CI sada instalira samo
  grupe `server`, `server-dev`, `dev` (kod iz `src`); na Linux-u se ne pokreću 2 testa sa lokalnom
  bazom računara (SQLCipher); `truststore` dodat u `server-dev` (ista verzija) za test HTTPS klijenta.
- **Windows**: exe, instalacija, PostgreSQL, zadatak u Planeru i log servera su radili; `-Adrese a,b`
  preko `powershell -File` stiglo je kao jedan tekst, pa je sertifikat napravljen za ime
  „localhost,127.0.0.1“. Ispravka: `sertifikat` deli adrese po zarezu/razmaku i strogo proverava ime
  (slova, cifre, crtica, tačka); `instaliraj.ps1` takođe deli adrese.

### CI run #2 posla `server` – Linux prošao ceo; Windows do nadogradnje
- **Linux**: testovi servera, slika, `instaliraj.sh`, HTTPS sa CA firme (bez CA odbijeno), kopija,
  restart, `up -d --build` – sve prošlo.
- **Windows**: HTTPS sa sertifikatom firme i dnevna kopija iz Planera zadataka (kao SYSTEM) – prošlo.
  Ponovna instalacija (nadogradnja): `icacls … /inheritance:r … /T` je postojećim fajlovima ukinuo
  nasleđena prava, a `(OI)(CI)` se na fajl ne primenjuje → podešavanja i logovi nečitljivi (EPERM).
  Ispravka: prava samo na glavnom folderu (bez `/T`), Windows ih sam prenosi; CI posle nadogradnje
  čita log i kopiju.

### CI run #3 posla `server` (02dc481) – prošao na oba
- **Linux**: ceo tok kao u run-u #2.
- **Windows x64**: instalacija, HTTPS sa sertifikatom firme, dnevna kopija iz Planera zadataka (SYSTEM),
  ponovna instalacija (nadogradnja: zaustavljanje, zamena programa, šema, ponovno pokretanje), posle
  nje log i kopija čitljivi; zadaci „server“ (Running) i „kopija“ (Ready). Paketi
  `DnevnikServer-Windows-x64.zip` i `DnevnikServer-Linux.tar.gz` su artefakti run-a.
- Ostaje: instalacija na pravom računaru u firmi po uputstvu i proba sa 2 računara (vlasnik).

### Ograničenja (za kasnije)
- Windows server samo x64 (`psycopg-binary` nema Windows ARM64).
- Kopije ostaju na istom računaru; prenos van računara je na firmi (uputstvo).
- Let's Encrypt/automatska obnova sertifikata nisu urađeni; sertifikat servera se obnavlja komandom.
- Linux servis kopija pravi kopiju na 24 h od pokretanja (ne u tačno vreme).
- Izvoz firme pri prelasku stoji nešifrovan na disku servera dok traje slanje – preporuka u uputstvu
  je šifrovan disk (BitLocker/LUKS) – nije posebno rešeno.

## Online nadogradnja programa (ADR-031, 11.12.2026)

### Urađeno
- `infrastructure/security/ed25519.py` – Ed25519 (RFC 8032) u čistom Python-u (provera ~2 ms), bez
  nove zavisnosti; `infrastructure/release.py` – `IZDANJE.json` (verzija, oznaka, commit; za svaku
  platformu ime, veličina, SHA-256), potpis `IZDANJE.json.sig`, `RELEASE_KEYS` (prazno dok vlasnik ne
  napravi ključ – do tada program jasno kaže da online nadogradnja nije moguća).
- `infrastructure/online_update.py` – `check` (poslednje objavljeno izdanje sa GitHub API-ja, potpis,
  oznaka = verzija, novija verzija, paket platforme, veličina u izdanju = potpisana) i `download`
  (napredak, prekid, veličina + SHA-256; fajl dobija ime tek posle provere; ništa ne ostaje posle
  greške/prekida). Bez interneta: jasna poruka.
- `apps/desktop/update_ui.py` – isti tok za ZIP i internet; Podešavanja → Program: „Proveri
  nadogradnju…“, „Proveravaj nadogradnju jednom dnevno“ (`Config/nadogradnja.json`, podrazumevano
  isključeno; provera u pozadini, samo obaveštenje administratoru). U radu sa serverom kopija
  `pre-nadogradnje` se ne pravi (podaci su na serveru).
- Server: `MIN_CLIENT_VERSION`, `/zdravlje` → `min_verzija_programa`; program šalje
  `X-Dnevnik-Verzija` (bez zaglavlja = 0.1.0); stariji program dobija 426 `UpdateRequired`; pri
  prijavi program to kaže i nudi proveru nadogradnje (bez prijave – samo potpisano izdanje).
- Verzija servera (`/zdravlje`) iz koda, ne iz metapodataka paketa (u Docker-u projekat nije instaliran).
- `installers/release/izdanje.py` (novi-kljuc – šifrovan PKCS#8 lozinkom; opis; potpisi – uz upis
  „POTPIŠI“; proveri – potpis i zbirovi ZIP-ova); `portable.yml`: posao `izdanje` za oznaku `v*`
  (oznaka = verzija, 5 ZIP-ova, `IZDANJE.json`, **nacrt** izdanja); verzija u macOS paketu iz koda.
- **Izmena 11.12.2026 (ADR-031, odobrio vlasnik)**: izdanje bez ključa – posao `izdanje` u okruženju
  `izdanje` čeka odobrenje vlasnika, pravi i proverava `IZDANJE.json` i objavljuje izdanje kao
  `github-actions[bot]`; program prihvata samo izdanje tog autora (ime i id) sa fajlovima sa adrese
  tog izdanja; potpis obavezan samo ako je u program ugrađen ključ. Proba (lažni GitHub): prihvatanje
  izdanja iz CI-ja bez potpisa i preuzimanje; odbijanje ručnog izdanja, lažnog „bot“ id-a, izdanja bez
  autora (i sa potpisom), fajla sa druge adrese, izdanja bez opisa paketa; sa ugrađenim ključem
  nepotpisano izdanje odbijeno; alat „proveri“ bez potpisa. Sam CI posao i okruženje sa odobrenjem –
  nisu probani (nema još oznake).
- Paketi servera u izdanju (zahtev vlasnika 11.12.2026): `server.yml` se poziva i iz `portable.yml` za
  oznaku `v*` (`workflow_call`; isti testovi i probna instalacija); posao `izdanje` čeka i njega i u
  izdanje dodaje `DnevnikServer-Linux.tar.gz`, `DnevnikServer-Windows-x64.zip` i
  `KONTROLNI-ZBIROVI.txt`. Program ih ne preuzima (test). Nije probano u CI-ju (nema još oznake).
- Uputstva: `docs/installation/IZDANJE-PROGRAMA.md`, korisničko uputstvo odeljak 9.

### Provereno (macOS ARM64)
- Ed25519: zvanični primeri RFC 8032 (TEST 1–3), poređenje sa `cryptography` (ključ, potpis,
  provera), odbijanje izmenjene poruke/potpisa, tuđeg ključa, `S ≥ L`, pogrešnih dužina.
- Provera/preuzimanje sa lažnim GitHub-om (bez interneta): ponuda i preuzimanje, nema izdanja (404),
  nije novije, tuđi ključ, izmenjen opis, nema ugrađenog ključa, oznaka ≠ opis, nepotpisano izdanje,
  nema platforme, izmenjen/veći ZIP, prekid, bez veze; alat vlasnika (ključ → opis → potpis → provera,
  pogrešna lozinka, izmenjen ZIP).
- Server: 426 bez zaglavlja i sa starijom verzijom, prolaz sa novom; pravi HTTP klijent šalje verziju.

### Nije probano
- Pravo GitHub izdanje (nema još nijednog): CI posao `izdanje` sa odobrenjem, „Proveri nadogradnju“
  protiv pravog GitHub-a i nadogradnja iz preuzetog paketa na Windows-u/macOS-u.
- Ekrani (dugme, napredak, ponuda pri prijavi) – samo provera tipova i `--gui-smoke`.


## Bezbednosni pregled koda Faze 7 (11.12.2026)

Ručni pregled (bez spoljnih alata): prijava, sesije i uređaji; izolacija firmi (RLS, poziv servisa,
prenos podataka); prelazak firme; prilozi; sertifikat i HTTPS u programu; online nadogradnja; logovi.

### Nađeno i ispravljeno
| # | Ozbiljnost | Šta | Ispravka |
|---|---|---|---|
| 1 | srednja | Uloga aplikacije (podaci firmi, RLS) imala je puna prava nad tabelama bez kolone firme, koje RLS ne štiti: `users` (heš lozinke, oznaka vlasnika platforme), `tenants`, `app_meta`, praznici, zakonska pravila, uloge i ovlašćenja. Servisi to nisu zloupotrebljavali, ali greška u servisu ne bi bila zaustavljena u bazi. | Migracija servera `s0005`: pravila/uloge/firme samo čitanje (firma vidi samo svoj zapis); korisnici bez brisanja i bez oznake vlasnika, izmena samo lozinke i brojača neuspelih prijava, samo svog naloga ili člana svoje firme; `app_meta` samo ključevi svoje firme; praznike menja samo vlasnik platforme; `devices`/`sync_state` bez prava. Test `test_app_role_cannot_change_shared_tables`. |
| 2 | niska | Prelazak firme: prilog iz izvoza čiji ID već postoji na serveru preskakao se bez provere, pa bi zapis nove firme mogao da pokazuje na tuđi prilog (potrebni kod vlasnika platforme, nasumičan ID i kontrolni zbir tuđeg priloga). | Postojeći prilog prihvata se samo sa istim sadržajem (ponovljen pokušaj); inače se ništa ne upisuje. Test `test_migration_blob_with_existing_id_must_match`. |
| 3 | niska | Izvoz firme (lični podaci) tokom prelaska čuvao se u sistemskom privremenom folderu; nedovršen izvoz posle restarta servera ostajao je na disku. | Folder `prelazak` pored kopija, u folderu podataka servera; pri pokretanju se brišu ostaci. Test `test_stale_uploads_are_removed_on_start`. |
| 4 | niska | Prijava sa nepostojećim imenom bila je brža (bez provere lozinke) – iz vremena odgovora moglo se zaključiti koja imena postoje. | Ista provera lozinke i za nepostojeće ime. Test `test_unknown_username_costs_a_password_check`. |
| 5 | srednja | Nalog vlasnika platforme prijavljivao se preko mreže samo lozinkom, sa svakog mesta koje vidi server (program ga ne koristi); 5 pogrešnih pokušaja spolja zaključalo bi nalog. | Odluka vlasnika 11.12.2026: prijava vlasnika samo sa samog servera i sa odobrenih adresa (`DNEVNIK_SERVER_VLASNIK_ADRESE`, i mreže `10.0.0.0/24`). Spolja – ista poruka kao pogrešna lozinka, bez provere lozinke i bez brojača (nalog se ne može zaključati), pokušaj u evidenciji. Testovi `test_platform_owner_signs_in_only_on_the_server`, `test_platform_owner_from_approved_addresses`. |

### Otvoreno (niska važnost, nije menjano)
- Promena lozinke ne poništava ostale prijave tog korisnika (važe do 12 h); deaktivacija korisnika i
  opoziv računara važe odmah.

### Pregledano bez nalaza
Tokeni i kodovi (u bazi samo SHA-256; 12 znakova iz 31 – nepogodivi), opoziv računara (odmah
poništava sesije, `DeviceRevoked`), deaktivacija korisnika i firme (proverava se na svaki zahtev),
poziv servisa (samo spisak metoda, `ctx` iz tokena, bez putanja fajlova na serveru, bez zapisa baze
od programa), prilozi (provera firme pod RLS-om + kontrolni zbir), stranica sinhronizacije
(ograničena), veličina zahteva, HTTPS u programu (samo CA firme posle potvrde otiska), ključevi
(0600), logovi servera (bez pristupnog loga i bez poruka grešaka baze), online nadogradnja (potpis,
veličina, SHA-256).

### Provereno
Svi testovi 245 (server), servisi preko API-ja 224, CI-način 199; pyright 0 grešaka u oba načina.
Migracija `s0005` na postojećem serveru radi se sama pri nadogradnji servera (`migriraj`).

## Proba opterećenja – server sa 50.000 reklamacija i dva računara (11.12.2026)

Skripta `tests/performance/server_load.py` (nije deo `pytest`-a): pravi PostgreSQL (pgembed), pravi
HTTP (uvicorn na ovom računaru, **bez TLS-a**), pravi program (lokalne kopije sa SQLCipher-om);
izmišljeni podaci se posle probe brišu. macOS ARM64 (M-serija), server i oba računara na istom Mac-u.

Podaci: 50.000 B2C reklamacija u 6 prodavnica, 1–3 artikla, 30 % u obradi, 1.000 priloga od 150 KB,
prijem tokom 2026 (17.705 sa isteklim rokom). Baza servera 444 MB.

### Nađeno i ispravljeno
- **Prva sinhronizacija je rasla kvadratno** (3.000 reklamacija 13,5 s; 6.000 – 44 s; 50.000 – posle
  17 min prekinuto). Uzrok: u delu izmena zavisni zapis je ponekad stizao pre nadređenog (npr.
  reklamacija pre kupca); dok postoji makar jedna odložena povreda stranog ključa, SQLite pri svakom
  upisu nadređenog zapisa pretražuje cele zavisne tabele. Ispravka: u svakom delu nadređeni zapisi
  pre zavisnih, brisanja obrnuto (`replica._parents_first`); upis reklamacije 2 ms → 0,05 ms. Test
  `test_sync_writes_parents_before_children`.

### Rezultati (50.000 reklamacija)
| Merenje | Vreme |
|---|---|
| Prva sinhronizacija – administrator (528.000 izmena, 1.000 priloga; kopija 391 MB) | 113 s |
| Prva sinhronizacija – prodavac jedne prodavnice (8.355 reklamacija, 188 priloga) | 40 s |
| Sinhronizacija posle jedne izmene | 0,01 s |
| Lista (prva strana / strana 500), filter prodavnica + status, istekli rokovi | 0,01–0,03 s |
| Pretraga po imenu kupca – server / lokalna kopija | 0,19 s / 0,28 s |
| Otvaranje reklamacije, nova reklamacija | 0,01 s |
| Kontrolna tabla | 0,08 s |
| Obaveštenja (200 prikazanih) | 0,81 s |
| Izveštaji za godinu (period, prodavnica, artikal, status, rokovi, vreme, kupac – 50.000 redova) | 0,12–0,54 s |
| 40 zahteva (liste i pretrage) sa dva računara istovremeno | 1,75 s ukupno |

### Napomene
- Prva sinhronizacija je jednom po računaru (i posle opoziva/ponovnog povezivanja) – na 50.000
  reklamacija oko 2 minuta. Od 12.12.2026 prikazuje napredak (vidi niže).
- Prodavac dobija samo svoju prodavnicu, ali server pri tome prolazi kroz ceo dnevnik izmena firme
  (zato 40 s za šestinu podataka).
- Nije mereno: pravi HTTPS i mreža između računara, server na Windows-u/Linux-u, sporiji disk.

## Šabloni prava i pojedinačna prava (ADR-032, 12.12.2026)

- 9 šablona po radnim mestima u trgovini; administrator štiklira pojedinačna prava (unos, vođenje,
  odluka, storno, izveštaji, partneri i artikli); „Vrati na šablon“; korisnici/organizacija samo za
  administratora; sopstvena prava se ne menjaju; promena u evidenciji. Migracije `0005` / `s0006`.
- Ekran: Korisnici → Novi korisnik / **Prava…** (šablon sa opisom, štiklirana prava, stanje
  „Prava šablona“ / „Prilagođena prava“); spisak prikazuje „– prilagođeno“.
- Provereno: lokalno 266, PostgreSQL (`--pg`) 245, preko API-ja (`--api`) 245, CI-način 218; pyright 0;
  `--gui-smoke` (otvara oba dijaloga i proverava izbor šablona). Novi testovi: šabloni (poslovođa
  odluka da / storno ne, knjigovodstvo bez izmena i partnera), prilagođena prava, ista kao šablon →
  šablon, administrator uvek sva prava, sopstvena prava, evidencija; pravila bez baze; pojedinačna
  prava preko pravog servera na drugom računaru (server odbija unos koji nije dat).
- Napomena: program i server moraju biti iz iste izrade (stariji program ne čita nova polja prava sa
  novijeg servera). Pri izdanju v1.0.0 podići `MIN_CLIENT_VERSION` na 1.0.0, da probne verzije pre v1
  same traže nadogradnju.

## Napredak sinhronizacije (12.12.2026)

- Server uz svaki deo izmena šalje i poslednju izmenu firme (`poslednji`, pod RLS-om); program iz toga
  računa procenat. Stariji server polje ne šalje – tada se prikazuje neodređen napredak.
- Prva sinhronizacija: prozor „Prva sinhronizacija“ (korak 1 – podaci %, korak 2 – prilozi n od
  ukupno); rad ide u posebnoj niti, prozor se osvežava. Pozadinska sinhronizacija: napredak u
  statusnoj traci („Sinhronizacija u toku – podaci 45 %“), obaveštenje samo kad se prikaz promeni.
- Provereno: test sa pravim serverom (12 reklamacija, 4 priloga, delovi od 10 izmena: procenat raste
  do 100 %, prilozi 1–4 od 4, statusna traka dobija napredak i posle kraja ga nema); izgled prozora
  pogledan na macOS-u (izmišljeni napredak). Testovi: lokalno 267, `--pg` 246, `--api` 246, CI-način
  218; pyright 0; `--gui-smoke`.
- Zauzeće diska (iz probe opterećenja, 50.000 reklamacija): oko 5–6 KB po reklamaciji bez priloga
  (baza servera i lokalna kopija); prilozi se čuvaju u punoj veličini (šifrovani, ne mogu se
  dodatno sabiti). Server čuva 14 dnevnih kopija baze **sa prilozima** – prostor za kopije ≈ 14 ×
  veličina baze; svaki računar u režimu servera čuva kopiju podataka svog opsega sa prilozima.

## Prostor na disku (ADR-033, 12.12.2026)

- A: fotografije se pri dodavanju smanjuju (1600 px, JPEG 85, uspravno po EXIF-u, bez EXIF/GPS);
  podešavanje firme, 0 = original. B: kopije servera bez sadržaja priloga, prilozi jednom u
  `kopije/prilozi` (samo novi), spisak sa zbirovima, vraćanje upisuje priloge. C: na računare unapred
  samo prilozi otvorenih i reklamacija mlađih od 6 meseci. D: zauzeće u Podešavanjima → Program;
  `dnevnik-server zauzece`.
- Provereno: lokalno 276, `--pg` 255, `--api` 255, CI-način 224; pyright 0; `--gui-smoke`. Novi
  testovi: smanjivanje (položaj iz EXIF-a, veličina, šta se ne dira), kopija sa pravim PostgreSQL-om
  (prilog od 4 bloka u folderu jednom, druga kopija ga ne upisuje ponovo, vraćanje vraća čitljiv prilog,
  oštećen/nedostajući prilog otkriven, brisanje nenavedenih), komanda `zauzece`, preuzimanje po potrebi
  preko pravog servera (bez veze – poruka), zauzeće po folderima. Kartica Program pogledana na macOS-u.
- Nije provereno: vraćanje na drugom (novom) serveru i prelazak Linux ↔ Windows; kopije u Docker-u i
  Planeru zadataka na Windows-u sa novim folderom `prilozi` (komande su iste); prave fotografije sa
  telefona (provereno na napravljenim JPEG-ovima sa EXIF položajem).

## Izbor godine i procena do punog diska (12.12.2026)

- Kontrolna tabla: izbor **Godina** (godina broja reklamacije; samo godine u kojima ima reklamacija i
  „Sve godine“; sama prati najnoviju dok korisnik ne izabere drugu – provereno u prozoru: nova 2027 se
  izabere sama, izbor korisnika ostaje i kad se pojavi 2028, „Poništi“ vraća najnoviju, bez reklamacija
  samo „Sve godine“); kartice i tabela po izabranoj godini; upozorenje ako u drugim godinama ima otvorenih
  reklamacija (nisu zatvorene ni stornirane). Servis: `SearchFilter.year`, `years`, `open_in_other_years`,
  `dashboard(year=…)`; rade i bez veze sa serverom (lokalna kopija).
- Zauzeće: procena do punog diska iz rasta u poslednjih 90 dana (nove reklamacije × prosečna veličina u
  bazi + novi prilozi, puta kopije); bar 14 dana istorije. Server (`dnevnik-server zauzece`): baza +
  14 kopija baze + prilozi dvaput (baza i folder kopija), pretpostavka – isti disk.
- Provereno: lokalno 280, `--pg` 259, `--api` 259, CI-način 224; pyright 0; `--gui-smoke`; ekrani
  pogledani na macOS-u (izmišljeni podaci).

## Kopije servera – jedan fajl po kopiji, raspored (ADR-034, 12.12.2026)

- Kopija = jedan `.kopija` fajl (baza + samo novi prilozi); pri brisanju najstarije prilozi prelaze u
  najstariju preostalu; raspored `dnevnik-server podesi-kopije`; lokalno – broj automatskih kopija u
  Podešavanjima.
- Provereno (pravi PostgreSQL): prilog od 4 bloka u prvoj kopiji, druga sadrži samo novi; posle brisanja
  prve druga sadrži oba i sama je potpuna; vraćanje vraća oba priloga čitljiva, a prilog nastao posle
  kopije nestaje; treća kopija bez priloga; bez ranije kopije u folderu – „Nedostaje 2 priloga“;
  izmenjen fajl – kontrolni zbir (i pri vraćanju). Raspored: čuvanje, sledeći termin, `kopija --auto`
  kad nije na redu ne dira bazu. Lokalno: rotacija po izabranom broju.
- Testovi: lokalno 282, `--pg` 260, `--api` 260, CI-način 229; pyright 0; `--gui-smoke`.
- Nije provereno: Docker i Planer zadataka na Windows-u sa novim fajlovima (komande iste); velike
  kopije (desetine GB) – spajanje prepisuje najstariju kopiju, pa traži toliko slobodnog prostora i vremena.

## Unos datuma i vremena, provera svih kopija (12.12.2026)

- Datum: otkucane cifre se pamte; kada prikaz sa tačkama dodatim pri kucanju nije ispravan, cifre se
  tumače ponovo (7125 → 07.01.2025, 112025 → 01.01.2025); dvosmislene (11125) traže tačke; godina
  1900–2099. Provereno kucanjem u pravom polju (i brisanje pa ponovno kucanje).
- Vreme prijema: 930, 9.30, 9,30 → 09:30; 9 → 09:00; provereno u pravom polju.
- Kopije servera: nedeljna provera celog niza (`proveri-kopije`, `kopija --auto`, ishod u `zauzece`);
  provereno sa pravim PostgreSQL-om: ispravan niz, izmenjen fajl, nedovršen privremeni fajl, ponavljanje
  dok traje problem.
- Testovi: lokalno 284, `--pg` 262, `--api` 262, CI-način 231; pyright 0; `--gui-smoke`.
- Nije provereno: izlaz greške zadatka u Planeru zadataka na Windows-u.

## Više adresa servera (ADR-035, 13.12.2026)

- Rezervne adrese na računaru, prelazak samo kad server na adresi ne odgovara; Podešavanja → Server →
  Adrese servera…; vodič §6a (javna adresa, DDNS, sertifikat, VPN).
- Provereno sa pravim HTTPS serverom: glavna adresa zatvorena → rezervna i pamćenje; adresa koja nije u
  sertifikatu se odbija, rezervna radi; greška servera (404) se ne ponavlja na drugoj adresi; početak od
  poslednje adrese koja je radila; nijedna ne odgovara – poruka; sačuvano podešavanje i token vezan za
  glavnu adresu. Bez mreže: zahtev poslat pa istek vremena – ne ponavlja se; nedostupna adresa se
  preskače bez punog čekanja; stari `server.json`. Prozor „Adrese servera“ u pravom wx prozoru.
- Testovi: lokalno 291, `--pg` 269, `--api` 269, CI-način 236; pyright 0; `--gui-smoke`.
- Nije provereno: pravi ruter (prosleđivanje porta, veza na javnu adresu iz lokalne mreže), DDNS,
  mobilni internet, Windows.- Dopuna: adresa i port u posebnim poljima (povezivanje računara, prelazak firme, adrese servera);
  rezervne adrese već pri povezivanju. Provereno u pravim prozorima (sastavljena adresa, prikaz
  postojeće adrese i porta). Testovi: lokalno 292, `--api` 270, CI-način 237; pyright 0; `--gui-smoke`.

## Nadogradnja iz ZIP-a u radu sa serverom, zatvaranje programa (13.12.2026)

- Prijava vlasnika (Windows): nadogradnja iz ZIP-a ne prolazi, program ponekad ostaje u procesima.
- Uzrok 1: u radu sa serverom radnja posle zatvaranja (zamena fajlova) se nije pokretala – nova verzija
  je raspakovana, program zatvoren, zamena izostala. Sada `run_after_exit` u oba režima.
- Uzrok 2 (verovatan): proces ostaje posle zatvaranja prozora (skriven prozor ili pozadinska
  sinhronizacija koja čeka mrežu); nadogradnja čeka da se stara verzija zatvori (60 s) i odustaje.
  Sada: prozor se odmah sklanja, `ExitMainLoop` posle zatvaranja glavnog prozora, proces se završava
  odmah posle zatvaranja baze (`os._exit` posle `logging.shutdown`).
- Provereno: test da se zamena pokreće i u radu sa serverom (pada na starom kodu); lokalno 294,
  `--api` 272, CI-način 239; pyright 0 (macOS, Windows, Linux); `--gui-smoke`.
- Nije provereno: stvarno zatvaranje i nadogradnja na Windows-u – proba vlasnika.

## Kod bez prepisivanja i mejl iz programa – ADR-036 (13.12.2026)

- Prozor „Kod za novi računar“: Kopiraj kod, Kopiraj poruku, Otvori u mejl programu (`mailto:`), a kad je
  mejl podešen – Kome + Pošalji. Unos koda je i ranije prihvatao mala slova, bez crtica i razmake
  (sada i test preko API-ja).
- Podešavanja → Mejl (administrator): SMTP (`smtplib`, STARTTLS/SSL obavezno, sertifikati sistema),
  lozinka u Keychain/DPAPI; probni mejl; evidencija „mejl.poslat“ bez primaoca.
- Provereno: lokalni probni SMTP server sa STARTTLS i prijavom (pogrešna lozinka, server bez STARTTLS,
  nepouzdan sertifikat, nedostupan server), evidencija lokalno/`--pg`/`--api`, pravi prozori (podešavanje,
  slanje koda); lokalno 300, `--api` 278, CI-način 241; pyright 0 (macOS, Windows, Linux); `--gui-smoke`.
- Nije provereno: pravo slanje preko Gmail-a i otvaranje mejl programa na Windows-u – proba vlasnika.

## Nadogradnja servera sa GitHub izdanja – ADR-037 (13.12.2026)

- `IZDANJE.json`: novi deo `server_paketi` (stari programi ga preskaču); `online_update.check(server=True)`.
- Kontejner: `dnevnik-server nadogradnja [--preuzmi FOLDER]` – provera izdanja, preuzimanje (veličina,
  SHA-256), bezbedno raspakivanje; izlazni kod 3 = nema novije verzije.
- Ubuntu: `nadogradi.sh` (kopija, zamena, slika, pokretanje, zdravlje, vraćanje prethodne verzije),
  `--proveri`, `--stanje`, `--automatski SS:MM | iskljuci` (systemd tajmer); u paketu servera.
- Provereno: lokalno 308, `--api` 286, CI-način 249; pyright 0 (macOS, Windows, Linux); `--gui-smoke`;
  `nadogradi.sh` pod `dash` sa lažnim Docker-om; pravi paket servera prolazi proveru raspakivanja.
  CI `server` dobija pravu proveru izdanja iz kontejnera.
- Nije provereno: prava nadogradnja sa objavljenog izdanja (još nema izdanja) i systemd tajmer na
  pravom Ubuntu-u – proba vlasnika.


## Korisnik sa opsegom prodavnice (prijava vlasnika, 14.12.2026)

- Operater ograničen na jednu prodavnicu: „nema pristup ničemu“, ne može da štampa dokumente.
- Uzrok: opšta provera prava bez mesta (`ctx.require(Action.VIEW)` – pravna lica, prodavnice, šifarnik,
  obaveštenja, izdavanje dokumenta) odbijala je svakog korisnika sa opsegom (opseg ne pokriva „bez mesta“).
- Ispravka: `AuthContext.can_any/require_any` – pravo bar u delu firme, za zajedničke podatke firme; za
  podatke reklamacije i dalje provera sa njenim mestom (izdavanje dokumenta: `add_attachment`). Označavanje
  obaveštenja pročitanim sada proverava i mesto reklamacije. Uprava firme (MANAGE_ORG/USERS) bez izmene.
- Provereno: test (pada na starom kodu) lokalno, `--pg`, `--api`; lokalno 309, `--pg` 287, `--api` 287,
  CI-način 250; pyright 0 (macOS, Windows, Linux); `--gui-smoke`. Provera je i na serveru – potrebna
  nadogradnja servera i programa.

## Sinhronizacija zastala posle preračuna rokova (prijava vlasnika, 14.12.2026)

- Dnevnik programa: „Osvežavanje lokalne kopije nije uspelo – UNIQUE constraint failed: complaint_deadlines“,
  ponavljano svakog minuta.
- Uzrok: posle promene statusa server preračunava rokove (stari redovi obrisani, novi sa novim ID-jem);
  lokalna kopija je u delu izmena upisivala nove pre brisanja starih.
- Ispravka (`replica._parents_first`): prvo brisanja (zavisni pre nadređenih), pa upis. Zaglavljena kopija
  se sama oporavlja pri sledećoj sinhronizaciji (deo se primenjuje u jednoj transakciji, kursor nije
  pomeren). Menja se samo program na računarima – server ne.
- Provereno: test sa pravim serverom (pada na starom kodu istom greškom); lokalno 310, `--pg` 288,
  CI-način 250; pyright 0 (macOS, Windows, Linux).

## Zahtevi iz probe 14.12.2026 (ADR-038) – deo 1

- Enter u pretrazi: na Windows-u Enter u polju pretrage šalje samo događaj pretrage – `widgets.on_search`
  (Enter i lupa, jedan pritisak = jedna pretraga) u sva četiri polja. Na Windows-u nije probano.
- Opseg: dugme „Opseg…“ – ako korisnik već ima opseg, pitanje „Zameni / Dodaj uz postojeći“.
- Izmena korisnika (ime, korisničko ime) i brisanje samo nikad prijavljenog korisnika; ostali –
  deaktivacija, spisak bez neaktivnih („Prikaži i neaktivne“). Server: migracija **s0007** (UPDATE
  `username`, `display_name`; DELETE nad `users` uz RLS: nije vlasnik, nikad prijavljen, nije član druge
  firme – provera funkcijom sa pravima vlasnika šeme). Kopija na računaru: korisničko ime obrisanog
  korisnika se oslobađa (novi korisnik istog imena ne ruši sinhronizaciju).
- Provereno: testovi lokalno 312, `--pg` 290, `--api` 290, CI-način 251; RLS test (druga firma,
  vlasnik, prijavljivan korisnik – 0 redova); sinhronizacija posle ponovne upotrebe imena (pada bez
  ispravke); pyright 0; `--gui-smoke`. Izgled ekrana „Korisnici“ nije pogledan ručno.

## Zahtevi iz probe 14.12.2026 (ADR-038) – deo 2: nalog prodavnice i pregled robe

- **Nalog prodavnice:** `tenant_users.sellers` (imena, jedno po redu). Posle prijave „Ko radi?“; levo
  dole „Prodavac: …“ i „Promeni prodavca“. Izabrani prodavac je u `AuthContext.extra["prodavac"]`;
  na serveru se pamti uz prijavu (`api_sessions.seller_name`, `POST /api/v1/prodavac` – ime mora biti
  sa spiska naloga), pa ga server dodaje u prava svakog zahteva; posle ponovne prijave program ga sam
  ponovo šalje. Upisuje se u `complaints.seller_name` i `complaint_status_history.seller_name`. Nalog sa
  prodavcima bez izabranog prodavca ne unosi reklamaciju i ne menja status.
- **Pregled robe:** `send_to_inspection` / `inspection_returned` (kuda, datumi, napomena; upis u
  istoriju); dugme „Poslato na pregled…“ / „Vraćeno sa pregleda…“; blok „Pregled robe“ na kartici Podaci.
- Migracije: lokalna **0006**, serverska **s0008** (kolone se dodaju bez ponovnog pravljenja tabela –
  okidači istorije ostaju). Format izvoza: nove kolone (IZVOZ-FORMAT).
- Usput: dugmad u prozoru reklamacije se u novom redu više ne razvlače preko cele širine.
- Provereno: testovi lokalno 314, `--pg` 292, `--api` 292, CI-način 252; test sa pravim serverom (izbor
  prodavca, pogrešno ime odbijeno, prodavac ostaje posle ponovne prijave, upis uz reklamaciju); pyright 0
  (macOS, Windows, Linux); `--gui-smoke`; snimci ekrana na macOS-u (Korisnici sa kolonom Prodavci,
  „Prodavci“, „Ko radi?“, prodavac levo dole, Podaci reklamacije, „Vraćeno sa pregleda“). Windows – nije
  probano.
