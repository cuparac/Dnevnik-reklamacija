# Dnevnik reklamacija – novosti

## Izmena 58 – 02.01.2027. (verzija 0.9.0)

Menja se samo program na računarima; server može da ostane na izmeni 56. Android važi kada se napravi nova aplikacija.

- **Kontrolna tabla:** kada stigne nova reklamacija, spisak ostaje na mestu do kog ste ga pomerili.
- **Otvorena reklamacija** se posle otključavanja ponovo učita, pa rok i status nisu od juče. Ako je u njoj započeta izmena, ostaje kako
  je bila. Isto važi u Android aplikaciji.
- **Vraćanje oštećene baze iz kopije:** lozinka nalepljena sa razmakom na kraju sada radi, kao i pri prijavi.

## Izmena 57 – 02.01.2027. (verzija 0.9.0)

Menja se samo program na računarima; server može da ostane na izmeni 56. Android važi kada se napravi nova aplikacija.

- **Organizacija:** posle čuvanja ostaje izabrano isto pravno lice, a tek dodato se odmah izabere. Ranije se izbor vraćao na prvo, pa je
  nova prodavnica mogla da se doda pogrešnoj firmi.
- **Kontrolna tabla** se sama osveži kada sa servera stignu promene (npr. reklamacija uneta telefonom) i posle otključavanja.
- **Veoma dugačak dokument:** pregled prikazuje prve strane i piše koliko ih je ukupno. Štampa i PDF i dalje sadrže sve.
- **„Označi sve kao pročitano“ bez veze** javlja grešku jednom, a ne za svako obaveštenje.
- **Nova lozinka** nalepljena sa razmakom na kraju sada radi pri prijavi.
- **Android:** posle otključavanja se ponovo čitaju rokovi i spisak. Ako izaberete previše slika, piše koliko ih nije dodato.

## Izmena 56 – 02.01.2027. (verzija 0.9.0)

Nadogradite server, pa računare. Ova izmena sadrži i sve iz ranijih izmena.

- **Dokumenti:** opis sa mnogo kratkih redova (npr. spisak jedan ispod drugog) nastavlja se na sledećoj strani. Ranije takav dokument
  nije mogao da se napravi.
- **Dodela zajedničkih artikala i partnera firmi** više ne zadržava čuvanje reklamacije koja se u isto vreme unosi.
- **Uvoz iz Excela:** ako fajl ne može da se pročita (npr. izvađen USB), program to jasno kaže.

## Izmena 55 – 02.01.2027. (verzija 0.9.0)

Nadogradite server, pa računare. Ova izmena sadrži i sve iz ranijih izmena.

- **Unos i podešavanja:** prodavnica više ne može da ostane bez naziva. Početna lozinka novog korisnika upisuje se dva puta. Pogrešna
  trenutna lozinka pri promeni lozinke broji se kao pri prijavi: posle pet pogrešnih nalog se zaključava na 15 minuta.
- **Fajl koji ne može da se pročita** (npr. izvađen USB): program to jasno kaže, a ostali izabrani fajlovi se dodaju.
- **Poslovni partneri:** kada ih je više od 1.000, piše da su prikazani samo prvi i da za ostale treba upisati naziv ili PIB.
- **Telefon i pregledač:** spiskovi „Istekao rok“ i „Rok uskoro“ počinju od najhitnije reklamacije, pa je i „Prvo uradite“ u Android
  aplikaciji uvek tačno.
- **Ponovna prijava:** pitanje za prijavu na server čeka da zatvorite otvoren prozor, pa ne prekida započet unos.
- **Dva korisnika u isto vreme:** ako upišu isto, drugi dobija jasnu poruku da osveži prikaz i pokuša ponovo. Zajednički artikli i
  partneri ne mogu da se u isto vreme dodele dvema firmama.
- **Server:** upozorenje o isteku sertifikata ostaje dok se server posle obnove ne pokrene ponovo, a javlja se i pre isteka sertifikata
  firme. Pun disk više ne zaustavlja obradu snimaka. Nadogradnja prekinuta nestankom struje ne sprečava sledeću.
- **Ostalo:** uklonjeni prilozi se ne preuzimaju na računare, a veoma duga napomena u dokumentu nastavlja se na sledećoj strani.

## Izmena 54 – 02.01.2027. (verzija 0.9.0)

Nadogradite server; računari mogu da ostanu na izmeni 53.

- **Mnogo serijskih brojeva u pregledaču:** uz artikal sada može da se upiše do 2.000 znakova, kao u programu (bilo je 500). Artikal sa
  dugim spiskom, unet na računaru, sada može da se menja i u pregledaču. U Android aplikaciji važi kada se napravi nova aplikacija.

## Izmena 53 – 02.01.2027. (verzija 0.9.0)

Menja se samo program na računarima; server može da ostane na izmeni 52.

- **Oštećeno podešavanje servera:** poruka sada kaže i da posle ponovnog povezivanja računar treba izabrati u **Organizacija → Računar za unos**.

## Izmena 52 – 02.01.2027. (verzija 0.9.0)

Nadogradite server, pa računare. Ova izmena sadrži i sve iz ranijih izmena.

- **Nestanak struje:** podešavanje veze sa serverom se na računaru upisuje tako da nestanak struje ne može da ga isprazni. Ako je fajl
  ipak oštećen, program to jasno kaže i objašnjava šta treba uraditi.
- **Dokumenta i izveštaji na ćirilici:** broj reklamacije i naziv robe štampaju se tačno kako su upisani (npr. „NS 1/2026“, „Bosch“).
  Ko koristi latinicu, neće primetiti razliku.

## Izmena 51 – 02.01.2027. (verzija 0.9.0)

Nadogradite računare; server može da ostane na izmeni 50. Ova izmena sadrži i sve iz ranijih izmena.

- **Nestanak mreže tokom čuvanja:** reklamacija ostaje na računaru prodavnice i šalje se sama kada se veza vrati, kao i do sada, ali sada
  za svaku vrstu prekida. Ranije je program nekad javio da radnja nije izvršena, pa je ponovnim unosom mogla da nastane ista
  reklamacija dva puta.
