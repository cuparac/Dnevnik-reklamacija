# Dnevnik reklamacija

Desktop aplikacija za evidenciju i obradu reklamacija u veleprodaji (B2B) i maloprodaji (B2C).

**Status: Faza 1 – tehnički prototip.** Aplikacija još nema funkcije za reklamacije;
prototip proverava platformu, bazu, PDF, Excel, backup i Portable build.

## Pokretanje Portable verzije
1. Raspakujte `DnevnikReklamacija-<platforma>-Portable.zip`.
2. Windows: pokrenite `DnevnikReklamacija.exe`. macOS: otvorite `DnevnikReklamacija.app`
   (nepotpisana aplikacija: prvi put desni klik → Open).

Podaci se čuvaju van foldera aplikacije:
* Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija`
* macOS: `~/Library/Application Support/MJ/DnevnikReklamacija`

## Razvoj
Potrebno: [uv](https://docs.astral.sh/uv/) (instalira i Python 3.14).

```bash
uv sync
```

```bash
uv run pytest
```

```bash
uv run dnevnik-reklamacija
```

```bash
uv run dnevnik-reklamacija --smoke-test
```

Za razvoj sa odvojenim podacima postavite `DNEVNIK_DATA_ROOT=/neki/folder`.

## Portable build
Gradi se na računaru (ili CI runner-u) iste arhitekture kao ciljna platforma:

```bash
uv run python installers/pyinstaller/build_portable.py
```

Rezultat: `dist/DnevnikReklamacija-<Platforma>-Portable.zip`. Svih 5 platformi:
`.github/workflows/portable.yml`.

## Dokumentacija
* `docs/installation/KOMPATIBILNOST.md` – kompatibilnost i rezultati testiranja
* `docs/architecture/ODLUKE.md` – arhitektonske odluke
* `docs/architecture/FAZA-1-IZVESTAJ.md` – izveštaj Faze 1 i plan Faze 2
* `docs/legal/LICENCE-ZAVISNOSTI.md` – licence biblioteka
