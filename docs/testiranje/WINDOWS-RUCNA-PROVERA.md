# Ručna provera na Windows računaru – spisak

Računar: Windows **11**, tip sistema **ARM** (fizički računar vlasnika), paket **ARM64**.
Za svaku stavku upišite ✅ (radi), ❌ (ne radi – opišite šta se desilo) ili — (nije probano).

Ovde je **samo ono što još treba probati**. Sve već probano je sažeto na kraju (odeljak
„Već probano“), sa datumom i rezultatom.

---

## Kako doći do novog paketa

Program koji je sada na računaru ima ispravnu nadogradnju (paket iz commit-a 87f5851 ili noviji),
pa se novi paket **ne instalira ručno**:

1. GitHub → **Actions → portable → Run workflow**; kada se završi (zeleno), otvorite to pokretanje
   i dole, u delu **Artifacts**, preuzmite `DnevnikReklamacija-Windows-ARM64-Portable`.
2. U programu: **Podešavanja → Program → Nadogradi iz ZIP fajla…** → izaberite preuzeti fajl
   (ne treba ga raspakovati – program prihvata i „ZIP u ZIP-u“ sa GitHub-a).

---

## Za probu (paket iz commit-a c83c16a ili noviji)

| # | Šta uraditi | Očekivano | Rezultat |
|---|---|---|---|
| J2 | Nadogradnja iz ZIP-a (gore, korak 2); posle ponovnog otvaranja programa sačekajte 10-ak sekundi i pogledajte folder u kome je program | Samo folder `DnevnikReklamacija` – **nema** `DnevnikReklamacija.nadogradnja` ni `DnevnikReklamacija.stara-…`; u Rezervnim kopijama postoji „pre nadogradnje“ | |
| I21 | Otvorite bilo koju reklamaciju → kartica **Artikli** | Dole, pored „Obriši izabrani…“, dugme **Obrisani artikli (N)…** (N može biti 0); klik otvara listu | |
| I19 | Reklamacija sa 2 artikla → **Obriši izabrani…** (uz razlog) → **Obrisani artikli (1)…** → izaberite artikal → **Vrati izabrani artikal** (kao administrator) | U listi: naziv, šifra, serijski broj, kada, ko i razlog; posle vraćanja artikal je ponovo među artiklima, a u **Istoriji** red „Vraćen obrisan artikal: …“ | |
| I19a | Isto kao Operater (Odjava → prijava korisnikom sa ulogom Operater) | Lista obrisanih se vidi, dugme „Vrati izabrani artikal“ je neaktivno | |
| I20 | Podešavanja → Bezbednost → **Zaključaj program sada**, u prozoru za lozinku **Prekid**; zatim isto dok je otvorena neka reklamacija | Program se zatvara (ne vraća se na prijavu); posle ponovnog pokretanja – prijava, podaci su tu | |
| E4 | Organizacija → pravno lice → **Izmeni…** → Pismo dokumenata: **Ćirilica**, pa u reklamaciji **Dokumenti / štampa…** → **Prikaži dokument** | Dokument na ćirilici (vratite posle na latinicu) | |

Po želji, ako imate drugi računar: isti paket za **Windows x64** (`…-Windows-x64-Portable`) ili
32-bitni Windows (`…-Windows-x86-Portable`) – pokretanje, jedna reklamacija, dokument, zatvaranje i
ponovno pokretanje bez ključa za oporavak. Ti paketi do sada nisu probani na pravom računaru.

---

## Kada nešto ne radi

Pošaljite: broj stavke, šta ste uradili, tačnu poruku (snimak ekrana: **Win + Shift + S**) i fajl
`%LOCALAPPDATA%\MJ\DnevnikReklamacija\Logs\dnevnik.log` (ne sadrži lične podatke kupaca). Za
nadogradnju je dovoljan red iz tog fajla koji počinje sa „Nadogradnja“.

## Posle probe – brisanje probnih podataka

1. Zatvorite program.
2. Obrišite folder programa (`DnevnikReklamacija`).
3. Obrišite folder `%LOCALAPPDATA%\MJ\DnevnikReklamacija` (tu su i baza, kopije i ključ u
   `Config\keys`). Izvoz podataka firme i kopije izvezene na spoljni disk obrišite ručno.

