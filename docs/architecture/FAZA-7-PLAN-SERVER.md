# Faza 7 – server i rad na više računara (PLAN – odluke vlasnika delimično donete)

Redosled koji je vlasnik odredio 10.12.2026: **1. server i više računara → 2. online nadogradnja →
3. priprema za stvarni rad.** Ovaj dokument je predlog (pravilo 0): ništa iz njega se ne radi dok
vlasnik ne odobri plan i odluke iz odeljka 6. Posle odobrenja odluke se upisuju kao ADR-028.

---

## 1. Cilj

- Više računara i prodavnica iste firme rade **na istim podacima** (reklamacije, prilozi,
  šifarnici, numeracija) preko centralnog servera.
- Vlasnik platforme (Platform Owner) upravlja firmama, korisnicima-administratorima, uređajima i
  verzijama sa servera – **bez pristupa sadržaju reklamacija** (osim vremenski ograničenog
  odobrenja za podršku, sa upisom u evidenciju – već postoji u šemi).
- Desktop program ostaje isti za korisnika (wxPython); kasnije mobilna aplikacija (Flutter) koristi
  isti API.
- Lokalni režim bez servera (današnji rad) **ostaje** – firma bira: lokalno ili preko servera.

## 2. Tehnologija (već dogovorena u specifikaciji)

| Deo | Izbor | Napomena |
|---|---|---|
| API | **FastAPI** + Uvicorn | samo na serveru (Linux); ne ulazi u desktop paket |
| Baza servera | **PostgreSQL** (16/17) sa **Row-Level Security** | tenant izolacija i u bazi, ne samo u kodu |
| Pristup bazi | SQLAlchemy 2.1 (isti modeli) + psycopg 3 | posebna Alembic grana za PostgreSQL |
| Poslovna logika | **isti `core/services`** | ista pravila (statusi, rokovi, numeracija, ovlašćenja) na serveru i lokalno |
| Desktop → server | HTTPS (JSON) | predlog: standardna biblioteka (`urllib`) + `truststore` (sistemski sertifikati; čist Python, MIT) – vidi odluku O4 |
| Pokretanje servera | zavisi od računara u firmi (O1): Windows servis ili Docker Compose na Linux-u; HTTPS obavezan | bira se pre podfaze 7.6 |

Serverske zavisnosti idu u posebnu grupu (`[dependency-groups] server`) – desktop paketi za 5
platformi se ne menjaju i ne rastu.

## 3. Kako desktop radi sa serverom (predlog)

**Online-first + lokalna kopija za pregled** – tačno kako specifikacija kaže („kada se uvede
server, offline je u prvoj verziji samo za pregled“, ADR-011):

1. Podešavanja → **Server**: adresa servera i registracija uređaja (jednokratni kod koji izda
   administrator firme). Bez toga program radi kao danas (lokalni režim).
2. Prijava ide na server (lozinka se ne čuva na računaru; dobija se token sesije vezan za uređaj).
3. **Svaki upis** (nova reklamacija, status, prilog, artikal…) ide na server; server dodeljuje broj
   reklamacije (vlasnik sekvence je server – nikad dva izvora za isti broj, ADR-010) i vraća
   rezultat. Poruka „sačuvano“ samo kada je server potvrdio upis.
4. Program drži **šifrovanu lokalnu kopiju** podataka za koje korisnik/uređaj ima pravo (baza +
   prilozi) i osvežava je delta-sinhronizacijom (samo izmene posle poslednjeg kursora, sa nastavkom
   prekinutog prenosa). Stariji podaci nikad ne prepisuju novije (`version`).
5. Bez veze: **samo pregled** iz lokalne kopije, jasan status „Offline – samo pregled, poslednja
   sinhronizacija: …“. Statusna traka: Online / Offline / Sinhronizacija u toku / Potrebna
   sinhronizacija.
6. Ograničeno trajanje offline pristupa (npr. 7 dana bez veze → lokalna kopija se zaključava) i
   opoziv uređaja koji važi **pri sledećem povezivanju** (ne predstavlja se kao trenutno brisanje).

Tehnički: GUI i dalje poziva `state.complaints.save(...)` itd.; u serverskom režimu iza istog
interfejsa stoji klijent koji poziva API. Ekrani se zato menjaju malo.

