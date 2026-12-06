# Faza 3 – Desktop interfejs: izveštaj

Datum: 06.12.2026. Provereno na: macOS 27.2 ARM64 (Python 3.14.10, wxPython 4.3.1).
Windows i macOS Intel: **pripremljeno, nije testirano**.

## Rezultat provera

| Provera | Rezultat |
|---|---|
| `uv run pytest` | **108 prošlo**, 1 preskočen (test macOS Keychain-a radi samo uz `DNEVNIK_TEST_KEYCHAIN=1`) |
| `pyright` (src + tests) | 0 grešaka |
| `uv run dnevnik-reklamacija --smoke-test` | OK |
| Prenosivi build macOS ARM64 + `--smoke-test` i `--gui-smoke` (svetli, tamni, sistemski) u zapakovanoj aplikaciji | OK |
| Ručna provera ekrana u zapakovanoj aplikaciji (klikovi i snimci ekrana) | urađeno – detalji ispod |
| Brzina na 10.000 reklamacija | pretraga i stranice 7–75 ms; kontrolna tabla ~0,5 s |

## Urađeno

**Prvo pokretanje i prijava** (ADR-018): ključ za oporavak (mora se potvrditi da je sačuvan) →
firma i njen administrator → prijava. Nema podrazumevanih naloga. Zaključavanje posle
neaktivnosti (podesivo, 1–120 min) i dugme „Zaključaj program sada“; otključavanje lozinkom.
Promena sopstvene lozinke; administrator postavlja novu lozinku drugom korisniku.

**Glavni prozor**: bočni meni (Kontrolna tabla, Obaveštenja sa brojem, Poslovni partneri;
Organizacija, Korisnici, Podešavanja samo za ovlašćene), gornja traka (firma ako ih je više,
pravno lice, B2C/B2B, prodavnica sa „Sve prodavnice“), statusna traka (lokalni režim,
korisnik, slobodan disk, poslednja automatska kopija).

**Kontrolna tabla**: 8 kartica (Ukupno, Nove, U obradi, Prihvaćene, Odbijene, Istekao rok,
Rok uskoro ističe, Završene); klik na karticu filtrira tabelu. Pretraga (broj, kupac, artikal,
šifra, serijski broj), status, datum prijema i kupovine od–do (kupovina samo u B2C), „Samo
istekli rokovi“. Tabela je virtuelna, sortira se klikom na kolonu, stranice po 100; boje redova
prema roku (istekao, danas, uskoro) i statusu.

**Unos reklamacije**: B2C – podaci prodavnice popunjeni automatski, podaci potrošača samo
koliko treba za komunikaciju, zahtev potrošača, dokaz i datum kupovine, artikli, prilozi; B2B
– izbor partnera ili „Novi partner…“, faktura/otpremnica, ugovoreni rokovi (sa upozorenjem
ako nisu uneti). Budući datum prijema se odbija. Posle čuvanja prikazuje se dodeljeni broj i
otvara detalj.

**Detalj reklamacije**: promena statusa (samo dozvoljeni prelazi), odgovor, izjašnjenje
potrošača, produženje roka, rešavanje, izmena podataka, dodavanje/uklanjanje priloga;
kartice Podaci, Artikli, Rokovi, Istorija statusa, Prilozi (otvori / sačuvaj kao).

**Administracija**: pravna lica (sa logom PNG/JPEG ≤ 2 MB), prodavnice i numeracija sa
prikazom primera broja, B2B numeracija, korisnici, uloge, opseg prava, poslovni partneri.

**Izgled** (ADR-021, dopuna po zahtevu vlasnika 07.12.2026): Sistemski / Svetli / Tamni u
Podešavanja → Opšte, za ovaj računar, važi od sledećeg pokretanja. Tamna paleta za sve
sopstvene boje (meni, kartice, statusi, rokovi); test kontrasta za obe palete otkrio je i dva
preslaba kontrasta u svetloj paleti (sporedni tekst, status „Stornirana“) – ispravljeno.
Tamni izgled pregledan snimcima ekrana: kontrolna tabla, obaveštenja, podešavanja, detalj
reklamacije, nova reklamacija.

