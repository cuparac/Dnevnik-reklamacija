# Ručna provera na Windows računaru – spisak

Verzija programa 0.1.0 (prva provera: CI pokretanje #3, commit 74d8d28 – urađena 07.12.2026 na
Windows 11 ARM64; za izmene posle nje – odeljak **I** – koristite novo CI pokretanje i stranicu tog
pokretanja umesto adrese u A1). Za svaku stavku upišite ✅ (radi),
❌ (ne radi – opišite šta se desilo) ili — (nije probano).

Računar: Windows **11**, tip sistema: **ARM** – fizički računar vlasnika
Paket: **ARM64**   Datum: **07.12.2026** (A–H, CI #3) i **08.12.2026** (I1–I9, paket sa ADR-025)

> Stanje provere (upisano 08.12.2026): A–H su označene prema zbirnom izveštaju vlasnika od 07.12.2026
> („sve radi, ćirilica nije probana“), ne stavku po stavku. I1–I9 prema pojedinačnom izveštaju od
> 08.12.2026. I10–I17 i J1 prema izveštaju od 09.12.2026 (paket iz commit-a 4163b3e); I18, I19 i J1–J6 prema
> izveštaju od 09.12.2026 (paket iz commit-a 87f5851). I20, I21 i ponovljeni J2 još nisu probani.
> Windows x64 i x86 ručno nisu probani.

---

## A. Preuzimanje

1. Na Windows računaru otvorite stranicu:
   **https://github.com/cuparac/Dnevnik-reklamacija/actions/runs/47922105297**
   (prijavite se na GitHub – repozitorijum je privatan).
2. Izaberite paket za vaš računar. Tip sistema piše u **Podešavanja → Sistem → Osnovni
   podaci → Tip sistema**:

   | Tip sistema | Paket (dole na stranici, deo **Artifacts**) |
   |---|---|
   | 64-bitni operativni sistem, procesor x64 (Intel/AMD) | `DnevnikReklamacija-Windows-x64-Portable` |
   | 32-bitni operativni sistem | `DnevnikReklamacija-Windows-x86-Portable` |
   | procesor ARM (npr. Snapdragon) | `DnevnikReklamacija-Windows-ARM64-Portable` |

3. Preuzeti fajl je ZIP u kome je još jedan ZIP: desni klik → **Izdvoji sve…**, pa isto i za
   unutrašnji `DnevnikReklamacija-Windows-…-Portable.zip`.
4. U raspakovanom folderu `DnevnikReklamacija` su `DnevnikReklamacija.exe`, `UPUTSTVO.txt`,
   `README.txt` i `THIRD-PARTY-NOTICES.txt`.

Artefakti se čuvaju do **21.12.2026**. Posle toga: Actions → portable → Run workflow.

---

## B. Pokretanje i prvo podešavanje

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| B1 | Dvoklik na `DnevnikReklamacija.exe` | Plavi prozor „Windows je zaštitio vaš računar“ → **Više informacija → Ipak pokreni** | ✅ |
| B2 | — | Program se otvara za par sekundi; ikonica „MJ“ na prozoru i u traci zadataka | ✅ |
| B3 | Prvo pokretanje: naziv firme, ime administratora, korisničko ime, lozinka (bilo koja, ne prazna) | Prazna lozinka ili lozinke koje se ne poklapaju se odbijaju sa porukom na srpskom | ✅ |
| B4 | Prozor **Ključ za oporavak** | Ključ se prikazuje; **Kopiraj u privremenu memoriju** radi; dalje tek kad štiklirate „Sačuvao/la sam…“ | ✅ |
| B5 | Prijava korisničkim imenom i lozinkom | Otvara se glavni prozor; dole piše „Lokalni režim – server nije podešen“, korisnik, slobodan disk | ✅ |
| B6 | Proverite da postoji folder `%LOCALAPPDATA%\MJ\DnevnikReklamacija` (nalepite u adresnu traku Explorer-a) | Folderi `Data`, `Backups`, `Config`, `Logs`; u folderu programa NEMA podataka | ✅ |

## C. Organizacija i korisnici

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| C1 | Organizacija → **Novo pravno lice…** (naziv, PIB, matični broj, adresa, mesto; po želji logo) | Pravno lice se pojavljuje u listi i u gornjoj traci | ✅ |
| C2 | **Nova prodavnica…** – dve prodavnice | Obe u listi i u izboru prodavnice u gornjoj traci | ✅ |
| C3 | **Izmeni prodavnicu i numeraciju…** – npr. prefiks „P1-“ | Sačuvano bez greške | ✅ |
| C4 | Poslovni partneri → **Novi partner…** (rok odgovor 5, rok rešavanje 20 dana) | Partner u listi | ✅ |
| C5 | Korisnici → **Novi korisnik…** sa ulogom Operater | Korisnik u listi | ✅ |

## D. Reklamacije

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| D1 | B2C, prodavnica 1 → **+ Nova reklamacija**: kupac, artikal, datum kupovine, opis, prilog (slika ili PDF) | Sačuvano; dodeljen broj (npr. „P1-1“); podaci prodavnice popunjeni sami | ✅ |
| D2 | Ista stvar u prodavnici 2 | Broj počinje od 1 – numeracija je posebna po prodavnici | ✅ |
| D3 | Dvoklik na reklamaciju → kartica **Rokovi** | Rok za odgovor i rok za rešavanje sa datumima (DD.MM.GGGG) | ✅ |
| D4 | **Prilozi** → **Otvori** priloga | Prilog se otvara u Windows programu (Photos, PDF čitač) | ✅ |
| D5 | **Promeni status…** → npr. „U obradi“ | Status promenjen; vidi se u **Istorija statusa** | ✅ |
| D6 | **Odgovor…**, **Produži rok…**, **Rešeno…** (po želji) | Bez grešaka; rokovi se menjaju | ✅ |
| D7 | B2B (gornja traka) → nova reklamacija za partnera | Rokovi po ugovoru partnera (5 / 20 dana), ne po zakonu | ✅ |
| D8 | Pretraga: ukucajte deo imena kupca ili artikla; filter statusa; „Samo istekli rokovi“ | Tabela se filtrira | ✅ |
| D9 | Klik na karticu na kontrolnoj tabli (npr. „Nove“) | Tabela prikazuje samo te reklamacije | ✅ |
| D10 | Unos sa slovima č ć ž š đ (npr. „Đorđe Čičić“) | Slova ispravno prikazana i sačuvana | ✅ |

## E. Dokumenti, štampa, izveštaji

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| E1 | U reklamaciji **Dokumenti / štampa…** → Potvrda o prijemu → **Prikaži dokument** | Pregled PDF-a sa podacima pravnog lica i prodavnice; uvećanje radi | ✅ |
| E2 | **Sačuvaj kao PDF…** | PDF se otvara u Windows PDF čitaču, slova č ć ž š đ ispravna | ✅ |
| E3 | **Štampaj…** (ako imate štampač, ili „Microsoft Print to PDF“) | Otvara se Windows dijalog za štampu; odštampano izgleda kao pregled | ✅ |
| E4 | Organizacija → pravno lice → **Izmeni…** → Pismo dokumenata: Ćirilica, pa ponovo E1 | Dokument na ćirilici | — nije probano |
| E5 | Izveštaji → npr. „Reklamacije po prodavnici“ → izvoz u **PDF** i **Excel** | Oba fajla se otvaraju (Excel ili LibreOffice) | ✅ |

## F. Rezervne kopije i podaci

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| F1 | Podešavanja → Rezervne kopije → **Napravi kopiju sada** | „Rezervna kopija je napravljena i proverena.“ | ✅ |
| F2 | **Proveri izabranu** | „Kopija je ispravna…“ | ✅ |
| F3 | **Izvezi na spoljni disk…** (USB ili bilo koji folder) | Kopija izvezena i proverena | ✅ |
| F4 | Dodajte još jednu reklamaciju, pa **Vrati iz izabrane…** (kopija iz F1) | Podaci kao u trenutku kopije; poruka gde su sačuvani prethodni podaci | ✅ |
| F5 | Podaci firme → **Izvezi sve podatke firme…** | Fajl izvoza napravljen (upozorenje da nije šifrovan) | ✅ |

## G. Ponovno pokretanje, bezbednost (najvažnije za Windows)

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| G1 | Zatvorite program i pokrenite ga ponovo | Otvara se prijava **bez traženja ključa za oporavak** (ključ je u Windows DPAPI) | ✅ |
| G2 | Odjava, pa prijava kao Operater (C5) | U meniju nema Korisnika ni Izveštaja; izmena organizacije i vraćanje kopije se odbijaju porukom | ✅ |
| G3 | 5 puta pogrešna lozinka | Nalog zaključan 15 minuta, poruka na srpskom | ✅ |
| G4 | Podešavanja → Bezbednost → **Zaključaj program sada** | Traži lozinku za nastavak | ✅ |
| G5 | **Proveri evidenciju aktivnosti** | „Evidencija aktivnosti je neizmenjena…“ | ✅ |
| G6 | Premestite ceo folder programa (npr. na Desktop) i pokrenite odatle | Isti podaci, sve radi | ✅ |
| G7 | Restart računara, pa pokretanje programa | Bez traženja ključa za oporavak | ✅ |

## H. Izgled i ostalo (po želji)

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| H1 | Podešavanja → Izgled programa → Tamni, ponovo pokrenuti | Tamni izgled (na Windows-u eksperimentalan – zabeležite šta ne izgleda dobro) | ✅ |
| H2 | Menjanje veličine prozora, uvećan prikaz Windows-a (125 % / 150 %) | Tekst se ne seče, dugmad vidljiva | ✅ |
| H3 | Rad posle 10 minuta neaktivnosti | Program se sam zaključava | ✅ |

## I. Izmene posle prve provere (ADR-025)

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| I1 | Nova B2C reklamacija: u „Datum kupovine“ ukucajte samo `71226` (ili `7122026`), pa Tab | Polje pokazuje `07.12.2026`; dugme sa kalendarom otvara kalendar, dvoklik upisuje datum | ✅ |
| I2 | Pokušajte da sačuvate reklamaciju bez računa, datuma kupovine, zahteva, opisa ili telefona/e-maila | Poruka „Popunite obavezna polja: …“; polja su označena sa * | ✅ |
| I3 | Pri unosu: dodajte artikal, pa **Izmeni izabrani…** (ili dvoklik) i promenite serijski broj | Izmena vidljiva u listi | ✅ |
| I4 | Sačuvanu reklamaciju otvorite → kartica **Artikli** → **Izmeni izabrani…** / **Dodaj artikal…** | Izmena sačuvana | ✅ – tražena i mogućnost brisanja artikla (urađeno, proverava se u I13) |
| I5 | Meni **Artikli** → **Sačuvaj primer Excel fajla…**, otvorite ga u Excel-u, dodajte par redova, pa **Uvezi iz Excel-a…** | Prikaz broja artikala, potvrda, artikli u listi | ✅ |
| I6 | Nova reklamacija → Dodaj artikal → u „Iz šifarnika“ ukucajte šifru iz I5 + Enter | Naziv i šifra se popune | ✅ – traženi predlozi dok se kuca (urađeno, proverava se u I14) |
| I7 | Organizacija → pravno lice → **Šablon dokumenata…** → **Sačuvaj primer šablona…**, pa **Uvezi šablon…** sa tim fajlom | Pregled zelenog primera; posle potvrde dokumenti (E1) imaju novi izgled | ✅ – tražena poruka posle „Vrati podrazumevano“ (urađeno, proverava se u I17) |
| I8 | Podešavanja → „Najmanja dužina lozinke“ = 6, pa novi korisnik sa lozinkom od 3 znaka | Odbijeno sa porukom; sa 6 znakova prolazi | ✅ |
| I9 | E4 – ćirilica (nije probano u prvoj proveri) | Dokument na ćirilici | — nije probano |
| I10 | Dodaj artikal: Količina 4, u „Serijski brojevi“ 4 broja, svaki u svom redu (dva mogu biti ista) | U listi brojevi razdvojeni zarezom; u potvrdi o prijemu svi brojevi | ✅ |
| I11 | Isto, ali 5 brojeva uz količinu 4 | Poruka o grešci, artikal se ne dodaje | ✅ |
| I12 | Pretraga reklamacija po trećem serijskom broju iz I10 | Reklamacija pronađena | ✅ – „Poništi“ filter nije odmah prikazivao sve (ispravljeno, proverava se u I18) |
| I13 | Sačuvana reklamacija sa 2 artikla → Artikli → **Obriši izabrani…**, upišite razlog | Artikal nestaje; na kartici **Istorija** red „Obrisan artikal: … Razlog: …“ sa korisnikom i vremenom | ✅ – traženo dugme „Obrisani artikli“ uz artikle i vraćanje od strane administratora (urađeno, I19) |
| I14 | Dodaj artikal → u „Iz šifarnika“ kucajte šifru, pa reči iz naziva | Ispod polja lista predloga; strelica + Enter ili dvoklik popune naziv i šifru | ✅ |
| I15 | Artikli → **Uvezi iz Excel-a…** sa originalnim `Artikli.xlsx` firme | Prozor „izbor kolona“ sa predlogom (Šifra, Naziv, Grupa); za „Vrsta robe“ izaberite „— nema —“ → Nastavi → uvoz | ✅ |
| I16 | Poslovni partneri → **Uvezi iz Excel-a…** sa originalnim `Komitenti.xlsx`, pa sa `Partneri-za-uvoz.xlsx` | Prvi: prozor „izbor kolona“; drugi (format programa): bez tog prozora; ~6.276 partnera | ✅ |
| I17 | Šablon dokumenata → **Uvezi šablon…** (`Gumapromet-sablon-dokumenata.json`), pa **Vrati podrazumevani izgled** | Posle svakog poruka šta je urađeno | ✅ |

| I18 | Reklamacije → izaberite status ili ukucajte tekst → **Primeni**, pa **Poništi** | Polja se isprazne i odmah se prikažu sve reklamacije (bez ponovnog „Primeni“) | ✅ |
| I19 | Posle I13: kartica Artikli → **Obrisani artikli (1)…** | Lista: naziv, šifra, serijski broj, kada, ko i razlog; administrator: **Vrati izabrani artikal** → artikal ponovo u listi, u Istoriji „Vraćen obrisan artikal: …“; operater vidi listu, ali ne može da vrati | ❌ (09.12.) dugme „Obrisani artikli“ nije viđeno – sada je uvek vidljivo i dostupno, i kad nema obrisanih (I21) |
| I20 | Podešavanja → Bezbednost → **Zaključaj program sada** (ili sačekajte vreme neaktivnosti), u prozoru za lozinku kliknite **Prekid** – probati i dok je otvorena neka reklamacija | Program se zatvara (ne vraća se na prijavu) | — čeka novi CI paket |
| I21 | Otvorite reklamaciju → kartica **Artikli** | Dole desno, pored „Obriši izabrani…“, dugme **Obrisani artikli (N)…** (N = broj obrisanih, može biti 0); otvara listu | — čeka novi CI paket |

## J. Nadogradnja iz programa i reset za probu (ADR-027)

Ručno jednom instalirajte paket sa ovim izmenama (prethodni paketi nemaju dugme za nadogradnju). Za
J1 preuzmite i sledeći paket (ili isti, ponovo – program tada upozori da je ista izrada).

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| J1 | Podešavanja → **Program** → **Nadogradi iz ZIP fajla…** → izaberite preuzeti ZIP (može i onaj sa GitHub-a, ZIP u ZIP-u) | Prikaz instalirane i nove verzije; posle potvrde program se zatvori i za par sekundi sam ponovo otvori; podaci (reklamacije, prilozi) su tu | ✅ (09.12., posle ispravke; prvi pokušaj ❌ – program se nije ponovo pokrenuo) |
| J2 | Posle J1 pogledajte folder u kome je program | Nema foldera `….nadogradnja` ni `….stara-…` (posle par sekundi); u Rezervnim kopijama postoji „pre nadogradnje“ | ❌ (09.12.) ostao folder `….nadogradnja` – ispravljeno, ponoviti (vidi ispod) |
| J3 | **Nadogradi iz ZIP fajla…** sa paketom za drugu platformu (npr. x64 na ARM računaru) | Poruka da paket nije za ovaj računar; ništa se ne menja | ✅ |
| J4 | **Resetuj program…**, upišite `resetuj` (malim slovima) | Odbijeno, podaci ostaju | ✅ |
| J5 | **Resetuj program…**, upišite `RESETUJ` | Program se zatvori i otvori kao prvi put (nova firma, ključ za oporavak) | ✅ |
| J6 | Posle J5: napravite novu firmu, pa Rezervne kopije → kopija „pre reseta“ → **Vrati iz izabrane…** | Stari podaci se vraćaju bez traženja ključa za oporavak | ✅ |


Uzrok neuspeha J1 (09.12.2026, najverovatniji – potvrda posle ponovljene probe): pomoćni proces
nadogradnje nasleđivao je radni folder starog programa (folder programa, kad se pokrene dvoklikom), a
Windows ne dozvoljava preimenovanje foldera koji je nekom procesu radni folder; posle 30 s nadogradnja
je odustala bez poruke. Sada: pomoćni proces radi iz foldera iznad programa; ako nadogradnja ipak ne
uspe, ponovo se otvara dosadašnja verzija sa porukom (podaci se ne menjaju). Pre ponavljanja J1 ručno
obrišite zaostali folder `DnevnikReklamacija.nadogradnja` i jednom ručno instalirajte novi paket.
Ako ne uspe ponovo, pošaljite red iz `Logs\dnevnik.log` koji počinje sa „Nadogradnja“.

Uzrok J2 (09.12.2026): nova verzija je brisala privremeni folder dok pomoćni proces (pokrenut iz tog
foldera) još nije bio zatvoren; Windows ne dozvoljava brisanje foldera sa pokrenutim programom. Sada
nova verzija čeka da se pomoćni proces zatvori (do 2 minuta), a zaostali folder `….nadogradnja` /
`….stara-…` starije od 10 minuta briše se pri svakom sledećem pokretanju programa. Zaostali folder od
ranije se tako briše sam posle prvog pokretanja nove verzije.
---

## Kada nešto ne radi
Pošaljite: broj stavke, šta ste uradili, tačnu poruku (snimak ekrana: **Win + Shift + S**) i fajl
`%LOCALAPPDATA%\MJ\DnevnikReklamacija\Logs\dnevnik.log` (ne sadrži lične podatke kupaca).

## Posle probe – brisanje probnih podataka
1. Zatvorite program.
2. Obrišite folder programa (`DnevnikReklamacija`).
3. Obrišite folder `%LOCALAPPDATA%\MJ\DnevnikReklamacija` (tu su i baza, kopije i ključ u
   `Config\keys`). Fajl izvoza iz F5 i kopiju iz F3 obrišite ručno.