Puni rad bez veze (unos offline pa kasnije slanje, rešavanje konflikata) **nije u ovoj fazi** – red
`pending_changes` je pripremljen u šemi za kasnije (odluka O2).

## 4. Server

- **Nalog vlasnika platforme**: pravi se samo na serveru komandom pri instalaciji (lozinku unosi
  vlasnik; nema podrazumevanih lozinki), ne može se obrisati običnom administracijom.
- **Firme (tenanti)**: vlasnik platforme pravi firmu i njenog prvog administratora (jednokratni
  poziv), dalje administrator firme upravlja svojim korisnicima, prodavnicama, pravnim licima –
  isto kao danas u programu.
- **Bezbednost**: scrypt lozinke (kao sada), zaštita od pogađanja lozinke, tokeni sesije sa
  rokom i opozivom, evidencija uređaja i opoziv, MFA (TOTP) **kasnije** (odluka O5), HTTPS obavezan, RLS u PostgreSQL-u po `tenant_id`, audit log append-only sa heš
  lancem (kao lokalno), bez ličnih podataka u logovima.
- **Prilozi**: na serveru šifrovani (ključ servera van baze), veza sa reklamacijom proverena,
  ograničenje veličine kao lokalno (50 MB).
- **Rezervne kopije servera**: automatski `pg_dump` + prilozi, provera kopije, čuvanje više kopija,
  postupak vraćanja – dokumentovano i isprobano.
- **Prelazak firme sa lokalnog rada na server**: administrator u programu bira „Prebaci podatke na
  server“ – šalje se postojeći izvoz firme (`IZVOZ-FORMAT.md`, sa prilozima), server proverava
  integritet i uvozi bez dupliranja; numeracija se nastavlja od poslednjeg broja.
- Licence/pretplate/uređaji: šema već postoji – u ovoj fazi samo evidencija uređaja i broj
  dozvoljenih uređaja po firmi; naplata ostaje za kasnije.

## 5. Podfaze (posle svake: izveštaj i čekanje na vlasnika)

| # | Šta | Rezultat koji se može proveriti |
|---|---|---|
| 7.1 | Ovaj plan + odluke vlasnika → ADR-028 | odobren plan |
| 7.2 | Osnova servera: projekat `apps/server`, PostgreSQL šema (Alembic), RLS, nalog vlasnika platforme, firme, prijava i tokeni, uređaji | testovi na PostgreSQL-u (izolacija tenanata, prijava, opoziv) |
| 7.3 | API reklamacija preko postojećih servisa: reklamacije, artikli, statusi, rokovi, prilozi, šifarnici, numeracija, dokumenti, izveštaji, audit | isti integracioni testovi kao lokalno, sada preko API-ja |
| 7.4 | Desktop u serverskom režimu: podešavanje servera, registracija uređaja, prijava, rad preko API-ja, statusna traka, lokalna kopija za pregled, delta-sinhronizacija priloga | dva programa (dva „računara“) rade na istoj firmi; prekid veze → samo pregled |
| 7.5 | Prelazak firme lokalno → server, ograničeno trajanje offline pristupa, opoziv uređaja | proba sa kopijom stvarnih (probnih) podataka |
| 7.6 | Instalacija servera na računaru u firmi (Windows servis ili Docker Compose na Linux-u, HTTPS), rezervne kopije servera, uputstvo za vlasnika platforme, završna provera | server podignut po uputstvu; vlasnik proba sa 2 računara |

Procena: ovo je najveća faza do sada (više od Faza 2–4 zajedno). Online nadogradnja (sledeća
tačka redosleda) kasnije može da koristi isti server ili GitHub izdanja – posebna odluka.

## 6. Odluke vlasnika (potrebne pre početka 7.2)

- **O1 – Gde radi server.** (a) iznajmljen virtuelni server u EU (npr. Hetzner, ~5–10 € mesečno;
  podaci u EU; potreban domen, npr. `reklamacije.vasdomen.rs`) – *preporuka*; (b) računar/server u
  firmi (bez mesečnog troška, ali prodavnice van zgrade traže javnu adresu ili VPN, a za struju,
  kvarove i kopije odgovara firma); (c) odluka kasnije – razvoj i probe lokalno, server se bira pre
  puštanja u rad. Za razvoj i testove nije potreban nikakav iznajmljen server.
