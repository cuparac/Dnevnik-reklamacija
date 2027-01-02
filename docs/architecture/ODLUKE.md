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
nije napravljen – Flutter aplikacija biće zaseban repozitorijum/projekat. (Izmenjeno u ADR-054: kod je u folderu `android/`.)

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
| Backup preko Backup API-ja, rotacija, provera | 1 ✅ (baza), 2 ✅ (prilozi, vraćanje, izvoz na spoljni disk) |
| Enkripcija baze i priloga, ključevi, zaključavanje | 2 ✅ (servisni sloj; ekran zaključavanja u 3) |
| Tenant/uloge/Platform Owner/vlasnički nalog | 2 ✅ |
| Audit log (append-only) | 2 ✅ |
| Izvoz/uvoz kompletnih podataka firme (verzionisan format) | 4 |
| Oporavak od oštećenja (čuvanje oštećene baze) | 2 ✅ |
| Status Online/Offline/Sinhronizacija | 3 (prikaz), server kasnije |
| Uređaji, opoziv, ograničen offline pristup, licence, MFA | Serverska faza (priprema šeme u 2) |

## ADR-013 Font za dokumente – P (odobrio vlasnik 06.12.2026)
Noto Sans (Regular, Bold; statični TTF iz zvanične distribucije notofonts), licenca SIL Open
Font License 1.1 – dozvoljava ugrađivanje i distribuciju u komercijalnom proizvodu. Fajlovi i
licenca u `src/reklamacije/assets/fonts/`. Sistemski fontovi se više ne koriste.

## ADR-014 Pyright – P (odobrio vlasnik 06.12.2026)
`pyright[nodejs]` (Node dolazi kao Python paket, bez globalne instalacije) u `dev` grupi za
proveru tipova u CI-ju i lokalno kao alat za pyright-lsp plugin. Ne povećava trošak.

## ADR-015 Servisni sloj i modeli – P (Faza 2, tehnička odluka u okviru dogovorene arhitekture)
- Čista pravila domena (statusi i prelazi, računanje rokova, format broja, ovlašćenja) su u
  `core/complaints`, `core/deadlines`, `core/numbering`, `core/security` i ne zavise od baze.
- Servisi (`core/services`) koriste SQLAlchemy modele iz `infrastructure/database/models.py`
  direktno (bez dodatnog sloja repozitorijuma) – manje koda, a ista logika kasnije radi i u
  FastAPI serveru. `core` i dalje nikad ne uvozi wx.
- Svaka provera prava je u servisu (`AuthContext.require`), nikad samo u GUI-ju.
- `user_permissions`: bez redova = korisnik vidi celu firmu u okviru svoje uloge; jedan ili
  više redova = vidi samo zbir navedenih opsega (pravno lice / prodavnica / modul).
- Šema baze priloga (`prilozi.db`) verzioniše se preko `PRAGMA user_version`, ne Alembic-om –
  ima dve jednostavne tabele i odvojena je od glavne baze (ADR-006).
- Vreme prijema reklamacije (`received_at`) je lokalno vreme kako ga unosi radnik; tehnička
  vremena (`created_at`, audit) su UTC.

## ADR-016 Zaobilaženje greške SQLite 3.51.1 – P (Faza 2)
`sqlcipher3-wheels` 0.5.7 sadrži SQLite 3.51.1. Testovi su pokazali da korelisani
`EXISTS (... AND kolona IN (...))` nad složenim jedinstvenim indeksom vraća duplirane redove
(greška optimizatora). Pravilo: u upitima pretrage koristi se `id IN (podupit)` umesto
korelisanog `EXISTS`. Test `test_search_and_dashboard` čuva ovo ponašanje. Pri nadogradnji
`sqlcipher3-wheels` proveriti da li je greška ispravljena.

## ADR-017 Rezervne kopije – P (Faza 2)
Kompletna kopija = folder `Backups/<oznaka>-<vreme>/` sa `reklamacije.db`, `prilozi.db` i
`manifest.json` (format, revizija šeme, verzija programa, sha256 i veličina fajlova). Oznake:
`rucno` (ne briše se automatski), `auto` (čuva se poslednjih 10), `pre-nadogradnje`; pre svake
migracije se pravi i kopija glavne baze `pre-migracije-<revizija>`. Kopije su šifrovane istim
ključem – za vraćanje na drugom računaru potreban je ključ za oporavak. Vraćanje: provera
kopije → dotadašnji fajlovi se premeštaju (ne brišu) u `Data/database/pre-vracanja-<vreme>/` →
otvaranje i migracija → zapis u audit; ako ne uspe, vraćaju se prethodni fajlovi. Baza koju je
napravila novija verzija programa se ne otvara i ne menja.

## ADR-018 Prvo pokretanje na računaru klijenta – P (odobrio vlasnik 06.12.2026)
Pri prvom pokretanju (baza bez ijednog korisnika) aplikacija prikazuje ključ za oporavak, a
zatim formular „Firma + njen administrator“: naziv firme, korisničko ime, ime i lozinka.
Kreiraju se firma (tenant), korisnik i članstvo sa ulogom Administrator firme, uz zapis
`instalacija.podesena` u auditu (`SetupService.create_local_installation`, dozvoljeno samo
jednom). **Nalog vlasnika platforme se ne pravi na računaru klijenta** – on pripada serveru i
dolazi sa serverskom fazom. Nema podrazumevanih naloga ni lozinki. Ako je korisnik član više
firmi, posle prijave bira firmu, a u gornjoj traci se pojavljuje „Promeni firmu…“.

## ADR-019 Zakonska pravila i praznici u aplikaciji – P (odobrio vlasnik 06.12.2026)
Zakonska pravila (`legal_rules`) u aplikaciji su **samo za pregled** (Podešavanja → Zakonska
pravila, sa osnovom, važenjem i oznakom „čeka pravnu proveru“). Nova ili izmenjena pravila
stižu isključivo nadogradnjom programa (Alembic migracija) posle provere iz zvaničnih izvora.
Praznike (neradne dane) unosi firma sama; dodavanje/brisanje praznika i promena broja dana za
podsetnik preračunavaju rokove svih otvorenih reklamacija i upisuju se u audit.

## ADR-020 Tehničke odluke desktop interfejsa – P (Faza 3)
- **Izgled**: ~~uvek svetla tema~~ – zamenjeno odlukom ADR-021.
- **Prezenteri**: formatiranje i unos (DD.MM.GGGG, RSD, srpski zapis brojeva, stanje rokova)
  su čiste Python funkcije u `apps/desktop/presenters.py`, testirane bez GUI-ja. Svi tekstovi
  prolaze kroz `_()`; `i18n.to_cyrillic` priprema ćirilicu.
- **Vreme**: vreme prijema je lokalno poslovno vreme (`fmt_datetime`); sistemska vremena
  (istorija statusa, prilozi, audit) čuvaju se u UTC i prikazuju preko `fmt_timestamp`, koji ih
  pretvara u lokalno vreme (SQLite ne čuva vremensku zonu).
- **Otvaranje priloga**: prilog se dešifruje u privremenu kopiju u `Data/privremeno/` i otvara
  podrazumevanim programom sistema; folder se prazni pri pokretanju i zatvaranju programa.
  To je jedino mesto gde prilog privremeno postoji nešifrovan (pod dozvolama korisnika).
- **Velike liste**: tabela reklamacija je virtuelna (`LC_VIRTUAL`), sa sortiranjem i
  stranicama od 100 redova na strani servisa.
- **Zaključavanje**: neaktivnost se meri na nivou aplikacije (`FilterEvent`); posle isteka
  sadržaj se sakriva i traži se lozinka. Automatska rezervna kopija se pravi po podešenom
  intervalu dok je program otvoren i pri pokretanju.
- **Provera GUI-ja**: `--gui-smoke [--seconds N]` otvara glavni prozor nad privremenim
  šifrovanim podacima sa nasumičnom lozinkom i primerom reklamacija, prolazi kroz sve
  stranice, B2B režim i detalj reklamacije; greška vraća izlazni kod 1 (test
  `test_gui_smoke` i korak u CI-ju nad zapakovanom aplikacijom).

## ADR-021 Izbor izgleda: svetli, tamni ili sistemski – P (odobrio vlasnik 07.12.2026)
Zamenjuje tačku „svetla tema“ iz ADR-020.
- Korisnik bira izgled u Podešavanja → Opšte: **Sistemski**, **Svetli** (podrazumevano) ili
  **Tamni**. To je podešavanje računara, ne firme: čuva se u `Config/izgled.json` (bez ličnih
  podataka), jer se izgled mora znati pre prvog prozora i pre prijave. Svaki korisnik ga može
  promeniti. Neispravan fajl → podrazumevani svetli izgled.
- Primena: pri pokretanju, pre prvog prozora (`wx.App.SetAppearance`). Promena važi od
  sledećeg pokretanja – na macOS-u je provereno da se promena u toku rada ne primeni na sve
  elemente, a na Windows-u wxPython dozvoljava promenu samo pre prvog prozora.
- Boje: dve palete u `apps/desktop/theme.py` (`LIGHT`, `DARK`, statusi `STATUS_LIGHT` /
  `STATUS_DARK`). Ako sistem ne prihvati zahtev, paleta prati stvarni izgled sistema, da tekst
  ostane čitljiv. Test proverava kontrast (WCAG AA, najmanje 4,5:1) za sve parove teksta i
  pozadine u obe palete.
- Windows: tamni režim je u wxPython-u 4.3.1 označen kao **eksperimentalan** i nije testiran
  (nema Windows računara) – zato je podrazumevan svetli izgled. macOS: provereno.
- Provera: `--gui-smoke --izgled sistemski|svetli|tamni`; testovi i CI pokreću svetli i tamni.

## ADR-022 Dokumenti, izveštaji, izvoz/uvoz – P (Faza 4, odobrio vlasnik 07.12.2026)
- **Pregled i štampa**: ugrađeni pregled PDF-a (`apps/desktop/pdf_preview.py`) – strane iscrtava
  **pypdfium2 5.15.2** (PDFium; BSD-3/Apache-2.0 + licence zavisnosti), štampa ide kroz
  sistemski dijalog (`wx.Printout`). Odštampano = sačuvani PDF (jedan izvor). pypdfium2 ima
  wheel za svih 5 arhitektura; `libpdfium.dylib` traži **macOS 13+** → `LSMinimumSystemVersion`
  13.0 (ranije 11). Odobrio vlasnik („Ugrađeni pregled“).
- **Model dokumenta**: `core/documents/model.py` (`Document`, blokovi) je nezavisan od formata;
  šabloni `core/documents/templates.py` (potvrda o prijemu, odgovor, produženje roka, zahtev za
  dokumentaciju, realizacija, interni list), crtanje `infrastructure/documents/pdf.py`
  (ReportLab, ugrađeni Noto Sans). Rokovi i zakonski osnov dolaze iz izračunatih rokova i
  tabele `legal_rules`; za B2B samo ugovoreni rokovi. Nazivi šifarnika su u
  `core/complaints/labels.py` (zajednički za GUI, dokumente i izveštaje).
- **Pismo dokumenata po pravnom licu** (`business_entities.document_script`, latinica |
  ćirilica, podrazumevano latinica; migracija 0002). Preslovljavanje `core/script.py`; e-mail,
  adrese sajtova, reči sa q/w/x/y, oznake od slova i cifara (P01, SN-2026-001) i vrednosti
  označene kao `Raw` (broj reklamacije, šifre, PIB…) ostaju latinicom.
- **Izdati dokument se čuva**: štampa ili čuvanje PDF-a = izdavanje → kopija se čuva šifrovana
  kao prilog vrste `generisan`, zapis `dokument.izdat` u auditu; izdavanje potvrde o prijemu
  upisuje datum potvrde u evidenciju. Izdavanje traži pravo izmene; interni list se ne izdaje.
  Odgovor beleži odluku (prihvata se / delimično / ne prihvata se – obrazloženje obavezno) i
  način dostavljanja (`complaints.response_delivery_method`, migracija 0002).
- **Izveštaji** (`core/services/reports.py`): po periodu, prodavnici, artiklu, kupcu, statusu,
  zaposlenom; odluke; istekli rokovi; prosečno vreme rešavanja; poređenje godina; evidencija
  reklamacija. Isti opseg kao pretraga; traže pravo **izvoza** (rukovodilac, administrator).
  Stornirane ne ulaze u zbirne pokazatelje (jesu u izveštaju po statusu i u evidenciji).
  Period najviše 3 godine. Izlaz: PDF (pregled/štampa) i Excel (openpyxl, brojevi i datumi
  kao vrednosti); svaki izvoz se beleži u auditu bez ličnih podataka.
- **Izvoz/uvoz podataka firme** (`core/services/transfer.py`, format
  `docs/database/IZVOZ-FORMAT.md`): verzionisan ZIP sa kontrolnim zbirovima; uvoz u novu
  instalaciju ili u istu firmu (dodaje samo nedostajuće, postojeće nikad ne menja, sukobi se
  prijavljuju), rezervna kopija pre uvoza. Fajl nije šifrovan – korisnik se upozorava.
  Odobrio vlasnik („U Fazi 4“).
- **Migracije sa isključenim stranim ključevima** (`migrate._run_upgrade`): SQLite „batch“
  migracije ponovo prave tabele; FK se isključuju van transakcije, pre potvrde se radi
  `PRAGMA foreign_key_check` (greška → migracija se poništava), a FK se uvek vraćaju.

## ADR-023 Portable paketi: ikonica, licence, provera arhitekture – P (Faza 5, 07.12.2026)
- **Ikonica aplikacije**: vlasnikova slika „MJ Dnevnik reklamacija“ (odobrio vlasnik). Izvor je
  `installers/ikonica/ikonica-izvor.png`; `napravi_ikonice.py` (Pillow, pokreće se ručno)
  pravi `src/reklamacije/assets/icons/ikonica.{png,ico,icns}`: crni uglovi postaju providni
  (maska zaobljenog kvadrata), macOS ikonica ima standardnu Apple marginu. `.ico` – ikonica
  `.exe` fajla i prozora na Windows-u; `.icns` – ikonica `.app` paketa; PNG – prozori.
- **THIRD-PARTY-NOTICES.txt** u svakom ZIP-u, pravi se pri build-u
  (`installers/pyinstaller/third_party.py`) iz instaliranih paketa: zavisnosti projekta za
  platformu na kojoj se gradi + Python, Noto Sans i PyInstaller bootloader, sa originalnim
  tekstovima licenci (uključujući licence biblioteka u PDFium-u). Ne održava se ručno.
- **Provera arhitekture** (`installers/pyinstaller/check_binaries.py`): posle build-a se čita
  zaglavlje svakog `.exe/.dll/.pyd` (PE) ili Mach-O fajla; paket pada ako bilo koji binarni fajl
  nije za ciljanu arhitekturu (32-bitni Windows bez x64 delova, ARM64 bez x64 emulacije).
  Pokreće se u CI-ju za svaku platformu.
- **CI**: ručno pokretanje (vlasnik), podrazumevano samo Windows; macOS se gradi lokalno
  (ARM64 nativno, Intel pod Rosetta 2 iz posebnog okruženja `.venv-intel`). Artefakti se
  čuvaju 14 dana.


## ADR-024 Završna provera: oporavak oštećene baze pri pokretanju, uputstvo u paketu – P (Faza 6, 07.12.2026)
- **Oporavak pri pokretanju**: kada provera integriteta pronađe oštećenu bazu, program je ranije
  samo javio grešku i zatvorio se, a vraćanje iz kopije bilo je dostupno tek posle prijave – koja
  bez baze nije moguća. Sada program odmah nudi proverene rezervne kopije iz foldera `Backups`
  (`app.offer_restore`). Pravilo iz Podešavanja ostaje: vraća samo **administrator firme** –
  korisničko ime i lozinka se proveravaju u samoj izabranoj kopiji (`BackupService.admin_in_backup`,
  nad privremenim duplikatom; kopija se ne menja), najviše 5 pokušaja kao pri prijavi. Oštećena
  baza se nikad ne briše: kopija ide u `dijagnostika/`, original u `pre-vracanja-…`. Ključ se
  uzima iz sistemskog skladišta (`DataStore.stored_key`) bez otvaranja baze; vraćanje se beleži
  u evidenciji aktivnosti vraćene baze.
- **Korisničko uputstvo** (`docs/KORISNICKO-UPUTSTVO.md`) ulazi u svaki ZIP kao `UPUTSTVO.txt`
  (provera u CI-ju).
- **Licenca SQLCipher-a**: pun tekst (Zetetic LLC, sa zvaničnog GitHub-a projekta) čuva se u
  `installers/pyinstaller/licenses/` i prilaže u THIRD-PARTY-NOTICES, jer ga wheel ne sadrži.

