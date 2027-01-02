# Dnevnik reklamacija – uputstvo za administratora firme

Administrator firme ima sva prava: korisnici, organizacija, podešavanja, rezervne kopije,
nadogradnja, izvoz i uvoz. Celo uputstvo sa svim detaljima je `UPUTSTVO.txt` u folderu programa;
ovde su poslovi administratora redom.

Brojevi u crvenom krugu na slikama odgovaraju brojevima u tekstu. Podaci na slikama su izmišljeni.

## 1. Organizacija (jednom, pa po potrebi)

Meni **Organizacija**:
- **Pravno lice:** naziv, PIB, matični broj, adresa, **logo** (Izmeni… → „Izaberi logo (PNG/JPEG)…“ –
  pojavljuje se na dokumentima; prazne ivice se same iseku, a najbolje je da slika bude široka bar 600 piksela), pismo dokumenata (latinica/ćirilica), **Šablon dokumenata…**
  (izgled dokumenata).
- **Prodavnice:** naziv, šifra, adresa – podaci se sami upisuju u svaku B2C reklamaciju.
- **Numeracija** (u prozoru prodavnice, odnosno pravnog lica): početni broj, prefiks, format,
  početak od 1 svake godine – posebno po prodavnici (B2C) i po pravnom licu (B2B).
- **Poslovni partneri** (B2B) i meni **Artikli**: uvoz iz Excel-a (**Sačuvaj primer Excel fajla…**,
  pa **Uvezi iz Excel-a…**). **Svaka firma ima svoje artikle i partnere**: pre uvoza izaberite firmu gore, u polju
  „Pravno lice“, pa uvoz ponovite za svaku firmu.

![Organizacija: gore pravna lica, dole prodavnice](slike/organizacija.png)

**Prodavnica koja više ne radi:** **Izmeni prodavnicu i numeraciju…** → skinite **Aktivna**. Stare reklamacije ostaju.
Prodavnica uneta greškom, bez ijedne reklamacije i bez računara za unos, briše se sa **Obriši prodavnicu…**

**Delatnost** (pravno lice → **Izmeni…**): štiklirajte čime se firma bavi (1), može i više. Prodavci te firme
pri unosu vide samo vrste robe za njene delatnosti. Klik na delatnost ispod liste pokazuje koje vrste ona
dodaje. Svako pravno lice bira svoju delatnost. Isključivanje ne menja stare reklamacije i artikle.

![Delatnost firme](slike/delatnost.png)

**Artikli:** vrsta robe se uvozi iz kolone „Vrsta robe“ u Excel-u. **Prvo uključite delatnost, pa uvezite
artikle** – inače se npr. gume upišu kao „Ostala roba“ (program na to upozori). Uvoz artikle sa istom šifrom
menja, a ništa ne briše. Ako vrsta robe u fajlu nije upisana ili je program ne prepoznaje, postojećem artiklu ostaje njegova.

Ako piše „Uneto ranije, vide ih sve firme“, izaberite firmu gore pa **Dodeli ovoj firmi…** – posle toga te artikle
(ili partnere) vidi samo ona. Oni koji su već u reklamacijama druge firme ostaju zajednički.

![Artikli (šifarnik)](slike/artikli.png)

## 2. Korisnici

Meni **Korisnici**:

![Korisnici](slike/korisnici.png)

**Nov prodavac, redom:** **Novi korisnik…** (1) → izaberite šablon → **Opseg…** (2) → njegova prodavnica.
Zaboravljena lozinka: **Nova lozinka…** (3). Nalog prodavnice: **Prodavci…** (4). Ko više ne radi:
**Aktiviraj / deaktiviraj** (5).

![Novi korisnik: šablon sam uključi prava za radno mesto](slike/novi-korisnik.png)

![Opseg: šta korisnik vidi](slike/opseg.png)

| Dugme | Šta radi |
|---|---|
| **Novi korisnik…** | ime, korisničko ime, lozinka, šablon (radno mesto) |
| **Izmeni…** | ime i prezime, korisničko ime |
| **Prava…** | šablon ili pojedinačna prava („Vrati na šablon“) |
| **Opseg…** | šta korisnik vidi: pravno lice, prodavnica, B2C/B2B – novi opseg **zamenjuje** ili se **dodaje** |
| **Cela firma** | uklanja opseg – korisnik vidi celu firmu |
| **Nova lozinka…** | zaboravljena lozinka |
| **Prodavci…** | imena prodavaca za nalog prodavnice (jedno po redu) |
| **Aktiviraj / deaktiviraj** | korisnik koji više ne radi – ostaje u istoriji |
| **Obriši…** | samo korisnik koji se **nikad nije prijavio** (napravljen greškom) |

**Koji šablon kome:** prodavac → „Prodavac / operater“ + opseg njegove prodavnice; poslovođa →
„Poslovođa prodavnice“ + opseg prodavnice; direktor → „Rukovodilac“ bez opsega; komercijalista →
„Komercijalista“ + opseg B2B; servis/magacin → „Magacin / servis“; knjigovodstvo → „Knjigovodstvo /
kontrola“.

