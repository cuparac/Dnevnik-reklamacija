---
name: dnevnik-reklamacija
description: Obavezna arhitektonska pravila projekta "Dnevnik reklamacija" (wxPython desktop, B2B/B2C reklamacije, multi-tenant, lokalni podaci, kasnije FastAPI/PostgreSQL/Flutter). Učitaj PRE svakog planiranja, pisanja ili izmene koda, šeme baze, zavisnosti, build-a ili dokumentacije u ovom repozitorijumu, i pre svakog predloga koji menja tehnologiju, strukturu, bezbednost, uloge ili način čuvanja podataka.
---

# Dnevnik reklamacija – obavezna pravila projekta

Vlasnik softverskog proizvoda, izvornog koda i platforme je korisnik ovog repozitorijuma
("vlasnik proizvoda"). Ovaj skill je sažetak dogovorene arhitekture. Detalji i obrazloženja:
`docs/architecture/ODLUKE.md` (ADR), `docs/installation/KOMPATIBILNOST.md`,
`docs/architecture/FAZA-1-IZVESTAJ.md`. Ako se ovaj fajl i ADR razlikuju, važi novija
odluka vlasnika – a razliku prijavi.

## 0. Kontrola izmena – NAJVAŽNIJE PRAVILO

Nijedno odstupanje od ovog dokumenta ne sme se uraditi tiho. Pre nego što:
- promeniš tehnologiju, biblioteku, verziju Pythona ili zaključanu verziju paketa,
- promeniš strukturu projekta, šemu baze van Alembic migracije, lokaciju podataka,
- uvedeš novu zavisnost (posebno nativnu), mrežnu komunikaciju ili spoljni servis,
- oslabiš bezbednost, tenant izolaciju, audit ili integritet podataka,
- preskočiš fazu ili implementiraš buduću funkcionalnost pre vremena,
- protumačiš nejasan ili kontradiktoran zahtev,

**STANI** i vlasniku proizvoda prikaži: šta predlažeš, zašto, koje su posledice (platforme,
podaci, migracije, licence, bezbednost), alternative – i sačekaj izričitu saglasnost.
Odobrenu odluku upiši kao novi ADR u `docs/architecture/ODLUKE.md`.

Nikad ne tvrdi da je nešto testirano, podržano ili završeno ako nije stvarno pokrenuto i
provereno. Platformu koju nisi fizički testirao označi "pripremljeno, nije testirano"
(Rosetta/emulacija se posebno navodi).

## 1. Vlasništvo i uloge

- **Platform Owner** (vlasnik platforme) – sistemska uloga van tenanata. Upravlja firmama,
  licencama, verzijama, globalnim podešavanjima, obaveštenjima, uređajima, stanjem sistema.
  **Nema podrazumevani pristup** sadržaju reklamacija i ličnim podacima klijenata; pristup
  radi podrške samo uz posebno, vremenski ograničeno odobrenje i upis u audit.
- **Tenant Administrator**, **Manager**, **Operator**, **Read Only** – unutar firme.
- Ovlašćenja = radnja (pregled, unos, izmena, odobravanje, izvoz, brisanje) × opseg
  (tenant, pravno lice, prodavnica, B2B/B2C). Provera **u servisnom sloju**, nikad samo
  sakrivanjem dugmadi.
- **Zabranjeno**: podrazumevane lozinke, nalozi ugrađeni u kod, skriveni/backdoor pristup,
  lozinke ili ključevi u običnom tekstu. Prvo pokretanje na računaru klijenta pravi firmu i
  njenog administratora (ADR-018); nalog vlasnika platforme pripada serveru i ne pravi se
  lokalno, a ne može se obrisati/deaktivirati običnom administracijom. Lozinke: spori heš
  (`hashlib.scrypt`). MFA, opoziv sesija/uređaja, brute-force zaštita – serverska faza,
  šema se priprema ranije.
- Klijent je vlasnik svojih poslovnih podataka i mora moći da ih izveze.

## 2. Platforme i tehnologije (zaključano)

| Platforma | Arhitektura | Napomena |
|---|---|---|
| Windows 10 32-bit | x86 | pravi 32-bitni exe, bez 64-bit zavisnosti |
| Windows 10/11 | x64 | |
| Windows ARM | ARM64 | nativno, bez x64 emulacije |
| macOS Intel | x86_64 | |
| macOS Apple Silicon | ARM64 | |

