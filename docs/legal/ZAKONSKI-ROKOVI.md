# Zakonski rokovi za reklamacije – istraživanje (06.12.2026)

> Ovo je tehnička analiza za potrebe aplikacije, **nije pravni savet**. Stavke označene sa
> **[PRAVNA PROVERA]** mora da potvrdi pravnik pre komercijalne upotrebe.

## 1. Koji propis važi

| Propis | Status na dan 06.12.2026 |
|---|---|
| Zakon o zaštiti potrošača, „Sl. glasnik RS“ br. **88/2021** | **Prestao da važi** danom početka primene novog zakona (čl. 219 novog zakona) |
| **Zakon o zaštiti potrošača, „Sl. glasnik RS“ br. 35/2026** | **Važi.** Usvojen 23.04.2026, stupio na snagu 01.05.2026, primenjuje se od **02.08.2026** (čl. 4. st. 1. i čl. 6. od 01.05.2026) |

Izvori:
* Tekst zakona: Narodna skupština Republike Srbije, usvojeni tekst
  `parlament.gov.rs/upload/archive/files/lat/pdf/zakoni/14_saziv/1317-26-lat..pdf` (103 str.).
  Odredbe ispod su prepisane iz tog dokumenta.
* Broj glasnika i datum početka primene: Paragraf Lex (paragraf.rs – „Zakon o zaštiti potrošača –
  Novi – 2026“ i vest „Primena Zakona počinje 2. avgusta 2026.“), usklađeno sa čl. 220:
  „stupa na snagu osmog dana od dana objavljivanja … a primenjuje se po isteku tri meseca od dana
  stupanja na snagu“.
* **Pravno-informacioni sistem (pravno-informacioni-sistem.rs) nije bio dostupan sa ovog računara
  (veza istekla)**, pa tekst nije upoređen sa zvaničnim prečišćenim tekstom na PIS-u.
  **[PRAVNA PROVERA]**: uporediti sa PIS-om / „Sl. glasnikom“ 35/2026 i proveriti da li postoje
  izmene posle objavljivanja.
* Prelazna odredba, čl. 215: „Postupci koji nisu okončani do dana početka primene ovog zakona,
  okončaće se po odredbama propisa po kojima su započeti.“ → reklamacije primljene pre
  02.08.2026 idu po zakonu 88/2021. **Pravila starog zakona nisu uneta u aplikaciju**; za takve
  reklamacije aplikacija ne računa rok automatski i traži ručni unos.

## 2. Odredbe relevantne za aplikaciju – član 63 (Reklamacija i način rešavanja reklamacije)

| Tema | Odredba (čl. 63) | Primena u aplikaciji |
|---|---|---|
| Ko može da izjavi | radi prava iz čl. 56 (roba) i čl. 102 (usluge), „kao i zbog pogrešno obračunate cene i drugih nedostataka“ | B2C modul pokriva robu i usluge |
| Prijem | „Trgovac je dužan da primi izjavljenu reklamaciju.“; usmeno, telefonom, pisanim, elektronskim putem ili na trajnom nosaču podataka, uz račun na uvid ili drugi dokaz o kupovini | polje „način prijema“, „dokaz o kupovini“ |
| Potvrda o prijemu | „Trgovac je dužan da potrošaču bez odlaganja izda pisanu potvrdu ili elektronskim putem potvrdi prijem reklamacije, odnosno saopšti broj pod kojim je zavedena…“ | PDF potvrda (Faza 4), datum izdavanja potvrde u evidenciji |
| Evidencija | „vodi se u obliku ukoričene knjige ili u elektronskom obliku i sadrži naročito ime i prezime podnosioca i datum prijema reklamacije, podatke o robi, kratkom opisu nesaobraznosti i zahtevu iz reklamacije, datumu izdavanja potvrde o prijemu reklamacije, odluci o odgovoru potrošaču, datumu dostavljanja te odluke, ugovorenom primerenom roku za rešavanje na koji se saglasio potrošač, načinu i datumu rešavanja reklamacije, kao i informacije o produžavanju roka“ | sva navedena polja postoje u tabeli `complaints` |
| Čuvanje evidencije | „najmanje dve godine od dana podnošenja reklamacija“ | pravilo čuvanja: brisanje nije dozvoljeno pre isteka 2 godine |
| **Rok za odgovor** | „bez odlaganja, a najkasnije u roku od **osam dana** od dana prijema reklamacije, pisanim ili elektronskim putem“ | pravilo `ZZP2026_ODGOVOR` = 8 dana |
| Sadržina odgovora | odluka da li prihvata, obrazloženje ako ne prihvata, izjašnjenje o zahtevu, konkretan predlog roka i načina | polja u odgovoru (Faza 4 – dokument) |
| **Rok za rešavanje** | „ne može da bude duži od **15 dana**, odnosno **30 dana za tehničku robu i nameštaj**, od dana podnošenja reklamacije“ | `ZZP2026_RESAVANJE` = 15; `ZZP2026_RESAVANJE_TEHNICKA` = 30; `ZZP2026_RESAVANJE_NAMESTAJ` = 30 |
| **Zastoj roka** | rok za rešavanje „zastaje kada potrošač primi odgovor trgovca … i nastavlja da teče kada trgovac primi izjašnjenje potrošača“ | računanje zastoja |
| **Izjašnjenje potrošača** | „najkasnije u roku od **tri dana** od dana prijema odgovora trgovca“; ako se ne izjasni, „smatraće se da nije saglasan sa predlogom trgovca“ | `ZZP2026_IZJASNJENJE` = 3 dana |
| **Produženje** | iz objektivnih razloga; obavestiti potrošača, navesti rok, „dobije njegovu saglasnost“, evidentirati; „Produžavanje … moguće je samo jednom.“ | produženje samo jednom, samo uz evidentiranu saglasnost; zakon ne propisuje najduži produženi rok |
| Odbijanje | obavestiti o vansudskom rešavanju sporova i nadležnim telima (st. 13) | tekst i lista tela u odgovoru (ADR-044) |
| Obaveštenje potrošača u odgovoru | obaveza izjašnjenja, posledice propuštanja i zastoj (st. 10) | tekst odgovora (ADR-044) |
| Isticanje na prodajnom mestu i sajtu | način i mesto prijema (st. 4); obaveza učešća u vansudskom rešavanju (čl. 173 st. 3) | dokument „Obaveštenje o reklamacijama“ (ADR-044) |
| Rešeno odmah | ako usmenu reklamaciju reši prilikom izjavljivanja po zahtevu potrošača, nije dužan da postupi po st. 7 (potvrda) i 9 (odgovor) | opcija „rešeno pri prijemu“ |