- **Pretraga bez veze sa serverom:** velika i mala slova č, ć, š, ž i đ se više ne razlikuju (npr. „šporet“ nalazi „Šporet“).

## Izmena 50 – 02.01.2027. (verzija 0.9.0)

Dovoljno je nadograditi server; računari mogu da ostanu na izmeni 48. Ova izmena sadrži i sve iz izmene 49.

- **Opseg korisnika:** administrator više ne može sam sebi da promeni opseg. Ranije je jednim pogrešnim izborom mogao da ostane bez
  pristupa korisnicima i podešavanjima firme.
- **Numeracija na prelazu godine:** kada se godišnja numeracija uključi pošto nova godina već ima reklamacije, brojevi se nastavljaju
  posle dodeljenih. Ranije je unos mogao da bude odbijen.
- **Naknadno poslata reklamacija iz prošle godine** (unos bez veze, bez godišnje numeracije): njen broj se više ne dodeljuje ponovo.

## Izmena 49 – 02.01.2027. (verzija 0.9.0)

Dovoljno je nadograditi server; računari mogu da ostanu na izmeni 48.

- **Vraćanje rezervne kopije na serveru:** može da se vrati i kopija napravljena pre nadogradnje koja je promenila bazu, i na novom
  računaru sa novijom verzijom servera. Ranije je vraćanje takve kopije moglo da stane, ili server posle toga nije mogao da se pokrene.

## Izmena 48 – 02.01.2027. (verzija 0.9.0)

Nadogradite računare; server može da ostane na izmeni 46. Ova izmena sadrži i sve iz ranijih izmena.

- **Uvoz artikala i partnera iz Excela:** čitaju se svi redovi i kada je program koji je napravio fajl upisao pogrešnu veličinu tabele.
  Ranije je deo redova mogao da bude preskočen bez upozorenja. Ako ste već uvozili, uporedite broj artikala i partnera sa fajlom; isti
  fajl može ponovo da se uveze.
- **Uvoz partnera:** matični broj koji počinje nulom (npr. 07123456) više se ne gubi kada ga Excel sačuva bez nule.

## Izmena 47 – 02.01.2027. (verzija 0.9.0)

Nadogradite računare; server može da ostane na izmeni 46. Ova izmena sadrži i sve iz ranijih izmena.

- **Izveštaji i evidencija aktivnosti:** period „Ova godina“ ili „Ovaj mesec“ uvek ide do današnjeg dana, i kada program danima ostane
  otvoren. Ranije se završavao danom kada je program pokrenut. Datumi koje sami upišete ostaju.
- **Spisak reklamacija:** oznake „uskoro“, „DANAS“ i „ISTEKAO“ uvek se računaju prema današnjem danu.
- **Promena prodavnice, firme ili B2C/B2B** vraća spisak na prvu stranu. Ranije je mogao da izgleda prazno.

## Izmena 46 – 02.01.2027. (verzija 0.9.0)

Dovoljno je nadograditi server; računari mogu da ostanu na izmeni 43 (bez veze sa serverom prikazuju vreme po starom).

- **Interni list:** vreme izdavanja potvrde o prijemu sada je po našem vremenu. Ranije je pisao sat manje zimi, a dva leti. Isto važi za
  datum potvrde u izveštaju „Evidencija reklamacija“.
- **Uvoz podataka firme i prebacivanje firme na server:** podsetnici za rokove se prave odmah posle uvoza.

## Izmena 45 – 02.01.2027. (verzija 0.9.0)

Dovoljno je nadograditi server; računari mogu da ostanu na izmeni 43.

- **Zamena računara prodavnice na početku godine:** kada brojevi svake godine kreću od početka, upisani „Sledeći broj“ sada važi za novu
  godinu i kada na server još nije stigla nijedna reklamacija iz nje. Ranije je mogao da bude odbijen ili zanemaren.
- **Isključivanje „Numeracija počinje od početka svake godine“:** brojevi se nastavljaju posle najvećeg ikada dodeljenog, pa se brojevi iz
  ranijih godina ne ponavljaju.

## Izmena 44 – 02.01.2027. (verzija 0.9.0)

Dovoljno je nadograditi server; računari mogu da ostanu na izmeni 43.

- **Sinhronizacija više ne staje** kada je u ranijoj reklamaciji izabran artikal koji je u šifarnik dodat kasnije, npr. posle većeg uvoza
  iz Excela. Zbog toga računar na kome se neko prijavljuje prvi put nije mogao da završi preuzimanje podataka ni da unese reklamaciju.
  Računari koji su stali nastavljaju sami posle nadogradnje servera.

## Izmena 43 – 02.01.2027. (verzija 0.9.0)

Ispravke posle desetog pregleda. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmene 42.

- **Čeka se realizacija** može da se izabere tek kada je odluka doneta.
- **Posle prihvatanja:** dok je status „Čeka se realizacija“ ili „Realizovana“, odgovor ne može da se promeni u „Odbijena“. Ako dogovoreno
  nije moguće, izaberite „Delimično prihvaćena“ i predložite drugo rešenje.
- **Produži rok…** pre čuvanja pokazuje novi rok i traži potvrdu, jer posle ne može da se menja. Rok ne može da bude pre prijema reklamacije.
- **Odgovor…:** datum kada je kupac primio odgovor ne može da bude posle njegovog izjašnjenja.

## Izmena 42 – 02.01.2027. (verzija 0.9.0)

Ispravke posle devetog pregleda, redom kojim se reklamacija vodi po uputstvu. Nadogradite server, pa računare. Ova izmena sadrži i sve iz
izmena od 35 do 41.

- **Odluku donosi samo ko ima to pravo:** i kroz „Odgovor…“, kao i kroz status. Prodavac može da upiše odgovor sa odlukom koja je već
  doneta. Ako u prodavnici nema ko da odlučuje, administrator zaposlenom dodaje pravo „Odluka“.
