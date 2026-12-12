# Dnevnik reklamacija

Desktop aplikacija za evidenciju i obradu reklamacija u maloprodaji (B2C) i veleprodaji (B2B):
više firmi, pravnih lica i prodavnica, numeracija po prodavnici i pravnom licu, zakonski rokovi,
statusi, prilozi, dokumenti (PDF, latinica i ćirilica), izveštaji (PDF i Excel), rezervne kopije
i izvoz/uvoz podataka firme. Radi potpuno lokalno; baza i prilozi su šifrovani.

**Verzija 0.1.0** – faze 1–6 urađene. Šta je i kako testirano, po platformi:
[`docs/installation/KOMPATIBILNOST.md`](docs/installation/KOMPATIBILNOST.md); poznata ograničenja:
[`docs/architecture/TEHNICKI-IZVESTAJ.md`](docs/architecture/TEHNICKI-IZVESTAJ.md).

## Za korisnike

[`docs/KORISNICKO-UPUTSTVO.md`](docs/KORISNICKO-UPUTSTVO.md) (u svakom ZIP paketu kao `UPUTSTVO.txt`):
pokretanje, prvo podešavanje, rad sa reklamacijama, dokumenti, izveštaji, **rezervne kopije i
vraćanje**, **nadogradnja**, rešavanje problema.

Ukratko:
1. Raspakujte `DnevnikReklamacija-<platforma>-Portable.zip` (Windows x86/x64/ARM64, macOS Intel/ARM64).
2. Windows: `DnevnikReklamacija.exe`. macOS 13+: `DnevnikReklamacija.app` (prvi put desni klik →
   Open – paketi još nisu potpisani).
3. Podaci su van foldera programa:
   * Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija`
   * macOS: `~/Library/Application Support/MJ/DnevnikReklamacija`

## Razvoj

Potrebno: [uv](https://docs.astral.sh/uv/) (instalira Python 3.14 i zaključane verzije iz `uv.lock`).
Pre rada pročitajte `CLAUDE.md` i `.claude/skills/dnevnik-reklamacija/SKILL.md` (pravila projekta).

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run pyright
```

```bash
uv run dnevnik-reklamacija
```

Provere bez ručnog klikanja:

```bash
uv run dnevnik-reklamacija --smoke-test
```

```bash
uv run dnevnik-reklamacija --gui-smoke --seconds 3 --izgled svetli
```

Za razvoj sa odvojenim podacima postavite `DNEVNIK_DATA_ROOT=/neki/folder`.

Struktura: `src/reklamacije/core` (poslovna logika, bez wx), `infrastructure` (baza, šifrovanje,
kopije, dokumenti), `apps/desktop` (wxPython prikaz); testovi u `tests/{unit,integration,platform}`;
šema baze isključivo kroz Alembic migracije (`infrastructure/database/migrations`).

## Portable build

Gradi se na računaru (ili CI runner-u) iste arhitekture kao ciljna platforma:

```bash
uv run python installers/pyinstaller/build_portable.py
```

Rezultat: `dist/DnevnikReklamacija-<Platforma>-Portable.zip` sa `README.txt`, `UPUTSTVO.txt` i
`THIRD-PARTY-NOTICES.txt` (licence, pravi se automatski). Arhitektura svih binarnih fajlova:

```bash
uv run python installers/pyinstaller/check_binaries.py dist/<Platforma>/portable <x86|x64|arm64>
```

Windows paketi: GitHub Actions → **portable** → Run workflow (`.github/workflows/portable.yml`,
pokreće se samo ručno). macOS Intel na Apple Silicon računaru: posebno x86_64 okruženje
(`.venv-intel`, vidi `docs/architecture/FAZA-5-IZVESTAJ.md`). Ikonice:
`installers/ikonica/napravi_ikonice.py`.

## Dokumentacija

* `docs/KORISNICKO-UPUTSTVO.md` – korisničko uputstvo
* `docs/installation/VODIC-ZA-INSTALACIJU.md` – instalacija korak po korak (jedan računar, server, povezivanje)
* `docs/architecture/TEHNICKI-IZVESTAJ.md` – tehnički izveštaj, testovi, poznata ograničenja
* `docs/installation/KOMPATIBILNOST.md` – kompatibilnost i rezultati testiranja po platformi
* `docs/architecture/ODLUKE.md` – arhitektonske odluke (ADR)
* `docs/architecture/PROVERA-ZAHTEVA.md` – zahtevi vlasnika i stanje
* `docs/architecture/FAZA-1…6-IZVESTAJ.md` – izveštaji po fazama
* `docs/database/IZVOZ-FORMAT.md` – format izvoza podataka firme
* `docs/legal/ZAKONSKI-ROKOVI.md` – zakonski rokovi i pitanja za pravnu proveru
* `docs/legal/ZASTITA-PODATAKA-O-LICNOSTI.md` – podaci o ličnosti u programu, pitanja za pravnika
* `docs/legal/LICENCE-ZAVISNOSTI.md` – licence biblioteka
