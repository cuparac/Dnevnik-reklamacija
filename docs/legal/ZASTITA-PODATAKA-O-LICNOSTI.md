# Podaci o ličnosti u programu „Dnevnik reklamacija“ – opis za pravnu proveru

> **Ovo nije pravna ocena.** Dokument opisuje šta program tehnički radi sa podacima o ličnosti
> (stanje koda 14.12.2026) da bi pravnik mogao da proceni usklađenost, pre svega sa Zakonom o zaštiti
> podataka o ličnosti („Sl. glasnik RS“ br. 87/2018) i Zakonom o zaštiti potrošača („Sl. glasnik RS“
> br. 35/2026). Pitanja za pravnika su u odeljku 9; pitanja o zakonskim rokovima reklamacija (N1–N7)
> su u `ZAKONSKI-ROKOVI.md`.

## 1. Program i učesnici

- **Program** vodi evidenciju reklamacija potrošača (B2C) i poslovnih partnera (B2B) za trgovinske
  firme: prijem, rokovi, odluke, dokumenti (potvrda o prijemu, odgovor), izveštaji.
- **Firma koja koristi program** („klijent“) unosi i drži podatke svojih kupaca i zaposlenih.
- **Proizvođač programa** (MJ, vlasnik proizvoda) ne dobija podatke firmi:
  - **lokalni rad** – podaci su samo na računaru firme;
  - **rad sa serverom** – server instalira firma na svom računaru (Windows ili Linux, ADR-030);
    računari firme rade sa njim preko lokalne mreže, VPN-a ili – ako firma tako odluči – preko javne
    adrese servera na internetu (program podržava glavnu i rezervne adrese istog servera).
- **Vlasnik platforme** (nalog na serveru za upravljanje firmama) **nema** pristup reklamacijama i
  podacima kupaca. Pristup radi podrške moguć je samo ako ga administrator firme odobri, na 1–72 sata,
  samo za pregled, uz upis u evidenciju.
- **Nadogradnja preko interneta**: program i server firme pitaju javni servis GitHub da li postoji nova
  verzija i preuzimaju je; šalju se samo zahtev i verzija programa (GitHub vidi IP adresu firme).
  Podaci firme se ne šalju. Server firme se može podesiti da se nadograđuje sam, noću.
- **Mejl iz programa** (od 13.12.2026): administrator firme može podesiti nalog mejla firme (npr. Gmail)
  da bi iz programa poslao **kod za povezivanje novog računara** kolegi. Poruka sadrži kod, adresu i port
  servera – ne podatke kupaca. Mejl ide preko mejl servisa koji je firma izabrala (taj servis vidi
  poruku i adresu primaoca). Program sam ne šalje ništa; šalje samo kada administrator to pokrene.

## 2. Čiji se podaci obrađuju i koji

| Lica | Podaci | Gde u programu | Obavezno |
|---|---|---|---|
| **Potrošači** (B2C) | ime i prezime; adresa, mesto, poštanski broj; telefon; e-mail | kupac i snimak podataka kupca u svakoj reklamaciji | ime – da; ostalo – ne |
| | podaci o kupovini i robi (račun, datum kupovine, artikal, serijski broj), opis nesaobraznosti, zahtev potrošača, izjava potrošača, odluka, način i datum rešavanja, dostava odgovora | reklamacija (zakonska evidencija, čl. 63 ZZP) | većina – da |
| | **slobodan tekst** (opis, izjava, napomena zaposlenog, razlozi) – može sadržati bilo šta | reklamacija | ne |
| | **prilozi** (račun, fotografije, dopisi – PDF, slike) – mogu sadržati bilo koje podatke | šifrovano skladište priloga | ne |
| | izdati dokumenti (potvrda, odgovor) sa podacima potrošača | šifrovano skladište priloga | – |
| **Kontakt osobe partnera** (B2B) | ime kontakt osobe, telefon, e-mail (za preduzetnike i naziv, adresa, PIB, matični broj) | poslovni partner, snimak u reklamaciji | ne |
| **Zaposleni firme** (korisnici programa) | ime za prikaz, korisničko ime, heš lozinke (scrypt; lozinka se ne čuva), uloga i ovlašćenja, vreme poslednje prijave, broj neuspelih prijava | korisnici | da |
| | **evidencija radnji** – ko je, kada, šta uradio (unos, izmena, status, prilog, izvoz, prijava/odjava, administracija) | evidencija (nepromenljiva) | da (automatski) |
| | **prijave i pokušaji prijave** – vreme, IP adresa, korisnik, uređaj, razlog odbijanja; od nepoznatog imena samo prva dva slova | server | da (automatski); briše se posle 90 dana |
| **Odgovorna lica** pravnih lica i prodavnica | ime, telefon, e-mail | podaci firme | ne |
| **Računari** (rad sa serverom) | naziv računara (upisuje korisnik), operativni sistem, verzija programa, vreme poslednje veze | server | da |
| **Primaoci mejla** iz programa (zaposleni firme) | mejl adresa – samo za slanje; **ne čuva se** (evidencija beleži samo da je mejl poslat i vrstu poruke) | – | – |
| **Administrator** koji podesi mejl | mejl adresa naloga za slanje (u podešavanju računara); lozinka u sistemskom skladištu ključeva | računar | ne |