**Podešavanja**: podsetnik pre isteka roka, zaključavanje, interval automatske kopije;
praznici; zakonska pravila – samo pregled (ADR-019); rezervne kopije (napravi, proveri, izvezi
na spoljni disk, vrati – vraćanje samo administrator); bezbednost (promena lozinke,
zaključavanje, provera i pregled evidencije aktivnosti).

**Novi servisi**: `SetupService`, `SettingsService` (podešavanja, praznici, obaveštenja bez
duplikata), izmene u korisnicima, partnerima, organizaciji i reklamacijama (redovi tabele,
sortiranje, izmena podataka). Sve provere prava su i dalje u servisima.

## Ručna provera ekrana (macOS ARM64, zapakovana aplikacija)
Pregledano: kontrolna tabla B2C i B2B, obaveštenja, organizacija, korisnici, sve kartice
podešavanja, detalj reklamacije, promena statusa i istorija, nova B2C reklamacija (provera
obaveznog artikla, čuvanje, broj), nova B2B reklamacija sa novim partnerom, ručna rezervna
kopija, zaključavanje. **Nije ručno prođeno**: izmena podataka, produženje roka, rešavanje,
dodavanje/otvaranje priloga, vraćanje iz kopije kroz GUI, više firmi za jednog korisnika – te
radnje imaju servisne testove, ali njihove dijaloge nisam kliknuo.

## Greške pronađene tokom faze i ispravljene
1. U tamnom režimu macOS-a tekst nije bio čitljiv → prvo je uveden stalni svetli izgled, zatim
   izbor izgleda sa posebnom tamnom paletom (ADR-021).
2. Obaveštenja su se ponavljala (49 za 12 reklamacija) → jedno obaveštenje po roku, „označi
   kao pročitano“ obuhvata i ranije podsetnike istog roka.
3. Vreme u istoriji statusa bilo je sat ranije (UTC prikazan kao lokalno) → `fmt_timestamp`.
4. Kartica „Podaci“ prikazivala je prazna polja („PIB  MB“) → prikazuju se samo popunjena.
5. Jednoredna polja razvlačila su se po visini pored višerednih; kolone i gornja traka nisu
   stajale na manjem ekranu; odsečen tekst i kolone u podešavanjima → ispravljeno.

## Nije urađeno / ograničenja
- **Windows i macOS Intel nisu testirani** (nema računara; CI je pripremljen i sada pokreće i
  `--gui-smoke` nad zapakovanom aplikacijom – pokreće se ručno).
- Dokumenti, štampa, pregled pre štampe, izveštaji i izvoz/uvoz podataka firme – Faza 4.
- Tamni izgled na Windows-u: wxPython ga označava kao eksperimentalan, nije testiran
  (podrazumevan je svetli). Izbor izgleda iz Podešavanja do ponovnog pokretanja proveren je
  testovima i opcijom `--izgled`, ne ručnim restartom stvarne instalacije.
- Ćirilica je pripremljena (`to_cyrillic`), ali nema prekidača u
  podešavanjima.
- Kontrolna tabla na 10.000 reklamacija traje ~0,5 s (8 upita za brojanje); za mnogo veći broj
  predlažem spajanje u jedan upit u Fazi 6.
- Evidencija aktivnosti prikazuje tehničke oznake radnji (npr. `reklamacija.kreirana`);
  čitljiviji nazivi uz izveštaje u Fazi 4.
- Online/Offline/Sinhronizacija: samo „Lokalni režim“ dok nema servera.
- U korenu repozitorijuma je fajl `MJ Dnevnik reklamacija icon.png` (nije deo koda); ikonica
  aplikacije još nije podešena u build-u – predlog za Fazu 5.

## Odluke vlasnika u ovoj fazi
- ADR-018: prvo pokretanje = firma + njen administrator; vlasnik platforme dolazi sa serverom.
- ADR-019: zakonska pravila samo pregled; nova pravila nadogradnjom; praznike unosi firma.
- ADR-021: izbor izgleda svetli/tamni/sistemski (podrazumevano svetli).

Sledeći korak: Faza 4 (dokumenti i izveštaji) – tek po odobrenju vlasnika.
