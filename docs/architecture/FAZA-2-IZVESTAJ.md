# Faza 2 – Baza i poslovna logika: izveštaj

Datum: 06.12.2026. Provereno na: macOS 27.2 ARM64 (Python 3.14.10). Windows i macOS Intel:
**pripremljeno, nije testirano** u ovoj fazi.

## Rezultat provera

| Provera | Rezultat |
|---|---|
| `uv run pytest` | **76 prošlo**, 0 palo (test macOS Keychain-a pokrenut uz `DNEVNIK_TEST_KEYCHAIN=1`) |
| `pyright` (src + tests) | 0 grešaka |
| `uv run dnevnik-reklamacija --smoke-test` | OK – baza šifrovana, kopija ispravna |
| Prenosivi build macOS ARM64 + `--smoke-test` i `--gui-smoke` u zapakovanoj aplikaciji | OK (migracije i SQLCipher su u paketu) |

## Urađeno

**Propisi** – `docs/legal/ZAKONSKI-ROKOVI.md`: novi Zakon o zaštiti potrošača („Sl. glasnik RS“
35/2026, primena od 02.08.2026), čl. 63. Rokovi su podaci u tabeli `legal_rules` (8 dana odgovor,
15 dana rešavanje, 30 dana tehnička roba i nameštaj, 3 dana izjašnjenje potrošača), sa osnovom,
periodom važenja i oznakom „čeka pravnu proveru“. Ništa nije hardkodovano u logici.

**Baza** (Alembic migracija `0001`) – 30 tabela: firme (tenant), korisnici, uloge i prava, opseg
prava, odobrenja pristupa podrške, pravna lica, prodavnice, numeracije, kupci/partneri,
dobavljači, artikli, reklamacije sa stavkama, istorijom statusa, dokumentima i rokovima, zakonska
pravila, praznici, obaveštenja, audit; šema za licence, pretplate, uređaje i sinhronizaciju
(bez logike). Složeni strani ključevi `(tenant_id, id)` sprečavaju mešanje firmi i na nivou baze.
UUID v7, `version`, `updated_by`, meko brisanje.

**Enkripcija i ključevi** – glavna baza i zasebna baza priloga su SQLCipher (AES-256); ključ je u
macOS Keychain-u / Windows DPAPI-ju, nikad pored baze. Pri prvom pokretanju prikazuje se ključ za
oporavak (za drugi računar ili reinstalaciju). Postojeći ključ se nikad ne prepisuje.

**Servisi** (`core/services`) – sve provere prava su u servisnom sloju:
- vlasnik platforme: kreira se samo jednom, nema podrazumevani pristup podacima firmi; pristup
  podrške odobrava administrator firme, samo za pregled, 1–72 h, opoziv, sve u auditu;
- prijava: scrypt heš, zaključavanje posle 5 neuspešnih pokušaja na 15 minuta, zaključavanje
  sesije posle 10 minuta neaktivnosti i otključavanje lozinkom;
- korisnici, uloge (administrator, rukovodilac, operater, samo pregled) i opseg po pravnom licu /
  prodavnici / B2B–B2C;
- pravna lica, prodavnice (snimak podataka se čuva u reklamaciji – kasnija izmena prodavnice ne
  menja istoriju), partneri sa ugovorenim rokovima;
- numeracija po prodavnici (B2C) i po pravnom licu (B2B): atomična dodela u istoj transakciji,
  prefiks/sufiks/cifre/format/godišnji reset, broj se nikad ne koristi ponovo (ni posle storna),
  provereno sa 4 paralelne niti bez duplikata;
- reklamacije B2C/B2B: prilozi se upisuju i proveravaju ponovnim čitanjem PRE transakcije; ako
  upis ne uspe, reklamacija se prijavljuje kao „NIJE sačuvana“ i broj se ne troši; nepovezani
  prilog briše se tek posle 24 h (pravilo za nedovršena čuvanja);