- **Kupac nije saglasan:** iz odluke može da se vrati na „Čeka se izjašnjenje potrošača“, izmeni odgovor i izabere nova odluka. Status i
  odluka u odgovoru više ne mogu da budu različiti dok je status jedna od odluka.
- **Odgovor kupcu** se štampa tek kada je popunjen „Odgovor…“, da ne izostane obrazloženje.
- **Odbijena reklamacija** na koju je odgovoreno više se ne prikazuje kao da joj je istekao rok za rešavanje.
- **Veleprodaja:** produženje roka se prati i kada rok nije ugovoren.

## Izmena 41 – 02.01.2027. (verzija 0.9.0)

Ispravke posle osmog pregleda celog programa. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmena od 35 do 40.

- **Delimično prihvaćena:** kada se odluka upiše kroz „Promeni status…“, prozor „Odgovor…“ se ponovo otvara, a odluka se vidi u evidenciji,
  izveštajima i na odgovoru kupcu.
- **Status i odgovor se slažu:** ako je u odgovoru kupcu upisana jedna odluka, status ne može da upiše drugu. Prvo se menja odgovor.
- **Nov predlog traži novu saglasnost:** kada se promeni odluka ili predlog, ranije izjašnjenje kupca više ne važi. Ostaje zapisano u istoriji.
- **Zatvaranje:** reklamacija kupca koja nije odbijena zatvara se tek kada je upisano „Rešeno…“, jer zakon traži datum i način rešavanja.

## Izmena 40 – 02.01.2027. (verzija 0.9.0)

Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmena od 35 do 39.

- **Roba kupljena pre 2. avgusta 2026:** advokat je odgovorio da za nju i dalje važe prava iz ranijeg zakona. Ako od kupovine nije prošlo
  šest meseci, program sada jasno kaže da kupac može odmah da bira zamenu, umanjenje cene ili raskid, a da je za popravku potrebna
  njegova izričita saglasnost. Prijem i obrada reklamacije idu po novom zakonu, kao i do sada.

## Izmena 39 – 02.01.2027. (verzija 0.9.0)

Ispravke posle sedmog pregleda celog programa. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmena 35, 36, 37 i 38.

- **Rok za rešavanje:** dok se kupac ne izjasni o odgovoru, program odmah računa 3 dana zastoja. Ranije je rok mogao da se prikaže kao
  istekao do 3 dana pre vremena. Ako se kupac izjasni ranije, rok se sam skraćuje.
- Ako se kupac izjasni posle isteka 3 dana, rok se više ne pomera do dana kada se javio.

## Izmena 38 – 02.01.2027. (verzija 0.9.0)

Ispravke posle šestog pregleda celog programa. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmena 35, 36 i 37.

- **Unos bez veze:** program odmah javlja ako je neki podatak predugačak (na primer telefon duži od 50 znakova) ili je cena prevelika, i kaže
  koje je polje. Ranije je takva reklamacija uneta bez veze ostajala na računaru, jer je server nije primao.
- Ista jasna poruka stiže i za partnere, prodavnice i ispravke podataka, umesto „Greška na serveru“.
- **Sinhronizacija:** jedan prilog koji server ne može da otvori više ne zaustavlja preuzimanje ostalih.

## Izmena 37 – 02.01.2027. (verzija 0.9.0)

Ispravke posle petog pregleda celog programa. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmena 35 i 36.

- **Izveštaji u Excel-u:** izveštaj se pravi i kada u nekom opisu ima nevidljivih znakova, na primer nalepljenih iz drugog programa. Ranije je
  zbog jednog takvog opisa ceo izveštaj javljao grešku.
- Tekst koji počinje znakom „=“ u Excel-u ostaje običan tekst.

## Izmena 36 – 02.01.2027. (verzija 0.9.0)

Ispravke posle četvrtog pregleda celog programa. Nadogradite server, pa računare. Ova izmena sadrži i sve iz izmene 35.

- **Uvoz artikala iz Excel-a:** kada vrsta robe u fajlu nije upisana ili je program ne prepoznaje, postojećem artiklu ostaje njegova vrsta.
  Ranije je postajala „Ostala roba“. Nov artikal i dalje dobija „Ostala roba“.
- **Pretraga artikala:** artikal sa tačno upisanom šifrom je uvek prvi, i kada ima više od hiljadu sličnih.

## Izmena 35 – 02.01.2027. (verzija 0.9.0)

Ispravke posle trećeg pregleda celog programa. Nadogradite i server i računare.

- **Cena sa tačkom:** „12.500“ je sada dvanaest hiljada i petsto dinara, u programu, u pregledaču i na telefonu. Ranije se bez zareza
  čitalo kao 12,50. Kod količine „1.500“ i dalje znači jedan i po.
- **Mnogo serijskih brojeva:** potvrda i ostali dokumenti se prave i kada artikal ima stotinu serijskih brojeva; spisak se nastavlja na
  sledećoj strani.
- **Windows ne može da otključa ključ programa** (na primer posle nasilne promene Windows lozinke): program sada to objasni i ponudi
  ponovno povezivanje novim kodom računara, a u radu bez servera traži ključ za oporavak. Ništa se pri tome ne briše.
- **Mejl:** nova lozinka za mejl može da se sačuva preko stare. Ranije je program javljao grešku.

## Izmena 34 – 02.01.2027. (verzija 0.9.0)

Ispravke posle drugog pregleda celog programa. Nadogradite i server i računare.

- **Zaključavanje:** ako administrator ukloni prodavca koji na tom računaru radi, program se posle lozinke normalno otključa i pita ko radi.
  Ranije je mogao da ostane prazan.
- **Dve osobe na istoj reklamaciji:** ko ima otvoren stari prikaz više ne može da prepiše tuđ odgovor, izjašnjenje kupca, produženje roka,
  rešavanje ili slanje na pregled. Dobija poruku da osveži prikaz.
- **Ponovno slanje sa telefona:** ako je reklamacija sačuvana već pri prvom slanju, a veza se prekinula, telefon sada upozori da kasnije
  izmene i slike nisu upisane.