## ADR-025 Izmene posle ručne provere vlasnika na Windows-u – P (07.12.2026, odobrio vlasnik)
Vlasnik je program ručno proverio na Windows 11 ARM64 (CI paket #3) i tražio izmene; izbor je
potvrđen pitanjima („Pravilo bira administrator“, „Šablon-fajl za uvoz (Preporučeno)“, obavezna
polja sa zvezdicom).
- **Lozinke**: podrazumevano je dovoljna bilo koja neprazna lozinka (mnogi korisnici se ne snalaze
  sa složenim lozinkama). Administrator firme u Podešavanjima bira najmanju dužinu
  (`lozinka_min_znakova`, 1–30) – važi za nove lozinke i promene (`ServiceBase.check_password`).
  Ostala zaštita ostaje: spori heš (scrypt), zaključavanje posle 5 pogrešnih pokušaja,
  šifrovana baza, automatsko zaključavanje programa.
- **Datumi**: tačke se dodaju same dok se kucaju cifre (`presenters.auto_date`); cifra posle koje
  dan bio > 31 ili mesec > 12 zatvara dan/mesec sa vodećom nulom (`71226` → `07.12.26`), a pri
  napuštanju polja datum dobija pun oblik DD.MM.GGGG (`normalize_date`; godina sa dve cifre = 20GG); uz svako polje datuma je dugme sa kalendarom (`widgets.DateInput`,
  `wx.adv.GenericCalendarCtrl` – deo wxPython-a, bez nove zavisnosti).
- **Obavezna polja** (označena „*“), proverava ih servisni sloj: B2C – ime kupca, kontakt
  (telefon ILI e-mail), račun/dokaz kupovine, datum kupovine, zahtev potrošača, opis nedostatka;
  B2B – opis nedostatka. Reklamacija se bez njih ne čuva; poruka navodi šta nedostaje.
- **Artikli**: izmena artikla pri unosu i posle čuvanja (`ComplaintService.save_item` – dodavanje
  ili ispravka, ne za zatvorene/stornirane, kontrola verzije, audit `artikal.dodat/izmenjen`).
- **Šifarnik artikala i uvoz iz Excel-a**: ekran „Artikli“ (pretraga, novi, izmena); pri unosu
  artikla polje „Iz šifarnika“ popunjava naziv i šifru. Uvoz `.xlsx` (openpyxl, već zavisnost):
  kolone se prepoznaju po zaglavlju (Šifra, Naziv, opciono Vrsta robe; sinonimi), postojeći artikal
  se prepoznaje po šifri (bez šifre po nazivu) i dobija novi naziv, ništa se ne briše, sve u
  jednoj transakciji, samo administrator firme, audit `artikli.uvezeni`. Ograničenja: 30 MB
  fajl, 300 MB raspakovano, 100.000 artikala; makroi i formule se ne izvršavaju. Primer fajla
  se čuva iz programa. Format konkretne firme prilagodiće se kada vlasnik dostavi njen fajl.
- **Šablon izgleda dokumenata** po pravnom licu: JSON fajl sa dokumentovanim formatom
  (`docs/documents/SABLON-DOKUMENATA.md`, `core/documents/style.py`) – boja, veličina slova,
  položaj i visina logotipa, prikaz PIB/MB i kontakta, napomena u zaglavlju, tekst podnožja,
  naslov/uvod/zaključak po vrsti dokumenta. Samo podaci: stroga provera (nepoznato polje =
  greška), bez izvršavanja koda, zamene samo fiksnih oznaka. Zakonski sadržaj (rokovi, osnov,
  izjašnjenje potrošača) šablon ne može da ukloni. Čuva se u novoj koloni
  `business_entities.document_style` (Alembic migracija **0003**; prazno = dosadašnji izgled);
  izvoz/uvoz firme je prenosi automatski. Izveštaji zadržavaju standardni izgled.

## ADR-026 Više komada istog artikla, uvoz partnera, prilagođenje izvozu firme – P (08.12.2026, zahtev vlasnika)
Vlasnik je dostavio izvoze iz knjigovodstvenog programa jedne firme (artikli, komitenti) i njene
odgovore na reklamacije i tražio: unos količine i različitih serijskih brojeva za isti artikal,
fajlove za probni uvoz i šablon dokumenata za tu firmu. Fajlovi firme (lični podaci, JMBG) se
nikad ne commit-uju (`.gitignore`: `Gumapromet doc/`).
- **Serijski brojevi**: jedan red artikla = jedan artikal × količina; serijski brojevi se unose
  jedan po redu (zarez/tačka-zarez takođe razdvajaju, razmak ne – „DOT 2322“ je jedan broj).
  Pravila (`core/complaints/serials.py`, primenjuje servisni sloj): najviše 100 znakova po broju,
  ne više brojeva od (celobrojne) količine; isti broj sme da se ponovi (npr. ista DOT oznaka – zahtev
  vlasnika posle provere). Kolona
  `complaint_items.serial_number` proširena sa 100 na 2000 znakova – Alembic migracija **0004**
  (vraćanje unazad skraćuje na 100). Čuva se razdvojeno novim redom, u dokumentima i listama se
  prikazuje razdvojeno zarezom; pretraga nalazi reklamaciju po bilo kom od brojeva. Format izvoza
  firme se ne menja (isto tekstualno polje).
- **Brisanje artikla** (zahtev vlasnika posle provere I4): pogrešno unet artikal se briše uz
  obavezan razlog (`ComplaintService.remove_item`, ne za zatvorene/stornirane, ne poslednji artikal).
  Brisanje je logičko (`deleted_at`, zapis ostaje u bazi i u izvozu firme); upisuje se u istoriju
  reklamacije (tabela koja se ne može menjati ni brisati – trigeri) sa podacima artikla, korisnikom i
  razlogom, i u evidenciju aktivnosti (`artikal.obrisan`). Kartica „Istorija statusa“ je postala
  „Istorija“. Obrisan artikal se ne prikazuje u reklamaciji, dokumentima, pretrazi ni izveštajima.
- **Predlozi iz šifarnika dok se kuca** (provera I6): `CatalogService.suggest_products` – tekst koji
  liči na šifru (bez razmaka, ima cifru) prvo traži šifre koje počinju njime, inače nazive koji
  sadrže sve unete reči; lista ispod polja, strelice/dvoklik/Enter biraju.
- **Prepoznavanje kolona pri uvozu** (odluka vlasnika: „program pregleda fajl, pokuša da pokupi
  kolone, predloži korisniku; ako pogreši, korisnik izabere koja kolona je šta; sopstveni format je
  primaran“): `infrastructure/documents/excel_table.py` – red zaglavlja (prvih 20 redova, najbolji
  list), sinonimi zaglavlja i prepoznavanje po sadržaju (PIB = 9 cifara, e-mail sa „@“). Fajl sa
  zaglavljima primera programa uvozi se odmah; ostali idu kroz prozor „izbor kolona“
  (`apps/desktop/import_dialogs.py`: izbor lista, kolona za svako polje, pregled prvih redova,
  provera obaveznih i dvostruko izabranih kolona). Važi za artikle i partnere.
- **Poruka posle šablona**: „Vrati podrazumevani izgled“ i uvoz šablona potvrđuju porukom šta je urađeno.
- **Uvoz poslovnih partnera iz Excel-a** (`infrastructure/documents/partner_excel.py`,
  `CatalogService.import_partners`): kao uvoz artikala (ista ograničenja fajla, jedna
  transakcija, samo administrator firme, audit `partneri.uvezeni`, primer fajla iz programa).
  Uvoze se samo firme – PIB od 9 cifara; redovi sa JMBG-om (13 cifara) i bez PIB-a se preskaču
  (minimizacija ličnih podataka). Postojeći partner se prepoznaje po PIB-u (bez PIB-a po nazivu),
  dobija samo popunjene izmenjene podatke; prazna ćelija ništa ne briše; ugovoreni rokovi se ne
  menjaju (unose se ručno). Prilagođenje izvozima knjigovodstvenih programa: „Mesto“ kao
  petocifren broj = poštanski broj, telefonu sačuvanom kao broj vraća se vodeća nula, „Tel“ i
  „Mob“ se spajaju, matični broj samo ako ima 8 cifara.
- **Uvoz artikala**: kolona „Grupa“ sa brojevima (šifre grupa knjigovodstvenog programa) ne
  tumači se kao vrsta robe – upisuje se „Ostala roba“ uz jednu napomenu.
- Probni fajlovi za tu firmu (artikli bez ugašenih „ZZZ“ i grupe 999 – zakup, režije; partneri
  bez duplikata PIB-a) i JSON šablon napravljeni su van repozitorijuma, u folderu sa fajlovima
  firme. Rokovi iz starog obrasca firme (pre izmena zakona 2026) nisu preneti u šablon.

- **Dopuna 09.12.2026 (provera vlasnika I13)**: pregled obrisanih artikala uz listu artikala
  (`ComplaintService.deleted_items` – vidi ga svako ko vidi reklamaciju; ko, kada, razlog iz istorije)
  i vraćanje obrisanog artikla (`restore_item`, samo `MANAGE_ORG`, ne za zatvorenu/storniranu;
  red u istoriji „Vraćen obrisan artikal: …“ i audit `artikal.vracen`).

## ADR-027 Nadogradnja iz programa (ZIP) i reset za probu – P (08.12.2026, odobrio vlasnik)
Vlasnik je tražio da nadogradnja radi bez brisanja podataka, uz „nadogradi iz ZIP fajla“ odmah i
online nadogradnju sa GitHub-a „tek kada je finalno sve“, i privremeni reset programa za probu
(izbor: „sve osim kopija“).
- **Podaci se pri nadogradnji ne diraju** (kao i do sada): folder podataka je van foldera programa,
  a bazu nova verzija nadograđuje pri pokretanju uz kopiju `pre-migracije-…` (ADR-017).
- **Opis paketa** `PAKET.json` u korenu Portable foldera (verzija, platforma, vreme izrade, commit,
  putanja programa) – pravi ga `build_portable.py`; CI proverava da postoji.
- **Nadogradi iz ZIP fajla…** (Podešavanja → Program, samo administrator firme;
  `infrastructure/update.py`): prihvata i ZIP u ZIP-u (GitHub artefakt); odbija pogrešnu
  platformu, stariju verziju, putanje van paketa i preveliki paket; istu ili ne-noviju izradu tek
  uz upozorenje. Pre izmene: zapis u evidenciji (`program.nadogradnja`) i rezervna kopija
  `pre-nadogradnje`. Nova verzija se raspakuje pored programa (`<folder>.nadogradnja`; na macOS-u
  `ditto`, zbog simboličkih linkova u .app). Program se zatvori; pomoćni proces iz nove verzije
  (`--dovrsi-nadogradnju`, bez prozora) čeka da se stari proces završi, stari folder preimenuje u
  `<folder>.stara-…`, novu verziju kopira na mesto starog foldera i pokrene je; ako kopiranje ne
  uspe, vraća stari folder i pokreće staru verziju. Nova verzija pri pokretanju
  (`--pocisti-nadogradnju`) briše privremeni i stari folder – samo foldere uz program sa tačno tim
  imenima. Ne radi u razvojnom pokretanju (nema `PAKET.json`); verzije bez `PAKET.json` (do sada
  izdati paketi) se zamenjuju ručno jednom. Bez potpisa paketa – korisnik sam bira fajl; za online
  nadogradnju biće obavezna provera kontrolnog zbira/potpisa.
- **Online nadogradnja** (preuzimanje sa GitHub-a): **nije urađena** – po odluci vlasnika tek u
  završnoj fazi; tada posebna odluka o mrežnoj komunikaciji i proveri paketa (pravilo 0).
- **Reset za probu** (Podešavanja → Program, samo administrator firme, upis reči „RESETUJ“;
  `core/services/maintenance.py`, `infrastructure/data_reset.py`): zapis u evidenciji
  (`program.reset`) i kopija `pre-reseta`, program se zatvori, folder `Data` se preimenuje (ako ne
  uspe – ništa nije obrisano) i briše, briše se `Config` osim ključa; ostaju rezervne kopije, dnevnik
  rada i ključ za šifrovanje. `DataStore.create_new` koristi zatečeni ključ, pa se kopija iz pre
  reseta vraća bez ključa za oporavak. Program se ponovo pokreće kao prvi put. **Privremeno**:
  isključuje se sa `TEST_RESET_ENABLED = False` (dugme nestaje, servis odbija), a kod se može ukloniti.
- Proveru u CI-ju radi `installers/pyinstaller/check_update.py`: stara instalacija se pokrene
  (drži svoje fajlove), pa se nadogradi istim paketom i proveri zamena i čišćenje.
- **Dopuna 09.12.2026 (J1 na Windows 11 ARM nije uspela)**: procesi koje nadogradnja pokreće dobijaju
  radni folder van foldera koji se preimenuje (pomoćni proces radi iz foldera iznad programa) – na
  Windows-u je nasleđen radni folder u folderu programa sprečavao preimenovanje. Ako zamena ne uspe,
  pomoćni proces ponovo pokreće staru verziju sa `--nadogradnja-nije-uspela` (poruka korisniku,
  brisanje privremenog foldera). CI provera sada pokreće staru verziju i pomoćni proces sa radnim
  folderom u folderu programa, kao pri pokretanju dvoklikom.
- **Dopuna 09.12.2026 (J2: ostao folder `.nadogradnja`)**: pomoćni proces prosleđuje novoj verziji svoj
  PID (`--pocisti-nadogradnju <privremeni> <stari> <pid>`); brisanje počinje kad se on zatvori, uz
  ponavljanje do 2 minuta. Pri običnom pokretanju `cleanup_stale` briše zaostale foldere sa tačno tim
  imenima starije od 10 minuta (mlađe ne dira – nadogradnja može biti u toku).
- **Zaključan ekran (09.12.2026, zahtev vlasnika)**: „Prekid“ u prozoru za lozinku zatvara program
  (zatvara otvorene prozore, odjavljuje korisnika) umesto povratka na prijavu.

## ADR-028 Server i rad na više računara – P (10.12.2026, odobrio vlasnik)
Plan i obrazloženje: `docs/architecture/FAZA-7-PLAN-SERVER.md`. Odobreno:
- **FastAPI + PostgreSQL (RLS)** na serveru, isti `core/services` kao lokalno; serverski paketi u
  posebnoj grupi `server` (FastAPI, Uvicorn, psycopg 3 – LGPL-3.0, koristi se nepromenjen kao
  biblioteka samo na serveru, ne ulazi u desktop paket); `server-dev` za testove (`pgembed` –
  PostgreSQL 17 u okruženju projekta, Apache-2.0, mali projekat – samo testovi sa izmišljenim
  podacima; `httpx` za FastAPI TestClient). Grupe nisu podrazumevane: `uv sync --group server
  --group server-dev`; desktop paketi za 5 platformi se ne menjaju.
- **Desktop online-first**: svaki upis ide na server i „sačuvano“ tek posle potvrde servera; broj
  reklamacije dodeljuje server; šifrovana lokalna kopija za pregled; bez veze **samo pregled**
  (vlasnik: „treba da ima konstantnu vezu sa serverom, ako nema – samo pregled“). Pun offline unos –
  ne u ovoj fazi.
- Server verovatno na **računaru u firmi**; operativni sistem tog računara bira se pre podfaze 7.6.
- Organizacija rada: prodavnice samo B2C (opseg korisnika = prodavnica), B2B po pravnom licu; jedan
  računar po prodavnici.
- Desktop → server: standardni `urllib` + `truststore` (MIT, čist Python) – uvodi se u podfazi 7.4.
- **MFA kasnije**; lokalni režim bez servera **ostaje**.
- Podfaze 7.2–7.6, posle svake izveštaj i čekanje na vlasnika.
- **Tehnička razrada u 7.4** (u okviru odobrenog, bez novih zavisnosti osim `truststore`):
  dnevnik izmena na serveru (`sync_changes`, popunjavaju ga trigeri; redosled upisa = redosled potvrde
  transakcija), delta-sinhronizacija po stranama sa nastavkom posle prekida (kursor se upisuje u istoj
  transakciji kao podaci); lokalna kopija je **posebna šifrovana baza po korisniku**
  (`ServerKopija/<korisnik>/`) i sadrži samo ono što korisnik sme da vidi (filter po opsegu reklamacija);
  pri promeni prava kopija se pravi iznova. Prijava bez veze proverava lozinku prema scrypt proveri iz
  poslednje prijave uz vezu (lozinka se ne čuva). Evidencija aktivnosti se ne kopira (vodi je server).
  Lokalna baza „samo ovaj računar“ se u serverskom režimu ne otvara i ne menja.
- **Prva kopija drugog korisnika (23.12.2026, izmena 11):** uz vezu se sve čita sa servera, pa se na prvu kopiju čeka samo
  kod prvog korisnika računara i na računaru za unos prodavnice (brojevi se dodeljuju iz kopije, ADR-045). Ostalima se
  pravi u pozadini (`server_ui.waits_for_first_sync`). Administrator ne čeka ni na računaru prodavnice, ali se nova
  reklamacija tamo odbija dok kopija nije gotova (`ServerMode.copy_pending`). Kopije ostaju odvojene po korisniku. Otisak prava više ne zavisi od
  redosleda opsega: ponovo sačuvana ista prava su ranije brisala kopiju. `__revision__` je 11.
- **Tehnička razrada u 7.5**: prelazak firme lokalno → server šalje postojeći izvoz firme
  (`IZVOZ-FORMAT.md`) u delovima od 32 MB; uvoz na serveru je „sve ili ništa“, firma zadržava svoje
  ID-jeve, korisnike i lozinke (heš), brojevi se nastavljaju. Dozvoljava ga jednokratan **kod za prelazak**
  koji izdaje vlasnik platforme (`dnevnik-server kod-prelaska`, važi 7 dana) uz lozinku administratora
  firme. Lokalna baza posle prelaska ostaje kao arhiva (označena, ne koristi se za rad). Rad bez veze je
  ograničen na **7 dana** od poslednje prijave ili sinhronizacije uz vezu – posle toga je pregled kopije
  zaključan do povezivanja. **Opoziv računara** važi pri sledećem povezivanju: program briše sve lokalne
  kopije sa tog računara (i njihove ključeve), token računara i podešavanje servera. Server tokom
  prelaska drži izvoz u privremenom folderu (dozvole 700) i briše ga posle uvoza ili greške.

## ADR-029 Šifrovani prilozi i praznici na serveru – P (10.12.2026, odobrio vlasnik)
Otvorena pitanja iz izveštaja podfaze 7.3; vlasnik je odobrio preporuke („Da, odobravam“).
- **Prilozi na serveru se šifruju**: paket `cryptography` 51.0.1 (Apache-2.0/BSD-3-Clause, uz `cffi` i
  `pycparser`) **samo u grupi `server`**. Isključenje iz desktop programa ostaje (nema Win x86 ni
  macOS Intel); server ide na Windows x64/ARM64, macOS ARM64 ili Linux, gde postoje wheel paketi.
  AES-256-GCM po bloku od 1 MB, nasumičan nonce, uz šifrat vezani ID priloga i redni broj bloka.
  Ključ je u fajlu **van baze** (`DNEVNIK_SERVER_KLJUC_PRILOGA`, pravi ga `dnevnik-server
  kljuc-priloga`, dozvole 600, nikad se ne prepisuje); u bazi je samo provera ključa – server odbija
  da radi sa pogrešnim ključem ili bez ključa. Kopija ključa se čuva odvojeno od rezervnih kopija baze.
  Promena ključa (rotacija) – kasnije, po potrebi.
- **Uz to: šifrovan disk servera** (BitLocker/FileVault) i šifrovane rezervne kopije – priprema servera
  u podfazi 7.6 (bez koda).
- **Praznici na serveru** su zajednički za sve firme i vodi ih **vlasnik platforme**
  (`/api/v1/platforma/praznici`); firme ih vide, ali ne menjaju. Posle izmene se rokovi otvorenih
  reklamacija preračunavaju u svim firmama, svaka sa svojim podešavanjem podsetnika. Lokalno praznike
  i dalje unosi administrator firme (ADR-019).

## ADR-030 Instalacija servera u firmi – P (10.12.2026, odobrio vlasnik)
Podfaza 7.6; vlasnik: server mora moći da radi „na oba“ (Windows i Linux), predlog odobren („Da, odobravam“).
- **Linux: Docker Compose** – zvanična slika `postgres:17` + slika servera iz našeg `Dockerfile`-a
  (`python:3.14-slim` + `uv`, samo serverski paketi – bez wxPython-a i desktop paketa). Ključ priloga,
  sertifikati, podešavanja i rezervne kopije su u folderima računara (van kontejnera). Linux x64 i ARM64.
- **Windows: samo x64** (`psycopg-binary` nema paket za Windows ARM64). PostgreSQL 17 – zvanični
  instaler; server kao ZIP sa `dnevnik-server.exe` (PyInstaller, gradi CI); pokretanje sa sistemom i
  dnevna kopija preko **Planera zadataka** (ugrađen u Windows; bez dodatnih alata za servis).
- **HTTPS**: komanda `dnevnik-server sertifikat` pravi sopstveno sertifikaciono telo firme i
  sertifikat servera (`cryptography`, već u grupi `server`). Program na računaru pri povezivanju
  prikaže **otisak** sertifikata, administrator ga uporedi sa ispisom komande i program od tada veruje
  tom sertifikatu (čuva se u `Config/server.json`); ništa se ne instalira u sistem računara. Sertifikat
  firme (domen) i dalje radi preko sistemskih sertifikata (`truststore`). Let's Encrypt – kasnije.
- **Rezervne kopije servera**: `dnevnik-server kopija` / `vrati` (`pg_dump`/`pg_restore`; prilozi su u
  bazi, šifrovani), dnevno automatski, čuva se 14 automatskih, svaka se proverava; ključ priloga se
  čuva odvojeno. Kopiranje van računara – odgovornost firme (uputstvo).
- Podešavanja servera u fajlu (`dnevnik-server.env`, dozvole samo za vlasnika) – lozinke se ne vide u
  spisku procesa ni u Planeru zadataka.
- Serverska grupa u `pyproject.toml` navodi i pakete koje server koristi iz glavnih zavisnosti
  (SQLAlchemy, Alembic, ReportLab, openpyxl – iste verzije), da se server instalira bez desktop paketa.
- CI: dva nova posla (Docker slika + provera na Linux-u; `dnevnik-server.exe` na Windows x64).

## ADR-031 Online nadogradnja programa – P (11.12.2026, odobrio vlasnik)
Druga tačka redosleda Faze 7 (ADR-028); dopunjuje ADR-027. Predlog odobren („Da, odobravam“).
- **Izvor: GitHub izdanja ovog (javnog) repoa.** Oznaka `vX.Y.Z` → postojeći CI (`portable.yml`) gradi
  ZIP-ove svih 5 platformi i pravi **nacrt** izdanja sa njima i fajlom `IZDANJE.json` (verzija,
  ime, veličina i SHA-256 svakog ZIP-a). Program vidi samo objavljena izdanja (ne nacrte, ne
  „pre-release“). Ako repo postane privatan – izdanja u poseban javni repo (program nikad ne nosi
  GitHub lozinku/token).
- **Potpis vlasnika**: `IZDANJE.json` vlasnik potpisuje na svom računaru (Ed25519,
  `installers/release/izdanje.py`; privatni ključ šifrovan lozinkom, nikad na GitHub-u), potpis
  `IZDANJE.json.sig` se dodaje izdanju i tek onda se izdanje objavljuje. Program prihvata samo izdanje
  sa ispravnim potpisom jednog od javnih ključeva ugrađenih u program i ZIP čiji se SHA-256 poklapa.
  Provera Ed25519 je u čistom Python-u (RFC 8032; `cryptography` nema paket za Win x86 / macOS
  Intel) – bez nove zavisnosti; testira se zvaničnim primerima iz RFC 8032 i poređenjem sa
  `cryptography` (samo testovi). Gubitak ključa: novi ključ ulazi u program ručnom nadogradnjom iz ZIP-a.
- **Kada program ide na internet**: samo na „Proveri nadogradnju“ (Podešavanja → Program, samo
  administrator firme) ili uz podešavanje računara „Proveravaj jednom dnevno“ (podrazumevano
  isključeno; samo obaveštenje). Šalje se samo zahtev za spisak izdanja i preuzimanje fajlova
  (GitHub vidi IP adresu); nikakvi podaci firme. Nadogradnja uvek tek na klik administratora.
- **Tok**: preuzimanje (napredak, prekid) u privremeni folder podataka → SHA-256 → dalje kao
  nadogradnja iz ZIP-a (ADR-027: provera paketa, zapis u evidenciji, kopija `pre-nadogradnje`, zamena,
  vraćanje stare verzije ako zamena ne uspe).
- **Server**: `/zdravlje` javlja `min_verzija_programa`; stariji program kaže da je potrebna
  nadogradnja (i nudi je). Server se i dalje nadograđuje paketom (ADR-030).
- Proces izdanja i čuvanje ključa: `docs/installation/IZDANJE-PROGRAMA.md`.
- **Izmena 11.12.2026 (odobrio vlasnik: „Da, odobravam“) – izdanje bez ključa, objavljuje ga CI posle
  odobrenja vlasnika.** Razlog: vlasnik ne želi da pravi, čuva ni prenosi ključ (ni ključ za CI –
  kratko probana varijanta sa tajnom `IZDANJE_KLJUC`, commit b6c034d, zamenjena ovom). Posao `izdanje`
  u `portable.yml` ima `environment: izdanje` (obavezno odobrenje vlasnika, samo oznake `v*`), pravi
  `IZDANJE.json` (veličina, SHA-256), proverava ga sa paketima i **objavljuje** izdanje kao
  `github-actions[bot]`; opis izmena je tekst anotirane oznake. Program (`online_update.check`)
  prihvata samo izdanje čiji je autor taj nalog (ime i id), sa svim fajlovima sa adrese tog izdanja
  ovog repozitorijuma, preko HTTPS-a sa proverenim sertifikatom; veličina i SHA-256 paketa i dalje
  obavezni. Ako je u program ugrađen javni ključ (`RELEASE_KEYS`), potpis vlasnika je dodatno
  obavezan (put ka jačoj zaštiti bez ručne nadogradnje). Posledica: zaštita zavisi od GitHub naloga
  vlasnika i od GitHub-a – ko preuzme nalog (ili token sa pravom izmene CI-ja), može da napravi
  izdanje koje program prihvata; ručno postavljeno izdanje (npr. ukradenim tokenom bez prava na CI)
  program odbija. Dvostepena prijava na GitHub obavezna. Odbačeno: GitHub potpis (Sigstore) – traži
  `cryptography` (nema Win x86 / macOS Intel) ili sopstvenu proveru X.509 lanca, za praktično istu
  zaštitu.

## ADR-032 Šabloni prava (radna mesta) i pojedinačna prava korisnika – P (12.12.2026, odobrio vlasnik)
Zahtev vlasnika: administrator da svakome posebno odredi prava, uz gotove opcije koje neko bez mnogo
znanja može da ostavi; „dodati različite nazive zaposlenih u trgovini“. Predlog odobren („Da, odobravam“).
- **Uloge postaju šabloni** (radna mesta u trgovini): Administrator firme, Rukovodilac (direktor,
  menadžer), Poslovođa prodavnice, Referent za reklamacije, Prodavac / operater, Komercijalista
  (veleprodaja), Magacin / servis, Knjigovodstvo / kontrola, Samo pregled. Postojeći kodovi (`tenant_admin`,
  `manager`, `operator`, `read_only`) ostaju – postojećim korisnicima se ništa ne menja.
- **Pojedinačna prava** (štikliranje): unos, vođenje, odluka, storno, izveštaji, partneri i artikli
  (nova radnja `catalog` – ranije uz unos/izmenu reklamacija). Pregled imaju svi; šta korisnik VIDI i
  dalje određuje opseg. Čuvaju se u `tenant_users.permissions` (NULL = prava šablona; ista prava kao
  šablon se čuvaju kao šablon). Migracije: lokalna `0005`, server `s0006` (kolona + novi šabloni u
  `roles`; izmena se okidačem prenosi na računare).
- **Bezbednost (uže od predloga, obrazloženo vlasniku):** korisnici, organizacija i podešavanja se NE
  štikliraju pojedinačno – pripadaju samo šablonu „Administrator firme“, koji uvek ima sva prava. Inače
  bi korisnik sa pravom na korisnike mogao sam sebi da proširi prava, a pravo na organizaciju uključuje
  i reset programa i kodove računara. Sopstvena prava se ne menjaju (uvek ostaje bar jedan
  administrator – onaj koji menja). Kopije, izvoz i uvoz cele firme – administrator bez opsega.
  Svaka promena u evidenciji (`korisnik.uloga_promenjena`, staro → novo). Proverava servisni sloj (na
  serveru server); program samo prikazuje.
- Izvoz firme: kolona `permissions` ulazi u `tenant_users` (format 1; stariji izvoz bez kolone = šablon).
- Stara verzija (vraćanje migracije `0005`): novi šabloni se svode na uži stari (`operator` / `read_only`).

## ADR-033 Prostor na disku: manje fotografije, prilozi u kopijama jednom, stariji prilozi po potrebi – P (12.12.2026, odobrio vlasnik)
Problem (procena): reklamacija bez priloga ~5–6 KB, ali fotografija sa telefona 2–5 MB; server je čuvao
14 dnevnih kopija sa svim prilozima, a svaki računar sve priloge svog opsega. Primer 3.000 reklamacija
godišnje sa fotografijama: ~13 GB priloga, ~190 GB kopija na serveru za godinu. Vlasnik odobrio A–D
(„uradi, a,b,c i d“).
- **A – smanjivanje fotografija pri dodavanju** (`apps/desktop/photos.py`, wx.Image – bez nove
  zavisnosti): JPEG čija je duža strana veća od podešavanja (podrazumevano 1600 px; 0 = isključeno, manje
  od 800 se tumači kao 800) ili koji je veći od 700 KB, ponovo se kodira (kvalitet 85). EXIF položaj se
  primenjuje (wx ga sam ne primenjuje – provereno); ostali EXIF se od izmene 24 prenosi (ADR-062). PNG/PDF/ostalo i
  rezultat koji nije manji – original. Podešavanje firme `fotografije_px`. Odluka o dokaznoj vrednosti:
  original se ne čuva kad je smanjivanje uključeno – firma bira (0 = original).
- **B – kopije servera**: `pg_dump --exclude-table-data=blob_chunks`; sadržaj priloga u
  `kopije/prilozi/xx/<id>.prilog` (šifrovani blokovi kakvi su u bazi), upisuje se samo prilog kojeg još
  nema; spisak priloga kopije sa SHA-256 i veličinom (`….prilozi.json`), zbir spiska u `.sha256`.
  Provera posle izrade: postojanje i veličina; pre vraćanja: zbir svakog priloga. Vraćanje: `pg_restore`,
  pa upis blokova za priloge koje vraćena baza navodi (jedna transakcija; greška → jasna poruka, kopija
  stanja pre vraćanja postoji). Prilog se iz foldera briše kad ga nijedna kopija ne navodi (ako se neki
  spisak ne može pročitati – ne briše se ništa). Starije kopije (bez spiska) vraćaju se kao ranije.
  Komanda `dnevnik-server zauzece`.
- **C – prilozi na računarima**: unapred samo prilozi otvorenih reklamacija i primljenih u poslednjih
  183 dana (`replica.RECENT_DAYS`); ostali se uz vezu otvaraju sa servera, bez veze – poruka „nije preuzet
  na ovaj računar“. Već preuzeti prilozi se ne brišu. Uz vezu se prilog ionako čita sa servera.
- **D – prikaz zauzeća**: Podešavanja → Program (baza, prilozi, privremeni dokumenti, kopije, slobodno).
- Lokalni režim (bez servera): rezervne kopije i dalje sadrže celu bazu priloga (SQLite kopija, 10
  automatskih) – A ih smanjuje; deljenje priloga među lokalnim kopijama nije urađeno.

## ADR-034 Kopije servera: jedan fajl po kopiji, prilozi jednom (spajanje), raspored po izboru – P (12.12.2026, odobrio vlasnik)
Zamenjuje deo B iz ADR-033 (folder `prilozi` sa fajlom po prilogu – hiljade fajlova; nije bio u izdanju).
Vlasnik: „sve novo da se spoji u jedan fajl … da sam korisnik izabere koliko često“. Predlog odobren.
- Kopija = `dnevnik-{auto|rucno}-DATUM-VREME.kopija` (ZIP bez sažimanja; prilozi su već šifrovani):
  `baza.dump` (`pg_dump -Fc --exclude-table-data=blob_chunks`), `opis.json` (format 2, SHA-256 baze,
  spisak svih priloga koje kopija koristi sa SHA-256 i veličinom) i `prilozi/<id>` samo za priloge
  kojih nema ni u jednoj ranijoj kopiji. Uz fajl `.sha256`.
- Vraćanje: provera (zbir fajla, zbir baze, `pg_restore --list`, svi prilozi dostupni u kopijama
  istog foldera; pre vraćanja i zbirovi tih kopija), `pg_restore` u jednoj transakciji, pa upis blokova
  za priloge koje vraćena baza navodi (jedna transakcija, zbir svakog priloga).
- Brisanje (raspored ili `remove`): prilozi brisane kopije koje druge kopije navode, a nemaju ih u svom
  fajlu, upisuju se u **najstariju preostalu kopiju** (novi fajl pod privremenim imenom, fsync, zamena,
  novi `.sha256`) – tek onda se stara briše. Prekid ne gubi ništa (prilog je najviše dvaput).
- Raspored: `kopije/raspored.json` (`dnevnik-server podesi-kopije --svakih-dana N --cuvaj M`;
  podrazumevano 1 dan / 14). Docker i Planer zadataka i dalje pokreću `kopija --auto` dnevno; kopija se
  pravi kad je na redu (rezerva 2 h). Lokalni režim: podešavanje firme „Broj automatskih rezervnih
  kopija“ (1–100, podrazumevano 10).
- Stare kopije `.dump` (ADR-030, prilozi u fajlu) vraćaju se kao ranije; format iz ADR-033 B (`.dump` +
  `.prilozi.json` + folder `prilozi`) više nije podržan – postojao je samo u commit-u 5ee58e5 (isti dan,
  bez izdanja).
- Cena: najstarija kopija je velika (svi stari prilozi), ostale male; ručno brisanje pojedinačnih
  fajlova ili kopiranje samo jedne kopije na spoljni disk – kopija nije potpuna (provera to kaže).
- Dopuna (12.12.2026, odobrio vlasnik): pošto vraćanje zavisi od niza kopija, `kopija --auto` jednom
  nedeljno proverava sve kopije (`verify(deep=True)` + nedovršeni privremeni fajlovi); ishod u
  `kopije/provera.json` (vreme, broj, poruke – samo imena fajlova), prikazuje ga `zauzece`; dok ima
  problema provera se ponavlja dnevno, a zadatak završava sa greškom (vidi se u Planeru zadataka).
  Ručno: `dnevnik-server proveri-kopije`.

## ADR-035 Više adresa istog servera na računaru (rezervne adrese) – P (13.12.2026, odobrio vlasnik)
Vlasnik: računar u firmi koristi lokalnu adresu, a van firme javnu; „trebalo bi da ima 2 i da proba
prvu ili drugu, pa koja radi“. Mnogi ruteri iz lokalne mreže ne propuštaju vezu na sopstvenu javnu adresu.
- `Config/server.json`: `adresa` (glavna – za nju je vezan token računara, ne menja se), nova polja
  `rezervne_adrese` i `poslednja_adresa`. Stari fajl bez njih radi kao ranije.
- `HttpTransport`: prvo adresa koja je poslednja radila; ako ima više adresa, pre adrese koja u ovom
  pokretanju još nije odgovorila brza TCP provera (4 s, ništa se ne šalje). Prelazak na sledeću adresu
  samo kad zahtev **nije stigao do servera** (veza nije uspostavljena – `URLError` iz `urllib`, ili
  sertifikat nije za tu adresu). Odgovor servera (i greška, npr. 401/404) se ne ponavlja; ako je zahtev
  poslat, a odgovor nije stigao (istek vremena, prekid) – ne ponavlja se na drugoj adresi (izmena bi
  mogla biti upisana dvaput), ConnectionLost kao i ranije. Uspešna druga adresa se pamti (`on_switch`).
- Bezbednost: sve adrese se proveravaju istim potvrđenim sertifikatom firme (ADR-030); adresa koja nije u
  sertifikatu servera se odbija (`dnevnik-server sertifikat --ime …` dodaje adresu, otisak isti).
- Podešavanja → Server → **Adrese servera…** (administrator firme): glavna samo za čitanje, rezervne
  jedna po redu; nove adrese se odmah probaju (nije u sertifikatu / ne odgovara – upozorenje, čuvanje
  uz potvrdu). Statusna traka i panel pokazuju trenutnu adresu kada ih ima više.
- Javna adresa servera je izbor firme (preporuka i dalje VPN – UPUTSTVO-SERVER §9); vodič §6a.
- Dopuna (13.12.2026, vlasnik): adresa i port u posebnim poljima (podrazumevano 8443) pri povezivanju
  računara, prelasku firme i u „Adrese servera…“; rezervne adrese mogu se upisati već pri povezivanju.
  Port napisan u adresi (`ime:9000`) ima prednost; prazan port – 443.

## ADR-036 Slanje mejla iz programa (kod za novi računar) – P (13.12.2026, odobrio vlasnik)

- **Zahtev:** kodovi bez prepisivanja. Prozor „Kod za novi računar“: Kopiraj kod, Kopiraj poruku
  (kod, adresa i port), Otvori u mejl programu (`mailto:` – program sam ništa ne šalje), a kad je mejl
  podešen – polje **Kome** i **Pošalji** (slanje iz programa).
- **Slanje:** SMTP iz standardne biblioteke (`smtplib`), bez nove zavisnosti. Port 465 – SSL od početka,
  ostali (587) – STARTTLS obavezno (server bez STARTTLS se odbija; lozinka nikad nešifrovano).
  Sertifikat mejl servera proverava se sertifikatima sistema (`truststore`, kao veza sa serverom).
- **Podešavanje** (Podešavanja → Mejl, samo administrator firme) važi za računar: `Config/mejl.json`
  (server, port, adresa, ime pošiljaoca); **lozinka** u sistemskom skladištu ključeva (Keychain/DPAPI),
  nikad u bazi, na serveru ili u dnevniku. Gmail: `smtp.gmail.com:587` + **lozinka za aplikacije**
  (prijava u dva koraka; razmaci iz Google prikaza se uklanjaju); obična lozinka naloga ne radi.
- **Sadržaj poruke:** kod, rok važenja, adresa(e) i port – **bez otiska sertifikata** (otisak se
  proverava drugim putem; lažna poruka ne sme moći da podmetne i adresu i otisak).
- **Evidencija:** „mejl.poslat“ sa vrstom poruke (`kod_racunara`, `probni_mejl`) – bez adrese primaoca i
  sadržaja; radnju sme samo administrator firme (provera u servisu `AuditService.note_mail_sent`).
- **Posledice:** mejl se podešava na svakom računaru sa kog se šalje; Gmail ograničava broj poruka
  (oko 500 dnevno); Google Workspace administrator može zabraniti lozinke za aplikacije. Kod je
  jednokratan i važi 24 h – presretnut mejl je rizik; za prijavu i dalje treba korisničko ime i lozinka.
- **Provereno:** lokalni probni SMTP server sa STARTTLS i prijavom (testovi i pravi prozor); pravo slanje
  preko Gmail-a – proba vlasnika.

## ADR-037 Nadogradnja servera sa GitHub izdanja (ručno jednom komandom ili noću automatski) – P (13.12.2026, odobrio vlasnik)

- **Zahtev:** server bez stalnog prenošenja paketa. Dopunjuje ADR-030 (paket servera) i ADR-031 (izdanja).
- **Izvor i provera – isto kao program na računaru:** objavljeno izdanje koje je napravio GitHub CI ovog
  repozitorijuma (`github-actions[bot]`), fajlovi sa adrese tog izdanja, veličina i SHA-256 iz
  `IZDANJE.json`. `IZDANJE.json` dobija deo **`server_paketi`** (Linux, Windows-x64); stariji programi
  čitaju samo `paketi` i taj deo preskaču.
- **Podela posla:** proveru, preuzimanje i bezbedno raspakivanje (samo obični fajlovi u `DnevnikServer/`)
  radi **kontejner servera** (`dnevnik-server nadogradnja --preuzmi`, postojeći kod `online_update`);
  kontejner nema nikakva prava nad sistemom (bez Docker utičnice). **`nadogradi.sh` na računaru** (root):
  kopija baze → čuvanje trenutne verzije (`.prethodna`, slika `dnevnik-server:prethodna`) → zamena fajlova
  preimenovanjem (`.env` i `podaci` se ne diraju) → `docker compose build` i `up -d` (šema se nadograđuje
  pri pokretanju, sa kopijom) → provera zdravlja. Ako server ne proradi – vraća prethodnu verziju; ako ni
  ona ne proradi (šema već nadograđena), uputstvo za vraćanje kopije.
- **Automatika:** `nadogradi.sh --automatski SS:MM` – systemd tajmer (svaki dan u to vreme, ako postoji
  novija verzija); podrazumevano isključena; `--automatski iskljuci`. Ishod u `podaci/nadogradnja.log`,
  `--stanje`. Jedna nadogradnja u isto vreme (zaključavanje folderom).
- **Mreža:** samo GitHub (spisak izdanja, opis, paket); bez podataka firme, bez tokena. U kontejneru se
  koriste sertifikati slike (`ssl.create_default_context`), jer `truststore` nije u serverskoj grupi.
- **Posledice:** radi samo sa **objavljenim izdanjima** (ne sa paketima pojedinačnih CI pokretanja);
  server ne radi oko minut tokom nadogradnje. Rizik kao ADR-031 (preuzet GitHub nalog vlasnika = izdanje
  koje server prihvata) – kod automatike niko ne gleda pre primene; dvostepena prijava na GitHub
  obavezna. Prvi put se paket sa `nadogradi.sh` postavlja ručno. Windows server: za sada samo
  `dnevnik-server nadogradnja` (provera); zamena i dalje `instaliraj.ps1`.
- **Provereno:** testovi sa lažnim GitHub-om (izdanje, izmenjen paket, nedozvoljene putanje, nepotpun
  paket) i `nadogradi.sh` pod `dash` sa lažnim Docker-om (nadogradnja, vraćanje posle neuspešnog
  pokretanja i neuspešne izrade slike, bez nove verzije, bez kopije, otkazivanje, zaključavanje, tajmer);
  CI `server`: prava provera izdanja iz kontejnera na probnoj instalaciji. Prava nadogradnja sa izdanja –
  posle prvog izdanja (proba vlasnika).


## ADR-038 Korisnici: izmena i brisanje, nalog prodavnice sa izborom prodavca, slanje robe na pregled – P (14.12.2026, odobrio vlasnik)

- **Zahtevi vlasnika (proba 14.12.2026):** administrator menja i briše korisnike (ne samo
  aktivira/deaktivira); prodavci koji se ne bi snašli sa ličnim nalogom rade pod nalogom prodavnice i
  biraju svoje ime; prodavac beleži kada je roba poslata u servis ili magacin na pregled; uputstvo po
  poziciji.
- **Izmena korisnika:** ime i prezime i korisničko ime (jedinstveno). Vlasnički nalog i korisnici drugih
  firmi se ne menjaju. Audit: „korisnik.izmenjen“ (bez ličnih podataka u detaljima).
- **Brisanje korisnika:** samo za korisnika koji se **nikad nije prijavio** (npr. napravljen greškom) –
  briše se nalog, članstvo i opseg. Ko je radio ima zapise u istoriji i dnevniku – samo deaktivacija;
  spisak podrazumevano ne prikazuje neaktivne („Prikaži i neaktivne“).
- **Server (izmena ADR-028/s0005, bezbednosno):** uloga aplikacije dobija UPDATE kolona `username`,
  `display_name` (i `is_active`) tabele `users` i DELETE nad `users` – samo za korisnika svoje firme koji
  nije vlasnik platforme i nikad se nije prijavio (RLS politika); ostale zabrane iz s0005 ostaju.
- **Nalog prodavnice:** uz lične naloge, administrator korisniku dodaje spisak **prodavaca** (ime i
  prezime). Posle prijave takvim nalogom program pita „Ko radi?“; u zaglavlju „Prodavac: …“ sa dugmetom
  Promeni (bez odjave). Uz novu reklamaciju i svaku promenu statusa upisuje se ime izabranog prodavca
  (snimak imena). Ime bira prodavac bez lozinke – nije dokaz kao lični nalog (obaveštenje u uputstvu).
- **Slanje robe na pregled:** radnja na reklamaciji – kuda (servis / magacin + naziv), datum slanja,
  napomena; kasnije datum povratka. Vidi se u istoriji i na kartici reklamacije.
- **Završene:** bez izmene – odbijena reklamacija se zatvara kada kupac preuzme robu (Odbijena →
  Zatvorena), realizovana takođe; obe su tada u „Završene“.
- **Posledice:** nove migracije (lokalna i serverska) – nadogradnja servera i programa; stariji program
  ne vidi prodavca ni slanje na pregled.


## ADR-039 Obaveštenja po korisniku, vrste robe za gume i akumulatore, prozor i opseg – P (19.12.2026, zahtev vlasnika)

- **Obaveštenja:** pročitano se pamti po korisniku – nova tabela `notification_reads` (korisnik, reklamacija,
  vrsta, dan). Nije vezana za `notifications.id`, jer se podsetnici pri preračunavanju prave iznova. Staro
  zajedničko `notifications.read_at` se ne koristi (ne zna se ko je čitao): posle nadogradnje se još aktivni
  podsetnici svakome pokažu ponovo. Na serveru RLS daje korisniku samo njegove zapise, pa se samo oni
  sinhronizuju. Migracije: lokalna `0007`, server `s0009`.
- **Vrste robe:** `guma_putnicka`, `guma_poluteretna`, `guma_teretna`, `akumulator` – izbor za prodavca.
  `labels.LEGAL_CATEGORY` ih prevodi u zakonsku vrstu (ostala roba, 15 dana) za rok i dokumente. Čeka
  pravnu proveru (ZAKONSKI-ROKOVI N8, pitanje A12).
- **Opseg:** B2C/B2B van opsega je zamagljen (`AuthContext.modules_in`); servisi su i dosad odbijali pristup.
- **Prozori:** glavni prozor pamti veličinu i položaj (`Config/prozor.json`, po računaru); prozori ne izlaze
  iz ekrana (`widgets.place_dialog`), dugmad pregleda štampe prelaze u drugi red na uskom ekranu.
- **Posledice:** nadograditi server, pa računare; stariji program ne poznaje nove vrste robe.
- **Dopuna 19.12.2026 (zahtev vlasnika):** i `guma_traktorska`, `guma_viljuskar`, `guma_moto`, `guma_bicikl`, `guma_unutrasnja` – isto pravilo
  (ostala roba, 15 dana), bez migracije. Program sa ADR-040 ih dobija sa servera, pa je dovoljno nadograditi server.

## ADR-040 Program čita liste i mogućnosti sa servera – P (19.12.2026, odobrio vlasnik)

- **Zašto:** nova stavka u listi ili stariji server ne treba da traže istovremenu nadogradnju svih računara.
- **Server** na `GET /api/v1/mogucnosti` (samo prijavljen računar) šalje verziju, `__revision__`, spisak radnji i
  liste: vrste robe (i njihovu zakonsku vrstu), zahteve potrošača, načine prijema i nazive statusa. Nema podataka firme.
- **Program** ih čita pri prijavi i posle svake sinhronizacije i čuva u lokalnoj kopiji za rad bez veze
  (`infrastructure/remote/info.py`, `core/complaints/lists.py`). Neispravna ili nepotpuna lista zamenjuje se
  ugrađenom. Lokalni režim koristi samo ugrađene liste.
- **Radnja koju server ne ume** ne šalje se; dugmad „Izmeni…“, „Prodavci…“, „Obriši…“ (korisnici) i „Poslato na
  pregled…“ se tada ne prikazuju. Server pre ADR-040 ne javlja spisak: dugmad ostaju, a poruka kaže da server
  treba nadograditi. Takvom serveru se nude samo prvobitne četiri vrste robe.
- **Nova verzija programa:** kad server ima veću verziju ili `__revision__`, statusna traka to kaže svima, a
  administrator dobija poruku jednom po pokretanju. Rad se ne prekida; `MIN_CLIENT_VERSION` (ADR-031) ostaje za
  slučaj kada stariji program zaista ne sme da radi.
- **Provera ostaje na serveru:** vrednost koje nema na listi se odbija (`lists.known`).
- **Ograničenja:** novi ekrani, dugmad i prelazi između statusa i dalje traže novi program. Nove liste vide
  samo programi od ove verzije nadalje. `__revision__` se povećava uz svaku izmenu koju računari treba da dobiju.

## ADR-041 Delatnosti pravnog lica – P (19.12.2026, zahtev vlasnika)

- **Zašto:** firma koja ne prodaje gume ne treba da ih vidi na listi; druge firme imaju svoje vrste robe.
- **Delatnost se bira po pravnom licu** (Organizacija → Novo pravno lice… / Izmeni…, može više) i ne važi za
  druga pravna lica u programu. Podrazumevano nijedna: nude se samo osnovne vrste (ostala i tehnička roba,
  nameštaj, usluga). Menja je samo administrator (`org.set_activities`), uz upis u evidenciju.
- **Spisak** (`core/complaints/activities.py`) prati oblasti trgovine iz Uredbe o klasifikaciji delatnosti („Sl. glasnik
  RS“ 91/2026), bez šifara: one se menjaju od 1.1.2027, a programu ne trebaju.
- **Rok zavisi od vrste robe, ne od delatnosti.** Svaka vrsta ima zakonsku vrstu (`labels.LEGAL_CATEGORY`): 30 dana
  samo za uređaje na struju, bateriju ili motor (čl. 5. tač. 41); gde nije jasno – 15 dana. Čeka pravnu proveru
  (ZAKONSKI-ROKOVI N9, pitanje A13).
- **Samo filter izbora:** server prihvata svaku poznatu vrstu, pa isključivanje ništa ne briše i stariji program radi.
- **Šifarnik artikala** nudi vrste za delatnosti svog pravnog lica (ADR-042). Uvoz iz Excel-a vrstu iz
  neuključene delatnosti upisuje kao ostalu robu i kaže koju delatnost treba uključiti.
- **Spisak delatnosti i njihovih vrsta šalje server** (ADR-040), pa nova delatnost traži samo nov server. Ako ga server
  ne šalje, program nudi sve vrste koje server zna, a izbor delatnosti se ne prikazuje.
- **Posledice:** kolona `business_entities.activities` (lokalna `0008`, server `s0010`); `__revision__` 2. Posle
  nadogradnje administrator jednom bira delatnost (za gume i akumulatore).

## ADR-042 Artikli i poslovni partneri po pravnom licu – P (19.12.2026, zahtev vlasnika)

- **Svako pravno lice ima svoje artikle i partnere** (`business_entity_id` u `products` i `customers`); unose se i
  uvoze za pravno lice izabrano u gornjoj traci. Ista šifra ili PIB u drugoj firmi je drugi zapis. Zamenjuje
  zajednički šifarnik iz ADR-025 i ADR-026.
- **Pristup:** korisnik sa opsegom vidi i menja samo zapise svojih pravnih lica (provera u servisu). B2B
  reklamacija prima samo partnera svoje firme; artikal druge firme ostaje upisan po nazivu i šifri, bez veze.
- **Lokalna kopija** dobija artikle i partnere samo za pravna lica iz opsega. Usput ispravljeno: potrošači su
  se slali svim korisnicima firme, a sada samo onima koji vide njihovu reklamaciju. Postojeća kopija zadržava
  ranije preuzete podatke (šifrovane, ne prikazuju se) dok se ne napravi nova.
- **Postojeći podaci** (lokalna `0009`, server `s0011`): firma sa jednim pravnim licem – sve postaje njegovo. Sa više
  njih program ne pogađa: zapisi ostaju zajednički (vide ih sve firme) dok ih administrator ne dodeli
  dugmetom **Dodeli ovoj firmi…** (`catalog.assign_to_entity`, uz evidenciju). Korišćeni u reklamacijama druge
  firme ostaju zajednički, pa stare reklamacije i njihove kopije ostaju cele.
- **Starije verzije:** stariji program ne šalje firmu, pa se zapis upisuje jedinoj firmi korisnika, a ako ih je više –
  kao zajednički; vidi artikle svih firmi iz opsega. Uz stariji server nov program radi sa zajedničkim šifarnikom i to kaže.

## ADR-043 Meni „Pomoć“: uputstva i spisak izmena u programu – P (19.12.2026, odobrio vlasnik)

- **Uputstva** po radnom mestu (`docs/uputstva/*.md` i slike) ulaze u paket kao podaci; program ih pri otvaranju
  pretvara u PDF (`infrastructure/documents/manual_pdf.py`, postojeći ReportLab) i prikazuje u pregledu za štampu.
  PDF fajlovi se ne čuvaju u repozitorijumu. Uputstvo za radno mesto prijavljenog korisnika je prvo; ostala vide svi.
  **Izmena (23.12.2026, zahtev vlasnika):** korisnik vidi samo uputstvo za svoje radno mesto, a administrator firme sva.
- **Novosti** (`docs/uputstva/NOVOSTI.md`) prikazuje `wx.html` (deo wxPython-a, bez nove zavisnosti). Uz svako povećanje
  `__revision__` na vrh se upisuje odeljak „Izmena N – datum“, jezikom korisnika; test to proverava.
- **Posledice:** sve radi bez interneta i servera; server i baza se ne menjaju. Paket je veći za oko 3,5 MB (slike).
  `__revision__` je 3.
- **Poruka posle nadogradnje (21.12.2026, izmena 10):** pri prvom pokretanju posle nadogradnje, pre prijave, prozor
  „Nadogradnja je uspela“ sa verzijom i odeljcima NOVOSTI novijim od izmene koju je računar imao. Poslednja viđena izmena
  je u `Config/izmena.json` (bez ličnih podataka). Prikazuje se posle nadogradnje iz programa i posle ručne zamene
  foldera kada je izmena veća; ne pri prvom pokretanju programa. Sam se zatvara posle 15 s (odbrojavanje na dugmetu).

## ADR-044 Dopune po čl. 63 i 173 ZZP: evidencija, odgovor, obaveštenje za prodavnicu – P (20.12.2026, odobrio vlasnik)

- **Evidencija reklamacija** dobija opis nedostatka, predlog i rok, datum prijema odgovora i produženje sa saglasnošću i
  razlogom. U PDF-u se tekst u ćeliji skraćuje na 200 znakova (red mora da stane na stranu); Excel sadrži ceo tekst.
- **Odgovor (B2C):** servis traži odluku, a uz prihvatanje i predlog (`complaints.required_response`). Isto proverava i
  prozor, jer stariji server to ne radi. Stariji program uz nov server dobija poruku šta nedostaje.
- **Vansudsko rešavanje:** tekst i adresa zvanične liste tela (`templates.ADR_LIST_URL`) na odgovoru kada je reklamacija
  odbijena ili delimično prihvaćena. Imena tela se ne upisuju, jer se lista menja. Tekst čeka potvrdu advokata (B2).
- **Obaveštenje za prodavnicu** (`documents.store_notice`, dugme u Izveštajima): podaci prodavnice i rokovi iz
  `legal_rules`; čita lokalnu kopiju i ne čuva se uz reklamaciju.
- **Stariji programi (ispravka 20.12.2026):** polje `Paragraph.small` je stizalo starijem programu kao nepoznato, pa nije mogao da
  napravi nijedan dokument. Novo polje u klasi koja putuje sada nosi `metadata=ADDED` i šalje se odvojeno („x“), što stariji
  program preskače. Čuva ga `tests/unit/test_codec_compat.py`; `__revision__` je 7.
- **Potvrda o prijemu (B2C):** obaveštenje o obradi podataka o ličnosti (čl. 23 ZZPL), sitnim slogom ispod potpisa, jer
  potpis nije pristanak na obradu. Čeka potvrdu advokata (B6).
- **Podsetnici:** broj fiskalnog računa „refundacija“ u prozoru „Rešeno…“ dopisuje se uz način rešavanja (nema posebnu
  kolonu, pa radi i sa starijim serverom); u prozoru „Odgovor…“ stoji obaveza prijave opasnog proizvoda.
- **Posledice:** baza se ne menja; `__revision__` je 4.

## ADR-045 Unos nove B2C reklamacije bez veze, na računaru određenom za prodavnicu – P (20.12.2026, odobrio vlasnik)

- **Zašto:** prodavac mora da primi reklamaciju i kada nema interneta. Menja ADR-028 (bez veze samo pregled) samo za
  unos nove B2C reklamacije; sve ostalo bez veze je i dalje samo pregled.
- **Računar prodavnice** (`stores.device_id`, `device_name`): određuje ga administrator (`POST /prodavnice/{id}/racunar`, server
  proverava da je računar firme i aktivan). Nove reklamacije te prodavnice prima samo sa njega, i uz vezu; ostali dobijaju
  poruku. Bez određenog računara sve je kao ranije. Vezuje se računar, a ne korisnik, jer isti nalog radi na više računara.
- **Broj dodeljuje računar** i uz vezu. Reklamacija i broj se prvo trajno upisuju u `Neposlato/<firma>/neposlato.db` (zasebna
  SQLCipher baza, jedna za sve korisnike računara, `synchronous=FULL`), pa se šalju (`complaints.receive_b2c`). Broj je veći od
  svega što računar zna: lokalne kopije, poslednje sinhronizacije i svojih brojeva. Posle prijema sadržaj se briše.
- **Ponovljeno slanje** iste reklamacije (ID daje računar) vraća već sačuvanu, pa izgubljen odgovor ne pravi duplikat.
- **Server proverava broj** pod bravom reda numeracije; istu bravu uzima i promena računara. Zauzet broj se odbija
  (`NumberTaken`). Broj sa bivšeg računara prima se samo ako je slobodan i manji od sledećeg.
- **Problem:** reklamacija ostaje na računaru sa razlogom. Zauzet broj: korisnik bira „Dodeli novi broj…“, a stari ostaje u
  napomeni, jer ga kupac ima na papiru. Uklanja samo administrator, uz razlog u evidenciji na serveru.
- **Ko je uneo:** u reklamaciji autor i prodavac iz trenutka unosa; u evidenciji i ko je poslao.
- **Lokalna kopija** prikazuje neposlatu reklamaciju (redni broj negativan, prikazani broj pravi); zapis sa servera je zamenjuje.
  Potvrda o prijemu izdata bez veze šalje se zajedno sa reklamacijom.
- **Opoziv računara** briše lokalne kopije, ali ne i neposlate reklamacije (jedini primerak, šifrovan); šalju se kada se računar
  ponovo poveže sa istom firmom.
- **Ograničenja:** posle 7 dana bez veze računar se zaključava i za unos; prilozi uz reklamaciju zajedno najviše 50 MB; kvar diska
  pre slanja znači da ostaje samo papirna potvrda. B2B se unosi samo uz vezu.
- **Usput ispravljeno:** unos reklamacije iz prethodne godine posle prvih iz nove godine (godišnji brojač).
- **Posledice:** lokalna migracija `0010`, server `s0012`; `__revision__` 5. Stariji program na računaru prodavnice radi uz vezu;
  nov program uz stariji server radi kao do sada.

## ADR-046 Rok koji ističe u nedelju ili na praznik – P (20.12.2026, odgovor advokata, odobrio vlasnik)

- **Osnov:** advokat je potvrdio da se računa svaki dan, a da se rok koji ističe u neradni dan pomera na prvi naredni radni
  dan. ZZP to ne uređuje; isto pravilo je u ZOO čl. 77.
- **Važi za** zakonska B2C pravila (`legal_rules.shift_if_nonworking`). B2B ugovoreni rokovi i dogovoreno produženje se ne menjaju.
- **Subota se ne pomera** dok advokat ne potvrdi da je neradna: raniji rok je bezbedniji. Isto važi i za praznik koji nije unet.
- **Zastoj:** pomera se konačan rok za rešavanje, jednom. Pomeranje roka za izjašnjenje ne produžava zastoj kada se kupac ne
  javi (N4 čeka odgovor).
- **Postojeći rokovi:** migracija (lokalna `0011`, server `s0013`) ostavlja oznaku, a program pri pokretanju, odnosno server pri
  nadogradnji, jednom preračuna otvorene reklamacije (`SettingsService.apply_changed_rules`). Kopije na računarima dobijaju ih
  sinhronizacijom, pa stariji program prikazuje nove rokove. `__revision__` je 6.
- Pravila i dalje nose oznaku „čeka pravnu proveru“, jer ostala pitanja (N1, N4–N9) nemaju odgovor.

## ADR-047 Evidencija aktivnosti: ko, koja reklamacija, period – P (21.12.2026, odobrio vlasnik)

- **Zašto:** administrator treba da vidi koji je korisnik šta uneo i uradio. Zapisi su to već imali, ali ekran je
  prikazivao samo vreme, aktivnost i vrstu objekta, i to poslednjih 200 zapisa.
- **Servis:** `audit.entries(ctx, firma, AuditFilter)` – period (UTC), korisnik, najviše 1000 zapisa (granica 5000).
  Vraća `AuditEntry`: ime naloga, prodavca, ID i broj reklamacije i detalje zapisa. Reklamacija je objekat zapisa ili
  „reklamacija“ u detaljima (prilog, artikal). Pravo je isto kao do sada: administrator firme (`MANAGE_USERS`).
- **Prodavac** se ne upisuje u evidenciju, jer ona ne nosi imena. Kod unosa se čita iz reklamacije, a kod ostalih radnji iz
  zapisa istorije iste reklamacije i istog naloga, nastalog najviše 10 s ranije ili kasnije. Za radnje bez zapisa u istoriji
  (dokument, prilog) piše samo nalog.
- **Vreme:** zapis se upisuje kao UTC bez zone i tako ulazi u heš lanca. PostgreSQL mu dodaje zonu sesije baze, pa
  `entries` uzima vreme bez te zone. Ništa se ne preračunava, a lanac ostaje isti. Stari pregled (`list_for_tenant`) se ne menja.
- **Ekran** (Podešavanja → Bezbednost) dobija kolone Korisnik, Aktivnost (razumljiv naziv, `presenters.AUDIT_LABELS`),
  Reklamacija i Detalji, izbor perioda i korisnika, a dvoklik otvara reklamaciju. Test proverava da svaka upisana aktivnost ima naziv.
- **Stariji server** (bez `audit.entries`, ADR-040): prikazuje se stari spisak sa razumljivim nazivima i porukom da treba
  nadograditi server. Stariji program uz novi server radi kao do sada. Baza se ne menja; `__revision__` je 8.
- **Ograničenje:** prijave i odjave se ne upisuju uz firmu, pa se ovde ne vide.
- **Ispravka nadogradnje (21.12.2026), izmena 9:** dok je folder programa otvoren u File Explorer-u, Windows ne dozvoljava
  njegovo preimenovanje (WinError 5). Stara verzija se i dalje vraća, a pomoćni proces joj šalje i `--folder-zauzet`, pa
  poruka kaže šta treba zatvoriti. Potvrda pre nadogradnje na to podseća. Način nadogradnje se ne menja; `__revision__` je 9.

## ADR-048 Reklamacije na telefonu: veb aplikacija, pa aplikacija za Android – P (21.12.2026, odobrio vlasnik)

Vlasnik: „Odobravam, varijanta A“. Detalji, obim i odbačene mogućnosti: `docs/architecture/PREDLOG-TELEFON.md`.
- **Redosled:** posle probe na Windows-u i verzije 0.9. Prvo veb aplikacija za telefon (Android i iPhone, u pregledaču,
  ikonica na početnom ekranu), proba na nekoliko telefona, pa aplikacija za Android (Flutter, samo Android, APK bez
  Google Play-a, zaseban projekat kao u ADR-002). Aplikacija za iPhone se ne pravi (Apple nalog).
- **Prva verzija:** prijava i odobren uređaj, spisak i pretraga, detalji, istorija, slike, promena statusa, odgovor i
  napomena. Bez unosa novih reklamacija, rada bez interneta i dokumenata (PDF i štampa ostaju na računaru).
- **Server:** novi `/api/v1/telefon/…` u običnom JSON-u; prava proveravaju postojeći servisi; svaka izmena u
  evidenciji aktivnosti. Program na računaru i stariji programi se ne menjaju.
- **Veb aplikacija:** HTML/CSS/JavaScript iz servera, bez spoljnih biblioteka, npm-a i sadržaja sa drugih sajtova
  (CSP); na telefonu se ne čuvaju podaci reklamacija; zaključavanje posle 10 minuta neaktivnosti.
- **Pristup spolja – varijanta A:** domen firme + Let's Encrypt preko Caddy-ja (zvanična Docker slika) ispred servera,
  port 443. Domen i otvaranje porta – vlasnik/firma. Odbačena varijanta B (VPN na svakom telefonu).
- **Android (kasnije):** token u Android Keystore, otisak prsta/PIN, provera sertifikata po otisku; APK potpisuje
  ključ vlasnika van GitHub-a. Flutter SDK i Android SDK na Mac-u – instalacija tek tada. Provera programera kod
  Google-a (od 2027) – proveriti u zvaničnoj dokumentaciji pre početka.
- **Pravna provera:** L14 (lični telefoni zaposlenih); veza sa L11 (server dostupan sa interneta). Do odgovora:
  preporuka – telefoni firme.
- **Promena redosleda** (vlasnik, 26.12.2026: „imam kucni server trenutno, uradi prve dve stavke bez apple“): veb aplikacija i
  Android se rade odmah, pre 0.9, na kućnom serveru.
- **Izvedeno (izmena 13, veb aplikacija)** – `apps/server/phone.py` i `apps/server/telefon/`:
  - Caddy je zaseban, podrazumevano isključen servis (`telefon.sh ukljuci <domen>`) i propušta samo `/telefon` i
    `/api/v1/telefon/…`. Pristup računara (8443) se ne menja.
  - Lozinka se proverava tek za odobren telefon, pa se spolja nalozi ne mogu ni pogađati ni zaključati. Vlasnik platforme ne
    može da se prijavi. Tokeni u pregledaču su samo u HttpOnly kolačićima, a izmene traže zaglavlje `X-Dnevnik-Telefon`.
  - Prijava prestaje posle 15 minuta bez zahteva (stranica se zaključava posle 10).
  - Otvaraju se samo slike, i to po sadržaju, a ne po nazivu; ostali prilozi bi ostali preuzeti na telefonu.
  - Napomena se dopisuje uz vreme i ime, a sve izmene proveravaju verziju zapisa. Telefon je uređaj „Telefon – naziv“ u
    istom spisku kao računari; nema migracije.
- **Android – provera programera** (zvanične stranice Google-a, pogledano 26.12.2026): obaveza se širi na ceo svet tokom 2027.
  Postoji besplatan nalog za ograničen broj telefona, bez ličnog dokumenta (Google navodi 20, najavljeno 50), a ostalo ide
  kroz potpunu proveru ili dodatne korake na telefonu. Proveriti ponovo pre deljenja APK-a. Nalog otvara vlasnik.

## ADR-049 Izveštaji za izabrane prodavnice i odluke po artiklu – P (24.12.2026, tražio vlasnik)

- **Izbor prodavnica:** `ReportFilter.store_ids` (`ADDED`). Pravo izvoza se proverava za svaku izabranu prodavnicu, a podaci
  se i dalje sužavaju po opsegu. Podnaslov ili napomena navodi koje su prodavnice uključene, a evidencija aktivnosti beleži njihove ID-jeve.
- **Zasebna radnja `reports.build_selected`:** stariji server bi nepoznato polje preskočio i vratio sve prodavnice. Ovako
  odbija zahtev i program javlja da treba nadograditi server. Jedna prodavnica ili sve rade i uz stariji server.
- **Po artiklu:** prihvaćene, delimično, odbijene, bez odluke i udeo opravdanih (prihvaćene i delimično prihvaćene među onima sa
  odlukom). Odluka se donosi za celu reklamaciju, pa se kod više artikala broji kod svakog; „Ukupno“ je broji jednom.
- **Prodavac** (vlasnik, 24.12.2026: „Daj svim prodavcima“): šablon „Prodavac / operater“ dobija pravo izvoza, ali samo kada su
  mu opseg isključivo određene prodavnice (`AuthContext.allowed`). Bez takvog opsega bi izvozio podatke kupaca cele firme.
  Prilagođena prava se ne menjaju. Izvoz se beleži u evidenciji aktivnosti.
- Prava određuje kod, pa nema migracije; uz stariji server prodavac vidi meni, ali server odbija izveštaj. `__revision__` je 12.

## ADR-050 Uređaji u tri grupe i posebni kodovi – P (27.12.2026, tražio vlasnik)

- **Grupe:** `server_devices.kind` = `racunar`, `veb` ili `aplikacija` (migracija s0014; telefoni iz izmene 13 se sami
  prebacuju, bez ponovnog odobravanja). Spisak i kodove vidi samo administrator; ostali vide naziv svog uređaja.
- **Kodovi:** kod važi samo za vrstu za koju je izdat. Pogrešna upotreba ga ne troši i poruka kaže koji kod treba. Kodovi
  izdati pre nadogradnje (najviše 24 sata stari) u pregledaču više ne važe.
- **Nazivi:** u bazi je samo ono što je korisnik upisao, a vrstu dodaje program (`core/devices.py`). Isti naziv aktivnog uređaja
  u istoj grupi dobija broj.
- **Bezbednost:** prijava sa telefona važi samo za adrese telefona, a prijava sa računara samo za ostale. Telefon ne može
  biti računar za unos reklamacija prodavnice (ADR-045).
- **Saglasnost:** stariji program ne šalje vrstu, pa dobija kod za računar, a telefon u njegovom spisku ima vrstu u nazivu.
  Novi program uz server pre izmene 14 prepoznaje telefone po opisu sistema i kaže da za kodove za telefon treba nadograditi server.
- Kartica za aplikaciju postoji, ali dugme za kod dolazi tek sa aplikacijom. `__revision__` je 14.
- **Veb i na računaru (dopuna vlasnika 27.12.2026):** stranica `/telefon/` od 900 px širine ima raspored za računar (tabela,
  dve kolone), a ispod toga raspored za telefon. Zato se grupa zove „Veb“, a kolona Sistem kaže da li je telefon ili računar.
  Adresa ostaje `/telefon/`, da već odobreni uređaji rade. I dalje se otvaraju samo slike, a prijava traje do 10 minuta mirovanja.
- **Više kartica pregledača:** rad u jednoj važi za sve, a odjava u jednoj sklanja podatke iz svih (`BroadcastChannel`; šalje se
  samo znak, bez podataka).
- **Bez posebnog prozora (tražio vlasnik):** grupe su na kartici Podešavanja → Server. Spisak se čita sa servera u pozadini.

## ADR-051 Unos, slike i dokumenta u pregledaču – P (27.12.2026, tražio vlasnik)

- **Zahtev:** na računaru u pregledaču vremenom sve kao u programu, a na telefonu najpre slike i nove reklamacije, za slučaj da
  računar ne radi. Ova izmena: B2C unos, slike na novoj i postojećoj reklamaciji, PDF potvrde i odgovora. Kasnije: ostali
  prilozi, izmena podataka i B2B; zatim izveštaji; na kraju administracija, uz poseban predlog zaštite.
- **Brojevi (odluka vlasnika):** veb uzima sledeći broj sa servera i kada prodavnica ima računar za unos (ADR-045); ostali
  računari i dalje ne mogu. Ako je računar bez veze kupcu već dao broj koji je u međuvremenu dobila reklamacija sa veba, njegova se
  upisuje sa istim brojem i oznakom „-A“, uz napomenu. U bazi je redni broj tada negativan, pa jedinstvenost ostaje, nema
  migracije, a stariji programi rade. U svim drugim slučajevima važi „Dodeli novi broj…“.
- **Ponovljeno slanje:** oznaku reklamacije daje pregledač, pa prekid veze ne pravi dve. `create_from_web` nije dostupan programima.
- **Slike:** pregledač ih ponovo iscrtava (podešavanje firme za veličinu, JPEG); EXIF se od izmene 24 prenosi (ADR-062). Server proverava
  sadržaj, najviše 10 slika i 25 MB po zahtevu; veliki zahtev čita samo za prijavljenog korisnika. Ostalo ostaje na 1 MB.
- **PDF:** u pregledaču se otvaraju samo dokumenti koje je napravio program i slike. Izdavanje se beleži kao u programu.
- Započet unos je samo u memoriji stranice i briše se odjavom ili zaključavanjem. Server radi po vremenu Srbije (`TZ`), da datum
  na dokumentima bude tačan i posle ponoći. `__revision__` je 15.

## ADR-052 Rad sa reklamacijama u pregledaču kao u programu – P (27.12.2026, tražio vlasnik)

- **Zahtev:** „na racunaru treba da bude kao i u programu“ i „uradi sve od jednom“. Dodato: B2B unos i nov partner, ostali
  prilozi, ispravke podataka i artikala, pregled robe, izjašnjenje, produženje, rešavanje, svi dokumenti i izveštaji.
- **Administracija nije na vebu (izbor vlasnika):** korisnici, prodavnice, šifarnici, podešavanja i izvoz firme ostaju u
  programu, da ukradena lozinka administratora spolja ne bi dala upravljanje firmom. Izuzetak je unos poslovnog partnera uz reklamaciju.
- **Servisi su isti:** pravila, prava i evidencija se ne ponavljaju. Kupac i datum prijema se ne menjaju, kao ni u programu. Radnje
  bez provere verzije u servisu proveravaju je u `phone.py`. Nabavna cena se kod B2C ne prikazuje, ali se pri izmeni čuva.
- **Prilozi:** dodaju se samo poznate vrste, do 15 MB. Prikazuju se samo prave slike i PDF, po sadržaju; sve ostalo se šalje kao
  `application/octet-stream` za preuzimanje, uz pitanje korisniku, jer ostaje na uređaju. Ovo menja pravilo iz ADR-048.
- **Izveštaji:** `web_reports.py`, na ekranu do 300 redova. PDF i Excel su obične veze sa oznakama i datumima (bez ličnih
  podataka u adresi) i beleže se kao izvoz. Bez novih zavisnosti i bez migracije. `__revision__` je 16.
- **Dopuna (27.12.2026, tražio vlasnik):** Caddy beleži samo greške, bez podataka o zahtevu (IP adresa, uređaj, adresa
  stranice), a dok se server ponovo pokreće zahtev čeka do 30 s umesto greške 502.
- **Izmena 17:** nova radnja `audit.verify` (samo administrator). Lanac evidencije je zajednički za ceo server, a RLS firmi krije
  tuđe zapise, pa ga server proverava sistemskom vezom i vraća samo redne brojeve spornih zapisa, bez sadržaja.

## ADR-053 Prijave i pokušaji prijave sa IP adresom – P (27.12.2026, tražio vlasnik)

- **Zahtev:** „u evidencijama treba da ima i ip adrese odakle pokusavaju prijave i ako neko pogresi da se zna sve, i da bude citko“.
- **Posebna tabela** `access_log` (s0015), ne neizmenjiva evidencija: IP adresa je podatak o ličnosti, a iz lanca ne može da se
  obriše. Čuva se **90 dana**. Ista pojava u roku od sat vremena je jedan red sa brojem ponavljanja.
- **Šta se beleži:** uspešna i odbijena prijava sa razlogom, povezan uređaj, pogrešan kod. Od nepoznatog imena samo prva dva slova,
  jer se u to polje greškom ukuca lozinka. Lozinke i kodovi se ne beleže. Samo otvaranje stranice se ne beleži.
- **Ko vidi:** administrator svoje firme. Pokušaji bez odobrenog uređaja vide se samo kada je na serveru jedna firma. Uloga aplikacije
  nema prava na tabelu, čita se sistemskom vezom uz proveru prava.
- **Prava adresa iza Caddy-ja:** `X-Forwarded-For` se uzima samo ako zahtev stiže sa adrese Caddy kontejnera.
- **Otvoreno za advokata (L7):** obaveštavanje zaposlenih i rok čuvanja.

## ADR-054 Aplikacija za Android, prva verzija – P (27.12.2026, vlasnik: „mozemo da krenemo sa androidom“, „Da, preuzmi i prihvati“)

Nastavak ADR-048. Kod je u folderu `android/` ovog repozitorijuma (vlasnik, 27.12.2026: „ja bih sve to smestio u radnom folderu gde
radimo i sve ostalo“). Time se menja ADR-002, po kome je mobilna aplikacija bila zaseban projekat. Program i server je ne uvoze i ne
pakuju. Alati su u `alati-android/`, van repozitorijuma.
- **Alati:** Flutter 3.50.4, Android SDK 36, Java 17, u folderu `alati-android/`, van repozitorijuma. Zavisnosti: `flutter_secure_storage` (sef telefona),
  `local_auth` i `image_picker` (Flutter tim). Prikaz PDF-a i obrada slika su sopstveni kod preko Android-a, bez biblioteke.
- **Obim:** B2C unos sa slikama, spisak, detalji, status, odgovor, napomena, potvrda o prijemu i odgovor (PDF na ekranu). B2B unos,
  izveštaji, ostale radnje i štampa ostaju u pregledaču i programu. Bez rada bez interneta.
- **Na telefonu se čuvaju** samo adresa servera, token uređaja i token prijave, u sefu. Lozinka i reklamacije se ne čuvaju; privremeni
  fajlovi slika i PDF-a se brišu odmah. Kopija na Google nalog je isključena, snimanje ekrana takođe.
- **Slike** telefon smanji i ponovo zapiše, a podatke o snimanju prenosi iz originala (ADR-062). Najniža verzija je Android 9.
- **Zaključavanje:** posle 2 minuta u pozadini i pri svakom pokretanju – otisak prsta ili PIN telefona. Zato na serveru za uređaje
  vrste „aplikacija“ ne važi istek posle 15 minuta mirovanja, nego samo rok prijave od 12 sati. Telefon bez zaključavanja ekrana ne
  čuva prijavu. Za veb se ništa ne menja.
- **Veza:** samo HTTPS sa važećim sertifikatom; preusmeravanja se ne prate, da token ne ode na drugu adresu.
- **Potpis:** ključ pravi i čuva vlasnik, van repozitorijuma, skriptom `android/napravi-apk.sh`. Lozinku traže `keytool` i `apksigner`
  pri svakoj izradi i nigde se ne čuva. APK bez tog ključa je samo za probu na emulatoru.
- **Novi izgled (01.01.2027, odobrio vlasnik „Da, uradi kombinaciju“):** početna sa brojkama i najhitnijim reklamacijama, meni pri dnu,
  reklamacija kao tok po koracima, unos u tri koraka. Server i zavisnosti se ne menjaju. Za „nazad“ se koristi prelaz
  `FadeForwards`, jer podrazumevani gest može da zatvori ekran ispod zaključanog (test u `aplikacija_test.dart`).
- **Otvoreno:** proba na pravom telefonu, ključ, Google provera programera (2027), L14 za lične telefone.

## ADR-055 Pregled priloga u programu – P (27.12.2026, zahtev vlasnika)

- **Zahtev:** „ako ima slika, pise samo naziv slike ne moze da se pregleda u programu … ako korisnik moze da pregleda odmah sliku u
  programu ili dokument“.
- **Rešenje:** na kartici Prilozi izabrani prilog se vidi pored liste, bez novog prozora. Veći prikaz je na dvoklik. Isto i pri unosu.
- **Svuda:** vlasnik je tražio da pregled postoji na svim platformama. Program ima isti kod za svih 5 platformi, a `--gui-smoke` pri
  svakoj izradi proverava sliku, PDF, Word i Excel. Pregledač i Android aplikacija su slike i PDF već prikazivali.
- **Vrste:** JPEG, PNG, GIF, BMP, PDF, Word (.docx) i Excel (.xlsx). Stari .doc i .xls otvaraju se drugim programom.
- **Word i Excel** (vlasnik: „Da, dodaj i pošalji“): sadržaj kao jednostavan HTML u `HtmlWindow`. Excel čita postojeći openpyxl, a Word
  nova zavisnost `mammoth` 1.13.1 (BSD-2-Clause, čist Python, uz `cobble` – BSD), za svih 5 platformi. Slike sa veze van dokumenta se ne
  učitavaju, linkovi se ne otvaraju, makroi se ne izvršavaju. Preko 30 MB XML-a se odbija; Excel prikazuje 300 redova i 30 kolona.
- **HEIC nije uveden:** gotovi paketi `pillow-heif` nose GPLv2 (x265) i nemaju 32-bitni Windows.
- **Ostalo bez novih zavisnosti:** slike prikazuje wxPython, PDF pypdfium2 (ADR-022). PDFium sada čita i tuđe PDF fajlove, zato ga treba
  redovno nadograđivati. Neispravan fajl daje poruku, ne grešku.
- **Privatnost:** pregled ne pravi privremenu kopiju na disku. Prilog se učitava tek kada je kartica otvorena.
- **Memorija:** fotografija se učitava umanjena na 4000 px, a slika preko 60 miliona piksela se odbija pre učitavanja (32-bitni Windows).

## ADR-056 Smanjivanje velikih PNG fotografija – P (27.12.2026, odobrio vlasnik)

- Dopuna ADR-033: program na računaru je PNG čuvao kakav jeste, pa je fotografija u tom formatu mogla da zauzme više od 10 MB.
- **Pravilo:** PNG veći od 700 KB, sa najmanje 0,8 bajtova po pikselu i bez providnosti, čuva se kao JPEG po istom podešavanju firme
  (`fotografije_px`, kvalitet 85), sa nastavkom .jpg. Original se ne čuva, kao ni kod JPEG-a.
- **Granica 0,8 je izmerena:** 24 snimka ekrana imaju najviše 0,40, a 14 slika pozadine iz macOS-a sačuvanih kao PNG najmanje 1,05.
  Slika između ostaje kakva jeste, jer je zamućen tekst gori od većeg fajla.
- Bez nove zavisnosti (wx.Image). Slika preko 60 miliona piksela se ne dira. Postojeći prilozi se ne menjaju.

## ADR-057 Logo popunjava mesto u zaglavlju – P (27.12.2026, zahtev vlasnika)

- **Zahtev:** kada je logo manji, na dokumentu ostaje prazan prostor; program sam da ga uklopi u okvir.
- **Uzrok:** prazne ivice u samoj slici računale su se kao logo, a širok logo je bio ograničen na oko 40 mm širine.
- **Rešenje** (`infrastructure/documents/logo.py`): providne i bele ivice se iseku; obojena podloga je deo logotipa i ostaje. Visina je
  kao u šablonu (podrazumevano 18 mm), širina do 60 mm, sredina po visini. Odnos stranica se ne menja.
- Obrada je pri pravljenju PDF-a, a u bazi ostaje original. Zato važi i za postojeće logotipe, na svim dokumentima i izveštajima.
- Ispod 150 tačaka po inču program upozori da logo može biti mutan; ne odbija ga.
- **Pillow** se koristi neposredno, ali nije nova zavisnost: već dolazi uz ReportLab, u istoj zaključanoj verziji, na svim platformama.
- Server treba nadograditi samo zbog dokumenata koji se prave u pregledaču i Android aplikaciji. Stari server i dalje radi.

## ADR-058 Početak zvaničnog rada: brisanje probnih reklamacija, praznici, zamena podataka na serveru – P (27.12.2026, zahtev vlasnika)

- **Zahtev:** zvanični rad od 1.1.2027. Reklamacije na serveru su probne. Reset ostaje, radi i uz server, a vidi ga samo administrator.
- **Reset na serveru** (`POST /firma/reset-probe`, `server_db/trial_reset.py`): briše reklamacije firme sa zavisnim zapisima i prilozima i
  potrošače, a brojače vraća na početni broj. Ostaju firma, prodavnice, korisnici, šifarnici, uređaji i podešavanja.
- **Zaštita:** administrator bez ograničenja opsega, upisana reč i lozinka (pogrešna se broji kao pri prijavi), pa uspešna rezervna kopija.
  Bez kopije nema brisanja. Upisuje se u evidenciju, koja se ne briše. Okidači istorije isključeni su samo u toj transakciji.
- **Od 4.1.2027. po srpskom vremenu server odbija brisanje** (`LIVE_FROM`), a program ne prikazuje dugme. Prvobitno je bilo 1.1.2027;
  pomerio vlasnik 30.12.2026, jer je 4.1. prvi radni dan. Datum proverava samo server, pa računari ne moraju da se nadograde.
  Lokalni reset (ADR-027) ostaje do verzije 1.0.
- **Računari:** server uz izmene šalje oznaku podataka (`oznaka_kopije`). Kada se promeni, program od izmene 21 isprazni lokalnu kopiju i
  napuni je iznova. Neposlate reklamacije ostaju. Stariji program prikazuje stare podatke dok se ne nadogradi, a isti broj u istoj godini
  može da mu zaustavi sinhronizaciju. Zato se prvo nadograđuju svi računari.
- **Izmena 22:** računar koji sam dodeljuje brojeve pre dodele pita server za oznaku. Ako je nova, prvo se sinhronizuje. Inače bi
  otvoren program posle brisanja nastavio stari niz. Reklamacija uneta bez veze pre brisanja stiže na server i posle njega, sa svojim brojem.
- **Vraćanje kopije servera** – ispravka: računar je pamtio veći broj poslednje izmene nego što ga vraćena baza ima, pa ne bi dobio sledeće
  izmene. Sada se posle vraćanja menja oznaka, a brojevi izmena se nastavljaju. Brojevi reklamacija koje je računar prodavnice već izdao
  ostaju zauzeti.
- **Praznici** – dopuna ADR-019 i ADR-029: po Zakonu o državnim i drugim praznicima („Sl. glasnik RS“, br. 43/2001, 101/2007 i 92/2011),
  čl. 1–3a, za tekuću i sledeću godinu, jednom po godini (`core/deadlines/holidays.py`). Uklonjen dan se ne vraća. Uz server ih dodaje
  server, pri pokretanju i uz dnevni zadatak kopija. Ako se zakon promeni, potrebna je nadogradnja.
- Bez migracije i novih zavisnosti. Verzija je 0.9.0, `__revision__` 21, a najstariji dozvoljen program ostaje 0.1.0.

## ADR-059: Poruka kupcu (28.12.2026, izmena 23)

- Zahtev vlasnika. Program samo sastavlja kratku poruku (`core/complaints/messages.py`), a šalje je zaposleni sa svog telefona. Nema SMS
  servisa: on bi tražio ugovor, trošak po poruci i slanje podataka kupca trećoj strani, pa je to posebna odluka.
- Prva je ponuđena poruka koja odgovara stanju reklamacije. Ako odluka ili pregled nisu upisani, piše upozorenje.
- Tekst je podrazumevano bez kvačica: sa njima u jedan SMS staje 70 umesto 160 znakova.
- Posle potvrde zaposlenog tekst ide u istoriju, a događaj u evidenciju. Datum slanja odgovora i rokovi se **ne menjaju**: da li je SMS
  dovoljan kao zakonski odgovor nije pravno provereno, pa se odgovor i dalje izdaje kao dokument.

## ADR-060: Promena glavne adrese servera (28.12.2026, izmena 23)

- Dopuna ADR-035. Administrator menja glavnu adresu na računaru, bez novog koda za povezivanje. Token računara je u skladištu vezan za
  adresu, pa se prebacuje; stari se briše tek kada je novo podešavanje sačuvano. Dosadašnja glavna adresa ostaje kao rezervna.
- Nova adresa se proverava istim sertifikatom firme i postojećom prijavom. Ako server na njoj ne poznaje ovaj računar, izmena se odbija, jer
  bi program inače to shvatio kao opoziv i obrisao lokalnu kopiju.
- Adresa se ne menja automatski na svim računarima.

## ADR-061: Video snimak kao prilog (28.12.2026, izmena 23)

- Vlasnik je odobrio `ffmpeg` na serveru i snimke bez ograničenja dužine, a rezoluciju bira administrator (`snimci_visina`: 1080,
  podrazumevano, ili 720).
- **Prijem** (`apps/server/video.py`): MP4, MOV, 3GP i WEBM, prepoznati po sadržaju, u delovima od 8 MB. Posle prekida se nastavlja od
  primljenog, a isti fajl istog korisnika i kasnije, do 24 sata. Slanje se odbija ako bi na disku servera ostalo manje od 3 GB.
- **Upozorenje na prostor:** ispod 10 GB slobodno na disku servera administrator firme dobija poruku (program i pregledač), a ostali ne. Meri
  se disk na kome je folder `podaci`; baza u Docker-u je obično na istom disku.
- **Obrada** u pozadini, jedan po jedan snimak, sa nižim prioritetom: H.264 i AAC u MP4, najviše 4 Mbit/s (1080p) ili 2 Mbit/s (720p) i 30
  slika u sekundi. Manji snimak se ne uvećava. Rezultat može imati najviše 2 GB (kolona
  `size`), što je oko 70 minuta u 1080p.
- **Podaci o snimanju** ostaju u smanjenom snimku od izmene 24 (ADR-062); izmena 23 ih je brisala.
- Snimak postaje prilog tek kada je obrađen, pa stariji programi i baza ne znaju za međustanje. Bez migracije: stanje je u fajlu pored snimka
  i preživi ponovno pokretanje. Ako kompresija ne uspe, čuva se original. Server na Windows-u nema `ffmpeg` i uvek čuva original.
- **Original** je do kraja obrade nešifrovan u folderu `podaci/snimci` (samo za korisnika servera), jer `ffmpeg` mora da ga čita; posle se
  briše. Rezervna kopija ne obuhvata snimke koji još čekaju obradu.
- `ffmpeg` se pokreće bez ljuske, sa zadatom vrstom fajla i pristupom samo lokalnim fajlovima. Dolazi iz Debian-a pri gradnji slike.
- **Puštanje i preuzimanje** su u delovima (HTTP Range za pregledač; iPhone ga zahteva). Baza i rezervne kopije takođe rade blok po blok, da
  veliki snimak ne zauzme memoriju servera. CSP je dopunjen sa `media-src 'self'`.
- Računari snimke ne preuzimaju unapred, da ne pune disk i vezu; otvaraju se dok ima veze sa serverom. Program do izmene 22 preuzima svaki
  prilog odjednom, pa umesto snimka većeg od 50 MB dobija kratak tekst.
- U lokalnom režimu (bez servera) nema kompresije i ostaje 50 MB.

## ADR-062: Podaci o snimanju ostaju u fotografijama i snimcima (28.12.2026, izmena 24)

- Odluka vlasnika: mesto, vreme, uređaj i ostali podaci o snimanju se ne gube pri smanjivanju. Zamenjuje brisanje iz ADR-033, ADR-051, ADR-054 i ADR-061.
- **Fotografije:** EXIF iz originala (JPEG, PNG, a u pregledaču i Android aplikaciji i HEIC i WEBP) upisuje se u smanjen JPEG. Slika je tada već uspravna,
  pa se položaj upisuje kao 1, a umanjeni prikaz iz originala izostavlja. Bez nove zavisnosti: isti postupak je u `photos.py`, `aplikacija.js` i
  `snimanje.dart`. Nečitljiv ili veći od 65.000 bajtova – fotografija se čuva bez njega. XMP, IPTC i profil boja se ne prenose.
- **Snimci:** `ffmpeg` prenosi zajedničke podatke fajla (`-map_metadata 0`, `use_metadata_tags`). Zasebni merni zapisi nekih telefona se ne prenose.
- Čuva se samo ono što telefon pošalje: neki telefoni sami uklone mesto kada se fajl bira iz galerije ili kroz pregledač.
- Mesto snimanja može biti lični podatak (npr. adresa kupca) i vidi ga svako ko dobije fajl – navedeno u `ZASTITA-PODATAKA-O-LICNOSTI.md` za pravnu proveru.

## ADR-063: HEIC slike postaju JPEG na serveru (28.12.2026, izmena 24)

- Vlasnik je odobrio `pi-heif` 1.4.0 (samo čitanje) u grupi `server`; Pillow 13.0.0 je već bio tu uz ReportLab, sada je naveden. `pi-heif` nema paket za
  Windows x86 i Windows ARM, pa pretvaranje ne može da bude u programu. `pillow-heif` nije izabran: veći je i ima deo za pravljenje HEIC-a koji nam ne treba.
- `apps/server/heic.py` radi za svaki prilog koji stigne na server (`ComplaintService.prepare`): stariji i noviji programi, unos bez veze posle slanja,
  pregledač i Android. HEIC se prepoznaje po sadržaju. Veličina prati podešavanje firme `fotografije_px`, a podaci o snimanju ostaju (ADR-062).
- Čuva se samo JPEG. Ako pretvaranje ne uspe ili slika ima više od 100 megapiksela, čuva se original. Pretvara se jedna po jedna, zbog memorije.
- Ranije sačuvane HEIC slike se ne menjaju. Lokalni režim bez servera čuva HEIC kakav jeste.

## ADR-064: Poruka kupcu ima delove odgovora iz čl. 63 (28.12.2026, izmena 25)

- Dopuna ADR-059, na zahtev vlasnika. Za B2C poruka o odluci sadrži odluku i zahtev potrošača, obrazloženje, predlog, obavezu izjašnjenja,
  posledicu propuštanja i zastoj roka, a kod odbijanja i delimičnog prihvatanja adresu liste tela za vansudsko rešavanje (st. 9, 10 i 13).
- Broj dana je iz `legal_rules` (`messages.reply_days`), kao na dokumentu. Bez pravila za taj datum rečenica se izostavlja. B2B je bez toga.
- Upozorava kada nedostaje obavezan predlog ili obrazloženje. Poruka može da ima više SMS-ova; preko tri predlaže skraćivanje, ne seče tekst.
- Datum dostavljanja odgovora se i dalje ne upisuje iz poruke: da li SMS važi kao odgovor čeka advokata (pitanje B11).

- Izmena 26 (29.12.2026, zahtev vlasnika): na kraju poruke je samo naziv firme, bez prodavnice i telefona. Izbor tela važi samo za `DISPUTE_KINDS`.

## ADR-065: Tela za vansudsko rešavanje prema mestu (28.12.2026, izmena 25)

- Zahtev vlasnika. Menja deo ADR-044 („imena tela se ne upisuju“): lista od 36 tela je u `core/complaints/adr.py`, prepisana sa
  `vansudsko.must.gov.rs/adrbodies` (stanje 28.12.2026), bez e-mail adresa. Stara adresa liste (`mtt.gov.rs`) vraća 404 i zamenjena je.
- Zakon ne vezuje telo za mesto (čl. 172 i 181): potrošač bira bilo koje. Zato uz telo uvek stoji adresa cele liste.
- Mesto je iz podataka kupca, izabrano ili upisano (`adr.city_of`: pismo, kvačice, poštanski broj, opštine Beograda), pa iz podataka
  prodavnice. Polje nije obavezno, da se ne traže nepotrebni podaci o ličnosti.
- Kada ih je u gradu više, dokument navodi sva, a poruka jedno, ravnomerno po reklamacijama; zaposleni može da izabere drugo.
- Lista se menja, pa se osvežava uz novu verziju programa (`LIST_DATE`). Program je ne preuzima sam sa interneta: to bi bila nova mrežna
  komunikacija i posebna odluka.

## ADR-066: Gotovi tekstovi za odgovor i poruka za produženje roka (29.12.2026, izmena 27)

- Zahtev vlasnika. `core/complaints/replies.py`: obrazloženja prema vrsti robe i predlozi prema zahtevu kupca, isti u programu i pregledaču.
  Obrazloženje se nikad ne bira samo; predlog se sam upisuje samo uz prihvatanje, prema onome što je kupac tražio.
- `BLANK` („____“) označava podatak koji program ne zna; servis odbija odgovor i poruku u kojima je ostao.
- Raskid ugovora navodi rok od tri dana za povraćaj (čl. 57). U prvoj godini program podseća na teret dokazivanja (čl. 59).
- Produženje (čl. 63): traži objektivan razlog, novi rok, saglasnost kupca i upis u evidenciju, samo jednom. Poruka „Roba je u servisu“ to
  nije, pa upozorava. Nova poruka `EXTENSION` samo traži saglasnost; rok se menja tek kroz „Produži rok…“.
- Zaključavanje: `widgets.conceal_windows` sakriva sadržaj svih prozora programa. Ne koristi `Hide()`, jer wx time zatvara modalni prozor.
  Sistemski prozori (izbor fajla, poruke) nisu obuhvaćeni.

Dopuna (izmena 28): poruka o pregledu navodi stvarni rok za odgovor, odnosno za rešavanje posle prihvatanja. Istekao rok se kupcu ne obećava,
nego se upozorava zaposleni.

Ispravka (izmena 29): zaštita od dvostrukog zaključavanja iz izmene 27 gledala je `session.locked`, koje `is_locked()` već postavi, pa se
prozor za lozinku nije otvarao. Sada je to posebna oznaka `_lock_open`, a ceo put (tajmer → lozinka) proverava `--gui-smoke`. Vreme
zaključavanja firme čita se uz sinhronizaciju i pamti na računaru (`ServerMode.lock_minutes`), pa važi bez nove prijave i bez veze.

## ADR-067: Provere po Zakonu o zaštiti potrošača (01.01.2027, izmena 30)

- Odobrio vlasnik posle ponovnog čitanja čl. 50–63, 101–103 i 173–186 zakona 35/2026 i čl. 51, 52 i 55 zakona 88/2021.
  `core/complaints/checks.py` koriste servis, program i pregledač.
- Zabranjeno (zakon je izričit): zatvaranje bez odgovora kupcu, „rešeno pri prijemu“ kada prijem nije bio lični (čl. 63), odbijanje sa
  obrazloženjem da je popravka ili zamena nesrazmerna (čl. 56 st. 3 i čl. 57), produženje uz saglasnost datu posle isteka roka.
- Samo upozorenje (zavisi od okolnosti): rešavanje bez upisane saglasnosti kupca i zahtev za robu kupljenu pre 02.08.2026, do šest meseci od
  kupovine. Zakon 35/2026 (čl. 215–219) ne kaže izričito koja prava važe za ranije kupovine; pitanje je kod advokata (A14).
- Datumi se porede sa danom po UTC+2, da server koji radi po UTC ne odbije unos posle ponoći.
- Reklamacija uneta bez veze se ne odbija zbog ovih pravila kada stigne na server, jer kupac već ima potvrdu; proverava je program pri unosu.

## ADR-068: Ispravke posle pregleda koda (02.01.2027, izmena 31)

- Odobrio vlasnik („ispravi sve“) posle pregleda od 01.01.2027.
- Istovremene izmene: svaka izmena reklamacije zaključava njen red (`FOR NO KEY UPDATE`), pa druga vidi novu verziju i dobija sukob. Slabija
  brava je izabrana namerno: preračun svih rokova samo pokazuje na reklamaciju i ne sme da je čeka (inače uzajamno čekanje sa bravom evidencije).
- Nova lozinka poništava prijave korisnika (`end_sessions`), preko sistemske veze, jer uloga aplikacije nema prava nad `api_sessions`. Ko menja
  svoju lozinku ostaje prijavljen na istom uređaju.
- Prijava na računaru proverava uređaj pre lozinke, kao i na telefonu (ADR-048). Bez uređaja je odgovor isti za sve naloge, da se ne vidi koji je
  vlasnikov. Opozvan računar zato briše kopiju pri svakom pokušaju prijave, i sa pogrešnom lozinkom; neposlate reklamacije ostaju (ADR-045).
- Brojač pogrešnih lozinki čita se pod bravom. Vreme poslednjeg rada se upisuje najviše na 30 sekundi.
- Prilozi završene reklamacije se ne menjaju ni preko servisa; izuzetak je izdat dokument („generisan“) i snimak koji je poslat pre zatvaranja.
- `upozorenje_kopije` u odgovoru o mogućnostima servera dobija samo administrator: nema kopije, kasni više od dana ili provera ima grešku.
- Pravilo za brisanje na serveru: sadržaj priloga koji nijedan zapis ne koristi, stariji od sedam dana, posle uspešne kopije. Uklonjeni prilozi imaju
  zapis i zato se čuvaju. Prijave i kodovi se brišu 90 dana posle isteka.
- „Danas“ je dan po vremenu računara (na serveru `TZ=Europe/Belgrade`), a ne po UTC.
- Brisanje probnih reklamacija (ADR-058) ostaje do 04.01.2027, pa se uklanja iz koda u sledećoj izmeni.

## ADR-069: Brisanje prodavnice bez reklamacija (02.01.2027, izmena 32)

- Odobrio vlasnik 02.01.2027. Briše administrator, trajno, zajedno sa numeracijom; u evidenciji ostaje naziv.
- Odbija se ako prodavnica ima ijednu reklamaciju (istorija i brojevi ostaju), ako je ikada imala računar za unos ili ako je u važećem opsegu nekog
  korisnika: brisanjem opsega korisnik bi video celu firmu. Nekadašnji (uklonjeni) opsezi brišu se sa prodavnicom.
- Računar za unos (izmena 33): i posle uklanjanja računar može da ima neposlate reklamacije (ADR-045), a server to ne zna. Kopija na njemu bi posle
  brisanja prodavnice odbijala svaku sinhronizaciju. Zato se gleda evidencija (`prodavnica.racunar`), a ne samo sadašnje stanje.
- Brave idu redom numeracija pa prodavnica, kao pri unosu, pa se brisanje i unos ne čekaju uzajamno. Kopije na računarima dobijaju brisanje
  postojećom sinhronizacijom. Uz stariji server dugme se ne prikazuje.


## ADR-070: Ispravke posle drugog pregleda koda (02.01.2027, izmena 34)

- Odobrio vlasnik svih sedam nalaza 02.01.2027.
- Izjašnjenje, produženje, rešavanje i pregled robe primaju `expected_version`, kao i odgovor. Program ga šalje samo serveru od izmene 34
  (`ServerInfo.checks_version`), jer bi stariji server odbio nepoznat podatak. Stariji programi ga ne šalju i rade kao do sada.
- Ponovljeno slanje iste oznake i dalje vraća sačuvanu reklamaciju i ne menja je; razlika se ne računa, nego se uvek vraća napomena.
- Prijava sa prodavcem koji više nije na spisku uspeva bez prodavca, pa se on bira ponovo. Server i dalje ne dozvoljava unos bez izbora.
- Upozorenje o isteku sertifikata ide istim putem kao upozorenje o kopijama (`upozorenje_kopije`), pa ga vide i stariji programi.
- Izveštaji po prodavnici koriste sadašnji naziv. Evidencija i dokumenta i dalje koriste naziv iz trenutka prijema.

## ADR-071: Cena sa tačkom, dugačak red u dokumentu, nečitljiv ključ (02.01.2027, izmena 35)

- Odobrio vlasnik sva tri nalaza 02.01.2027.
- Brojeve čita jedna funkcija (`core/text.py`, `parse_number`) za program, veb i telefon. Cena ima najviše dve decimale, pa je tačka ispred tačno
  tri cifre oznaka za hiljade. Količina ima tri decimale, pa se kod nje ništa ne menja.
- Red tabele se deli između strana samo kada ima tekst duži od 500 znakova; ostali redovi ostaju celi.
- Windows ključ koji DPAPI ne otključava računa se kao da ga nema, pa rade postojeći putevi (ključ za oporavak, nova kopija sa servera). Fajl
  ključa se ne briše: ako je greška prolazna, sledeće pokretanje radi kao pre; tek se pri upisu novog ključa stari sklanja (`.necitljiv-…`).
- Računar bez tokena nudi povezivanje novim kodom. Neposlate reklamacije (ADR-045) bez ključa ne mogu da se pročitaju, pa se njihov folder
  sklanja (`…-necitljivo-…`) i korisnik dobija poruku. Računar dobija novu oznaku, pa ga administrator ponovo bira kao računar za unos.

## ADR-072: Uvoz artikala ne briše vrstu robe (02.01.2027, izmena 36)

- Odobrio vlasnik sva tri nalaza četvrtog pregleda 02.01.2027.
- Vrsta robe koja u Excel-u nije upisana, koja je šifra grupe iz knjigovodstva, nepoznata ili iz neuključene delatnosti šalje se kao prazna.
  Server tada postojećem artiklu ostavlja vrstu, a novom upisuje „Ostala roba“. Stariji programi i dalje šalju „ostalo“, pa se kod njih uvoz
  ponaša kao do sada.
- Server pre izmene 36 odbija praznu vrstu, pa program pre slanja traži nadogradnju servera (`ServerInfo.keeps_category`).
- Obrisane su funkcije koje program nije koristio: `change_role`, `normalize_date`, `primary_url`, `set_alternates`.

## ADR-073: Tekst u Excel izveštaju (02.01.2027, izmena 37)

- Odobrio vlasnik oba nalaza petog pregleda 02.01.2027.
- Svaki tekst u Excel izveštaju upisuje se izričito kao tekst, nikad kao formula, a kontrolni znakovi koje Excel format ne dozvoljava
  zamenjuju se razmakom. Podaci u reklamaciji se ne menjaju. Isti kod koriste program i server (veb).

## ADR-074: Dužina podataka i neispravan prilog (02.01.2027, izmena 38)

- Odobrio vlasnik oba nalaza šestog pregleda 02.01.2027.
- Pre svakog upisa poslovnog zapisa proverava se da li podatak staje u polje baze (dužina teksta, veličina broja), prema opisu baze, isto
  na računaru i na serveru. SQLite to sam ne proverava. Gledaju se samo podaci koji se menjaju. Nulti znak se izostavlja.
- Prilog ili logo koji server ne može da pošalje preskače se i pokušava ponovo pri sledećoj sinhronizaciji. Prekid veze, istekla
  prijava i opoziv računara i dalje zaustavljaju sinhronizaciju.

## ADR-075: Zastoj roka ne zavisi od dana računanja (02.01.2027, izmena 39)

- Odobrio vlasnik oba nalaza sedmog pregleda 02.01.2027.
- Rok se upisuje samo pri izmeni reklamacije, pa ne sme da zavisi od današnjeg dana. Dok izjašnjenja nema, zastoj je odmah ceo rok za
  izjašnjenje (3 dana). Izjašnjenje primljeno u roku skraćuje ga na stvaran broj dana.
- Izjašnjenje primljeno posle roka ne produžava zastoj. To je oprezno tumačenje (raniji rok za trgovca) dok advokat ne odgovori na N4.
- Rokove računa server, pa stariji programi posle nadogradnje servera dobijaju ispravne rokove.

## ADR-076: Prava za robu kupljenu pre 02.08.2026 (02.01.2027, izmena 40)

- Odobrio vlasnik 02.01.2027, prema odgovoru advokata na pitanje A14 istog dana: prava kupca su po zakonu 88/2021, a postupak po 35/2026.
- Menja se samo tekst upozorenja iz ADR-067 (unos reklamacije i prozor za odgovor, i na vebu). Upozorenje i dalje ništa ne zabranjuje.
- Bez promene: rokovi za odgovor i rešavanje (35/2026) i pretpostavka od godinu dana da je nedostatak postojao, jer je povoljnija za kupca.

## ADR-077: Odluka, saglasnost i zatvaranje (02.01.2027, izmena 41)

- Odobrio vlasnik 02.01.2027. posle osmog pregleda.
- Status „Delimično prihvaćena“ upisuje odluku `delimicno`, istu kao odgovor. Ranije je upisivana šifra statusa. Podaci se ne popravljaju
  migracijom, jer na serveru još nema reklamacija; veb i poruke i dalje prepoznaju staru vrednost.
- Kada je odgovor upisan, status ne može da promeni odluku; prvo se menja odgovor. Važi i za B2B.
- Promena odluke ili predloga briše izjašnjenje potrošača, uz zapis u istoriji. Dopuna datuma ili obrazloženja ga ne dira.
- Zatvaranje B2C reklamacije koja nije odbijena traži datum i način rešavanja (čl. 63, sadržaj evidencije), i kada je rešena pri prijemu.
  Stariji programi dobijaju istu poruku od servera.

## ADR-078: Ko odlučuje i promena odluke (02.01.2027, izmena 42)

- Odobrio vlasnik 02.01.2027. posle devetog pregleda.
- Odgovor koji upisuje novu ili drugačiju odluku traži pravo `approve`, kao i status. Odgovor sa već donetom odlukom traži samo `edit`.
- Novi prelazi: iz sve tri odluke u „Čeka se izjašnjenje potrošača“. Dok je status odluka, odgovor ne može da bude drugačiji. Odbijena
  reklamacija ne može u „Čeka se realizacija“. Stariji programi ne nude nove prelaze, ali ih server dozvoljava.
- Dokument „Odgovor na reklamaciju“ traži upisan odgovor, ne samo odluku.
- Kod odbijene reklamacije rok za rešavanje se vodi kao ispunjen danom slanja odgovora, da ne bude lažnih upozorenja. Datum roka se ne
  menja. Da li je reklamacija završena kada se kupac ne saglasi pita se u B15 (**pravna provera**).
- B2B: produženi rok se upisuje i kada rok za rešavanje nije ugovoren.

## ADR-079: Realizacija traži odluku, potvrda produženog roka (02.01.2027, izmena 43)

- Odobrio vlasnik 02.01.2027. posle desetog pregleda. Dopunjuje ADR-077 i ADR-078.
- Prelaz u „Čeka se realizacija“ traži upisanu odluku. U statusima „Čeka se realizacija“ i „Realizovana“ odluka u odgovoru mora da ostane
  „Prihvaćena“ ili „Delimično prihvaćena“.
- Produženje ostaje jednokratno (čl. 63), pa program i veb pre čuvanja traže potvrdu datuma. Datum pre prijema se odbija. Stariji programi
  nemaju potvrdu. Gornja granica nije uvedena, jer na pitanje A11 advokat još nije odgovorio.
- Kada je izjašnjenje kupca upisano, prijem odgovora ne može da bude posle njega niti prazan.

## ADR-080: Artikal se šalje uz stavku koja na njega upućuje (02.01.2027, izmena 44)

- Odobrio vlasnik 02.01.2027. posle jedanaestog pregleda.
- Izmene se šalju u delovima, a svaki zapis u sadašnjem stanju. Stavka zato može da upućuje na artikal iz kasnijeg dela, pa je kopija
  odbijala ceo deo (strani ključ). Server sada uz stavku šalje i njen artikal ako ga nema u istom delu, i pravno lice tog artikla
  (kao ADR-042). Ponovljen zapis u kasnijem delu ne smeta. Radi i sa starijim programima, jer se menja samo server.

## ADR-081: Brojač i promena godine (02.01.2027, izmena 45)

- Odobrio vlasnik 02.01.2027. posle dvanaestog pregleda.
- „Sledeći broj“ pri promeni računara prodavnice poredi se sa sledećim brojem za tekuću godinu, a ne sa brojačem koji još stoji u
  prošloj, i važi za tekuću godinu.
- Kada se godišnji početak isključi, brojač ide iza najvećeg broja iz svih godina. Podešavanje numeracije zaključava brojač, kao i dodela
  broja.

## ADR-082: Vreme potvrde na dokumentima i podsetnici posle uvoza (02.01.2027, izmena 46)

- Odobrio vlasnik 02.01.2027. posle trinaestog pregleda.
- Vreme izdavanja potvrde čuva se u UTC, a na internom listu i u evidenciji ispisuje se po lokalnom vremenu, kao i istorija.
- Podsetnici nisu deo izvoza. Posle uvoza i prelaska na server prave se iz uvezenih rokova, za otvorene reklamacije koje ih nemaju. Rokovi
  se pri tome ne računaju ponovo, da ponovljen uvoz istog fajla ne bi prijavio razlike.

## ADR-083: Današnji dan u otvorenom programu (02.01.2027, izmena 47)

- Odobrio vlasnik 02.01.2027. posle četrnaestog pregleda.
- Ekrani ne pamte datum od pokretanja: oznaka roka se računa pri prikazu, a izabran period se ponovo upisuje pri otvaranju stranice.
  Ručno upisan period se ne menja.
- Promena prodavnice, pravnog lica ili modula vraća spisak na prvu stranu, kao i strana koja je ostala prazna.
- Menja se samo program na računaru; `SERVER_REVISION` ostaje 46.

## ADR-084: Uvoz iz Excela čita sve redove (02.01.2027, izmena 48)

- Odobrio vlasnik 02.01.2027. posle petnaestog pregleda.
- Veličina lista upisana u fajlu se zanemaruje (`reset_dimensions`), kao i u pregledu priloga; čita se do poslednjeg reda.
- Matični broj sa 7 cifara dobija nulu na početku, kao telefon. Ostale dužine se i dalje odbacuju.
- Menja se samo program na računaru; `SERVER_REVISION` ostaje 46.

## ADR-085: Vraćanje kopije starije šeme na server (02.01.2027, izmena 49)

- Odobrio vlasnik 02.01.2027. posle šesnaestog pregleda.
- Pre vraćanja se prazni cela šema `public`, u istoj transakciji sa upisom kopije: `pg_restore` pravi SQL, a izvršava ga `psql`
  (isti paket alata kao do sada). Ako upis ne uspe, baza ostaje kakva je bila. Posle vraćanja starije kopije šemu nadograđuje
  `migriraj`, pri pokretanju servera.
- Privremeni SQL fajl je u folderu kopije, čitljiv samo nalogu servera, i briše se odmah.
- Menja se samo server; `SERVER_REVISION` je 49.

## ADR-086: Sopstveni opseg, numeracija nove godine, provera vraćanja u Docker-u (02.01.2027, izmena 50)

- Odobrio vlasnik 02.01.2027. posle sedamnaestog pregleda.
- Sopstveni opseg se ne menja, kao ni sopstvena prava: to radi drugi administrator firme.
- Pri prelasku u novu godinu prvi broj je posle najvećeg već dodeljenog u toj godini, a najmanje „početni broj“. Bez godišnjeg početka
  niz je jedan, pa i broj sa starijim datumom prijema, dodeljen bez veze, pomera brojač.
- Paket servera #58 je pao jer je `psql` iz `pgembed` 0.2.0 za Linux neispravan (ruši se i na `--version`). Testovi na Linux-u zato
  koriste `psql` iz sistema. Server koristi `postgresql-client-17` iz Debian-a; posao „server“ sada vraća kopiju u Docker-u.
- Menja se samo server; `SERVER_REVISION` je 50.

## ADR-087: Svaki prekid mreže i pretraga naših slova na računaru (02.01.2027, izmena 51)

- Odobrio vlasnik 02.01.2027. posle osamnaestog pregleda.
- Svaka mrežna greška dok se čeka odgovor servera je prekid veze (`ConnectionLost`). Zahtev se ne ponavlja na drugoj adresi.
- Baza na računaru dobija Python-ov `lower()`, koji koristi `ilike`. Indeksi i podaci se ne menjaju.
- Menja se samo program na računaru; `SERVER_REVISION` ostaje 50.

## ADR-088: Upis podešavanja servera i ćirilica bez izmene broja i robe (02.01.2027, izmena 52)

- Odobrio vlasnik 02.01.2027. posle devetnaestog pregleda.
- `server.json` se upisuje na disk (`fsync`) pre zamene starog fajla. Oštećen fajl daje poruku, a program ga sam ne briše.
- Dopuna ADR-022: na ćirilici broj reklamacije i naziv artikla ostaju kako su upisani i unutar teksta. U izveštajima to važi za
  kolone „Broj“, „Šifra“, „Artikal“ i „Roba“, po nazivu kolone, jer oznaka `Raw` ne prelazi preko mreže.
- Poznato ograničenje: rimski brojevi („Petra I“) se i dalje preslovljavaju.

## ADR-089: Šesnaest sitnih ispravki (02.01.2027, izmena 55)

- Zatražio vlasnik 02.01.2027. posle dvadeset drugog pregleda.
- Provera lozinke i brojanje pogrešnih pokušaja su na jednom mestu (`refuse_password`), za prijavu i za promenu sopstvene lozinke.
- Istovremeni upis koji baza odbije (dupli ključ, strani ključ, uzajamno čekanje) server vraća kao `ConflictError` (409). Radnja se ne
  ponavlja sama. Slanje reklamacija unetih bez veze se ne menja: njegove greške i dalje obrađuje `ComplaintService`.
- Grupe „istekao“ i „uskoro“ na vebu sortira server po najbližem neispunjenom roku. Nov APK nije potreban.
- Upozorenje o sertifikatu čita se iz onoga sa čim je server pokrenut i obuhvata ceo lanac.
- `nadogradi.sh` u folder zaključavanja upisuje broj procesa; folder procesa koji više ne radi se uklanja. Poznato ograničenje: ako isti
  broj u međuvremenu dobije drugi program, važi dosadašnja poruka o brisanju foldera.
- Menjaju se server i program na računaru; `SERVER_REVISION` je 55.

## ADR-090: Dopuna šesnaest ispravki (02.01.2027, izmena 56)

- Odobrio vlasnik 02.01.2027. posle pregleda izmene 55.
- Dodela zajedničkih podataka zaključava redove sa `FOR NO KEY UPDATE`: druga dodela čeka, a unos reklamacije koji samo pokazuje na
  artikal ili partnera ne čeka.
- Red tabele u PDF-u sme da se prelomi na sledeću stranu kada je tekst dug ili ima mnogo redova (`_long`, isto za podatke i tabele).
- Menjaju se server i program na računaru; `SERVER_REVISION` je 56.

## ADR-091: Osvežavanje prikaza i izbor pravnog lica (02.01.2027, izmena 57)

- Odobrio vlasnik 02.01.2027. posle dvadeset trećeg pregleda.
- Sinhronizacija koja je donela promene osvežava samo kontrolnu tablu: na ostalim stranicama bi se izgubio izbor ili prikazan izveštaj.
- Pregled PDF-a crta strane dok ukupno ne pređu 150 miliona piksela (`MAX_PREVIEW`), zbog memorije na 32-bitnom Windows-u.
- Menjaju se program na računaru i Android aplikacija (nov APK); `SERVER_REVISION` ostaje 56.

## ADR-092: Otvorena reklamacija posle otključavanja (02.01.2027, izmena 58)

- Odobrio vlasnik 02.01.2027. posle pregleda izmene 57.
- Posle otključavanja otvorena reklamacija se ponovo čita, osim kada je iz nje otvoren drugi prozor: započeta izmena ostaje vezana za
  verziju sa kojom je počela, pa provera istovremenih izmena i dalje važi.
- Menjaju se program na računaru i Android aplikacija (nov APK); `SERVER_REVISION` ostaje 56.