Python 3.14; wxPython 4.3.1; SQLAlchemy 2.1.10; Alembic 1.20.1; ReportLab 5.1.3;
openpyxl 3.1.5; pypdfium2 5.15.2 (pregled/štampa PDF-a, ADR-022 – traži macOS ≥ 13);
PyInstaller 6.22.3; pytest 9.2.0. Upravljanje: `uv` + `uv.lock`.
Svaka nova zavisnost mora imati binarni paket (wheel) za **svih 5** arhitektura – proveri
na PyPI pre predloga. `cryptography` je isključena iz desktop programa (nema Win x86 ni macOS Intel); dozvoljena je
samo u serverskoj grupi za šifrovanje priloga na serveru (ADR-029).
Enkripcija: `sqlcipher3-wheels` za bazu i za zasebnu bazu priloga (ADR-006, odobreno).
U pretrazi ne koristiti korelisani `EXISTS` – greška u SQLite 3.51.1 (ADR-016).
Budućnost (ne raditi sada): FastAPI + PostgreSQL (RLS), Flutter mobilna aplikacija preko API-ja.
wxPython se nikad ne pokreće na mobilnim uređajima.

## 3. Struktura i slojevi

```
src/reklamacije/core/            poslovna logika – NE uvozi wx; domen ne zavisi od GUI-ja
src/reklamacije/infrastructure/  baza, putanje, backup, dokumenti, bezbednost, sinhronizacija
src/reklamacije/apps/desktop/    wxPython – samo prikaz i pozivi servisa
tests/{unit,integration,platform}
installers/pyinstaller/          jedan spec, build NATIVNO po arhitekturi
.github/workflows/portable.yml   matrica za svih 5 platformi
android/                         Flutter aplikacija (ADR-054); alati u alati-android/ (nisu u gitu)
```
Tipizacija, jasna imena, bez nepotrebne složenosti, bez lažnih funkcija i dugmadi koja
ništa ne rade.

## 4. Podaci, lokacija i offline

