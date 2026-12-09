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

## Za probu

Na računaru vlasnika (Windows 11 ARM64) trenutno **nema neprobanih stavki** – sve je prošlo
(poslednja provera 10.12.2026, vidi „Već probano“). Nove stavke se dodaju ovde uz sledeće izmene.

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
| Dokumenti (pregled, PDF, štampa), izveštaji PDF/Excel | E1–E3, E5 | CI #3 | 07.12.2026 | ✅ (ćirilica E4 – niže) |
| Rezervne kopije, provera, izvoz, vraćanje, izvoz podataka firme | F1–F5 | CI #3 | 07.12.2026 | ✅ |
| Ponovno pokretanje bez ključa (DPAPI), uloge, zaključavanje naloga, evidencija, premeštanje foldera, restart | G1–G7 | CI #3 | 07.12.2026 | ✅ |
| Tamni izgled, uvećan prikaz, zaključavanje posle neaktivnosti | H1–H3 | CI #3 | 07.12.2026 | ✅ |
| Unos datuma, obavezna polja, izmena artikla, uvoz artikala, šifarnik, šablon dokumenata, dužina lozinke | I1–I8 (ADR-025) | posle ADR-025 | 08.12.2026 | ✅ |
| Više serijskih brojeva, provera broja, pretraga po serijskom broju, brisanje artikla, predlozi dok se kuca, uvoz sa izborom kolona (artikli, partneri), uvoz šablona i poruke | I10–I17 (ADR-026) | 4163b3e | 09.12.2026 | ✅ |
| „Poništi“ odmah prikazuje sve reklamacije | I18 | 87f5851 | 09.12.2026 | ✅ |
| Nadogradnja iz ZIP-a – program se zatvori i sam ponovo otvori, podaci ostaju | J1 (ADR-027) | 87f5851 | 09.12.2026 | ✅ (prvi pokušaj sa 4163b3e ❌ – ispravljeno) |
| Paket za drugu platformu se odbija | J3 | 87f5851 | 09.12.2026 | ✅ |
| Reset za probu: pogrešna reč odbijena, reset, vraćanje kopije „pre reseta“ bez ključa | J4–J6 | 87f5851 | 09.12.2026 | ✅ |
| Posle nadogradnje ne ostaje privremeni ni stari folder programa | J2 | c83c16a | 10.12.2026 | ✅ (sa 87f5851 ❌ – ispravljeno) |
| Dugme „Obrisani artikli (N)…“ uvek vidljivo; lista obrisanih i vraćanje (administrator) | I21, I19 | c83c16a | 10.12.2026 | ✅ (sa 87f5851 dugme nije viđeno – ispravljeno) |
| Operater vidi obrisane artikle, ali ne može da ih vrati | I19a | c83c16a | 10.12.2026 | ✅ |
| „Prekid“ na zaključanom ekranu zatvara program (i kad je otvorena reklamacija) | I20 | c83c16a | 10.12.2026 | ✅ |
| Dokumenti na ćirilici | E4 (I9) | c83c16a | 10.12.2026 | ✅ |
| Prijava: Enter u korisničkom imenu prelazi na lozinku, Enter u lozinci prijavljuje | K1, K2 | cd7755a | 10.12.2026 | ✅ |

A–H su označene prema zbirnom izveštaju vlasnika („sve radi, ćirilica nije probana“), ne stavku po
stavku; od I1 nadalje – po pojedinačnim izveštajima.

Ispravljeno posle provere 09.12.2026 i potvrđeno 10.12.2026:
- **J1** (paket 4163b3e): program se posle nadogradnje nije ponovo pokrenuo – pomoćni proces je
  nasleđivao radni folder u folderu programa, pa Windows nije dozvoljavao preimenovanje; ispravljeno
  u 87f5851 i potvrđeno (J1 ✅).
- **J2** (paket 87f5851): ostao folder `….nadogradnja` – brisan je dok je pomoćni proces iz njega još
  radio; sada se čeka da se on zatvori, a zaostali folderi stariji od 10 minuta brišu se pri
  svakom pokretanju (i onaj koji je ostao od ranije). J2 ✅.
- **I19** (paket 87f5851): dugme „Obrisani artikli“ nije viđeno (bilo je neaktivno dok nema obrisanih);
  sada je uvek vidljivo i dostupno. I19, I19a, I21 ✅.
- **Zaključan ekran**: „Prekid“ je vraćao na prijavu – sada zatvara program. I20 ✅.
