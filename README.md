# Dnevnik reklamacija

Program za evidenciju i obradu reklamacija u maloprodaji (B2C) i veleprodaji (B2B), na srpskom jeziku.
Radi na jednom računaru bez interneta ili na više računara preko servera u firmi.

> **Stanje: verzija 0.1.0, probni rad.** Zvanično izdanje još nije objavljeno. Rokovi i dokumenti u programu
> čekaju pravnu proveru ([pitanja](docs/legal/ZAKONSKI-ROKOVI.md)).

![Kontrolna tabla: pregled reklamacija i rokova](docs/uputstva/slike/kontrolna-tabla.png)

*Podaci na slikama su izmišljeni. Crveni brojevi pripadaju uputstvu za prodavca.*

## Šta program radi

- **Reklamacije:** prijem, statusi, istorija, prilozi i fotografije, slanje robe na pregled.
- **Rokovi:** računa rokove za odgovor i rešavanje i upozorava na one koji ističu ili su istekli.
- **Dokumenti:** potvrda o prijemu, odgovor kupcu i drugi, u PDF-u, latinicom ili ćirilicom.
- **Izveštaji:** po periodu, prodavnici, zaposlenom i partneru, u PDF-u i Excel-u.
- **Više firmi i prodavnica:** numeracija, artikli, partneri i delatnosti vode se posebno za svaku firmu.
- **Korisnici i prava:** gotovi šabloni po radnom mestu, pojedinačna prava i ograničenje na prodavnicu ili firmu.
- **Uvoz i izvoz:** artikli i partneri iz Excel-a, izvoz svih podataka firme.
- **Pomoć u programu:** uputstvo za radno mesto prijavljenog korisnika i spisak novosti.

| Nova reklamacija | Odgovor kupcu |
|---|---|
| ![Unos nove reklamacije](docs/uputstva/slike/nova-reklamacija.png) | ![Odluka i odgovor kupcu](docs/uputstva/slike/odgovor.png) |

## Bezbednost podataka

- Baza i prilozi na računaru su šifrovani, a ključ je u sistemskom skladištu (Windows DPAPI, macOS Keychain).
- Nema podrazumevanih lozinki. Evidencija aktivnosti se ne može menjati iz programa.
- Rezervne kopije se prave automatski i pre svake nadogradnje baze, uz proveru ispravnosti.
- Veza sa serverom ide preko HTTPS-a, a prilozi su i na serveru šifrovani.
- U lokalnom radu podaci ne napuštaju računar. Program se povezuje na internet samo za ono što administrator
  koristi: proveru nadogradnje i slanje mejla.

## Preuzimanje