---

## Već probano (Windows 11 ARM64, fizički računar vlasnika)

Oznake stavki su iz ranijih verzija ovog spiska (na njih se pozivaju `ODLUKE.md` i izveštaji).

| Celina | Stavke | Paket | Datum | Rezultat |
|---|---|---|---|---|
| Preuzimanje, pokretanje, prvo podešavanje, ključ za oporavak, lokacija podataka | A, B1–B6 | CI #3 (74d8d28) | 07.12.2026 | ✅ |
| Pravna lica, prodavnice, numeracija, partneri, korisnici | C1–C5 | CI #3 | 07.12.2026 | ✅ |
| Reklamacije B2C/B2B, numeracija po prodavnici, rokovi, prilozi, statusi, pretraga, č ć ž š đ | D1–D10 | CI #3 | 07.12.2026 | ✅ |
| Dokumenti (pregled, PDF, štampa), izveštaji PDF/Excel | E1–E3, E5 | CI #3 | 07.12.2026 | ✅ (ćirilica E4 – gore) |
| Rezervne kopije, provera, izvoz, vraćanje, izvoz podataka firme | F1–F5 | CI #3 | 07.12.2026 | ✅ |
| Ponovno pokretanje bez ključa (DPAPI), uloge, zaključavanje naloga, evidencija, premeštanje foldera, restart | G1–G7 | CI #3 | 07.12.2026 | ✅ |
| Tamni izgled, uvećan prikaz, zaključavanje posle neaktivnosti | H1–H3 | CI #3 | 07.12.2026 | ✅ |
| Unos datuma, obavezna polja, izmena artikla, uvoz artikala, šifarnik, šablon dokumenata, dužina lozinke | I1–I8 (ADR-025) | posle ADR-025 | 08.12.2026 | ✅ |
| Više serijskih brojeva, provera broja, pretraga po serijskom broju, brisanje artikla, predlozi dok se kuca, uvoz sa izborom kolona (artikli, partneri), uvoz šablona i poruke | I10–I17 (ADR-026) | 4163b3e | 09.12.2026 | ✅ |
| „Poništi“ odmah prikazuje sve reklamacije | I18 | 87f5851 | 09.12.2026 | ✅ |
| Nadogradnja iz ZIP-a – program se zatvori i sam ponovo otvori, podaci ostaju | J1 (ADR-027) | 87f5851 | 09.12.2026 | ✅ (prvi pokušaj sa 4163b3e ❌ – ispravljeno) |
| Paket za drugu platformu se odbija | J3 | 87f5851 | 09.12.2026 | ✅ |
| Reset za probu: pogrešna reč odbijena, reset, vraćanje kopije „pre reseta“ bez ključa | J4–J6 | 87f5851 | 09.12.2026 | ✅ |

A–H su označene prema zbirnom izveštaju vlasnika („sve radi, ćirilica nije probana“), ne stavku po
stavku; od I1 nadalje – po pojedinačnim izveštajima.

Ispravljeno posle provere 09.12.2026, ponovo se proverava gore:
- **J1** (paket 4163b3e): program se posle nadogradnje nije ponovo pokrenuo – pomoćni proces je
  nasleđivao radni folder u folderu programa, pa Windows nije dozvoljavao preimenovanje; ispravljeno
  u 87f5851 i potvrđeno (J1 ✅).
- **J2** (paket 87f5851): ostao folder `….nadogradnja` – brisan je dok je pomoćni proces iz njega još
  radio; sada se čeka da se on zatvori, a zaostali folderi stariji od 10 minuta brišu se pri
  svakom pokretanju (i onaj koji je ostao od ranije).
- **I19** (paket 87f5851): dugme „Obrisani artikli“ nije viđeno (bilo je neaktivno dok nema obrisanih);
  sada je uvek vidljivo i dostupno (I21).
- **Zaključan ekran**: „Prekid“ je vraćao na prijavu – sada zatvara program (I20).
