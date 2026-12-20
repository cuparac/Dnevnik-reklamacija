# Predlog: reklamacije na telefonu – veb aplikacija i aplikacija za Android

Status: **ODOBRENO** (21.12.2026, vlasnik: „Odobravam, varijanta A“) – ADR-048 u `ODLUKE.md`. Pitanje advokatu: L14.

Vlasnik: aplikacija za iPhone se ne isplati (Apple nalog oko 99 USD godišnje). Traži se pregled i praćenje
reklamacija na telefonu i, po mogućnosti, kucanje odgovora.

## 1. Šta se predlaže

Dva dela, istim redom:

1. **Veb aplikacija za telefon** – stranica koju otvara sam server (`https://server/telefon`). Na telefonu se otvori
   u pregledaču i doda ikonica na početni ekran. Radi na **Android-u i iPhone-u**, bez prodavnica i plaćanja.
2. **Aplikacija za Android** (Flutter, kao što arhitektura predviđa) – posle probe veb aplikacije, ako zatreba ono što
   pregledač ne može dovoljno dobro: sef telefona za pristup, otisak prsta, kamera, kasnije unos bez interneta.

Oba dela koriste **isti novi deo servera** (tačka 2). Program na računaru se ne menja.

Prva verzija oba dela:
- prijava istim nalogom; telefon se odobrava kao uređaj (kod od administratora, kao računar) i može se ukinuti;
- spisak reklamacija sa pretragom i filterima (status, rok, prodavnica), samo ono za šta korisnik ima pravo;
- detalji: podaci, rokovi, istorija, slike;
- promena statusa (samo dozvoljeni prelazi) i unos odgovora/odluke i napomene;
- **nema** unosa novih reklamacija, rada bez interneta ni pravljenja dokumenata (PDF odgovora i štampa ostaju na
  računaru, jer imaju propisan sadržaj).

## 2. Server: pristup za telefon

- Novi skup adresa `/api/v1/telefon/…` u **običnom JSON-u** (spisak, detalji, slika, promena statusa, odgovor).
  Program na računaru i dalje koristi svoj način (`/servis/…`); stariji programi rade kao do sada.
- Sva provera prava je u **postojećim servisima** (radnja × pravno lice × prodavnica × B2B/B2C), kao i za računar.
  Telefon ne dobija ništa što isti korisnik ne bi video na računaru.
- Svaka izmena sa telefona ide u evidenciju aktivnosti, kao i sa računara.
- Postojeće zaštite važe: zaključavanje naloga posle više pogrešnih lozinki, sesija ističe posle 12 sati, ukidanje
  uređaja važi odmah.
- Slike se šalju u originalu, a telefon ih smanjuje za prikaz (bez nove biblioteke na serveru). Ako se pokaže sporim,
  smanjivanje na serveru je posebna odluka.

## 3. Veb aplikacija – kako

- Obični HTML, CSS i JavaScript koje server šalje sa svojim fajlovima; **bez spoljnih biblioteka, bez npm-a i bez
  sadržaja sa drugih sajtova** (stroga pravila stranice – CSP). Ništa novo se ne instalira.
- Na telefonu se **ne čuvaju podaci reklamacija** – samo izgled stranice i token uređaja. Bez interneta piše
  „Nema veze sa serverom“.
- Zaključavanje posle 10 minuta neaktivnosti (ponovo lozinka), dugme „Odjava“.
- Izgled kao program: svetli/tamni, velika slova i dugmad za prst.

**Uslov: server mora biti dostupan sa telefona preko HTTPS-a koji pregledač priznaje.** Sadašnji sertifikat firme
(ADR-030) pregledač ne priznaje bez ručne instalacije na svakom telefonu. Mogućnosti:

| | Kako | Za | Protiv |
|---|---|---|---|
| A | **Domen + Let's Encrypt** (besplatan sertifikat), npr. `reklamacije.firma.rs`, preko **Caddy**-ja – zvanična Docker slika ispred servera, sam obnavlja sertifikat | radi na svakom telefonu bez podešavanja; isto rešenje za VPS | server je dostupan sa interneta (port 443); domen se plaća godišnje (vlasnik) |
| B | **VPN** (WireGuard aplikacija na telefonu) + sertifikat firme instaliran na telefon | server nije otvoren ka internetu | podešavanje svakog telefona; VPN mora biti uključen |

Preporuka: **A**, uz VPS ili kućni server. Server već ima zaključavanje naloga i odobravanje uređaja, pa je izložen
samo uređajima koje je administrator odobrio – bez odobrenog uređaja prijava ne prolazi.

## 4. Aplikacija za Android – kako

- **Flutter**, samo Android; zaseban projekat, kako je predviđeno u ADR-002.
- Token uređaja u sefu telefona (Android Keystore), otključavanje otiskom prsta ili PIN-om telefona.
- Sertifikat servera se proverava po otisku, kao na računaru – radi i **bez domena** (varijanta B ili kućna mreža).
- Distribucija: **APK fajl, bez Google Play-a**. Od 2027. Google traži proveru programera i za aplikacije van
  Play-a; prema dostupnim izvorima postoji besplatan nalog za ograničen broj uređaja (oko 50) – **proveriti u
  zvaničnoj Google dokumentaciji pre početka**. Nalog otvara vlasnik.
- APK potpisuje ključ vlasnika (kao potpis izdanja, ADR-031 – privatni ključ nikad na GitHub-u). Pravi ga GitHub
  Actions (Linux), pokreće ručno vlasnik.
- Za izradu na ovom Mac-u: **Flutter SDK i Android SDK** (Android Studio) – instalira se uz odobrenje vlasnika.

## 5. Obim posla (okvirno)

| Deo | Obim |
|---|---|
| Server: `/api/v1/telefon`, testovi (lokalno, PostgreSQL, sa starijim programom) | 2–3 dana |
| Veb aplikacija: prijava i uređaj, spisak, detalji, slike, status i odgovor, zaključavanje | 4–6 dana |
| HTTPS za telefon (Caddy + Let's Encrypt u Docker Compose-u), uputstvo | 1 dan |
| **Ukupno veb aplikacija** | **oko 1,5–2 nedelje** |
| Aplikacija za Android (koristi isti server) | dodatno 1,5–2 nedelje |

Proba na pravim telefonima, podešavanje domena i otvaranje naloga zavise od vlasnika.

## 6. Šta treba od vlasnika

- Odobrenje ovog predloga (pravilo 0): novi deo servera, Caddy, kasnije Flutter.
- Za varijantu A: domen (ili poddomen postojećeg domena firme) i otvaranje porta 443 na ruteru ili VPS-u.
- Za Android: Google nalog za proveru programera (kad postane obavezno) i telefon za probu.
- **Pravna provera (advokat):** rad prodavaca na **ličnim** telefonima sa podacima potrošača (ZZPL – mere zaštite,
  evidencija radnji obrade). Do odgovora: preporuka da se koriste telefoni firme.

## 7. Šta se ne menja

Baza, pravila, rokovi, dokumenti i program na računaru. Stariji programi rade sa novim serverom.

## 8. Odbačeno

- **Aplikacija za iPhone** – Apple Developer nalog (oko 99 USD godišnje); bez njega aplikacija ističe posle 7 dana.
  iPhone korisnici koriste veb aplikaciju.
- **Android aplikacija pre veb aplikacije** – veb aplikacija pokriva oba telefona, brža je i ne traži naloge kod
  Google-a; Android aplikacija ima smisla tek kada zatreba ono što pregledač ne može.
- **Gotov okvir za veb (React i slično)** – nova zavisnost i alat za izradu (npm), a stranice su jednostavne.

## Redosled

Ne pre završetka probe na Windows-u i verzije 0.9. Prvo veb aplikacija (sa odlukom A ili B o pristupu spolja), proba
na nekoliko telefona, pa odluka o aplikaciji za Android.