- **Nova B2B reklamacija:** poslovni partner mora da se izabere. Ranije je prvi sa spiska bio unapred izabran. Na spisku su sada svi partneri.
- **Sertifikat servera:** administrator dobija upozorenje 60 dana pre isteka.
- **Izveštaj po prodavnici:** preimenovana prodavnica je jedan red sa sadašnjim nazivom, a dve sa istim nazivom se prikazuju odvojeno.
- Obaveštenje o produženju roka za firme više ne pominje potrošača.

## Izmena 33 – 02.01.2027. (verzija 0.9.0)

Nadogradite i server i računare. Ova izmena sadrži i sve iz izmena 31 i 32.

- **Obriši prodavnicu…:** prodavnica koja je imala računar za unos ne može da se obriše, nego se isključuje. Na tom računaru mogu biti
  reklamacije koje još nisu poslate.
- Prodavnica može da se obriše kada korisniku promenite opseg, a poruka sada kaže kom korisniku treba da ga promenite.

## Izmena 32 – 02.01.2027. (verzija 0.9.0)

Nadogradite i server i računare. Ova izmena sadrži i sve iz izmene 31.

- **Obriši prodavnicu…** (Organizacija): administrator može da obriše prodavnicu koja nema nijednu reklamaciju, na primer unetu greškom.
  Prodavnica sa reklamacijama se i dalje samo isključuje.
- **Nova lozinka…** (Korisnici): program sada potvrdi da je lozinka postavljena.

## Izmena 31 – 02.01.2027. (verzija 0.9.0)

Ispravke posle pregleda celog programa. Nadogradite i server i računare.

- **Prekid interneta pri čuvanju:** ako veza pukne dok odgovor servera stiže, program sada zna da je reklamacija možda već sačuvana i ne
  javlja da nije. Ranije je prodavac mogao da je unese dva puta.
- **Dve osobe na istoj reklamaciji:** ako je sačuvaju u istom trenutku, druga dobija poruku da osveži prikaz. Ranije je jedna izmena mogla
  da se izgubi.
- **Nova lozinka** odjavljuje korisnika sa svih uređaja. Ko sam promeni svoju lozinku ostaje prijavljen na uređaju na kojem radi.
- **Završena reklamacija:** prilozi ne mogu da se dodaju ni uklone ni kada je na ekranu još otvorena. Štampa dokumenata i dalje radi.
- **Rezervne kopije servera:** administrator dobija upozorenje ako kopija kasni ili provera nađe grešku.
- **Prijava:** sa uređaja koji nije odobren više ne može da se zaključa tuđ nalog, a broje se i istovremeni pogrešni pokušaji.
- Posle ponoći program više ne odbija današnji datum kada robu šaljete na pregled.
- Znakovi % i _ u pretrazi traže se baš kao takvi.
- Server sam briše sadržaj priloga čije čuvanje nije uspelo, posle sedam dana i tek posle uspešne rezervne kopije.

## Izmena 30 – 01.01.2027. (verzija 0.9.0)

Program je ponovo upoređen sa Zakonom o zaštiti potrošača. Ovo važi za reklamacije kupaca, osim provere datuma, koja važi i za firme.

- **Zatvaranje:** reklamacija ne može da se zatvori dok nije upisan odgovor kupcu, ni kada je odbijena.
- **Rešeno…:** program upozorava ako nije upisan odgovor ili saglasnost kupca sa predlogom. Saglasnost uzmite pre popravke ili zamene.
- **„Rešeno odmah pri prijemu“** može samo kada kupac dođe lično. Za reklamaciju primljenu telefonom, mejlom ili pisano izdaju se
  potvrda i odgovor.
- **Popravka ili zamena nije moguća:** to nije razlog da se cela reklamacija odbije. Izaberite **Delimično prihvaćena** i predložite
  umanjenje cene ili raskid ugovora.
- **Produži rok…:** datum saglasnosti kupca mora da bude pre isteka roka.
- **Roba kupljena pre 2. avgusta 2026:** ako od kupovine nije prošlo šest meseci, program podseća da je kupac po ranijem zakonu imao širi
  izbor. Koji zakon tada važi pitali smo advokata.
- **Datumi** odgovora, izjašnjenja i rešavanja ne mogu da budu pre prijema reklamacije ni u budućnosti.
- Nadogradite i server i računare.

## Izmena 29 – 29.12.2026. (verzija 0.9.0)

- **Važna ispravka:** u izmenama 27 i 28 program se nije sam zaključavao posle neaktivnosti, radilo je samo dugme „Zaključaj program
  sada“. Sada ponovo radi.
- **Automatsko zaključavanje:** administrator na **Podešavanja → Bezbednost** upisuje posle koliko minuta bez rada program traži lozinku
  (od 1 do 120). Ranije je to bilo na kartici Opšte i važilo je tek od sledeće prijave. Sada važi odmah, a na ostalim računarima posle
  njihove sledeće sinhronizacije. U pregledaču je i dalje 10 minuta.
- Izabrano vreme sada važi i kada računar radi bez veze sa serverom. Ranije je tada uvek bilo 10 minuta.
- **Brisanje probnih reklamacija** moguće je do kraja 3. januara 2027, jer je prvi radni dan 4. januar. Brišu se sve reklamacije, i prave,
  zato do brisanja ne unosite prave. Za ovaj novi rok treba nadograditi i server.

## Izmena 28 – 29.12.2026. (verzija 0.9.0)

- **Poruka „Roba je u servisu / na pregledu“:** kupcu sada piše do kog datuma dobija odgovor, a kada je reklamacija prihvaćena, do kada će biti
  rešena. Datum program uzima iz rokova reklamacije. Ako je rok za odgovor istekao, program vas na to upozori.
- Umesto „roba se šalje u servis“ piše „roba se šalje na pregled“, jer popravka počinje tek uz saglasnost kupca.
- Kod poruke „Nije prihvaćena, roba ide u servis“ program upozorava da se reklamacija ne odbija dok pregled ne pokaže uzrok.
- Za poruke u pregledaču nadogradite server, a za poruke u programu računare.