Program **ne prikuplja** JMBG, broj lične karte ni podatke o plaćanju, i sam ne traži lokaciju. Ali u
**fotografijama i video snimcima** ostaju mesto, vreme i uređaj, ako ih je telefon upisao (ADR-062). To pomaže kao dokaz, ali
mesto snimanja može da bude i adresa kupca – za pravnu proveru. Program ne
ograničava sadržaj slobodnog teksta i priloga, pa u njih korisnik može da unese bilo šta.

## 3. Svrha

Vođenje evidencije reklamacija koju trgovac mora da vodi (čl. 63 Zakona o zaštiti potrošača 35/2026;
sadržaj evidencije – `ZAKONSKI-ROKOVI.md`), praćenje zakonskih i ugovorenih rokova, komunikacija sa
podnosiocem (telefon, e-mail, adresa za dostavu odgovora), izveštaji za firmu. Program ne koristi
podatke za marketing, profilisanje ni automatsko odlučivanje – odluke o reklamacijama donosi zaposleni.

## 4. Gde se podaci čuvaju

| Mesto | Šta | Napomena |
|---|---|---|
| Računar firme, folder podataka programa (Windows `%LOCALAPPDATA%\MJ\DnevnikReklamacija`, macOS `~/Library/Application Support/MJ/DnevnikReklamacija`) | baza i prilozi | šifrovano (odeljak 5) |
| Rezervne kopije na računaru | iste baze | šifrovane; čuva se 10 automatskih (firma bira 1–100) + ručne |
| Kopije izvezene na spoljni disk | iste baze | šifrovane; čuva ih firma |
| **Izvoz podataka firme** (ZIP) | svi podaci i prilozi firme | **nije šifrovan**; pravi ga administrator, za prelazak ili arhivu |
| **Izveštaji (PDF, Excel) i dokumenti** koje korisnik sačuva ili odštampa | podaci iz izveštaja/dokumenta | van programa – na mestu koje izabere korisnik |
| Privremene kopije priloga pri otvaranju | jedan prilog | dešifrovane, u folderu podataka; brišu se pri izlasku i pokretanju |
| **Server firme** (rad sa serverom) | baza PostgreSQL i prilozi | prilozi šifrovani; baza nije šifrovana na nivou fajla – preporuka šifrovan disk |
| Rezervne kopije servera | baza servera i prilozi (jedan fajl po kopiji) | raspored po izboru firme (podrazumevano svaki dan, čuva se 14) + ručne; prilozi šifrovani; provera svih kopija jednom nedeljno |
| Računari u radu sa serverom | lokalna kopija podataka za koje korisnik ima pravo (prilozi: otvorene reklamacije i one iz poslednjih 6 meseci; stariji se otvaraju sa servera) | šifrovana; bez veze najviše 7 dana pregleda, posle zaključano; brisanje posle opoziva računara |
| Računar prodavnice: reklamacije unete bez veze (od 20.12.2026) | podaci iz reklamacije i prilozi, dok ih server ne primi | šifrovano; posle slanja sadržaj se briše; ne briše se opozivom računara, jer je to jedini primerak |
| Dnevnik rada programa i servera (logovi) | tehničke poruke | **bez podataka o ličnosti** (pravilo projekta) |