**Tehnička roba** (čl. 5. tač. 41): „složena stvar, odnosno uređaj industrijske proizvodnje
trajnije upotrebe (aparati za domaćinstvo, kompjuteri, telefoni, motorna vozila i sl.) za čiji je
rad neophodna električna energija, drugo sredstvo napajanja (npr. baterija ili akumulator) ili
motor na unutrašnje sagorevanje“. **Nameštaj nije definisan u zakonu**; kategoriju robe bira
korisnik.

**Zahtevi potrošača** (čl. 56–57): opravka ili zamena (potrošač bira), odgovarajuće umanjenje cene,
raskid ugovora; ako se nesaobraznost pojavi u roku od 30 dana od isporuke, potrošač može odmah
da bira zamenu, umanjenje cene ili raskid; raskid nije moguć ako je nesaobraznost neznatna.
Aplikacija nudi: Opravka, Zamena, Umanjenje cene, Raskid ugovora i povraćaj novca, Drugo (uz
obrazloženje), i upozorava (ne zabranjuje) kada izbor nije u skladu sa čl. 56–57.

## 3. Računanje rokova – nejasnoće [PRAVNA PROVERA]

Zakon o zaštiti potrošača **ne propisuje** kako se računaju rokovi za reklamaciju (prvi dan,
poslednji dan u neradni dan). Aplikacija zato koristi podesiva pravila i, dok pravnik ne odluči,
**konzervativne** pretpostavke (one koje daju raniji rok, pa trgovac ne može da zakasni):

| # | Pitanje | Privremena pretpostavka u aplikaciji |
|---|---|---|
| N1 | Da li dan prijema ulazi u rok? | Ne ulazi; rok počinje narednog dana (opšte pravilo obligacionog prava, nije provereno u izvoru) |
| N2 | Kalendarski ili radni dani? | Kalendarski. **Potvrdio advokat 20.12.2026** |
| N3 | Ako poslednji dan pada u neradni dan/praznik – pomera li se? | **Pomera se na prvi naredni radni dan – advokat, 20.12.2026** (ADR-046; ZOO čl. 77). Nedelja i uneti praznici; da li je subota neradna nije odgovoreno, pa se ne pomera (raniji rok) |
| N4 | Ako se potrošač ne izjasni u roku od 3 dana – kada se završava zastoj? | Zastoj se završava istekom roka od 3 dana, i kada izjašnjenje stigne kasnije (ADR-075) |
| N5 | Da li rok za rešavanje počinje od „podnošenja“ ili „prijema“ (različiti izrazi u st. 9) | Isti dan – datum prijema reklamacije |
| N6 | Da li rok za odgovor (8 dana) teče i za reklamacije rešene na licu mesta | Ne (st. 12) – opcija „rešeno pri prijemu“ |
| N7 | Datum početka primene: 01.08. ili 02.08.2026 | 02.08.2026 (Paragraf); razlika utiče samo na reklamacije primljene 01.08.2026 |
| N8 | Gume i akumulatori – tehnička roba (30 dana) ili ostala roba (15)? | **Ostala roba, 15 dana.** Guma nije „uređaj“ kome je za rad neophodno napajanje ili motor (čl. 5. tač. 41). Akumulator zakon pominje samo kao sredstvo napajanja drugih uređaja – nije izričito, uzet kraći rok. Zvanično mišljenje nije nađeno (pretraga 19.12.2026). Podela guma na putničke, poluteretne i teretne (klase C1, C2, C3) je tehnička i ne utiče na rok; isto važi za traktorske, viljuškarske, moto, gume za bicikl i unutrašnje gume |
| N9 | Koje su vrste robe po delatnosti (ADR-041) tehnička roba? | 30 dana samo za uređaje kojima je za rad neophodna struja, baterija ili motor (čl. 5. tač. 41). Auto-delovi, rasveta, satovi, dušeci, pribor za računare i medicinska pomagala: **15 dana** (nejasno, uzet kraći rok) |