Dok nema zvaničnog izdanja, probni paketi su u [Actions](https://github.com/cuparac/Dnevnik-reklamacija/actions)
→ **portable** ili **server** → poslednje uspešno pokretanje → **Artifacts**. Za preuzimanje je potrebna prijava na
GitHub, a paketi se čuvaju 14 dana.

| Računar | Paket |
|---|---|
| Windows 10/11, 64-bitni (većina računara) | `DnevnikReklamacija-Windows-x64-Portable` |
| Windows 10, 32-bitni | `DnevnikReklamacija-Windows-x86-Portable` |
| Windows na ARM procesoru | `DnevnikReklamacija-Windows-ARM64-Portable` |
| Mac sa Apple procesorom, macOS 13 ili noviji | `DnevnikReklamacija-macOS-ARM64-Portable` |
| Mac sa Intel procesorom, macOS 13 ili noviji | `DnevnikReklamacija-macOS-Intel-Portable` |
| Server, Linux sa Docker-om | `DnevnikServer-Linux` |
| Server, Windows x64 | `DnevnikServer-Windows-x64` |

macOS paketi se prave samo na zahtev. Šta je i na čemu testirano: [kompatibilnost](docs/installation/KOMPATIBILNOST.md).

## Pokretanje na jednom računaru

1. Raspakujte ZIP. Instalacija i administratorska prava nisu potrebni.
2. Na Windows-u pokrenite `DnevnikReklamacija.exe`, a na Mac-u `DnevnikReklamacija.app`. Paketi još nisu digitalno
   potpisani, pa sistem pri prvom pokretanju može da prikaže upozorenje.
3. Program vas vodi kroz pravljenje firme i administratora.

Podaci su van foldera programa, pa ih zamena ili brisanje programa ne dira:

- Windows: `%LOCALAPPDATA%\MJ\DnevnikReklamacija`
- macOS: `~/Library/Application Support/MJ/DnevnikReklamacija`

Za server i povezivanje više računara pratite [vodič za instalaciju](docs/installation/VODIC-ZA-INSTALACIJU.md).

## Uputstva

| Za koga | Uputstvo |
|---|---|
| Prodavac | [1-PRODAVAC](docs/uputstva/1-PRODAVAC.md) |
| Rukovodilac, poslovođa, referent | [2-RUKOVODILAC](docs/uputstva/2-RUKOVODILAC.md) |
| Komercijalista | [3-KOMERCIJALISTA](docs/uputstva/3-KOMERCIJALISTA.md) |
| Magacin, knjigovodstvo, pregled | [4-MAGACIN-KNJIGOVODSTVO-PREGLED](docs/uputstva/4-MAGACIN-KNJIGOVODSTVO-PREGLED.md) |
| Administrator firme | [5-ADMINISTRATOR](docs/uputstva/5-ADMINISTRATOR.md) |
| Svi detalji | [Korisničko uputstvo](docs/KORISNICKO-UPUTSTVO.md) |
| Održavanje servera | [Uputstvo za server](docs/installation/UPUTSTVO-SERVER.md) |

Šta je novo: [novosti u programu](docs/uputstva/NOVOSTI.md).

## Za programere

Python 3.14, wxPython, SQLAlchemy i Alembic. Na računaru je SQLCipher baza, a na serveru FastAPI i PostgreSQL.
Potreban je [uv](https://docs.astral.sh/uv/), koji preuzima Python i zaključane verzije biblioteka.

```bash
uv sync
uv run dnevnik-reklamacija
```

Provere:

```bash
uv run pytest
uv run pyright
uv run dnevnik-reklamacija --gui-smoke --seconds 3
```

Testovi servera traže i serverske grupe:

```bash
uv sync --group server --group server-dev
uv run pytest tests/server
```

Da razvoj ne koristi prave podatke, postavite `DNEVNIK_DATA_ROOT` na drugi folder.

| Folder | Sadržaj |
|---|---|
| `src/reklamacije/core` | poslovna logika, bez interfejsa |
| `src/reklamacije/infrastructure` | baze, šifrovanje, kopije, dokumenti, veza sa serverom |
| `src/reklamacije/apps/desktop` | wxPython program |
| `src/reklamacije/apps/server` | FastAPI server |
| `installers` | portable paketi i instalacija servera |
| `tests` | testovi |

Portable paket se pravi na istoj vrsti računara za koju je namenjen:

```bash
uv run python installers/pyinstaller/build_portable.py
```

Pre izmena pročitajte [pravila projekta](.claude/skills/dnevnik-reklamacija/SKILL.md) i
[arhitektonske odluke](docs/architecture/ODLUKE.md). Ostalo:
[tehnički izveštaj](docs/architecture/TEHNICKI-IZVESTAJ.md),
[format izvoza](docs/database/IZVOZ-FORMAT.md),
[postupak izdanja](docs/installation/IZDANJE-PROGRAMA.md),
[podaci o ličnosti](docs/legal/ZASTITA-PODATAKA-O-LICNOSTI.md).

## Licenca

Licenca za korišćenje ovog koda nije objavljena; sva prava zadržava vlasnik programa. Korišćene biblioteke imaju
svoje licence: [spisak](docs/legal/LICENCE-ZAVISNOSTI.md).