## Izmena 27 – 29.12.2026. (verzija 0.9.0)

- **Zaključavanje sakriva sve prozore:** ranije je otvorena reklamacija ostajala vidljiva i kada program traži lozinku. Posle otključavanja
  sve je kao pre, i ono što ste upisali a niste sačuvali.
- **Pomoć pri odgovoru:** u prozoru **Odgovor…** birate gotovo obrazloženje i gotov predlog, pa ne morate da kucate. Kada izaberete
  „prihvata se“, predlog prema zahtevu kupca i rok upišu se sami. Tekst možete da menjate, a mesto označeno crtama morate da dopunite.
  Birajte samo ono što je pregledom zaista utvrđeno.
- **Produženje roka po zakonu:** nova poruka kupcu **Produženje roka** navodi razlog i novi rok i traži saglasnost. Poruka „Roba je u servisu“
  ne produžava rok i program sada na to upozorava. Kada se kupac saglasi, upišite to u **Produži rok…** Moguće je samo jednom.
- Za pregledač nadogradite server, a za program računare.

## Izmena 26 – 29.12.2026. (verzija 0.9.0)

- **Telo za vansudsko rešavanje u poruci kupcu:** piše jasnije („Spor možete rešiti vansudski. Telo za vansudsko rešavanje: …“). Izbor tela
  je dostupan samo za poruke o odbijanju i delimičnom prihvatanju, jer se samo u njima navodi.
- Na kraju poruke program upiše naziv firme, a prodavnica i broj telefona se više ne navode.
- Za poruke u pregledaču nadogradite server, a za poruke u programu računare.

## Izmena 25 – 28.12.2026. (verzija 0.9.0)

- **Verzija programa u spisku računara** (Podešavanja → Server → Računari) sada se osvežava čim se nadograđeni računar poveže. Ranije je
  ostajala ona od dana kada je računar odobren. Uz verziju piše i izmena, za računare od izmene 25.
- **Poruka kupcu (SMS) ima sve što zakon traži u odgovoru** (čl. 63 Zakona o zaštiti potrošača): odluku o zahtevu kupca, obrazloženje ili
  predlog, obavezu da se izjasni u roku od 3 dana i šta sledi ako to ne uradi, zastoj roka, a kod odbijanja i vansudsko rešavanje spora.
  Program upozorava kada predlog ili obrazloženje nisu upisani. Poruke za firme (B2B) to ne sadrže.
- **Telo za vansudsko rešavanje prema gradu:** kod odbijanja i delimičnog prihvatanja poruka navodi telo u mestu kupca, a odgovor kao dokument
  sva tela u tom mestu. U novoj reklamaciji **Mesto** se bira sa spiska ili upisuje ručno; program prepoznaje i „Nis“, „НИШ“ i „Novi Beograd“.
  Ako je mesto prazno ili u njemu nema tela, uzima se mesto prodavnice. U prozoru poruke telo možete da promenite. Kupac po zakonu može da
  izabere bilo koje telo, pa uvek stoji i adresa cele liste. U programu je 36 tela sa liste ministarstva, stanje 28.12.2026.
- **Ispravljena adresa zvanične liste tela:** ministarstvo ju je premestilo, a stara više ne radi. Ponovo odštampajte **Obaveštenje za
  prodavnicu…** (Izveštaji), jer na ranije odštampanom stoji stara adresa.
- Poruka zato obično ima dva ili tri SMS-a, a kupcu stiže kao jedna. Broj SMS-ova se vidi i u pregledaču, a za više od tri piše da je
  skratite. I dalje izdajte odgovor kao dokument.
- Poruke u programu se menjaju kada se nadogradi računar, a u pregledaču kada se nadogradi server.
- Za tačnu verziju dovoljno je nadograditi server. Broj izmene se vidi kada se nadograde i računari.

## Izmena 24 – 28.12.2026. (verzija 0.9.0)

- **Podaci o snimanju ostaju u fotografijama i video snimcima:** mesto, datum, vreme i uređaj se više ne brišu pri smanjivanju. Važi za
  nove priloge dodate u programu i u pregledaču, i samo za podatke koje je telefon upisao i poslao. Ako mesto nedostaje, na telefonu uključite
  lokaciju za kameru.
- **HEIC slike (iPhone i noviji telefoni) postaju JPG:** server ih pretvori čim se dodaju, iz programa ili pregledača, pa se vide na svakom
  računaru i telefonu. Podaci o snimanju ostaju. Ranije dodate HEIC slike se ne menjaju. U radu bez servera HEIC ostaje kakav jeste.
- Nadogradite server, pa računare. Ako server još nije na izmeni 23, možete odmah na 24.

## Izmena 23 – 28.12.2026. (verzija 0.9.0)

- **Poruka kupcu (SMS):** u otvorenoj reklamaciji kliknite **Poruka kupcu…** Program sastavi tekst: prihvaćena, delimično prihvaćena, nije
  prihvaćena, nije prihvaćena pa roba ide u servis, ili roba je u servisu. Tekst možete da izmenite. Poruku šaljete vi: na računaru kopirajte
  tekst, a u pregledaču na telefonu dugme **Otvori u porukama** upiše i broj i tekst. **Upiši da je poslata** je beleži u istoriju.
- Poruka je samo obaveštenje. Odgovor na reklamaciju se i dalje izdaje kao dokument.
- **Video snimak kao prilog:** sa telefona (**Snimi video** ili **Izaberi slike i snimke**) i sa računara (**Dodaj prilog…**). Dužina nije
  ograničena, sve dok na serveru ima mesta. Server snimak smanji, pa se među prilozima pojavi tek kada je gotov. U pregledaču se pušta
  odmah, a u programu se preuzima i otvara u drugom programu.
- **Rezolucija snimaka:** administrator bira Full HD (1080p) ili HD (720p) u Podešavanja → Opšte. Minut zauzima najviše oko 31 MB u Full HD,
  odnosno 16 MB u HD. Izbor važi za nove snimke.
