# Faza 5 – Portable za svih 5 platformi: izveštaj

Datum: 07.12.2026. Razvojni računar: macOS 27.2 ARM64. Windows paketi su napravljeni i
provereni na GitHub Actions (CI pokretanje #2, commit e3aebb5) – na virtuelnim mašinama,
ne na fizičkim računarima.

## Rezultat provera

| Platforma | Build | pytest | Arhitektura binarnih fajlova | Smoke / GUI provera | Status |
|---|---|---|---|---|---|
| macOS ARM64 | ✅ lokalno | ✅ 139 prošlo, 1 preskočen | ✅ 47/47 arm64 | ✅ smoke, GUI svetli/tamni/sistemski; i iz raspakovanog ZIP-a | **fizički testirano** |
| macOS Intel | ✅ lokalno (x86_64 Python) | ✅ 136 prošlo, 1 preskočen – Rosetta 2 | ✅ 39/39 x86_64 | ✅ smoke, GUI svetli/tamni – Rosetta 2; i iz ZIP-a | **samo pod Rosetta 2, nije na fizičkom Intel Mac-u** |
| Windows x64 | ✅ CI, Windows Server 2025 | ✅ 137 prošlo, 3 preskočena | ✅ 100/100 x64 | ✅ smoke (64-bitni proces), GUI svetli/tamni | **CI virtuelna mašina, nije fizički računar** |
| Windows x86 (32-bit) | ✅ CI, 32-bitni Python 3.14.10 | ✅ 137 prošlo, 3 preskočena | ✅ 56/56 x86 | ✅ smoke (32-bitni proces), GUI svetli/tamni | **32-bitni program na 64-bitnom Windows-u (WOW64); nije isproban na pravom 32-bitnom Windows 10** |
| Windows ARM64 | ✅ CI, Windows 11 ARM64 (`windows-11-arm`) | ✅ 137 prošlo, 3 preskočena | ✅ 95/95 arm64 | ✅ smoke (nativno ARM64), GUI svetli/tamni | **CI virtuelna mašina, nije fizički računar** |

Preskočeni testovi: macOS Keychain (samo uz `DNEVNIK_TEST_KEYCHAIN=1`), a na Windows-u još dva
testa POSIX dozvola foldera (ne odnose se na Windows). pyright: 0 grešaka na macOS-u, Windows
x64 i ARM64; na Windows x86 se ne pokreće (pyright traži Node.js, koji nema 32-bitni Windows
paket) – kod je isti za sve platforme. Svaki ZIP sadrži `README.txt` i
`THIRD-PARTY-NOTICES.txt` (provera u CI-ju).

Paketi:
- `DnevnikReklamacija-macOS-ARM64-Portable.zip` ~44,6 MB, `…-macOS-Intel-Portable.zip` ~46,6 MB
  (u `dist/` lokalno);
- `DnevnikReklamacija-Windows-x64-Portable.zip` ~44,5 MB, `…-Windows-x86-…` ~39,3 MB,
  `…-Windows-ARM64-…` ~39 MB – artefakti CI pokretanja #2, čuvaju se **14 dana** (do 21.12.2026);
  preuzimaju se sa stranice pokretanja na GitHub-u (Actions → portable → #2 → Artifacts).

## Urađeno

- **Ikonica aplikacije** (vaša slika): `.app` (macOS), `.exe` i prozori (Windows), prozori i
  dijalozi prijave. Crni uglovi su providni; za macOS standardna margina. ADR-023.
- **THIRD-PARTY-NOTICES.txt** u svakom ZIP-u – automatski iz instaliranih paketa, sa
  originalnim tekstovima licenci (Python, Noto Sans, wxPython, SQLAlchemy, Alembic, ReportLab,
  openpyxl, Pillow, sqlcipher3, pypdfium2 sa bibliotekama PDFium-a, PyInstaller…). README u
  paketu upućuje na njega.
- **Provera arhitekture svakog binarnog fajla** u paketu (Windows PE i macOS Mach-O) – u CI-ju
  posle build-a; potvrdila je da 32-bitni paket nema nijedan 64-bitni DLL i da ARM64 paket
  nema x64 delove.
- **macOS Intel** ponovo napravljen (Faza 3 paket nije imao pypdfium2) iz posebnog x86_64
  okruženja `.venv-intel`; ceo skup testova pokrenut pod Rosetta 2.
- **Windows na CI-ju**: sva tri paketa izgrađena nativno (x64, x86, ARM64), testovi, provera
  arhitekture i sadržaja ZIP-a, smoke test i otvaranje GUI-ja zamrznute aplikacije.
- Potvrđeno: GitHub nudi runner `windows-11-arm` za privatni repozitorijum i 32-bitni
  Python 3.14.10 za `setup-python`.

## Problemi i ispravke

Prvo CI pokretanje (#1) je palo:
1. **Windows x64/ARM64** – 2 testa GUI provere: log fajl je ostajao otvoren, a Windows ne
   dozvoljava brisanje otvorenog fajla, pa privremeni folder testa nije mogao da se obriše.
   Ispravka: GUI provera zatvara log pre završetka (`close_logging()`).
2. **Windows x86** – instalacija zavisnosti: `pyright[nodejs]` vuče Node.js, koji nema paket za
   32-bitni Windows. Ispravka: pyright je u posebnoj grupi `typecheck` koja se na x86 ne
   instalira (sam paket aplikacije se ne menja – pyright nikad nije bio u njemu).

Drugo pokretanje (#2) je uspelo na sve tri platforme. Upozorenja koja ne utiču na rezultat:
`actions/upload-artifact@v5` cilja Node.js 20 (GitHub ga zastareva) i keš `setup-uv` nije
sačuvan jer su ga dva posla pravila istovremeno.

## Nije urađeno / ograničenja

- **Nijedan Windows paket nije isproban na fizičkom računaru** – samo na CI virtuelnim
  mašinama (Windows Server 2025 i Windows 11 ARM64). Windows 10 (posebno 32-bitni) nije isproban.
  Preporuka pre prodaje: ručno pokretanje bar na jednom pravom Windows 10/11 računaru.
- macOS Intel testiran samo pod Rosetta 2, ne na fizičkom Intel Mac-u.
- Čuvanje ključa u Windows DPAPI nema poseban automatski test; na Windows-u nije isproban ni
  stvarni rad korisnika (prvo pokretanje, unos, štampa).
- Paketi **nisu potpisani** (Apple Developer ID / Windows sertifikat): macOS Gatekeeper i
  Windows SmartScreen upozoravaju pri prvom pokretanju. Potpisivanje traži kupovinu
  sertifikata – odluka vlasnika pre komercijalne distribucije.
- Pun tekst licence SQLCipher-a treba dodati u obaveštenja (wheel ga ne sadrži).
- Preuzeti Windows ZIP-ovi nisu lokalno pregledani – provera je urađena u CI-ju (logovi).
- Klasični instaleri (MSI/DMG) – kasnije, po specifikaciji.
- Štampa na fizičkom štampaču i dalje neisprobana (od Faze 4).