## 5. Zaštita (tehničke mere)

- **Šifrovanje**: baza i prilozi na računaru – SQLCipher (AES-256); ključ odvojen od podataka, u
  sistemskom skladištu ključeva (Windows DPAPI, macOS Keychain); **ključ za oporavak** (za drugi
  računar) dobija administrator pri prvom pokretanju. Prilozi na serveru – AES-GCM, ključ u posebnom
  fajlu van baze.
- **Prenos** računar–server: HTTPS; računar pri prvom povezivanju traži potvrdu otiska sertifikata.
  Mejl iz programa – samo šifrovana veza sa mejl serverom (STARTTLS/SSL, provera sertifikata).
- **Pristup**: lični nalozi (bez zajedničkih i podrazumevanih lozinki); uloge (administrator,
  menadžer, operater, samo pregled) i opseg po pravnom licu, prodavnici i vrsti (B2B/B2C), proverava
  ih program i server; najmanja dužina lozinke po pravilu firme; zaključavanje naloga na 15 minuta
  posle 5 pogrešnih lozinki; zaključavanje ekrana posle neaktivnosti (podrazumevano 10 minuta).
- **Rad sa serverom**: samo registrovani računari firme; opoziv računara važi odmah na serveru, a
  računar briše svoju kopiju pri sledećem povezivanju; podaci firmi na istom serveru razdvojeni u
  samoj bazi (Row-Level Security).
- **Evidencija radnji**: ne može se menjati ni brisati (zabrana u bazi + heš lanac); beleži i izvoz
  podataka i izveštaja.
- **Integritet**: reklamacija se ne prijavljuje kao sačuvana dok podaci i prilozi nisu upisani;
  provera baze i kopija; kopija pre svake nadogradnje.
- Proizvođač nema skriveni pristup (nema ugrađenih naloga ni „zadnjih vrata“); nadogradnje se
  prihvataju samo iz izdanja koje je napravio postupak izdanja proizvođača na GitHub-u (posle odobrenja
  proizvođača), uz proveru veličine i kontrolnog zbira paketa.

## 6. Rokovi čuvanja i brisanje – stanje programa

- Program **ništa ne briše automatski**. Reklamacija se ne može obrisati (može se stornirati); kupac
  (partner) se ne briše; uklonjen prilog ostaje sačuvan (vidljiv u istoriji).
- **Nema funkcije** brisanja ili anonimizacije podataka jednog lica, ni brisanja posle isteka roka.
- Evidencija radnji se čuva trajno.
- Rezervne kopije se zamenjuju novim (podrazumevano 10 na računaru i 14 na serveru, broj bira firma);
  ručne kopije i izvozi ostaju dok ih firma ne obriše.
- Zakon o zaštiti potrošača traži čuvanje evidencije **najmanje dve godine** od podnošenja
  reklamacije (`ZAKONSKI-ROKOVI.md`); najduži rok program ne određuje.

## 7. Prava lica – šta program omogućava

| Pravo | Program |
|---|---|
| Uvid / kopija | pretraga po imenu kupca, broju reklamacije, artiklu; ispis i PDF dokumenata reklamacije; izveštaj „po kupcu“ |
| Ispravka | izmena podataka partnera i opisa u reklamaciji (uz zapis u evidenciji). **Podaci potrošača u već zavedenoj reklamaciji (snimak pri prijemu: ime, adresa, telefon, e-mail) ne mogu se ispraviti** – izmena partnera ne menja stare reklamacije ni dokumente |
| Brisanje, ograničenje obrade | **nema posebne funkcije** (odeljak 6) |
| Prenosivost | samo izvoz cele firme, ne podataka jednog lica |

## 8. Ko vidi podatke

- zaposleni firme – po ulozi i opsegu (npr. prodavac samo svoju prodavnicu);
- administrator firme – sve podatke firme, korisnike, evidenciju;
- vlasnik platforme – samo uz vremenski ograničeno odobrenje firme (odeljak 1);
- proizvođač – ne, osim ako mu firma sama dâ kopiju ili izvoz (npr. radi podrške);
- treća lica – ne (nema slanja podataka kupaca van firme; GitHub vidi samo IP pri proveri
  nadogradnje; mejl servis firme vidi poruke koje administrator pošalje iz programa – kod računara).