- **Malo prostora na serveru:** kada na disku servera ostane manje od 10 GB, administrator dobija poruku u programu i u pregledaču. Ispod 3 GB
  server ne prima nove snimke, a reklamacije se i dalje čuvaju. Slobodan prostor piše na kartici Podešavanja → Server.
- **Glavna adresa servera može da se promeni:** Podešavanja → Server → **Adrese servera…** (administrator, na svakom računaru). Stara adresa
  ostaje kao rezervna.
- **Praznici:** ako je na serveru starije izdanje, program to sada napiše umesto prazne liste. Isto piše i na kartici Server.
- Nadogradite server, pa računare. Nadogradnja servera ovog puta traje duže, jer preuzima i alat za smanjivanje snimaka. Android aplikacija još nema poruku kupcu i slanje video snimka.

## Izmena 22 – 27.12.2026. (verzija 0.9.0)

- **Brojevi posle brisanja probnih reklamacija:** kreću iznova i kada je program u prodavnici bio otvoren tokom brisanja. Ranije je prva
  sledeća reklamacija mogla da nastavi stari niz.
- Dovoljno je nadograditi računare. Server može da ostane na izmeni 21.

## Izmena 21 – 27.12.2026. (verzija 0.9.0)

- **Brisanje probnih reklamacija:** Podešavanja → Program → **Obriši sve probne reklamacije…** Vidi ga samo administrator firme, dok je
  računar povezan sa serverom. Brišu se sve reklamacije sa prilozima i podacima potrošača, a brojevi kreću iznova. Firma, prodavnice,
  korisnici, artikli, partneri i uređaji ostaju. Server pre toga pravi rezervnu kopiju. Traže se upisana reč i vaša lozinka.
  **Od 1. januara 2027. dugme nestaje** (rok je pomeren u izmeni 29), da se prave reklamacije ne bi mogle obrisati.
- **Praznici se dodaju sami:** zakonski neradni dani za tekuću i sledeću godinu. Rok za potrošača koji ističe na praznik pomera se na prvi
  naredni radni dan, pa se rokovi otvorenih reklamacija mogu promeniti.
- **Posle vraćanja rezervne kopije servera** računari sami preuzimaju podatke iz te kopije.
- Prvo nadogradite server, pa sve računare, i tek onda obrišite probne reklamacije.

## Izmena 20 – 27.12.2026.

- **Logo na dokumentima popunjava svoje mesto:** prazne ivice oko logotipa se same iseku, a širok logo dobija više mesta. Važi za sve
  dokumente i izveštaje. Logo koji ste već ubacili ne treba ponovo birati.
- U prozoru pravnog lica logo se sada i vidi. Ako je slika previše sitna za štampu, program to napiše.
- **Velike PNG fotografije se smanjuju** pri dodavanju, kao i do sada JPEG, i čuvaju se kao .jpg. Zauzimaju mnogo manje mesta.
- Snimci ekrana ostaju kakvi jesu, da tekst ostane oštar. Prilozi koji su već u programu se ne menjaju.
- Nadogradite računare. Server nadogradite ako dokumente pravite i u pregledaču ili aplikaciji, da logo i tamo bude isti.

## Izmena 19 – 27.12.2026.

- **Slike, PDF, Word i Excel se vide u programu:** otvorite reklamaciju, kartica **Prilozi**. Izabrani prilog se odmah prikazuje pored liste.
  Dugmad **+** i **−** uvećavaju, a strelice listaju strane PDF-a i listove Excel-a. Dvoklik ili **Prikaži veće** daje prikaz na većem prostoru.
- I pri unosu nove reklamacije dodati fajl može da se pogleda: dvoklik ili **Pregledaj**.
- Word (.docx) i Excel (.xlsx) prikazuju sadržaj, a raspored može malo da se razlikuje. Pravi izgled daje dugme
  **Otvori u drugom programu** (ranije „Otvori“). Tako se otvaraju i stari .doc i .xls fajlovi i HEIC slike sa iPhone-a.
- Da iPhone šalje slike koje svi vide: Podešavanja → Kamera → Formati → **Najkompatibilnije**.
- Dovoljno je nadograditi računar. Server ne mora.

## Izmena 18 – 27.12.2026.

- **Aplikacija za Android, prva probna verzija:** Podešavanja → Server → kartica **Mobilna aplikacija → Kod za aplikaciju…**
  U aplikaciji se radi sa spiskom i detaljima reklamacija, unosi se nova reklamacija potrošača sa slikama, menja status, upisuju
  odgovor i napomena, i prave potvrda o prijemu i odgovor. Zaključava se otiskom prsta ili PIN-om telefona.
- Instalira se iz fajla koji daje administrator, za Android 9 i noviji. Ostali telefoni i dalje koriste rad u pregledaču.
- Za ovo treba nadograditi server i računar administratora.

## Izmena 17 – 27.12.2026.

- **Ko se i odakle prijavljuje:** Podešavanja → Bezbednost → Evidencija aktivnosti, izbor **Prijave i pokušaji**. Vide se
  uspešne prijave, pogrešne lozinke i imena, pogrešni kodovi i novi uređaji, sa **IP adresom** i nazivom uređaja. Vidi samo
  administrator. Beleži se od ove izmene i čuva 90 dana.
- **Proveri evidenciju aktivnosti** (Podešavanja → Bezbednost) sada radi i kada je program povezan sa serverom. Ranije je
  javljao da je server starija verzija, iako nije. Potrebno je nadograditi i server i računar administratora.

## Izmena 16 – 27.12.2026.

- **U pregledaču sada može skoro sve kao u programu**, na računaru i telefonu, po pravima vašeg naloga:
  - **B2B reklamacije:** unos, izbor poslovnog partnera i unos novog partnera;
  - **dokumenti:** uz slike možete da dodate PDF, Word, Excel i druge dokumente (do 15 MB), da ih otvorite ili uklonite uz razlog;
  - **ispravke:** opis, račun, napomena i artikli (izmena, dodavanje, brisanje uz razlog);
  - **radnje:** slanje robe na pregled i povratak, izjašnjenje potrošača, produženje roka i rešavanje;
  - **svi dokumenti u PDF-u**, i interni list;
  - **izveštaji** na ekranu, u PDF-u i u Excel-u, za prodavnice koje izaberete.