**Nalog prodavnice** (prodavci bez svog naloga): napravite jedan nalog za prodavnicu (šablon
„Prodavac / operater“, opseg te prodavnice), pa **Prodavci…** i upišite imena. Posle prijave program
pita „Ko radi?“ (sa samo jednim upisanim imenom ne pita – bira ga sam), a ime prodavca se upisuje uz reklamaciju i istoriju. Ime bira sam prodavac, bez
lozinke – za odgovornost je sigurniji lični nalog svakog prodavca.

![Prodavci pod nalogom prodavnice](slike/prodavci.png)

Neaktivni korisnici se ne prikazuju – štiklirajte „Prikaži i neaktivne“.

## 3. Podešavanja

- **Opšte:** upozorenje pre roka, najmanja dužina lozinke,
  smanjivanje fotografija, rezolucija video snimaka (Full HD ili HD), automatske kopije, izgled programa.
- **Podaci o snimanju:** mesto, vreme i uređaj ostaju u fotografijama i snimcima, ako ih je telefon upisao. Ko dobije fajl, može da ih vidi.
- **Bezbednost:** promena svoje lozinke, „Zaključaj program sada“, **automatsko zaključavanje** (posle koliko minuta bez rada program
  traži lozinku, od 1 do 120, za sve računare firme) i **evidencija aktivnosti** – ko je šta uradio:
  vreme, korisnik (kod naloga prodavnice i prodavac, npr. „Prodavnica Centar (Marko)“), aktivnost, broj reklamacije i
  kratko objašnjenje (npr. „Primljena → U obradi“). Izaberite period i, po potrebi, jednog korisnika, pa **Prikaži**.
  Dvoklik na red sa brojem otvara reklamaciju. Prikazuje se najviše 1000 zapisa – za više suzite period. Uz server se
  evidencija vidi samo dok je računar povezan. Prijave i odjave se ovde ne prikazuju.
- **Praznici:** zakonski neradni dani za tekuću i sledeću godinu dodaju se sami. U radu bez servera možete dodati i druge neradne dane.
- **Program → Obriši sve probne reklamacije…** (samo administrator, uz vezu sa serverom, do kraja 3. januara 2027): briše sve reklamacije firme i
  vraća brojeve na početak. Server pre toga pravi rezervnu kopiju. Prvo nadogradite sve računare.
- **Zakonska pravila:** samo pregled.

## 4. Rad sa serverom

- **Prostor na serveru:** piše na Podešavanja → Server. Ispod 10 GB dobijate upozorenje, a ispod 3 GB server ne prima nove video snimke. Javite
  se onome ko održava server: potreban je veći disk ili oslobađanje prostora. Pojedinačne rezervne kopije ne brišite ručno, jer novije zavise od starijih.
- **Podešavanja → Server:** uređaji firme u karticama Računari, Veb i Mobilna aplikacija; kod za novi računar („Kopiraj kod“, „Kopiraj poruku“, slanje mejlom).
  Otisak sertifikata recite telefonom.
  Kada server dobije novu IP adresu, na svakom računaru je upišite kao glavnu: **Adrese servera…** (adresa prvo mora biti u sertifikatu servera).
- **Podešavanja → Mejl:** slanje mejla iz programa (za Gmail lozinka za aplikacije).
- Status veze i sinhronizacije je u statusnoj traci. Bez veze program radi samo za pregled, najviše 7 dana. Izuzetak je
  računar prodavnice, na kome mogu da se unose i nove B2C reklamacije (ispod).
- Rezervne kopije u radu sa serverom pravi server.

### Aplikacija za Android (probna verzija)

Radi preko iste adrese kao rad u pregledaču, za Android 9 i noviji.

1. Na telefonu uključite zaključavanje ekrana (otisak prsta ili PIN) i instalirajte fajl aplikacije koji ste dobili.
2. **Podešavanja → Server →** kartica **Mobilna aplikacija → Kod za aplikaciju…** (važi 24 sata, jednom).
3. U aplikaciji upišite adresu servera (npr. `telefon.vasa-firma.rs`), naziv uređaja i kod, pa se prijavite nalogom iz programa.

Lozinka se upisuje jednom u 12 sati. Aplikacija se zaključava posle 2 minuta van upotrebe i otključava otiskom prsta ili PIN-om.
Bez interneta ne radi. B2B unos, izveštaji i ređe radnje su u pregledaču.

### Rad u pregledaču (telefon i računar)

Radi kada je na serveru uključen pristup sa telefona (uputstvo za server, odeljak 10).

1. **Podešavanja → Server →** kartica **Veb → Kod za veb…** (važi 24 sata, jednom). Kod za računar važi samo u programu.
2. Na telefonu ili računaru, u pregledaču, otvorite adresu (npr. `https://telefon.vasa-firma.rs`), upišite naziv uređaja i kod.
3. Zaposleni se prijavljuje svojim nalogom. U meniju pregledača može da izabere **Dodaj na početni ekran**.

