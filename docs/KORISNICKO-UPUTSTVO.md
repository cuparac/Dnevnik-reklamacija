# Dnevnik reklamacija – korisničko uputstvo

Verzija programa 0.9.0. Program vodi reklamacije u maloprodaji (B2C – potrošači) i
veleprodaji (B2B – poslovni partneri). Radi na računaru, bez interneta; ništa se ne šalje
na internet.

## 1. Pokretanje

1. Raspakujte ZIP za vaš računar:

   | Računar | Paket |
   |---|---|
   | Windows 10/11, 64-bitni (većina računara) | `DnevnikReklamacija-Windows-x64-Portable.zip` |
   | Windows 10, 32-bitni | `DnevnikReklamacija-Windows-x86-Portable.zip` |
   | Windows na ARM procesoru (npr. Snapdragon) | `DnevnikReklamacija-Windows-ARM64-Portable.zip` |
   | Mac sa Apple procesorom (M1, M2…) | `DnevnikReklamacija-macOS-ARM64-Portable.zip` |
   | Mac sa Intel procesorom | `DnevnikReklamacija-macOS-Intel-Portable.zip` |

2. Pokrenite program:
   - **Windows:** `DnevnikReklamacija.exe` u raspakovanom folderu. Ako se pojavi plavi prozor
     „Windows je zaštitio vaš računar“ (Windows protected your PC): **Više informacija → Ipak
     pokreni** (More info → Run anyway), jer program još nije digitalno potpisan.
   - **macOS (13 Ventura ili noviji):** `DnevnikReklamacija.app`. Prvi put: desni klik →
     **Open (Otvori)** → **Open**, jer aplikacija još nije potpisana kod Apple-a.

Instalacija i administratorska prava nisu potrebni.

### Gde su podaci

Podaci se **ne čuvaju** u folderu programa, već u sistemskom folderu vašeg korisničkog naloga:

- Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija`
- macOS: `~/Library/Application Support/MJ/DnevnikReklamacija`

U tom folderu su `Data` (šifrovana baza i prilozi), `Backups` (rezervne kopije), `Config`
(podešavanja) i `Logs` (dnevnik rada programa, bez ličnih podataka kupaca). Folder programa
smete da premestite, obrišete ili zamenite novom verzijom – podaci ostaju. Ne menjajte i ne
brišite fajlove u folderu podataka ručno.

## 2. Prvo pokretanje

Pri prvom pokretanju program traži:

1. **Naziv firme** i podatke **administratora** (ime, korisničko ime, lozinka).
   Lozinka može biti bilo koja (ne sme biti prazna). Administrator kasnije u **Podešavanjima**
   može da odredi najmanju dužinu lozinke za firmu. Podrazumevanih lozinki nema.
2. **Ključ za oporavak podataka** – prikazuje se jednom. Zapišite ga ili odštampajte i čuvajte
   van računara (npr. u sefu). Bez njega se podaci ne mogu otvoriti na drugom računaru ili posle
   reinstalacije operativnog sistema. Program nastavlja tek kad potvrdite da ste ga sačuvali.

Ako prelazite sa drugog računara, umesto nove firme izaberite **Uvezi postojeće podatke iz
izvoza…** (vidi odeljak 8).

Zatim u delu **Organizacija** unesite pravno lice (naziv, PIB, matični broj, adresa, logo) i
prodavnice. U **Korisnici** dodajte radnike.

**Delatnost** pravnog lica (Organizacija → **Izmeni…**): štiklirajte čime se firma bavi, može i više. Od toga zavisi
koje se vrste robe nude pri unosu reklamacije za to pravno lice; druga pravna lica biraju svoju delatnost. Kada
delatnost isključite, stare reklamacije i artikli zadržavaju svoju vrstu.

## 3. Prijava, zaključavanje, korisnici

- Svako radi pod svojim korisničkim imenom. Pri prijavi Enter u polju „Korisničko ime“ prelazi na
  lozinku, a Enter u polju „Lozinka“ prijavljuje. Posle 5 pogrešnih lozinki nalog se zaključava
  na 15 minuta.
- Program se sam zaključava posle neaktivnosti (podrazumevano 10 minuta; Podešavanja). Za
  nastavak unesite lozinku; **Prekid** zatvara program (podaci su sačuvani). Odmah zaključavanje: Podešavanja → Bezbednost → **Zaključaj
  program sada**.
- **Prava korisnika** (Korisnici → **Novi korisnik…** ili **Prava…**): izaberite **šablon** (radno
  mesto) – prava se popune sama. Ko ne zna šta da menja, ostavi šablon. Po potrebi štiklirajte ili
  odštiklirajte pojedinačna prava (u spisku piše „prilagođeno“); **Vrati na šablon** vraća prava
  šablona.

  | Šablon | Unos | Vođenje | Odluka | Storno | Izveštaji | Partneri i artikli |
  |---|:-:|:-:|:-:|:-:|:-:|:-:|
  | Administrator firme (+ korisnici, organizacija, podešavanja, kopije) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
  | Rukovodilac (direktor, menadžer) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
  | Poslovođa prodavnice | ✅ | ✅ | ✅ | – | ✅ | ✅ |
  | Referent za reklamacije | ✅ | ✅ | ✅ | – | ✅ | – |
  | Prodavac / operater | ✅ | ✅ | – | – | ✅ svoja prodavnica | ✅ |
  | Komercijalista (veleprodaja) | ✅ | ✅ | – | – | ✅ | ✅ |
  | Magacin / servis | – | ✅ | – | – | – | – |
  | Knjigovodstvo / kontrola | – | – | – | – | ✅ | – |
  | Samo pregled | – | – | – | – | – | – |

  *Vođenje* = statusi, odgovor, rokovi, rešeno, artikli, prilozi, dokumenti; *Odluka* = prihvaćena /
  delimično prihvaćena / odbijena; *Izveštaji* = pregled i izvoz u PDF/Excel. Pregled imaju svi.
  Korisnike, organizaciju, podešavanja i kopije ima samo **Administrator firme** (uvek sva prava).
  Sopstvena prava niko ne menja sam – to radi drugi administrator.
- **Opseg – šta korisnik vidi** (Korisnici → **Opseg…**; ako korisnik već ima opseg, program pita da li novi **zamenjuje** postojeći ili se **dodaje** uz njega): jedno pravno lice, jedna
  prodavnica ili samo B2C/B2B (može više opsega). Npr. prodavac: šablon „Prodavac / operater“ +
  opseg njegove prodavnice – reklamacije drugih prodavnica ne vidi. Bez opsega – cela firma.
- **Izmena i brisanje korisnika:** Korisnici → **Izmeni…** menja ime i prezime i korisničko ime (novo
  korisničko ime važi od sledeće prijave). **Obriši…** briše samo korisnika koji se **nikad nije
  prijavio** (npr. napravljen greškom). Ko je već radio ostaje u istoriji reklamacija i dnevniku – njega
  **deaktivirajte**; neaktivni se ne prikazuju na spisku (štiklirajte „Prikaži i neaktivne“).
- **Nalog prodavnice (više prodavaca, jedna prijava):** za prodavce kojima je lakše da ne pamte
  svoj nalog, administrator napravi jedan nalog za prodavnicu (npr. „Prodavnica Centar“, šablon
  „Prodavac / operater“, opseg te prodavnice) i u Korisnici → **Prodavci…** upiše imena prodavaca,
  jedno po redu. Posle prijave tim nalogom program pita **„Ko radi?“**; izabrano ime piše levo dole
  („Prodavac: …“), a pri smeni drugi prodavac klikne **Promeni prodavca** – bez odjave. Ime izabranog
  prodavca upisuje se uz novu reklamaciju („Primio (prodavac)“) i uz svaku promenu u istoriji. Ako je
  upisan samo jedan prodavac, program ga bira sam (bez pitanja i bez dugmeta „Promeni prodavca“). Bez
  izabranog prodavca takav nalog ne može da unese reklamaciju niti promeni status. Napomena: ime bira
  sam prodavac, bez lozinke – za odgovornost je sigurniji lični nalog svakog prodavca.
- Pravilo za lozinke bira administrator: Podešavanja → „Najmanja dužina lozinke“ (1 = bilo koja
  lozinka). Važi za nove lozinke i promene lozinki.
- Promena svoje lozinke: Podešavanja → Bezbednost → **Promeni lozinku…**. Zaboravljenu lozinku
  radnika postavlja administrator (Korisnici).
- Ko je šta uradio (samo administrator): Podešavanja → Bezbednost → **Evidencija aktivnosti** – vreme, korisnik
  (i prodavac kod naloga prodavnice), aktivnost i broj reklamacije; izbor perioda i korisnika, dvoklik otvara reklamaciju.

## 4. Glavni prozor

- **Gornja traka:** pravno lice, B2C (maloprodaja) ili B2B (veleprodaja), prodavnica ili
  „Sve prodavnice“; „Promeni firmu…“ ako radite za više firmi. Ko po opsegu vidi samo B2C (ili samo
  B2B), drugi izbor mu je zamagljen, a bez B2B nema ni menija „Poslovni partneri“.
- **Prozor** se otvara onako kako je poslednji put zatvoren na tom računaru (veličina, mesto, preko celog
  ekrana).
- **Kontrolna tabla:** kartice Ukupno, Nove, U obradi, Prihvaćene, Odbijene, Istekao rok, Rok
  uskoro ističe i Završene – klik na karticu filtrira tabelu.
- **Godina** (levo od pretrage): numeracija kreće od 1 svake godine, pa se biraju reklamacije jedne
  godine, ranije godine (npr. 2025) ili **Sve godine**. U izboru su **samo godine u kojima ima
  reklamacija** – nova godina se pojavi sama sa prvom reklamacijom u njoj. Program sam prikazuje
  najnoviju godinu (i prelazi na novu kad se pojavi); kad izaberete drugu godinu, ona ostaje izabrana
  do „Poništi“. Kartice i tabela prikazuju izabranu godinu. Ako u drugim godinama ima još otvorenih reklamacija, ispod filtera
  piše upozorenje sa brojem – da se ne previde.
- **Tabela reklamacija:** pretraga po broju, kupcu, artiklu, šifri i serijskom broju; filteri
  po statusu, datumu prijema i kupovine, „Samo istekli rokovi“; sortiranje klikom na kolonu;
  stranice po 100 redova (‹ Prethodna / Sledeća ›).
- **Pomoć:** uputstvo za vaše radno mesto (otvara se u programu, može da se odštampa ili sačuva kao PDF;
  administrator vidi sva uputstva) i **Novosti u programu** – šta je izmenjeno u kojoj verziji. Radi i bez interneta.
- **Statusna traka:** „Lokalni režim – server nije podešen“, prijavljeni korisnik, slobodan
  prostor na disku i vreme poslednje automatske kopije.

## 5. Reklamacije

### Nova reklamacija
**+ Nova reklamacija** – za B2C se bira prodavnica; podaci prodavnice i pravnog lica se
popunjavaju sami i čuvaju u reklamaciji (kasnija izmena prodavnice ne menja staru reklamaciju).
Unose se kupac, artikli (naziv, šifra, serijski broj, količina, cena), datum kupovine, opis
nedostatka, zahtev potrošača i prilozi (račun, fotografije). Za B2B se bira poslovni partner;
rokovi se računaju po ugovorenim danima partnera, ne po Zakonu o zaštiti potrošača.

Polja označena zvezdicom (*) su obavezna; bez njih se reklamacija ne može sačuvati. Za B2C:
ime i prezime kupca, telefon **ili** e-mail, račun / dokaz kupovine, datum kupovine, zahtev
potrošača i opis nedostatka; za B2B: opis nedostatka.

**Vrsta robe:** uvek se nude ostala roba, tehnička roba, nameštaj i usluga. Ostale vrste zavise od **delatnosti**
koju je administrator izabrao za pravno lice (Organizacija) – npr. „Prodaja guma“ dodaje putničke, poluteretne,
teretne, traktorske, moto i druge gume. U dokumentu za kupca piše vrsta po zakonu (npr. „Ostala roba“), a po njoj
se računa i rok: 30 dana za uređaje na struju, bateriju ili motor i za nameštaj, 15 dana za sve ostalo (čeka
pravnu proveru – odeljak 11).

**Datumi:** dovoljno je kucati cifre – tačke se dodaju same, a dan i mesec se dopunjavaju nulom:
`07122026`, `7122026`, `071226`, `71226` i `7.12.26` daju `07.12.2026` (pun oblik se upiše kada
pređete na sledeće polje). Kratko otkucano tumači se po ciframa: `7125` → `07.01.2025`,
`112025` → `01.01.2025`. Ako cifre mogu biti dva datuma (npr. `11125` – 01.11. ili 11.01.), program
traži da datum unesete sa tačkama. Godina mora biti između 1900 i 2099. Dugme sa kalendarom pored
polja otvara kalendar (dvoklik ili **Izaberi**).

**Vreme:** može i bez dvotačke – `930`, `9.30` i `9,30` daju `09:30`, a `9` daje `09:00`.

**Artikli:** **Dodaj artikal…**; zaboravljen podatak ispravite sa **Izmeni izabrani…** ili
dvoklikom na artikal. U prozoru artikla polje **Iz šifarnika**: dok kucate šifru ili reči iz naziva
(npr. `205 tigar`), ispod se pojavljuje lista artikala iz šifarnika (odeljak 5a); izaberite artikal
strelicama i Enter-om ili dvoklikom – naziv i šifra se popune.

**Više komada istog artikla:** upišite **Količinu** (npr. 4) i u polje **Serijski brojevi**
svaki broj u svoj red (Enter posle svakog; zarez takođe razdvaja, razmak ne – „DOT 2322“ je jedan
broj). Brojeva ne može biti više od količine; isti broj sme da se ponovi. Reklamacija se pronalazi
pretragom po bilo kom od tih brojeva.

Broj reklamacije dodeljuje program pri čuvanju: posebno za svaku prodavnicu (B2C) i za svako
pravno lice (B2B), po formatu iz Organizacije. Brojevi se ne ponavljaju; storno ne oslobađa broj.
Reklamacija je sačuvana tek kada su upisani i svi prilozi – ako nešto ne uspe, ništa se ne čuva
i program to jasno kaže.

### Rad sa reklamacijom (dvoklik na red)
- **Promeni status…** – samo dozvoljeni sledeći statusi; svaka promena ostaje u istoriji.
  Storno traži razlog.
- **Odgovor…**, **Izjašnjenje potrošača…**, **Produži rok…** (jednom, uz razlog), **Rešeno…**
- **Rokovi** – rok za odgovor i rok za rešavanje sa zakonskim osnovom. Oznaka „čeka pravnu
  proveru“ znači da tumačenje pravila treba da potvrdi pravnik (vidi odeljak 11).
- **Artikli** – **Dodaj artikal…** i **Izmeni izabrani…** (ili dvoklik) i posle čuvanja
  reklamacije; izmena se beleži u evidenciji aktivnosti. **Obriši izabrani…** uklanja pogrešno
  unet artikal uz obavezan razlog; brisanje (ko, kada, koji artikal i zašto) trajno ostaje na
  kartici **Istorija** i ne može se ukloniti ni sakriti. **Obrisani artikli (N)…** prikazuje sve obrisane artikle
  (kada, ko i zašto); administrator firme tu može da **vrati izabrani artikal** – i vraćanje se
  upisuje u istoriju. Poslednji artikal se ne briše – prvo dodajte
  ispravan. Zatvorena ili stornirana reklamacija se ne menja.
- **Prilozi** – dodavanje, otvaranje, „Sačuvaj kao…“, uklanjanje (uz razlog; ostaje u evidenciji).
  **Fotografije (JPEG) se pri dodavanju smanjuju** tako da duža strana ima najviše 1600 piksela
  (fotografija sa telefona od 3 MB postaje oko 300–600 KB; oštećenje, natpis i serijski broj se i dalje
  čitaju). Uspravna fotografija ostaje uspravna; mesto, vreme snimanja i podaci o telefonu ostaju u fotografiji. PNG,
  PDF i ostali fajlovi se ne menjaju. HEIC slike sa telefona server pretvara u JPG. Administrator menja ili isključuje smanjivanje: Podešavanja →
  Opšte → „Smanjivanje fotografija“ (0 = bez smanjivanja; tada se čuva original).
- **Poslato na pregled…** – roba je poslata u servis ili magacin: kuda, datum slanja i napomena. Dok je
  roba na pregledu, isto dugme se zove **Vraćeno sa pregleda…** (datum povratka). Oba upisa se vide na
  kartici **Podaci** („Pregled robe“) i u **Istoriji**.
- **Zatvaranje:** odbijena reklamacija se zatvara kada kupac preuzme robu (**Promeni status…** →
  **Zatvorena**); realizovana takođe. Zatvorene su na kontrolnoj tabli među **Završenim**.
- **Dokumenti / štampa…** – vidi odeljak 6.

### Obaveštenja
Meni **Obaveštenja** prikazuje rokove koji ističu (podrazumevano 2 dana ranije; Podešavanja) i istekle rokove.
„Označi kao pročitano“ važi **samo za vas** – ostalim korisnicima obaveštenje ostaje dok ga sami ne pročitaju
(prodavci pod zajedničkim nalogom prodavnice dele obaveštenja tog naloga).

## 5a. Šifarnik artikala i uvoz iz Excel-a

Meni **Artikli**: lista artikala firme (šifra, naziv, vrsta robe), pretraga, **Novi artikal…**,
**Izmeni…**. Šifarnik služi za brži i ujednačen unos – pri unosu reklamacije artikal se bira
poljem „Iz šifarnika“.

**Svaka firma (pravno lice) ima svoje artikle i svoje poslovne partnere.** Firma se bira gore, u polju
„Pravno lice“: lista, unos i uvoz važe samo za nju. Ako program vodi više firmi, uvoz se radi za svaku posebno.
Podaci uneti pre ove mogućnosti, dok je u programu bilo više firmi, vide se u svima (kolona „Firma“: „sve firme“).
Administrator izabere firmu, pa **Dodeli ovoj firmi…** – samo izabrani ili sve odjednom. Oni koji su već u
reklamacijama druge firme ostaju zajednički.

**Uvoz iz Excel-a** (samo administrator firme):
1. **Sačuvaj primer Excel fajla…** – primer sa kolonama **Šifra**, **Naziv** i (po želji)
   **Vrsta robe** i listom „Uputstvo“ (nude se vrste za delatnosti izabrane firme; vrsta iz delatnosti
   koja nije uključena uvozi se kao „Ostala roba“, uz upozorenje).
2. Popunite ga ili izvezite artikle iz svog programa u Excel (`.xlsx`). Redosled kolona nije
   bitan; prepoznaju se i nazivi kao „Šifra artikla“, „Kod“, „Naziv artikla“. Zaglavlje može biti
   i u nekom od prvih 20 redova (iznad mogu biti naslov ili datum). Stari format `.xls` sačuvajte
   kao `.xlsx`.
3. **Uvezi iz Excel-a…** – fajl po primeru programa uvozi se odmah. Za fajl iz drugog programa
   otvara se prozor **izbor kolona**: program predloži koja kolona sadrži šifru, naziv i vrstu robe
   (i list u fajlu, ako ih ima više), a ispod pokaže prve redove. Ako je pogrešio ili nešto nije
   prepoznao (crvena poruka), izaberite pravu kolonu („— nema —“ = kolona se ne uvozi), pa
   **Nastavi**.
4. Program pokazuje koliko je artikala pronašao i napomene (npr. red bez naziva), pa traži potvrdu.

Artikal sa istom šifrom kao postojeći dobija novi naziv i vrstu robe; artikal bez šifre se
prepoznaje po nazivu. Ništa se ne briše. Ako je u fajlu greška, ne uvozi se ništa.
Kolona „Grupa“ sa brojevima (šifre grupa iz knjigovodstvenog programa) se zanemaruje – takvi
artikli dobijaju vrstu „Ostala roba“.

**Uvoz poslovnih partnera (B2B)** – Organizacija → **Poslovni partneri** → **Sačuvaj primer
Excel fajla…** / **Uvezi iz Excel-a…** (samo administrator firme). Obavezne kolone su **Naziv**
i **PIB**; ostale (Matični broj, Adresa, Mesto, Poštanski broj, Telefon, E-mail) po želji.
Fajl iz drugog programa (npr. „komitenti“ iz knjigovodstva) ide kroz isti prozor **izbor kolona**
kao kod artikala; PIB i e-mail program prepoznaje i po sadržaju kolone. „Mesto“ sa petocifrenim
brojem uvozi se kao poštanski broj. Uvoze se samo firme sa PIB-om od 9 cifara – redovi bez
PIB-a i sa JMBG-om (fizička lica) se preskaču. Partner sa istim PIB-om dobija nove podatke za
kontakt; prazna ćelija ne briše postojeći podatak. **Ugovorene rokove** (dani za odgovor i
rešavanje) unesite ručno za svakog partnera – uvoz ih ne menja.

## 6. Dokumenti i štampa

U reklamaciji: **Dokumenti / štampa…** → izbor dokumenta:
potvrda o prijemu, odgovor na reklamaciju, obaveštenje o produženju roka, zahtev za dodatnu
dokumentaciju, dokument o realizaciji, interni list reklamacije.

**Prikaži dokument** otvara pregled pre štampe (uvećanje, strane); zatim **Štampaj…** ili
**Sačuvaj kao PDF…**. Štampom ili čuvanjem PDF-a dokument se smatra izdatim: kopija se čuva uz
reklamaciju kao prilog i beleži u evidenciji aktivnosti (za potvrdu o prijemu i datum izdavanja).
Interni list se ne izdaje stranci i ne čuva se kao izdat dokument. Izdavanje traži pravo izmene
reklamacije; ostali mogu samo da pregledaju. Pismo dokumenata (latinica ili
ćirilica) podešava se po pravnom licu u Organizaciji.

**Izgled dokumenata** (boja, veličina slova, položaj logotipa, prikaz PIB-a i kontakta, napomena
u zaglavlju, tekst podnožja, naslovi i dodatni tekstovi) menja se po pravnom licu: Organizacija →
izaberite pravno lice → **Šablon dokumenata…**. Tu su **Sačuvaj primer šablona…**, **Uvezi
šablon…** (pre primene se prikazuje primer dokumenta), **Izvezi trenutni šablon…** i **Vrati
podrazumevani izgled**. Šablon je tekstualni fajl (JSON) – format je opisan u
`SABLON-DOKUMENATA.txt` u folderu programa. Zakonski
sadržaj dokumenta šablon ne može da ukloni.

## 7. Izveštaji

Meni **Izveštaji**: po periodu, prodavnici, artiklu, kupcu (B2B: poslovnom partneru), statusu,
prihvaćene i odbijene, istekli rokovi, prosečno vreme rešavanja, po zaposlenom, poređenje
godina i evidencija reklamacija. Izaberite period (brzi izbor ili od–do, najviše tri godine) i
izvezite u **PDF** ili **Excel**. Izveštaje mogu da prave korisnici sa pravom izvoza.

**Prodavnice…** (B2C): sve prodavnice su štiklirane, a skinite kvačicu sa onih koje ne želite. Nude se samo prodavnice iz
opsega korisnika. *Evidencija reklamacija* je spisak svih reklamacija; *Reklamacije po artiklu* ređa artikle od najviše
reklamiranog i pokazuje koliko je prihvaćeno, delimično prihvaćeno i odbijeno. „Opravdane“ je udeo prihvaćenih i delimično
prihvaćenih među reklamacijama sa odlukom. Prodavac pravi izveštaje samo za svoju prodavnicu, pa mora
imati opseg te prodavnice (Korisnici → **Opseg…**); bez opsega prodavnice nema meni Izveštaji. Ako mu piše „prilagođeno“,
štiklirajte „Izveštaji“ u **Prava…**.

## 8. Rezervne kopije i vraćanje podataka

Podešavanja → **Rezervne kopije**.

- **Automatska kopija** – podrazumevano na svakih 24 sata dok program radi (podešava se u
  Podešavanjima; 0 = isključeno). Čuva se poslednjih 10 automatskih kopija – broj se menja u
  Podešavanja → Opšte → „Broj automatskih rezervnih kopija koje se čuvaju“ (manje kopija = manje
  prostora, ali kraći period unazad).
- **Napravi kopiju sada** – ručna kopija (ručne kopije se ne brišu automatski).
- Program sam pravi kopiju i **pre svake nadogradnje baze** i pre vraćanja ili uvoza podataka.
- **Proveri izabranu** – proverava kontrolne zbirove i ispravnost baze u kopiji.
- **Izvezi na spoljni disk…** – kopira izabranu kopiju na USB disk ili drugi folder.
  Preporuka: bar jednom nedeljno kopija na spoljni disk koji se čuva odvojeno od računara.

**Vraćanje** (samo administrator firme): **Vrati iz izabrane…** ili **Vrati iz foldera…**
(npr. sa spoljnog diska – folder sa fajlom `manifest.json`). Program prvo proverava kopiju; ako
nije ispravna, ništa se ne menja. Dotadašnji podaci se ne brišu, nego premeštaju u folder
`pre-vracanja-…`, čija se putanja prikaže. Kopija napravljena na drugom računaru traži **ključ za
oporavak**.

### Izvoz i uvoz podataka firme
Podešavanja → **Podaci firme – izvoz i uvoz**:
- **Izvezi sve podatke firme…** – jedan fajl sa svim reklamacijama, prilozima, šifarnicima i
  korisnicima (za prelazak na drugi računar ili arhivu; format je javno dokumentovan u tehničkoj
  dokumentaciji programa). Fajl nije šifrovan – čuvajte ga kao poverljiv.
- **Uvezi podatke…** – dodaje ono što nedostaje; postojeće zapise nikad ne menja i ne duplira.
  Pre uvoza se automatski pravi kopija.
- Na novom računaru: pri prvom pokretanju **Uvezi postojeće podatke iz izvoza…**, zatim se
  prijavite korisničkim imenom i lozinkom iz izvezenih podataka.

## 9. Nadogradnja na novu verziju

Podaci (baza, prilozi, rezervne kopije) su van foldera programa (odeljak 1), pa ih nadogradnja ne
dira. Ako nova verzija menja strukturu baze, pri prvom pokretanju sama napravi kopiju
`pre-migracije-…` i tek onda nadogradi bazu; ako to ne uspe, originalna baza ostaje nepromenjena.

**Preko interneta (preporučeno)** – Podešavanja → **Program** → **Proveri nadogradnju…** (samo
administrator firme):
1. Program pita GitHub za poslednje objavljeno izdanje (šalje se samo zahtev; podaci firme se ne
   šalju) i prihvata ga samo ako ga je napravio postupak izdanja programa na GitHub-u (posle
   odobrenja vlasnika programa).
2. Ako postoji novija verzija, prikaže šta je novo i veličinu paketa; posle potvrde ga preuzme (može
   se prekinuti) i proveri da se veličina i kontrolni zbir poklapaju sa opisom izdanja.
3. Dalje je isto kao nadogradnja iz ZIP-a (ispod): kopija „pre nadogradnje“, zatvaranje, zamena,
   ponovno pokretanje.

Uz **„Proveravaj nadogradnju jednom dnevno“** (podrazumevano isključeno) program jednom dnevno
proveri da li postoji nova verzija i samo javi administratoru; nadogradnja je uvek na njegov klik.
U radu sa serverom: ako server traži noviju verziju programa, program to kaže pri prijavi i odmah
ponudi proveru nadogradnje.

U radu sa serverom program **ne mora uvek biti najnoviji**: vrste robe, zahteve potrošača, načine prijema i
nazive statusa čita sa servera, pa se nove stavke pojave same (posle sinhronizacije ili prijave). Kada postoji noviji
program, u statusnoj traci piše „Dostupna je nova verzija programa“, a administrator dobija i poruku; rad
se ne prekida. Nadogradnja računara je potrebna za nove ekrane, dugmad i ispravke u samom programu.

**Iz ZIP fajla** (bez interneta) – Podešavanja → **Program** → **Nadogradi iz ZIP fajla…** (samo
administrator firme):
1. Preuzmite paket za vaš računar (npr. `DnevnikReklamacija-Windows-x64-Portable.zip`; može i ZIP
   preuzet sa GitHub-a, u kome je taj ZIP).
2. Izaberite ga u programu. Program proveri da je paket za ovaj računar i da nije starija verzija,
   pokaže instaliranu i novu verziju i traži potvrdu.
3. Program napravi rezervnu kopiju „pre nadogradnje“, zatvori se, zameni svoje fajlove i za
   nekoliko sekundi se sam ponovo pokrene. Ako zamena ne uspe, vraća se stara verzija.
4. Pre prijave se pojavi poruka „Nadogradnja je uspela“ sa novom verzijom i spiskom novosti. Spisak je uvek i u meniju
   Pomoć → Novosti u programu. Prozor se sam zatvori posle 15 sekundi i otvara se prijava.

Pre nadogradnje zatvorite prozore File Explorer-a u kojima je otvoren folder programa: dok je folder otvoren, Windows
ne dozvoljava njegovu zamenu. Program tada pokrene staru verziju i kaže to; zatvorite prozor i ponovite nadogradnju.

Folder pored programa koji se zove `….nadogradnja` ili `….stara-…` je privremen i program ga sam
briše.

**Ručno** (verzije bez dugmeta za nadogradnju, ili ako folder programa nije upisiv):
1. Napravite ručnu rezervnu kopiju i zatvorite program.
2. Raspakujte novu verziju i zamenite (ili obrišite) stari folder programa.
3. Pokrenite novu verziju.

Starija verzija programa **odbija** da otvori bazu koju je već nadogradila novija verzija (da
ne bi oštetila podatke) – u tom slučaju koristite noviju verziju.

### Reset programa za probu (privremeno)
**Rad sa serverom:** Podešavanja → **Program** → **Obriši sve probne reklamacije…** Vidi ga samo administrator firme, uz vezu sa
serverom, do kraja 3. januara 2027. Brišu se sve reklamacije sa prilozima, a brojevi kreću iznova. Ostalo se ne dira. Server pre toga
pravi rezervnu kopiju. Prvo nadogradite sve računare.

**Rad bez servera:** Podešavanja → **Program** → **Resetuj program (briše sve podatke)…** (samo administrator firme).
Upišite reč `RESETUJ` za potvrdu. Briše firmu, korisnike, reklamacije, priloge i podešavanja na
ovom računaru, pa se program pokreće kao prvi put. **Rezervne kopije se ne brišu**, a pre brisanja se
pravi kopija „pre reseta“ – podatke iz nje možete vratiti (Rezervne kopije → Vrati iz izabrane…) bez
ključa za oporavak. Ova mogućnost služi samo za probu i biće uklonjena iz završne verzije.

## 9a. Rad sa serverom (više računara)

Kada firma radi sa serverom (instalira ga vlasnik platforme po `UPUTSTVO-SERVER`), svi računari
rade sa istim podacima.

- **Povezivanje računara:** pri prvom pokretanju „Sa serverom firme…“.
  Upišite adresu servera (npr. `192.168.1.50` ili `server.firma.rs`), port (`8443`, već upisan) i
  kod koji ste dobili. Rezervne adrese (npr. javna adresa za rad van firme) mogu se upisati odmah ili
  kasnije u Podešavanja → Server → Adrese servera….
- **Otisak sertifikata:** ako server koristi sertifikat firme, program prikaže njegov otisak (niz od
  32 para znakova). Uporedite ga sa otiskom koji vam je dao administrator servera i potvrdite samo
  ako se **potpuno** poklapa. Pita se samo jednom po računaru.
- **Prelazak firme na server:** Podešavanja → Rezervne kopije → „Prebaci firmu na server…“ (kod prelaska daje
  vlasnik platforme); svi podaci, korisnici i prilozi prelaze na server, a pre toga se pravi
  rezervna kopija.
- **Bez veze sa serverom** program prikazuje podatke samo za pregled, najviše 7 dana od poslednje
  veze; izmene su moguće kada se veza vrati. Na računaru koji je administrator odredio za prodavnicu
  (Organizacija → Računar za unos…) i tada može da se unese nova B2C reklamacija. Statusna traka pokazuje stanje veze i poslednju
  sinhronizaciju, a tokom sinhronizacije i napredak („podaci 45 %“, „prilozi 120 od 800“).
- **Prva sinhronizacija** na računaru (i posle ponovnog povezivanja) prikazuje prozor sa napretkom:
  korak 1 – podaci (procenat), korak 2 – prilozi (broj preuzetih od ukupno). Svaki korisnik ima svoju kopiju. Kada se na
  istom računaru prvi put prijavi još neko, radi odmah, a njegova kopija se pravi u pozadini; dok se ne završi, bez veze
  ne vidi sve podatke. Na računaru za unos reklamacija prodavnice čeka se kraj, jer se tamo dodeljuju brojevi. Administrator ni tamo ne
  čeka, ali novu reklamaciju može da sačuva tek kada se preuzimanje završi. Računar u režimu
  servera čuva kopiju svih reklamacija koje korisnik vidi, a od priloga samo one iz **otvorenih
  reklamacija i reklamacija primljenih u poslednjih 6 meseci**. Stariji prilozi zatvorenih reklamacija
  otvaraju se sa servera kada zatrebaju; bez veze sa serverom program kaže da prilog nije preuzet.
- **Zauzeće prostora**: Podešavanja → Program → „Zauzeće prostora na ovom računaru“ (baza, prilozi,
  rezervne kopije, slobodno na disku) i **procena za koliko bi se disk napunio** – iz rasta u
  poslednja 3 meseca (nove reklamacije i prilozi, sa rezervnim kopijama); potrebne su bar 2 nedelje
  rada. Zauzeće i procena na serveru: komanda `dnevnik-server zauzece`.
- Rezervne kopije podataka u režimu servera pravi server (ne ovaj računar).
- **Kod za novi računar** (Podešavanja → Server → Računari, administrator firme): kod se ne prepisuje – „Kopiraj
  kod“, „Kopiraj poruku“ (kod, adresa i port), „Otvori u mejl programu…“ ili, kada je mejl podešen,
  **Kome** + **Pošalji**. Otisak sertifikata recite telefonom – ne šalje se uz kod.
- **Mejl iz programa** (Podešavanja → Mejl, administrator firme): mejl adresa, server za slanje, port i
  lozinka; podešavanje važi za ovaj računar, a lozinka se čuva u zaštićenom skladištu sistema. Za Gmail:
  server `smtp.gmail.com`, port `587`, a umesto lozinke naloga **lozinka za aplikacije** (Google nalog →
  Bezbednost → Prijava u dva koraka → Lozinke za aplikacije). Proverite dugmetom „Pošalji probni mejl…“.
  Program šalje mejl samo kada ga vi pokrenete; u evidenciji se beleži da je mejl poslat (bez adrese).

## 10. Kada nešto ne radi

| Poruka / problem | Šta uraditi |
|---|---|
| „Nije moguće pristupiti folderu sa podacima aplikacije“ | Proverite prava nad folderom podataka i da li je disk dostupan (odeljak 1); program ne premešta podatke sam. |
| Program traži ključ za oporavak | Podaci su prebačeni na drugi računar ili je sistemski ključ izgubljen – unesite ključ za oporavak. |
| Baza je oštećena | Program oštećenu bazu ne briše (čuva kopiju za dijagnostiku) i pri pokretanju nudi vraćanje iz proverene rezervne kopije – uz korisničko ime i lozinku administratora firme. Kopiju sa spoljnog diska prvo iskopirajte u folder `Backups`. |
| „MALO PROSTORA!“ u statusnoj traci | Oslobodite prostor na disku; kopije i prilozi se ne brišu sami. |
| Automatska kopija NIJE uspela | Napravite kopiju ručno i proverite prostor na disku. |
| „Evidencija aktivnosti je IZMENJENA van programa“ | Neko je menjao bazu mimo programa – obavestite odgovornu osobu, sačuvajte kopiju. |

Dnevnik rada programa (`Logs`) možete poslati podršci – ne sadrži lične podatke kupaca.

## 11. Važne napomene

- Zakonski rokovi se računaju po pravilima iz Zakona o zaštiti potrošača (Podešavanja →
  Zakonska pravila, samo pregled). Pravila označena „čeka pravnu proveru“ treba da potvrdi
  pravnik pre oslanjanja na njih. Zakonski neradni praznici za tekuću i sledeću
  godinu dodaju se sami (Podešavanja → Praznici). B2C rok koji ističe u nedelju ili na unet praznik pomera se na prvi naredni
  radni dan; subota se ne pomera.
- Program tehnički štiti podatke (šifrovanje, prava pristupa, evidencija aktivnosti), ali
  usklađenost sa Zakonom o zaštiti podataka o ličnosti zavisi i od pravila rada u firmi.
