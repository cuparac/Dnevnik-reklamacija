# Izveštaj o kompatibilnosti – Faza 1

Datum provere: 06.12.2026. Izvor podataka o paketima: PyPI JSON API i python.org/ftp.
Razvojni računar: macOS 27.2.1, Apple Silicon (arm64), Rosetta 2 dostupna.

## 1. Python

| Verzija | Windows x86 | Windows x64 | Windows ARM64 | macOS Intel | macOS ARM64 | Napomena |
|---|---|---|---|---|---|---|
| **3.14.10 (izabrano)** | da (zip / Python Install Manager) | da | da | da (universal2) | da (universal2) | Klasični `.exe` instaler za win32 više ne postoji od 3.14; 32-bit Python se dobija preko Install Manager-a, zip paketa ili `actions/setup-python` |
| 3.13.18 | da | da | da | da | da | Rezervna opcija, nije bila potrebna |
| 3.15.2 | da | da | da | da | da | Objavljen pre ~2 meseca; svi paketi imaju cp315 wheel. Kandidat za kasniji prelazak |

## 2. Paketi (wheel za cp314)

| Paket | Verzija | Win x86 | Win x64 | Win ARM64 | mac Intel | mac ARM64 | Source build | Poznata ograničenja | Test |
|---|---|---|---|---|---|---|---|---|---|
| wxPython | 4.3.1 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | 4.3.2 postoji, ali bezuslovno zahteva numpy (+~30 MB); ostajemo na 4.3.1 do procene | ✅ arm64, ✅ x86_64 (Rosetta) |
| pypdfium2 (Faza 4, pregled i štampa PDF-a) | 5.15.2 (PDFium) | ✅ | ✅ | ✅ | ✅ (macOS ≥ 13) | ✅ (macOS ≥ 13) | ne | Wheel je `py3-none` (bez zavisnosti od verzije Pythona); `libpdfium.dylib` traži **macOS 13** | ✅ arm64 (testovi, zapakovana aplikacija) |
| SQLAlchemy | 2.1.10 | ✅ | ✅ | ✅ | ⚠️ čist Python | ✅ | ne | Za macOS Intel nema C ubrzanja (radi sporije, funkcionalno isto) | ✅ arm64, ✅ x86_64 |
| SQLite (stdlib) | 3.x uz Python | ✅ | ✅ | ✅ | ✅ | ✅ | ne | — | ✅ |
| alembic | 1.20.1 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Čist Python | instaliran, koristi se u Fazi 2 |
| reportlab | 5.1.3 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Zahteva pillow ≥ 13 | ✅ PDF sa latinicom i ćirilicom |
| pillow | 13.0.0 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | — | ✅ (posredno) |
| openpyxl | 3.1.5 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Čist Python | ✅ |
| mammoth + cobble (ADR-055) | 1.13.1 / 0.1.4 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Čist Python | ✅ |
| PyInstaller | 6.22.3 | ✅ | ✅ | ✅ | ✅ (universal2) | ✅ | ne | Nema cross-compile: svaka arhitektura se gradi na svojoj mašini | ✅ arm64, ✅ x86_64 |
| sqlcipher3-wheels (kandidat za enkripciju) | 0.5.7 (SQLCipher 4.12.0) | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Projekat zajednice (manji broj održavalaca) – rizik održavanja | ✅ arm64 (probni kod, nije u aplikaciji) |
| cryptography | 51.0.1 | ❌ | ✅ | ✅ | ❌ | ✅ | da (Rust) | **Nema wheel-a za Win x86 ni macOS Intel → ne koristiti** | — |
| pytest | 9.2.0 | ✅ | ✅ | ✅ | ✅ | ✅ | ne | Samo razvoj | ✅ |

Sve verzije su zaključane u `pyproject.toml` (direktne) i `uv.lock` (sve, sa heš vrednostima,
za sve platforme – provereno da lock sadrži wxPython wheel za svih 5 arhitektura).

## 3. Rezultati testiranja

| Platforma | Build | pytest | Smoke test zamrznute aplikacije | GUI otvaranje | Premeštanje/brisanje foldera | Status |
|---|---|---|---|---|---|---|
| macOS ARM64 | ✅ napravljen | ✅ 15/15 | ✅ | ✅ | ✅ podaci ostaju | **Fizički testirano** |
| macOS Intel | ✅ napravljen | ✅ 14/14* | ✅ | ✅ | — | **Testirano pod Rosetta 2 na Apple Silicon – NIJE testirano na fizičkom Intel Mac-u** |
| Windows x64 | pripremljen (CI) | — | — | — | — | **Nije izgrađeno ni testirano** |
| Windows x86 | pripremljen (CI) | — | — | — | — | **Nije izgrađeno ni testirano** |
| Windows ARM64 | pripremljen (CI) | — | — | — | — | **Nije izgrađeno ni testirano** |