- Korisnici, prodavnice, šifarnici i podešavanja ostaju samo u programu, radi bezbednosti.
- Ispravljeno: prvi PDF posle pokretanja servera ponekad nije uspevao ako ga dva korisnika prave u istom trenutku.
- Ispravljeno: na telefonu su polja za datum izlazila iz okvira.
- Dok se server nadograđuje, stranica na telefonu kratko sačeka umesto da javi grešku. Zapisi servera su kraći i bez podataka o posetiocima.
- Za ovo treba nadograditi server. Stariji programi rade i dalje.

## Izmena 15 – 27.12.2026.

- **Nova reklamacija u pregledaču**, na telefonu i računaru: isti podaci kao u programu, sa slikama. Korisno i kada računar
  prodavnice ne radi. Potreban je internet.
- **Slike sa telefona:** reklamaciju unesete na računaru, a slike dodate telefonom – otvorite je i dodirnite **Slikaj** ili
  **Izaberi slike**. Slike se pre slanja smanje, a podaci o mestu snimanja se ne šalju. Posle sinhronizacije su i u programu.
- **Potvrda o prijemu i odgovor kupcu** mogu da se naprave i otvore kao PDF u pregledaču.
- **Brojevi:** reklamacija iz pregledača dobija sledeći broj sa servera, i za prodavnicu koja ima svoj računar za unos. Ako je taj
  računar bez interneta već izdao isti broj, njegova reklamacija dobija oznaku **A** (npr. P1-125/2026-A), a u napomeni piše zašto.
- Za ovo treba nadograditi server. Stariji programi rade i dalje.

## Izmena 14 – 27.12.2026.

- **Uređaji firme** su sada na samoj kartici Podešavanja → Server (samo administrator), u tri grupe: **Računari**, **Veb**
  i **Mobilna aplikacija** (u pripremi). Uz naziv grupe piše koliko je uređaja aktivno.
- **Rad u pregledaču i na računaru:** stranica za telefon sada ima i raspored za veliki ekran – spisak kao tabela, a
  reklamacija u dve kolone. Na telefonu izgleda kao i do sada.
- **Posebni kodovi:** kod za računar važi samo u programu, a kod za veb samo u pregledaču. Uz kod za veb piše i adresa
  koju treba otvoriti.
- **Nazivi:** upiše se samo npr. „Prodavnica 1“, a program dodaje „Računar –“ ili „Veb –“. Ako naziv već postoji u istoj
  grupi, dobija broj. U koloni Sistem piše da li se u pregledaču radi na telefonu ili računaru.
- Svako na svom uređaju vidi samo naziv tog uređaja.
- Telefoni odobreni ranije sami prelaze u grupu Veb i ne odobravaju se ponovo. Prvo treba nadograditi server.

## Izmena 13 – 26.12.2026.

- **Reklamacije na telefonu:** u pregledaču telefona (Android i iPhone) vidite spisak i pretragu, rokove, detalje, slike i
  istoriju, menjate status, upisujete odgovor i odluku i dodajete napomenu. Isti nalog i ista prava kao na računaru.
- Telefon jednom odobrava administrator, istim kodom kao za novi računar. Izgubljen telefon se opoziva u spisku računara.
- Na telefonu se ne čuvaju podaci reklamacija; posle 10 minuta neaktivnosti traži se ponovna prijava.
- Nove reklamacije, štampa i rad bez interneta ostaju na računaru.
- Radi samo ako administrator uključi pristup sa telefona na serveru. Za ovo treba nadograditi server.

## Izmena 12 – 24.12.2026.

- **Izveštaji za izabrane prodavnice:** dugme „Prodavnice…“ – sve su štiklirane, a izbacite one koje ne želite. U
  izveštaju piše koje su prodavnice uključene. Svako vidi samo svoje prodavnice.
- **Reklamacije po artiklu:** uz broj reklamacija sada piše koliko je prihvaćeno, delimično prihvaćeno i odbijeno i koliki
  je udeo opravdanih.
- **Evidencija reklamacija:** iznad spiska piše koliko je ukupno prihvaćeno, odbijeno i bez odluke.
- **Prodavci** sada imaju meni Izveštaji, samo za svoju prodavnicu. Prodavac bez opsega prodavnice ga nema.
- Za ovo treba nadograditi i server.

## Izmena 11 – 23.12.2026.

- **Drugi korisnik na istom računaru** počinje da radi odmah: njegovi podaci za rad bez veze preuzimaju se u pozadini, a
  napredak piše u statusnoj traci. Prozor „Prva sinhronizacija“ ostaje za prvog korisnika računara i za prodavce na
  računaru određenom za unos reklamacija prodavnice. Administrator ni tamo ne čeka.
- **Ispravljeno:** podaci se više ne preuzimaju iznova kada administrator ponovo sačuva ista prava korisnika.
- **Pomoć:** svako vidi uputstvo za svoje radno mesto, a administrator sva uputstva.

## Izmena 10 – 21.12.2026.

- **Posle nadogradnje** program pre prijave pokaže poruku „Nadogradnja je uspela“, novu verziju i šta je novo od verzije
  koju je računar imao. Prozor se sam zatvori posle 15 sekundi (odbrojavanje piše na dugmetu „U redu“). Isto i kada
  se folder programa zameni ručno novim.

## Izmena 9 – 21.12.2026.

- **Nadogradnja:** program pre nadogradnje podseti da zatvorite folder programa u File Explorer-u. Ako je folder ipak
  otvoren, posle neuspele nadogradnje jasno kaže zašto, umesto opšte poruke.
- **Ređanje po brojevima:** korisnici, prodavnice i pravna lica ređaju se kako se čita – „Prodavnica 2“ pre
  „Prodavnica 10“.

## Izmena 8 – 21.12.2026.

