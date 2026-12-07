# Faza 6 – Završna provera: izveštaj

Datum: 07.12.2026. Razvojni računar: macOS 27.2 ARM64. Specifikacija za Fazu 6: testovi,
ispravke grešaka, dokumentacija, korisničko uputstvo, README, tehnički izveštaj.

## Rezultat provera

| Provera | Rezultat |
|---|---|
| `uv run pytest` (macOS ARM64) | **140 prošlo**, 2 preskočena (Windows DPAPI – samo na Windows-u; macOS Keychain – samo uz `DNEVNIK_TEST_KEYCHAIN=1`) |
| pytest macOS Intel (Rosetta 2) | 140 prošlo, 1 preskočen (pokrenuto pre dodavanja DPAPI testa) |
| pyright | 0 grešaka |
| macOS ARM64 paket | ponovo napravljen; 47/47 arm64; smoke + GUI svetli/tamni iz raspakovanog ZIP-a ✅ |
| macOS Intel paket | ponovo napravljen; 39/39 x86_64; smoke + GUI svetli/tamni iz ZIP-a pod Rosetta 2 ✅ |
| Windows x64 / x86 / ARM64 (CI #3, commit 74d8d28) | ✅ svaki: 139 prošlo, 3 preskočena (Keychain, 2× POSIX); **DPAPI test prošao**; 100/100 x64, 56/56 x86, 95/95 arm64; `UPUTSTVO.txt` u ZIP-u; smoke (x86 kao 32-bitni proces) + GUI svetli/tamni ✅ – virtuelne mašine |
| 22 obavezna testa iz specifikacije (§20) | svi pokriveni – mapa u `TEHNICKI-IZVESTAJ.md` §4.2 |
| Nadogradnja sa verzije iz Faze 3 | ✅ (vidi ispod) |

## Urađeno

### Testovi i provere
- Svih 22 obavezna testa iz specifikacije povezano sa konkretnim testovima (tabela u tehničkom
  izveštaju) – nijedan nije nedostajao.
- **Stvarna provera nadogradnje:** kod iz Faze 3 (commit 6fb049e, šema 0001) napravio je firmu,
  dve prodavnice, partnera, 3 reklamacije i prilog; trenutni kod je otvorio iste podatke:
  migracija na 0002, automatska kopija `pre-migracije-0001-…`, prijava starom lozinkom, sve
  reklamacije i prilog čitljivi, za staru reklamaciju izdat novi dokument (Faza 4), veze priloga
  i audit lanac ispravni. Rađeno na nivou servisa, ne klikom kroz dve zamrznute verzije.
- **Novi test Windows DPAPI-ja** (čuvanje ključa i ceo tok prvo pokretanje → ponovno otvaranje).
  Do sada DPAPI nije bio proveren nigde – smoke test na CI-ju koristi skladište u memoriji.
  Test se pokreće samo na Windows-u; na CI pokretanju #3 prošao je na x64, x86 i ARM64.

### Ispravke grešaka
- **Oštećena baza – nije bilo načina da se vrate podaci (ozbiljno).** Program je javljao
  „podatke vratite iz rezervne kopije“ i zatvarao se, a vraćanje je moguće samo posle prijave,
  koja bez baze ne radi. Sada program pri pokretanju nudi proverene kopije; vraća samo
  administrator firme (korisničko ime i lozinka se proveravaju u samoj kopiji, najviše 5
  pokušaja); oštećena baza se čuva. ADR-024; integracioni test + provera toka programa skriptom
  sa simuliranim odgovorima u dijalozima.
- **Licenca SQLCipher-a:** pun tekst (sa zvaničnog GitHub-a projekta) sada je u
  THIRD-PARTY-NOTICES svakog paketa (zatvoreno ograničenje iz Faze 5).

### Dokumentacija
- **Korisničko uputstvo** `docs/KORISNICKO-UPUTSTVO.md` – pokretanje po platformi, prvo
  podešavanje i ključ za oporavak, prijava i uloge, rad sa reklamacijama, dokumenti, izveštaji,
  rezervne kopije i vraćanje, izvoz/uvoz, nadogradnja, rešavanje problema. Ulazi u svaki ZIP kao
  `UPUTSTVO.txt` (i proverava se u CI-ju). Tekst je usklađen sa stvarnim ekranima i
  podrazumevanim vrednostima u kodu.
- **README** – ažuriran (bio je iz Faze 1).
- **Tehnički izveštaj** `docs/architecture/TEHNICKI-IZVESTAJ.md` – arhitektura, verzije,
  bezbednost, testovi, isporuka po §23 i **spisak poznatih ograničenja** (16 stavki).
- `PROVERA-ZAHTEVA.md` (konačna tabela), `KOMPATIBILNOST.md`, `ODLUKE.md` (ADR-024),
  `LICENCE-ZAVISNOSTI.md`, skill projekta.

## Ručna provera vlasnika na fizičkom računaru (07.12.2026)

Vlasnik je prošao spisak `docs/testiranje/WINDOWS-RUCNA-PROVERA.md` na **fizičkom računaru
Windows 11 ARM64**, paket `DnevnikReklamacija-Windows-ARM64-Portable` (CI #3):

| Deo | Rezultat |
|---|---|
| B pokretanje i prvo podešavanje | ✅ |
| C organizacija i korisnici | ✅ |
| D reklamacije | ✅ (sa zahtevima za poboljšanje – ispod) |
| E štampa i čuvanje PDF-a | ✅; ćirilica nije probana na Windows-u |
| F rezervne kopije i podaci | ✅ |
| G ponovno pokretanje, DPAPI, prava, zaključavanje, premeštanje foldera, restart | ✅ |
| H izgled (i tamni), prikaz | ✅ |

Zahtevi vlasnika posle probe (odobreni 07.12.2026, ADR-025): unos datuma bez kucanja tačaka i
kalendar, izmena artikla u formi, obavezna polja označena zvezdicom (datum kupovine i račun, opis
nedostatka, zahtev potrošača, kontakt kupca), šifarnik artikala sa uvozom iz Excel-a (sa primerom),
šablon izgleda dokumenata za uvoz (sa šemom), pravilo lozinke koje bira administrator
(podrazumevano bilo koja neprazna lozinka).

## Šta treba da uradite

Izmene su commit-ovane (74d8d28) i Windows paketi napravljeni na CI-ju (pokretanje #3,
artefakti do 21.12.2026). Pre prodaje (vaše odluke): sertifikati za potpisivanje, pravna provera (N1–N7, tekstovi
   dokumenata, zaštita podataka o ličnosti), ručna provera na fizičkom Windows računaru.

## Nije urađeno / ograničenja

Pun spisak: `TEHNICKI-IZVESTAJ.md` §6. Najvažnije:
- Windows: fizički isproban samo Windows 11 ARM64 (vlasnik); x64 i x86 samo na CI virtuelnim
  mašinama, Windows 10 nije isproban. macOS Intel samo pod Rosetta 2.
- Windows DPAPI: automatski test na CI-ju (x64, x86, ARM64) i ručna provera na fizičkom Windows 11 ARM64.
- Oporavak oštećene baze pri pokretanju nije ručno klikan (logika testirana; dijalozi su
  standardni wx dijalozi, tok proveren simulacijom).
- Paketi nisu potpisani; pravna pitanja otvorena; štampa na fizičkom štampaču neisprobana.

Aplikacija **nije proglašena završenom za prodaju**: funkcionalnosti iz specifikacije za prvu
verziju su implementirane i testirane na macOS-u, ali Windows i pravna strana zahtevaju gore
navedene korake.