## 9. Pitanja za pravnika

| # | Pitanje | Zašto je bitno |
|---|---|---|
| L1 | Uloga proizvođača: da li je obrađivač kada firma radi lokalno ili sa sopstvenim serverom (proizvođač nema pristup)? A kada odobri pristup podrške? Treba li ugovor o obradi? | ugovori sa klijentima |
| L2 | Pravni osnov za podatke iznad zakonske evidencije (telefon, e-mail, adresa) – zakonska obaveza, ugovor ili legitimni interes? Treba li ih označiti kao neobavezne (sada jesu)? | minimizacija |
| L3 | Koliko dugo se smeju čuvati reklamacije posle minimalne 2 godine? Treba li program da **briše ili anonimizuje** podatke posle roka – automatski ili na zahtev administratora? | odeljak 6 |
| L4 | Kako postupiti po zahtevu za brisanje pre isteka zakonske obaveze čuvanja? Treba li funkcija anonimizacije jednog lica? | odeljak 7 |
| L4a | Pravo na ispravku: podaci potrošača u zavedenoj reklamaciji su nepromenljiv snimak (zbog verodostojnosti evidencije). Treba li omogućiti ispravku uz zapis stare vrednosti u istoriji? | odeljak 7 |
| L5 | Treba li program da nudi tekst obaveštenja potrošaču o obradi (npr. na potvrdi o prijemu)? | informisanje lica |
| L6 | Slobodan tekst i prilozi mogu sadržati posebne vrste podataka (npr. zdravstveni podaci kod medicinskih proizvoda). Treba li upozorenje korisniku ili ograničenje? | posebne vrste podataka |
| L7 | Evidencija radnji zaposlenih (ko je šta radio, prijave) – treba li obaveštenje zaposlenima, rok čuvanja evidencije? | zaposleni |
| L8 | Izvoz podataka firme nije šifrovan. Da li je dovoljno upozorenje, ili treba šifrovan izvoz? | prenos i arhiva |
| L9 | Server u oblaku (ako ga firma tako postavi) – prenos podataka van Srbije, ugovor sa pružaocem usluge? | buduća primena |
| L10 | Da li je potrebna procena uticaja ili evidencija radnji obrade – za firmu (rukovaoca), i šta proizvođač treba da joj dostavi? | dokumentacija za klijente |
| L11 | Server firme dostupan preko javne adrese na internetu (umesto VPN-a): da li to utiče na obaveze firme (bezbednost obrade, procena rizika)? Treba li program da upozori? | odeljak 1, 5 |
| L12 | Mejl iz programa preko javnog servisa (Gmail i sl.): poruka ne sadrži podatke kupaca. Ima li obaveza za firmu ili proizvođača? Treba li isto važiti ako se kasnije omogući slanje dokumenata kupcu mejlom? | odeljak 1 |
| L14 | Pregled i odgovor na reklamacije sa telefona (veb aplikacija, kasnije Android): na telefonu se ne čuvaju podaci reklamacija. Smeju li zaposleni da koriste **lične** telefone? Šta firma treba da propiše (zaključavanje telefona, gubitak uređaja)? | ADR-048 |
| L15 | U fotografijama i snimcima ostaju mesto, vreme i uređaj snimanja; mesto može da bude i adresa kupca. Sme li to da ostane i treba li obavestiti kupca? | odeljak 2, ADR-062 |
| L13 | Automatska nadogradnja servera (noću, sa GitHub-a): treba li za to izričita saglasnost firme u ugovoru, i ko odgovara ako nadogradnja prouzrokuje prekid rada? | ugovori sa klijentima |

## 10. Šta je moguće dodati u program (po odluci posle pravne provere)

- brisanje ili anonimizacija podataka lica (pojedinačno i posle roka koji odredi firma), uz zapis u
  evidenciji i čuvanje broja i datuma reklamacije;
- šifrovan izvoz firme i upozorenje pri izvozu i čuvanju izveštaja;
- tekst obaveštenja o obradi na potvrdi o prijemu;
- izvoz podataka jednog lica;
- ispravka podataka potrošača u zavedenoj reklamaciji (stara vrednost ostaje u istoriji);
- rok čuvanja evidencije radnji.