Advokat je 20.12.2026. odgovorio samo na N2 i N3; ostalo čeka odgovor.

Sve pretpostavke su upisane u pravila (`legal_rules.requires_legal_review = 1`) i vidljive su u
aplikaciji dok ih administrator, posle pravne provere, ne potvrdi ili izmeni.

## 4. B2B
Zakon o zaštiti potrošača se ne primenjuje na odnose između privrednih subjekata. Za B2B se
koriste samo ugovoreni rokovi po partneru ili ugovoru (kalendarski ili radni dani). Za radne
dane potreban je kalendar praznika – **zakonski neradni praznici dodaju se sami od verzije 0.9.0** (ADR-058)
po Zakonu o državnim i drugim praznicima, čl. 1–3a.

## 5. Pregled propisa 20.12.2026
* Usvojeni tekst upoređen je član po član sa tekstom 35/2026 na paragraf.rs: suštinskih razlika nema. PIS i dalje nije
  upoređen. Podzakonski akti se donose u roku od godinu dana (čl. 216); do tada važe raniji ako nisu suprotni (čl. 217).
* Zakon o obligacionim odnosima, čl. 77: rok u danima počinje prvog dana posle događaja (potvrđuje N1), a ako poslednji
  dan pada u neradni dan, ističe sledećeg radnog (N3: od 20.12.2026. tako računa i program, ADR-046).
* Nije u programu (predlozi, nisu odobreni): podsetnik za povraćaj novca u roku od 3 dana posle raskida (čl. 57),
  saglasnost za ponovnu opravku (čl. 56), upozorenja na 2 godine i godinu dana od isporuke i polovnu robu (čl. 59),
  „pogrešno obračunata cena“ kao poseban razlog (čl. 63), a za B2B rokovi za prijavu nedostatka (ZOO čl. 481–482).
* Ostali propisi (paragraf.rs, 20.12.2026):
  * Pravilnik o vrstama fiskalnih računa („Sl. glasnik RS“ 31/2021 … 57/2022), čl. 3 i 11: račun „refundacija“ za povraćaj
    celog ili dela iznosa i za vraćanje i zamenu dobara, sa pozivom na broj prvobitnog računa → polje u prozoru „Rešeno…“.
  * Zakon o opštoj bezbednosti proizvoda (41/2009, 77/2019), čl. 12: hitno pisano obaveštenje o opasnom proizvodu →
    podsetnik u prozoru „Odgovor…“.
  * Zakon o zaštiti podataka o ličnosti (87/2018), čl. 23: obaveštenje u trenutku prikupljanja → potvrda o prijemu.
  * Poštanske usluge (19/2025, čl. 74–78), turizam (17/2019, čl. 78) i energetika imaju posebna pravila i rokove; program
    ih ne podržava. Trgovina, elektronska trgovina i bezbednost hrane nemaju posebna pravila o reklamacijama.
    Elektronske komunikacije nisu detaljno proverene.

## 6. Ponovni pregled 01.01.2027 (ADR-067)
* Novi zakon skraćuje izbor zamene, umanjenja cene ili raskida sa šest meseci (88/2021, čl. 51) na 30 dana (35/2026, čl. 56), a pretpostavku
  da je nedostatak postojao produžava sa šest meseci (čl. 52) na godinu dana (čl. 59).
* **Odgovor advokata 02.01.2027 (A14):** za robu kupljenu pre 02.08.2026. i dalje važe prava i rokovi koje je kupac imao po ranijem zakonu, a
  prijem, obrada i ostali postupci posle tog dana idu po novom. Program zato navodi šest meseci iz čl. 51 (ADR-076). Nije izričito rečeno na
  koje se rokove misli; rokove za odgovor i rešavanje program računa po novom zakonu (**[PRAVNA PROVERA]**).
* Zakon to ne uređuje izričito: čl. 215 govori o nezavršenim postupcima, čl. 218 o digitalnom sadržaju, a o robi kupljenoj pre 02.08.2026. i
  reklamiranoj posle toga nema izričite odredbe. Program upozorava, a teret dokazivanja računa na godinu dana (povoljnije za kupca).
* Izmene zakona 35/2026 posle objavljivanja nisu nađene u javnoj pretrazi; PIS i dalje nije proveren.
* Tekst 88/2021: `must.gov.rs/extfile/sr/2221/zakon_o_zastiti_potrosaca.pdf`.