- **Evidencija aktivnosti** (Podešavanja → Bezbednost, samo administrator): sada piše ko je šta uradio – korisnik i
  prodavac kod naloga prodavnice – i na koju se reklamaciju odnosi. Može da se izabere period i jedan korisnik, a dvoklik
  otvara reklamaciju. Za ovo treba nadograditi i server.

## Izmena 7 – 20.12.2026.

- **Nadogradnja bez žurbe:** program koji još nije nadograđen i dalje štampa potvrdu i ostala dokumenta kada server
  dobije noviju verziju.

## Izmena 6 – 20.12.2026.

- **Rokovi (B2C):** rok koji ističe u nedelju ili na praznik sada se pomera na prvi naredni radni dan. Subota se ne
  pomera. Rokovi otvorenih reklamacija se posle nadogradnje sami preračunaju.

## Izmena 5 – 20.12.2026.

- **Nova reklamacija i kada nema interneta:** administrator za svaku prodavnicu određuje jedan računar (Organizacija →
  **Računar za unos…**). Na njemu prodavac unosi B2C reklamaciju i bez veze, kupac odmah dobija pravi broj i potvrdu, a
  program je sam šalje na server kada se veza vrati.
- **Neposlate reklamacije…** (Podešavanja → Server): šta još čeka slanje. Ako server nešto ne primi, program javi razlog i
  šta treba uraditi. Ništa se ne briše samo.
- Kada prodavnica ima određen računar, nove reklamacije za nju ne mogu da se unose sa drugih računara.
- **Ispravka:** reklamacija iz prethodne godine može da se unese i posle prvih reklamacija iz nove godine.

## Izmena 4 – 20.12.2026.

- **Odgovor kupcu (B2C):** program traži odluku, a kada se reklamacija prihvata i predlog: kako će biti rešena i do
  kada. Na odgovoru sada piše šta je kupac tražio i da je dužan da se izjasni.
- **Odbijena i delimično prihvaćena reklamacija:** na odgovoru piše da kupac spor može da reši vansudskim putem i gde
  je lista nadležnih tela.
- **Obaveštenje za prodavnicu…** (Izveštaji): štampa se i ističe u prodavnici. Piše gde i kako se primaju reklamacije,
  koji su rokovi i da firma mora da učestvuje u vansudskom rešavanju sporova.
- **Evidencija reklamacija** sada sadrži i opis nedostatka, predlog i rok, datum kada je kupac primio odgovor i
  podatke o produženju roka sa saglasnošću kupca.
- **Potvrda o prijemu:** ispod potpisa piše kako se koriste lični podaci kupca i koja prava kupac ima.
- **Rešeno…:** može da se upiše broj fiskalnog računa „refundacija“, koji se izdaje kada se kupcu vraća novac ili se
  roba menja.
- **Odgovor…:** podsetnik šta firma mora da uradi ako je roba opasna.

## Izmena 3 – 19.12.2026.

- **Meni Pomoć:** uputstvo za vaše radno mesto otvara se u programu i može da se odštampa. Na istom
  ekranu je ovaj spisak novosti.

## Izmena 2 – 19.12.2026.

- **Delatnost firme** (administrator, Organizacija → Izmeni…): bira se, na primer, „Prodaja guma“ ili
  „Akumulatori“. Delatnost određuje koje vrste robe se nude pri unosu i važi samo za tu firmu.
- **Nove vrste robe:** putničke, poluteretne, teretne, traktorske i moto gume, gume za viljuškare i bicikle,
  unutrašnje gume, akumulatori i vrste za ostale delatnosti.
- **Artikli i poslovni partneri se vode posebno za svaku firmu.** Prikazuju se podaci firme izabrane gore, u
  polju „Pravno lice“. Ranije unete zajedničke podatke administrator dodeljuje dugmetom **Dodeli ovoj firmi…**.
- **Obaveštenja:** kada obaveštenje označite kao pročitano, nestaje samo kod vas, a kolegama ostaje.
- **Prozor programa** se otvara iste veličine i na istom mestu gde je bio kada je zatvoren.
- **B2C ili B2B** je zamagljen ako administrator korisniku nije dao taj deo posla.
- **Rad sa serverom:** nove vrste robe stižu sa servera i bez nadogradnje računara. Kada postoji noviji program,
  to piše u dnu prozora.

## 14.12.2026.

- **Nalog prodavnice:** više prodavaca radi pod jednim nalogom, a program pita „Ko radi?“. Ako je u prodavnici
  samo jedan prodavac, program ga sam izabere.
- **Poslato na pregled… i Vraćeno sa pregleda…:** beleži se kada je roba poslata u servis ili magacin i kada
  se vratila.
- **Korisnici** (administrator): izmena imena i korisničkog imena i brisanje korisnika koji se nikad nije prijavio.
- **Nova reklamacija:** prozor staje na ekran, a lista artikala i priloga raste dok ih dodajete.
- **Ispravljeno:** korisnik jedne prodavnice vidi svoju prodavnicu i može da štampa dokumente.
- **Ispravljeno:** sinhronizacija više ne staje posle promene statusa.

## 13.12.2026.

- **Kod za novi računar** (administrator) može da se kopira ili pošalje mejlom iz programa.
- **Više adresa servera:** računar radi i u firmi i van nje, program sam nađe adresu koja odgovara.
- **Nadogradnja iz ZIP fajla** radi i na računarima povezanim sa serverom.

## 12.12.2026.

- **Prava korisnika** (administrator): gotovi šabloni po radnom mestu i prava koja se štikliraju pojedinačno.
- **Izbor godine** na kontrolnoj tabli, uz upozorenje ako u drugim godinama ima otvorenih reklamacija.
- **Brži unos datuma i vremena:** dovoljno je kucati cifre, na primer 7125 za 07.01.2025.
- **Fotografije** se pri dodavanju smanjuju, pa zauzimaju manje mesta.

## 08–11.12.2026.

- **Rad na više računara** preko servera u firmi.
- **Nadogradnja iz programa:** Podešavanja → Program (administrator).
- **Uvoz artikala i poslovnih partnera iz Excel-a**, uz izbor kolona.
- **Više serijskih brojeva** za isti artikal.