- statusi samo po dozvoljenim prelazima, istorija, kontrola istovremene izmene (verzija);
- zakonski događaji: odgovor, prijem odgovora, izjašnjenje potrošača (zastoj roka), produženje
  samo jednom uz saglasnost, rešavanje; podsetnici (unapred, danas, istekao);
- pretraga (broj, kupac, artikal, šifra, serijski broj, statusi, datumi, istekli/uskoro rokovi)
  sa paginacijom; brojke za kontrolnu tablu.

**Audit** – append-only (trigeri zabranjuju UPDATE/DELETE i nad istorijom statusa), heš lanac
otkriva naknadnu izmenu, upis u istoj transakciji kao radnja, bez ličnih podataka u detaljima.

**Rezervne kopije i oporavak** (ADR-017) – kompletna kopija (baza + prilozi + manifest sa
kontrolnim zbirovima), ručne i automatske (čuva se 10), provera, izvoz na spoljni disk, vraćanje
(dotadašnji fajlovi se premeštaju, ne brišu; audit), kopija pre svake migracije, neuspela migracija
vraća original, baza novije verzije programa se ne otvara, oštećena baza se kopira u
`dijagnostika` i ne dira.

## Greške pronađene tokom faze i ispravljene
1. Neuspešne prijave se nisu pamtile (izuzetak je poništavao transakciju) → zaključavanje naloga
   nije radilo. Ispravljeno.
2. Oštećena šifrovana stranica izazivala je izuzetak umesto karantina. Ispravljeno.
3. Godišnji reset numeracije zanemarivao je ručno podešen sledeći broj. Ispravljeno.
4. SQLite 3.51.1 (u `sqlcipher3-wheels`) vraća duplirane redove za korelisani `EXISTS` →
   pretraga koristi `IN (podupit)` (ADR-016).
5. Produženje roka otvaralo je drugu sesiju dok je prva držala zaključanu bazu. Ispravljeno.

## Nije urađeno / ograničenja
- **Windows DPAPI skladište ključa je napisano, ali nije pokrenuto** (nema Windows računara);
  isto važi za ceo Windows i macOS Intel build ove faze – proverava CI kada ga pokrenete.
- Ekrani (prvo pokretanje, prijava, zaključavanje, unos) su Faza 3; tehnički prototip sada samo
  otvara šifrovanu bazu i prikazuje ključ za oporavak.
- Izvoz/uvoz kompletnih podataka firme (verzionisan format) je u planu za Fazu 4.
- Automatsko pravljenje kopija po rasporedu i periodična provera integriteta pokreću se iz GUI-ja
  (Faza 3); servisi postoje.
- Praznici nisu uneti (zakonski rokovi su u kalendarskim danima; tabela postoji).
- MFA, uređaji, licence, sinhronizacija: samo šema (serverska faza).

## Otvorena pravna pitanja (za pravnika)
N1–N7 u `docs/legal/ZAKONSKI-ROKOVI.md` (početak roka, pomeranje roka koji pada u neradni dan,
kraj zastoja kada se potrošač ne izjasni, datum početka primene 01. ili 02.08.2026…). Sva
pravila imaju oznaku „čeka pravnu proveru“, a aplikacija je bira konzervativno (raniji rok).
Tekst zakona proveren je iz PDF-a Narodne skupštine; Pravno-informacioni sistem nije bio
dostupan tokom rada – treba ga uporediti pre komercijalne upotrebe.

## Odluke koje vlasnik može da potvrdi
- Rokovi koji padaju u neradni dan se **ne pomeraju** (N3) – potvrda pravnika.
- Podsetnik „rok uskoro“ dva dana unapred (podesivo).
- Ključ za oporavak: korisnik ga mora sačuvati; bez njega se šifrovani podaci ne mogu povratiti
  na drugom računaru.

Sledeći korak: Faza 3 (desktop interfejs) – tek po odobrenju vlasnika.