- Podaci **nikada** pored exe-a, u Portable folderu, na Desktopu, u Downloads ili javnim
  folderima. Lokacija:
  - Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija\` (`Data\`, `Backups\`, `Config\`, `Logs\`)
  - macOS: `~/Library/Application Support/MJ/DnevnikReklamacija/` (dozvole 700)
- Bez administratorskih privilegija. Ako lokacija nije upisiva: jasna poruka, **bez tihog
  premeštanja**. Brisanje/zamena/premeštanje foldera aplikacije ne sme dirati podatke.
- Lokalna kopija sadrži sve potrebno za rad bez interneta: baza + fizički svi prilozi,
  fotografije, PDF-ovi, generisani dokumenti, šifarnici, stanje sinhronizacije. Sme da
  sadrži samo podatke za koje korisnik/uređaj ima pravo.
- Prva verzija radi potpuno lokalno, bez obavezne mreže; ništa se ne šalje na internet bez
  izričitog zahteva. Status na ekranu: Online / Offline / Sinhronizacija u toku / Potrebna
  sinhronizacija + vreme poslednje uspešne sinhronizacije (dok nema servera: "Lokalni režim").
- Lokalni režim bez servera = pun unos i izmene (ADR-011). Kada se uvede server: offline je u
  prvoj verziji samo za pregled. Izuzetak (ADR-045, odobrio vlasnik 20.12.2026): nova B2C reklamacija na
  računaru određenom za prodavnicu.
- Priprema za sinhronizaciju (ne implementirati server/sync sada): UUID (v7), `created_at`,
  `updated_at`, `version`, `updated_by`, meko brisanje, `sync_state`, `pending_changes`,
  delta-sinhronizacija sa nastavkom prekida, kontrola konflikata – stariji podaci nikad ne
  prepisuju novije. Ograničeno trajanje offline pristupa; opoziv važi pri sledećem
  povezivanju (ne predstavljati ga kao trenutno brisanje).

## 5. Baza i integritet

- SQLite: `foreign_keys=ON`, WAL, `busy_timeout`; šemu vodi **isključivo Alembic**.
- Multi-tenant od početka: Platforma → Tenant → Pravno lice → Prodavnica → Reklamacija.
  Svaka poslovna tabela ima `tenant_id`; složeni strani ključevi `(tenant_id, id)` sprečavaju
  mešanje tenanata; UUID ključevi; indeksi za pretragu.
- Snimak podataka prodavnice/firme čuva se u reklamaciji (istorija se ne menja).
- Reklamacija se **nikad** ne prijavljuje kao sačuvana ako podaci ili obavezni prilozi nisu
  zaista upisani (transakciono). Svaki prilog ima ispravnu vezu sa reklamacijom.
- Provera integriteta pri pokretanju i periodično; oštećena baza se čuva za dijagnostiku,
  nikad se automatski ne prepisuje; ponuditi oporavak iz kopije.
- Praćenje prostora na disku i upozorenje. Ne brisati priloge/kopije bez definisanog pravila.

## 6. Backup, migracije, nadogradnja

- Backup isključivo SQLite Backup API-jem (WAL-bezbedno) + kopija priloga, provera
  integriteta svake kopije, čuvanje više kopija, ručno i automatski, izvoz na eksterni disk,
  vraćanje iz kopije, jasna poruka o neuspehu.
- Obavezan backup pre svake migracije i nadogradnje; neuspela migracija čuva original.
- Nova verzija nikad ne sme prepisati bazu praznom bazom; proverava verziju baze/aplikacije.

## 7. Bezbednost i privatnost

- Enkripcija baze i poverljivih priloga; ključ odvojen od baze (Windows DPAPI, macOS
  Keychain); zaključavanje posle neaktivnosti; otključavanje autentifikacijom.
- Minimizacija ličnih podataka; **bez ličnih podataka u logovima**; parametrizovani upiti
  (bez SQL injection-a); bezbedno rukovanje prilozima i putanjama.
- Audit log je append-only (trigeri zabranjuju UPDATE/DELETE, heš lanac): korisnik, vreme
  (UTC), vrsta aktivnosti, tip i ID objekta. Beleži: reklamacije, statuse, rokove, priloge,
  prava, prijave/odjave, izvoz/uvoz, administratorske radnje, sinhronizaciju.
- Kontrolisano uklanjanje lokalne kopije samo uz upozorenje i potvrdu administratora.
- Usklađenost sa propisima RS o zaštiti podataka o ličnosti – tehnika sama ne garantuje
  pravnu usklađenost; nejasno označi za pravnu proveru.

## 8. Poslovna pravila

- **Numeracija**: nezavisna po prodavnici (B2C) i po pravnom licu (B2B); nikad globalna.
  Podešavanja: početni/sledeći broj, prefiks, sufiks, broj cifara, format, godišnji reset.
  Dodela transakciono, bez duplikata; storno/brisanje ne oslobađa broj.
- **B2C**: podaci prodavnice se popunjavaju automatski; zahtevi potrošača po zakonu.
  **B2B**: ugovorni rokovi po partneru/ugovoru – potrošački rokovi se ne primenjuju automatski.
- **Statusi**: Primljena, Čeka se pregled, U obradi, Čeka se dodatna dokumentacija, Čeka se
  izjašnjenje potrošača, Prihvaćena, Delimično prihvaćena, Odbijena, Čeka se realizacija,
  Realizovana, Zatvorena, Stornirana – samo dozvoljeni prelazi, svaka promena u istoriji.
- **Zakonski rokovi**: nikad hardkodovani; tabela `legal_rules` (osnov i član, vrednost,
  način računanja, kalendarski/radni dani, važenje od-do, kategorija). Izvori isključivo
  zvanični (pravno-informacioni-sistem.rs, nadležno ministarstvo). Nejasnoće se dokumentuju i
  šalju na pravnu proveru – **nikad ne izmišljaj pravilo**. Testovi sa unapred proverenim
  očekivanim rezultatima. U aplikaciji su pravila samo za pregled; menjaju se isključivo
  nadogradnjom (migracijom). Zakonski praznici se dodaju sami, ostale neradne dane unosi firma (ADR-019, ADR-058).
- Dokumenti: PDF sa Unicode fontom (latinica i ćirilica), podaci pravnog lica i prodavnice.
  Datum `DD.MM.YYYY`, valuta RSD, jezik srpski latinica (priprema za ćirilicu).
- Izvoz kompletnih podataka firme (verzionisan, dokumentovan format, sa prilozima i vezama) i
  kontrolisan uvoz sa proverom integriteta i bez dupliranja.
- Licenciranje/pretplate/uređaji: samo šema i priprema, odvojeno od logike reklamacija.

## 9. Portable distribucija

ZIP po arhitekturi: `DnevnikReklamacija-{Windows-x86|Windows-x64|Windows-ARM64|macOS-Intel|macOS-ARM64}-Portable.zip`.
Bez instalacije Pythona. Build samo nativno (CI matrica). Klasični instaleri – kasnije.
Pre komercijalne distribucije: potpisivanje (Apple Developer ID / Windows sertifikat) i
THIRD-PARTY-NOTICES.

## 10. Faze (ne preskakati)

1. Analiza i tehnički prototip – **završeno na macOS-u**; Windows build-ovi samo pripremljeni.
2. Baza i poslovna logika – **završeno** (izveštaj: `docs/architecture/FAZA-2-IZVESTAJ.md`).
3. Desktop interfejs – **završeno na macOS-u** (izveštaj: `docs/architecture/FAZA-3-IZVESTAJ.md`).
4. Dokumenti i izveštaji – **završeno na macOS-u** (izveštaj: `docs/architecture/FAZA-4-IZVESTAJ.md`).
5. Portable za svih 5 platformi – **završeno** (izveštaj: `docs/architecture/FAZA-5-IZVESTAJ.md`); Windows na CI virtuelnim mašinama, a vlasnik ga je ručno proverio na fizičkom Windows 11 ARM64 (07.12.2026); macOS Intel pod Rosetta 2.
6. Završna provera – **urađeno** (izveštaj: `docs/architecture/FAZA-6-IZVESTAJ.md`; tehnički izveštaj i
   poznata ograničenja: `docs/architecture/TEHNICKI-IZVESTAJ.md`; korisničko uputstvo: `docs/KORISNICKO-UPUTSTVO.md`).
7. Server i više računara (ADR-028, posle Faze 6 po redosledu vlasnika: server → online
   nadogradnja → priprema za stvarni rad) – plan `docs/architecture/FAZA-7-PLAN-SERVER.md`, izveštaj
   `docs/architecture/FAZA-7-IZVESTAJ.md`; podfaze 7.2–7.6, posle svake čekanje na vlasnika.
   Server: `apps/server` (FastAPI), `infrastructure/server_db` (PostgreSQL, sopstvena Alembic grana
   `s0001…`, RLS po `tenant_id` preko `app.tenant_id`, uloga `dnevnik_app`), `core/services/server_access.py`.
   Grupe `server`/`server-dev` nisu podrazumevane (`uv sync --group server --group server-dev`);
   testovi servera `tests/server` traže isključen sandbox (pgembed pokreće PostgreSQL).
Posle svake faze: izveštaj o urađenom, neurađenom, problemima – i čekanje na vlasnika.

Odobreno 06.12.2026: ADR-002 (struktura), ADR-006 (SQLCipher baza + zasebna SQLCipher baza
priloga, ključ u DPAPI/Keychain), ADR-011 (lokalni režim bez servera = pun unos), ADR-013 (Noto Sans),
ADR-014 (Pyright). Faza 2 (tehničke, u okviru arhitekture): ADR-015 servisni sloj,
ADR-016 SQLite 3.51.1, ADR-017 rezervne kopije. Faza 3: ADR-018 prvo pokretanje (odobrio
vlasnik), ADR-019 zakonska pravila samo pregled (odobrio vlasnik), ADR-020 tehničke odluke
GUI-ja (prezenteri, UTC/lokalno vreme, privremene kopije priloga, `--gui-smoke`), ADR-021 izbor
izgleda svetli/tamni/sistemski (odobrio vlasnik; boje samo iz palete u `theme.py`, nikad heks u ekranu).
Faza 5: ADR-023 (ikonica, THIRD-PARTY-NOTICES, provera arhitekture). Faza 6: ADR-024 (oporavak
oštećene baze pri pokretanju – samo administrator, provera u kopiji; uputstvo u paketu).
Faza 4: ADR-022 (odobrio vlasnik) – pypdfium2 pregled i štampa, `Document` model nezavisan od
formata (šabloni u `core/documents`, PDF u `infrastructure/documents/pdf.py`), pismo dokumenata
po pravnom licu (`core/script.py`, `Raw` se ne preslovljava), izdati dokument = šifrovan prilog
„generisan“ + audit, izveštaji traže pravo izvoza i beleže izvoz, izvoz/uvoz firme po formatu
`docs/database/IZVOZ-FORMAT.md` (uvoz nikad ne menja postojeće zapise), migracije sa
isključenim FK + `foreign_key_check`.
Faza 5: ADR-023 – ikonica (`installers/ikonica`, izlaz u `assets/icons`), THIRD-PARTY-NOTICES
se pravi pri build-u (`third_party.py`), `check_binaries.py` proverava arhitekturu svakog
binarnog fajla; macOS Intel se gradi iz `.venv-intel` (x86_64 Python, `arch -x86_64`).
Posle ručne provere vlasnika (Win11 ARM64): ADR-025 (odobrio vlasnik) – lozinka: bilo koja
neprazna, najmanju dužinu bira administrator (`lozinka_min_znakova`); datumi sa automatskim
tačkama i kalendarom (`DateInput`); obavezna polja sa „*“ provera u servisu; izmena artikala
(`save_item`); šifarnik artikala + uvoz iz Excel-a (`product_excel.py`); šablon izgleda
dokumenata po pravnom licu (JSON, `core/documents/style.py`, migracija 0003,
`docs/documents/SABLON-DOKUMENATA.md`).

GUI pravila: `apps/desktop` samo prikazuje i poziva servise (`run_action` za poruke grešaka);
formatiranje/parsiranje ide u `presenters.py` (testirano bez wx); svaki tekst kroz `_()`;
posle izmene GUI-ja pokrenuti `uv run dnevnik-reklamacija --gui-smoke` i pogledati ekran.

## 11. Radni postupak

- Testovi se pišu uz funkcionalnost i **pokreću** posle svake značajne izmene:
  `uv run pytest`. Test koji je samo napisan nije uspešan test.
- Pre slanja svake izmene: novi server uz starije programe, `uv run pytest -s tests/server/test_old_clients.py`
  (zahtev vlasnika 24.12.2026 – računari se ne nadograde uvek na vreme). U izveštaju navesti koje su izmene probane.
- Sve korisničke poruke i greške na srpskom, razumljive korisniku.
- Licence novih zavisnosti proveriti pre uvođenja (bez nejasnih licenci).
- Git: commit/push samo na zahtev vlasnika; tajne se nikad ne commit-uju.
- Trošak: ne povećavati potrošnju (sub-agenti, plaćeni dodaci, automatski LLM pregledi,
  spoljni servisi) ako nije neophodno; pregled koda/bezbednosti pokretati ručno po potrebi.
- Aplikacija mora ostati upotrebljiva sa velikim brojem reklamacija (indeksi, paginacija).
ADR-026 (zahtev vlasnika): više serijskih brojeva po artiklu (jedan po redu, ≤ količine, bez
ponavljanja – `core/complaints/serials.py`, migracija 0004); uvoz poslovnih partnera iz Excel-a
(`partner_excel.py` – samo PIB od 9 cifara, JMBG/fizička lica se ne uvoze, ugovoreni rokovi se ne
menjaju). Fajlovi firmi koje vlasnik dostavi (`Gumapromet doc/`) se nikad ne commit-uju.
Posle provere ADR-026: serijski brojevi smeju da se ponove; brisanje artikla = logičko + razlog +
upis u nepromenljivu istoriju (`remove_item`); predlozi iz šifarnika dok se kuca
(`suggest_products`); uvoz iz Excel-a sa prepoznavanjem kolona i prozorom za izbor kolona
(`excel_table.py`, `import_dialogs.py`) – sopstveni format (primer fajla) je primaran.
ADR-027 (odobrio vlasnik): nadogradnja iz ZIP-a u programu (`infrastructure/update.py`, `PAKET.json`
u paketu, pomoćni režim `--dovrsi-nadogradnju`, podaci se ne diraju); online nadogradnja tek u
završnoj fazi (posebna odluka); reset za probu – privremeno (`TEST_RESET_ENABLED`), briše Data i
Config osim ključa, kopije ostaju.