- Po svojim pravima radi sa reklamacijama kao u programu: unos (B2C i B2B), slike i dokumenti, ispravke, statusi, odgovori,
  rokovi, dokumenta u PDF-u i izveštaji. Svaka izmena i svaki izvoz izveštaja vide se u evidenciji aktivnosti.
- Ko pokušava da uđe: **Podešavanja → Bezbednost → Evidencija aktivnosti → Prijave i pokušaji**. „(internet)“ uz IP adresu znači
  da je pokušaj stigao spolja, „(lokalna mreža)“ da je iz vaše mreže. Nepoznat **povezan** uređaj odmah opozovite.
- Korisnici, prodavnice, šifarnici i podešavanja su **samo u programu**, da se firmom ne može upravljati preko interneta.
- Izveštaji i dokumenti koji se preuzmu ostaju na tom uređaju. Koristite samo uređaje kojima verujete.
- Unos u pregledaču radi i za prodavnicu koja ima **Računar za unos**; broj daje server. Ako je taj računar bez interneta već
  izdao isti broj, njegova reklamacija se upisuje sa oznakom **A** (npr. P1-125/2026-A), a napomena to objašnjava.
- **Izgubljen telefon ili odlazak zaposlenog:** **Podešavanja → Server → Veb** ili **Mobilna aplikacija → Opozovi izabrani uređaj**.
  Pristup prestaje odmah, a na telefonu nema sačuvanih reklamacija.
- Kada se obrišu podaci pregledača, telefon se odobrava ponovo; staru stavku opozovite.
- Preporuka: telefoni firme, sa uključenim zaključavanjem ekrana. Za lične telefone zaposlenih čeka se odgovor advokata.

### Računar prodavnice (unos bez interneta)

1. **Organizacija** → izaberite prodavnicu → **Računar za unos…** → izaberite računar u toj prodavnici → **Sačuvaj**.
2. Na tom računaru neka se svaki prodavac bar jednom prijavi uz vezu i sačeka da se sinhronizacija završi.

![Računar za unos](slike/racunar-prodavnice.png)

Od tada u programu nove reklamacije za tu prodavnicu unosi **samo taj računar**, sa vezom i bez nje, pa se brojevi ne ponavljaju.
Kada on ne radi, reklamacija može da se unese u pregledaču.
Ostali računari ih vide i vode kao i do sada.

- **Zamena računara:** sačekajte da na starom u statusnoj traci ne piše „NEPOSLATO“, pa odredite novi.
- **Računar se pokvario:** pogledajte poslednju odštampanu potvrdu prodavnice. Odredite novi računar i kao **Sledeći broj**
  upišite broj veći od njenog. Reklamacije koje nisu poslate unesite ponovo sa papirnih potvrda; dobiće nove brojeve, pa
  ih javite kupcima.
- **Server nije primio reklamaciju:** Podešavanja → Server → **Neposlate reklamacije…** Izaberite je i pročitajte razlog.
  Ako je broj zauzet, kliknite **Dodeli novi broj…** i odštampajte novu potvrdu. Stari broj ostaje u napomeni.
- **Ukloni…** koristite samo ako je reklamacija već uneta na drugi način. Brisanje je trajno, a razlog ostaje u evidenciji.
- Dok se ne pošalje, reklamacija postoji samo na tom računaru, zato kupcu uvek odštampajte potvrdu.

## 5. Rezervne kopije i podaci (lokalni režim)

- Podešavanja → **Rezervne kopije:** automatska kopija, **Napravi kopiju sada**, **Proveri izabranu**,
  **Izvezi na spoljni disk…** (bar jednom nedeljno), **Vrati iz izabrane…**.
- **Ključ za oporavak** čuvajte van računara – bez njega se kopija ne otvara na drugom računaru.
- **Podaci firme – izvoz i uvoz:** sve reklamacije, prilozi, šifarnici i korisnici u jednom fajlu
  (fajl nije šifrovan – čuvajte ga kao poverljiv).

## 6. Nadogradnja programa

Podešavanja → **Program** → **Proveri nadogradnju…** (preko interneta) ili **Nadogradi iz ZIP
fajla…**. Program pre nadogradnje sam napravi rezervnu kopiju. Nadogradnju radi samo administrator –
i na računarima prodavaca (prijavite se tamo kao administrator). U radu sa serverom
prvo nadogradite server, pa računare kada stignete: stariji program radi i dalje, a nove vrste robe i
nazive dobija sa servera. Kada postoji noviji program, to piše u statusnoj traci.

## 7. Uputstva i novosti

Meni **Pomoć** svakom korisniku nudi uputstvo za njegovo radno mesto, pa ne morate da ih šaljete. Sva uputstva vidite
samo vi, kao administrator. Ispod uputstava je spisak novosti – pogledajte ga posle svake nadogradnje.

![Pomoć: uputstvo za vaše radno mesto (1) i novosti u programu (2)](slike/pomoc.png)

## 8. Kada nešto ne radi

Dnevnik rada programa je u folderu `Logs` (Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija\Logs`) –
ne sadrži lične podatke kupaca i može se poslati podršci. Ostalo: odeljak „Kada nešto ne radi“ u
`UPUTSTVO.txt`.