\* Intel test je pokrenut pre dodavanja 15. testa (izveštaj u fajl); Intel build je posle toga
ponovo napravljen i smoke test sa izveštajem u fajl je prošao.

Windows build-ovi su pripremljeni u `.github/workflows/portable.yml` (GitHub Actions, nativni
runner za svaku arhitekturu, uključujući `windows-11-arm` za ARM64 i 32-bitni Python za x86).
Workflow još nije pokrenut; nazivi runner-a `windows-11-arm` i `macos-15-intel` moraju se
potvrditi pri prvom pokretanju.

## 4. Otkriveni problemi

1. **cryptography nema wheel za Win x86 i macOS Intel** → enkripcija priloga ne sme zavisiti
   od nje. Predlog u `docs/architecture/ODLUKE.md` (ADR-006).
2. **Nema klasičnog win32 instalera za Python 3.14** – rešeno korišćenjem zip/Install Manager
   distribucije u CI-ju; potvrditi prvim CI pokretanjem.
3. **Font za PDF** – rešeno: ugrađen Noto Sans (OFL 1.1), test proverava sva slova srpske
   latinice i ćirilice; sistemski fontovi se više ne koriste.
4. **Potpisivanje aplikacija**: macOS paketi nisu potpisani ni notarizovani – Gatekeeper će
   blokirati pokretanje preuzetog ZIP-a (desni klik → Open ili `xattr -dr com.apple.quarantine`).
   Za komercijalnu distribuciju potreban je Apple Developer ID; za Windows sertifikat za
   potpisivanje koda (SmartScreen).
5. **Bug pronađen i ispravljen**: `with sqlite3.connect(...)` u Python-u ne zatvara konekciju;
   backup sada koristi `contextlib.closing`.
6. **Windows GUI build nema stdout** – smoke test zato podržava `--report fajl.json`.

## 3a. Rezultati Faze 5 (07.12.2026)

| Platforma | Build | pytest | Arhitektura svih binarnih fajlova | Smoke test | GUI provera (svetli/tamni) | Status |
|---|---|---|---|---|---|---|
| macOS ARM64 | ✅ lokalno | ✅ 139 (+1 preskočen) | ✅ 47/47 arm64 | ✅ (i iz raspakovanog ZIP-a) | ✅ (+ sistemski) | **Fizički testirano** |
| macOS Intel | ✅ lokalno, x86_64 Python | ✅ 136 (+1 preskočen) pod Rosetta 2 | ✅ 39/39 x86_64 | ✅ pod Rosetta 2 (i iz ZIP-a) | ✅ pod Rosetta 2 | **Testirano pod Rosetta 2 – NIJE na fizičkom Intel Mac-u** |
| Windows x64 | ✅ CI (`windows-latest`, Windows Server 2025) | ✅ 137 (+3 preskočena) | ✅ 100/100 x64 | ✅ (64-bitni proces) | ✅ | **Izgrađeno i testirano na CI virtuelnoj mašini – NIJE na fizičkom računaru** |
| Windows x86 (32-bit) | ✅ CI, 32-bitni Python 3.14.10 | ✅ 137 (+3 preskočena) | ✅ 56/56 x86 | ✅ (32-bitni proces na x64 Windows-u, WOW64) | ✅ | **CI virtuelna mašina; NIJE testirano na pravom 32-bitnom Windows 10** |
| Windows ARM64 | ✅ CI (`windows-11-arm`, Windows 11) | ✅ 137 (+3 preskočena) | ✅ 95/95 arm64 | ✅ (machine ARM64, nativno) | ✅ | **CI virtuelna mašina – NIJE na fizičkom ARM računaru** |