- **O2 – Rad bez veze sa serverom.** (a) samo pregled, kako kaže specifikacija – *preporuka*
  za ovu fazu; (b) pun rad bez veze sa kasnijim slanjem i rešavanjem konflikata (znatno složenije,
  rizik od dupliranih ili izgubljenih izmena; može kao sledeća faza).
- **O3 – PostgreSQL za razvoj i testove na ovom Mac-u.** Na računaru trenutno nema PostgreSQL-a
  ni Docker-a. (a) razvojna zavisnost koja donosi PostgreSQL u virtuelno okruženje projekta (bez
  instalacije u sistem; treba proveriti paket i licencu pre uvođenja); (b) instalacija
  Postgres.app (zvanični program za macOS) – vaša instalacija; (c) samo u CI-ju (troši GitHub minute,
  sporiji rad).
- **O4 – HTTPS klijent u desktop programu.** Predlog: bez nove biblioteke za mrežu (standardni
  `urllib`), uz `truststore` da bi program verovao sertifikatima operativnog sistema na svih 5
  platformi (čist Python, bez nativnog koda). Alternativa: `httpx` + `certifi` (2–3 nova paketa).
- **O5 – MFA (kod iz aplikacije na telefonu, TOTP).** (a) obavezno za vlasnika platforme,
  po izboru za administratore firme – *preporuka*; (b) kasnije.
- **O6 – Da li lokalni režim ostaje** i posle uvođenja servera (firma bez servera radi kao danas) –
  *preporuka: da*.

## 6a. Odgovori vlasnika (10.12.2026)

- **O1**: server će „verovatno“ raditi na **računaru u firmi**; razvoj i probe lokalno. Posledice:
  pre podfaze 7.6 treba utvrditi operativni sistem tog računara (Windows ili Linux) – PostgreSQL i
  API rade na oba, ali se instalacija razlikuje (Windows servis umesto Docker-a); prodavnice van
  zgrade traže javnu adresu sa HTTPS-om ili VPN; rezervne kopije servera i van tog računara
  (spoljni disk ili drugi računar) – odgovornost firme, uputstvo pišemo mi.
- **O2**: program treba da ima **stalnu vezu** sa serverom; bez veze – **samo pregled** (kako je
  predloženo u odeljku 3).
- **O3**: PostgreSQL **u okruženju projekta**. Pronađen paket `pgembed` 0.2.0 (PostgreSQL 17;
  paketi za Python 3.14: macOS ARM64 ≥ 15, Linux x64/ARM64, Windows x64; licenca Apache-2.0; samo
  razvojna grupa – ne ulazi u program koji se isporučuje). Rizik: mali projekat (≈55 zvezdica na
  GitHub-u, gotovi binarni fajlovi treće strane) – koristi se isključivo za testove sa izmišljenim
  podacima. **Čeka izričitu saglasnost za uvođenje.**
- **Organizacija rada (vlasnik, 10.12.2026)**: prodavnice rade samo B2C i nemaju dodira sa B2B;
  pristup se bira pri dodeljivanju opsega korisniku (već postoji: Korisnici → **Dodaj opseg…** –
  prodavnica znači B2C, B2B se dodeljuje po pravnom licu). Svaka prodavnica radi na jednom
  računaru, pa sudar brojeva praktično ne postoji; broj ipak dodeljuje server (program je ionako
  stalno na vezi), što bez dodatnog posla štiti i kada se kasnije doda drugi računar.
- **O5**: MFA **kasnije** (u ovoj fazi: lozinka, zaštita od pogađanja, opoziv sesija i uređaja).
- **O4** (HTTPS klijent: `urllib` + `truststore`) i **O6** (lokalni režim ostaje): predlog, čeka
  potvrdu.

## 7. Šta se NE radi u ovoj fazi

Mobilna aplikacija, online nadogradnja, naplata pretplata, pun offline unos sa konfliktima, javna
registracija firmi preko interneta, potpisivanje paketa, MFA.
