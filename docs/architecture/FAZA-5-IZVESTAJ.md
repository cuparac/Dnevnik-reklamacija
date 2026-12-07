# Faza 5 – Portable za svih 5 platformi: izveštaj (deo 1 – macOS)

Datum: 07.12.2026. Razvojni računar: macOS 27.2 ARM64. Windows paketi se prave na GitHub
Actions – **workflow još nije pokrenut** (pokreće ga vlasnik ručno), pa Windows nije ni
izgrađen ni testiran.

## Rezultat provera

| Platforma | Build | pytest | Arhitektura binarnih fajlova | Smoke / GUI provera | Status |
|---|---|---|---|---|---|
| macOS ARM64 | ✅ | ✅ 139 prošlo, 1 preskočen | ✅ 47/47 arm64 | ✅ smoke, GUI svetli/tamni/sistemski; i iz raspakovanog ZIP-a | **fizički testirano** |
| macOS Intel | ✅ (x86_64 Python) | ✅ 136 prošlo, 1 preskočen – Rosetta 2 | ✅ 39/39 x86_64 | ✅ smoke, GUI svetli/tamni – Rosetta 2; i iz ZIP-a | **samo pod Rosetta 2, nije na fizičkom Intel Mac-u** |
| Windows x64 | pripremljeno | — | — | — | čeka CI |
| Windows x86 (32-bit) | pripremljeno | — | — | — | čeka CI |
| Windows ARM64 | pripremljeno | — | — | — | čeka CI |

Preskočen test je test macOS Keychain-a (radi samo uz `DNEVNIK_TEST_KEYCHAIN=1`). pyright:
0 grešaka (sada i za `installers/`).

Paketi: `dist/DnevnikReklamacija-macOS-ARM64-Portable.zip` (~44,6 MB),
`dist/DnevnikReklamacija-macOS-Intel-Portable.zip` (~46,6 MB). Raspakovano ~90 MB.

## Urađeno

- **Ikonica aplikacije** (vaša slika): `.app` (macOS), `.exe` i prozori (Windows), prozori i
  dijalozi prijave. Crni uglovi su providni; za macOS standardna margina. ADR-023.
- **THIRD-PARTY-NOTICES.txt** u svakom ZIP-u – automatski iz instaliranih paketa, sa
  originalnim tekstovima licenci (Python, Noto Sans, wxPython, SQLAlchemy, Alembic, ReportLab,
  openpyxl, Pillow, sqlcipher3, pypdfium2 sa bibliotekama PDFium-a, PyInstaller…). README u
  paketu upućuje na njega.
- **Provera arhitekture svakog binarnog fajla** u paketu (Windows PE i macOS Mach-O) – u CI-ju
  posle build-a; sprečava 32-bitni paket sa 64-bitnim DLL-om i ARM64 paket sa x64 delovima.
- **macOS Intel** ponovo napravljen (Faza 3 paket nije imao pypdfium2) iz posebnog x86_64
  okruženja `.venv-intel`; ceo skup testova pokrenut pod Rosetta 2.
- **CI** (`.github/workflows/portable.yml`): dodata provera arhitekture i sadržaja ZIP-a
  (README, licence); artefakti se čuvaju 14 dana.

## Šta treba da uradite za Windows (deo 2)

1. Commit i push izmena Faze 5 (na vaš zahtev).
2. Na GitHub-u: **Actions → portable → Run workflow**, platforme: `windows`.
3. Javite kad se završi – proveriću rezultate (logove i preuzete artefakte) i dopuniti izveštaj.

Procena: tri Windows posla po ~10–15 minuta; na privatnom repou Windows minuti se računaju
dvostruko, što je i dalje u okviru besplatne mesečne kvote.

Prvo pokretanje će potvrditi i ono što ne mogu da proverim lokalno: da GitHub nudi runner
`windows-11-arm` za privatne repozitorijume i 32-bitni Python 3.14 za `setup-python`.
Ako neki od njih ne postoji, posao za tu platformu padne, a ostali se završe
(`fail-fast: false`).

## Nije urađeno / ograničenja

- Windows paketi: nisu izgrađeni ni testirani (čeka se CI). Ni posle CI-ja neće biti testirani
  na fizičkom računaru – CI je virtuelna mašina; to će biti jasno navedeno.
- Paketi **nisu potpisani** (Apple Developer ID / Windows sertifikat): macOS Gatekeeper i
  Windows SmartScreen upozoravaju pri prvom pokretanju. Potpisivanje traži kupovinu
  sertifikata – odluka vlasnika pre komercijalne distribucije.
- Pun tekst licence SQLCipher-a treba dodati u obaveštenja (wheel ga ne sadrži).
- Klasični instaleri (MSI/DMG) – kasnije, po specifikaciji.