Windows: CI pokretanje #2 (commit e3aebb5), sva tri posla uspešna. Preskočeni testovi na
Windows-u: macOS Keychain i dva testa POSIX dozvola (ne odnose se na Windows). Provera tipova
(pyright) pokrenuta na x64 i ARM64 (0 grešaka); na x86 se ne pokreće jer pyright nema Node.js
za 32-bitni Windows – kod je isti, pa provera na ostalim platformama pokriva i x86.
Prvo pokretanje (#1) je palo: (a) log fajl ostajao otvoren pa Windows nije dao brisanje
privremenog foldera u testu GUI provere – ispravljeno; (b) pyright/Node.js na x86 – ispravljeno.

### Faza 6 (07.12.2026)
- macOS ARM64: 140 testova prošlo; paket ponovo napravljen (sa `UPUTSTVO.txt` i licencom
  SQLCipher-a), 47/47 arm64, smoke i GUI provera iz raspakovanog ZIP-a – **fizički testirano**.
- macOS Intel: 140 testova prošlo pod Rosetta 2; 39/39 x86_64; smoke i GUI provera iz ZIP-a pod
  Rosetta 2 – **nije na fizičkom Intel Mac-u**.
- Windows x64 / x86 / ARM64 (CI #3, commit 74d8d28): 139 testova prošlo (3 preskočena), uključujući
  novi test Windows DPAPI-ja; arhitektura 100/100, 56/56, 95/95; `UPUTSTVO.txt` u ZIP-u; smoke i GUI
  provera – **CI virtuelne mašine, ne fizički računar**.
- Nadogradnja: podaci napravljeni kodom iz Faze 3 otvoreni trenutnim kodom (migracija 0001 → 0002,
  kopija pre migracije, svi podaci ispravni) – na macOS ARM64.
- **Windows 11 ARM64 – fizički računar vlasnika** (paket CI #3, 07.12.2026): ručna provera po spisku
  `docs/testiranje/WINDOWS-RUCNA-PROVERA.md` – radi (ćirilica u dokumentima probana 10.12.2026 – radi).
  Windows x64 i x86 i dalje samo na CI virtuelnim mašinama.
- Izmene ADR-025 (migracija 0002 → 0003): testovi na macOS ARM64; ručna provera vlasnika na
  Windows 11 ARM64 (08.12.2026, stavke I1–I8) – radi; ćirilica u dokumentima (I9/E4) – radi (10.12.2026).
- Izmene ADR-026 (migracija 0003 → 0004, više serijskih brojeva, uvoz partnera): testovi na macOS
  ARM64; ručna provera vlasnika na Windows 11 ARM64 (09.12.2026, I10–I18) – radi.
- Nadogradnja iz ZIP-a (ADR-027): zamrznut paket na macOS ARM64 i u CI-ju na Windows paketima
  (`check_update.py`); ručno na Windows 11 ARM64 (09.–10.12.2026): nadogradnja bez gubitka podataka,
  brisanje privremenog i starog foldera, odbijanje paketa za drugu platformu, reset za probu (J1–J6),
  obrisani artikli i vraćanje (I19, I19a, I21), „Prekid“ na zaključanom ekranu (I20) i ćirilica u
  dokumentima (E4) – radi. Windows x64 i x86 i dalje samo na CI virtuelnim mašinama.
  Aktuelni spisak: `docs/testiranje/WINDOWS-RUCNA-PROVERA.md`.

## 4a. Minimalne verzije sistema (od Faze 4)

- **macOS 13 (Ventura) ili noviji** – zbog PDFium biblioteke u pypdfium2 (ADR-022);
  `LSMinimumSystemVersion` u paketu je 13.0. Na starijem macOS-u program se ne pokreće.
- Windows 10/11 – bez promene (pypdfium2 ima win32, win_amd64 i win_arm64 wheel). Testirano samo
  na CI virtuelnim mašinama (Windows Server 2025, Windows 11 ARM64); Windows 10 nije isproban.

## 5. Veličina paketa

| Paket | ZIP | Raspakovano |
|---|---|---|
| macOS ARM64 (Faza 5, sa ikonicom i licencama) | ~44,6 MB | ~89 MB |
| macOS Intel (Faza 5) | ~46,6 MB | ~92 MB |
| Windows x64 (Faza 5) | ~44,5 MB* | — |
| Windows x86 (Faza 5) | ~39,3 MB* | — |
| Windows ARM64 (Faza 5) | ~39 MB* | — |
| macOS ARM64 (Faza 4, sa pypdfium2) | ~42,8 MB | — |
| macOS ARM64 (Faza 3) | ~29,5 MB | ~65 MB |
| macOS Intel | ~31,2 MB | — |

\* veličina artefakta na GitHub-u (ZIP paket upakovan u artefakt), približno veličini ZIP-a.
