# Faza 4 – Dokumenti i izveštaji: izveštaj

Datum: 07.12.2026. Provereno na: macOS 27.2 ARM64 (Python 3.14.10, wxPython 4.3.1).
Windows i macOS Intel: **pripremljeno, nije testirano**.

## Rezultat provera

| Provera | Rezultat |
|---|---|
| `uv run pytest` | **132 prošlo**, 1 preskočen (test macOS Keychain-a radi samo uz `DNEVNIK_TEST_KEYCHAIN=1`) |
| `pyright` (src + tests) | 0 grešaka |
| `uv run dnevnik-reklamacija --smoke-test` | OK |
| Prenosivi build macOS ARM64 + `--smoke-test` i `--gui-smoke` (svetli, tamni, sistemski) | OK – `libpdfium.dylib` je u paketu, `LSMinimumSystemVersion` 13.0 |
| `--gui-smoke` sada otvara i izbor dokumenta, PDF pregled, dijalog prvog pokretanja i **sve** izveštaje | OK |
| Ručna provera izgleda (snimci ekrana) | izbor dokumenta i pregled pre štampe, stranica Izveštaji (svetli i tamni), PDF evidencije, Podešavanja → izvoz/uvoz; PDF-ovi svih 6 dokumenata u latinici i ćirilici |
| Brzina na 10.000 reklamacija | izveštaji 40–210 ms; PDF evidencije od 10.000 redova ~6,7 s (1,3 MB), Excel ~4 s; izvoz firme 1 s (3,2 MB); uvoz (spajanje) 3,3 s |

## Urađeno

**Dokumenti reklamacije** (detalj reklamacije → „Dokumenti / štampa…“): potvrda o prijemu,
odgovor na reklamaciju, obaveštenje o produženju roka, zahtev za dodatnu dokumentaciju,
dokument o realizaciji i interni list (sa istorijom statusa i rokovima). Na svakom dokumentu
su podaci pravnog lica (iz snimka u trenutku prijema), logo, prodavnica, broj stranice i vreme
izrade. Rokovi i zakonski osnov se ne pišu u šablon – dolaze iz izračunatih rokova i tabele
zakonskih pravila; za B2B se pominju samo ugovoreni rokovi. Dokument koji nema podatke (npr.
odgovor bez evidentirane odluke) se ne pravi – poruka kaže šta prvo treba uneti.

**Pregled i štampa**: ugrađeni pregled (uvećanje 75–150 %), „Štampaj…“ (sistemski dijalog –
štampač, broj kopija, strane) i „Sačuvaj kao PDF…“. Štampa ili čuvanje = izdavanje: kopija se
čuva šifrovana uz reklamaciju (prilog „generisan“), zapis u auditu, a potvrda o prijemu upisuje
datum potvrde u evidenciju. Korisnik bez prava izmene može samo da pregleda.

**Odgovor na reklamaciju** sada beleži i odluku (prihvata se / delimično / ne prihvata se –
obrazloženje obavezno kad nije u potpunosti prihvaćena) i način dostavljanja (lično, poštom,
e-poštom, na trajnom nosaču).

**Ćirilica**: pravno lice ima podešavanje „Pismo dokumenata“ (latinica podrazumevano). Ostaju
latinicom: e-mail, adrese sajtova, strana imena sa q/w/x/y, oznake od slova i cifara (P01,
SN-2026-001), broj reklamacije, šifre, PIB.

**Izveštaji** (nova stranica u meniju, vidljiva rukovodiocu i administratoru): po periodu
(mesečno), prodavnici (B2C), artiklu, kupcu / poslovnom partneru, statusu, zaposlenom;
prihvaćene i odbijene; istekli rokovi (stanje na dan); prosečno vreme rešavanja; poređenje
poslovnih godina (mesec × godina, promena u %); evidencija reklamacija (pejzažni A4, kolone po
čl. 63; sa kolonom prodavnice kada su izabrane sve prodavnice). Period: ova/prošla godina,
ovaj/prošli mesec ili proizvoljno od–do (najviše 3 godine). Pravno lice, B2B/B2C i prodavnica
iz gornje trake. Izlaz: pregled na ekranu (do 500 redova), PDF sa pregledom i štampom, Excel
(brojevi, datumi i procenti kao vrednosti, filteri, zamrznuto zaglavlje). Svaki izvoz/štampa se
beleži u auditu bez ličnih podataka. Stornirane reklamacije ne ulaze u zbirne pokazatelje.

**Izvoz i uvoz podataka firme** (Podešavanja → Rezervne kopije, samo administrator firme bez
ograničenja opsega): ZIP u dokumentovanom formatu (`docs/database/IZVOZ-FORMAT.md`) sa
manifestom, kontrolnim zbirovima, svim tabelama firme i prilozima. Uvoz: (1) pri prvom
pokretanju – „Uvezi postojeće podatke iz izvoza…“ (prelazak na novi računar; prijava istim
nalozima), (2) u istu firmu – dodaje samo ono čega nema, postojeće ne menja, sukobe prijavljuje;
pre uvoza automatska rezervna kopija; brojači numeracije se podižu iznad uvezenih brojeva.
Oštećen ili tuđ fajl se odbija pre bilo kakvog upisa.

**Baza**: migracija 0002 (`business_entities.document_script`,
`complaints.response_delivery_method`), provereno i nadogradnjom postojeće baze 0001 sa
podacima. Migracije sada rade sa privremeno isključenim stranim ključevima i proverom
`foreign_key_check` (ranije bi „batch“ migracija pala na bazi sa podacima).

Odluke: ADR-022 u `docs/architecture/ODLUKE.md`. Nova zavisnost: pypdfium2 5.15.2 (odobrio
vlasnik) – zbog nje je **minimalni macOS sada 13 (Ventura)**, ZIP za macOS ARM64 je ~42,8 MB
(ranije ~29,5 MB).

## Nije urađeno / ograničenja

- **Štampa na fizičkom štampaču nije isprobana** – provereni su PDF, pregled i otvaranje
  sistemskog dijaloga u kodu; stvarnu štampu treba probati na štampaču u radnji.
- Windows (x86, x64, ARM64) i macOS Intel: nije izgrađeno ni testirano u Fazi 4. Stari macOS
  Intel ZIP u `dist/` je iz Faze 3 i **nema** pypdfium2 – ne koristiti ga.
- Fajl izvoza podataka **nije šifrovan** (sadrži lične podatke) – program upozorava pre izvoza.
  Šifrovan izvoz bi tražio dogovor o lozinci/ključu (predlog za kasnije, uz saglasnost).
- Tekstovi dokumenata (formulacije odgovora, potvrde) su sastavljeni prema ZZP 35/2026, ali
  ih pre komercijalne upotrebe treba dati na **pravnu proveru**.
- Excel izveštaj nema logo (samo naziv pravnog lica); PDF ga ima.
- THIRD-PARTY-NOTICES (uključujući licence PDFium biblioteka) – planirano za Fazu 5.

## Sledeće (Faza 5 – čeka odobrenje vlasnika)

Portable paketi za svih 5 platformi (CI matrica), THIRD-PARTY-NOTICES u paketu, provera na
fizičkim Windows/Intel računarima ili jasno označeno kao neprovereno.
