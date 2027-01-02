<p align="center">
  <img src="src/reklamacije/assets/icons/ikonica.png" alt="Logo programa Dnevnik reklamacija" width="112">
</p>

<h1 align="center">Dnevnik reklamacija</h1>

<p align="center">
  <b>Od prijema robe do odgovora kupcu, sa rokovima pod kontrolom.</b><br>
  Program za evidenciju i obradu reklamacija u maloprodaji i veleprodaji, na srpskom jeziku.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/verzija-0.9.0-1F3A5F" alt="Verzija 0.9.0">
  <img src="https://img.shields.io/badge/Windows-x86_%7C_x64_%7C_ARM64-2563EB" alt="Windows x86, x64 i ARM64">
  <img src="https://img.shields.io/badge/macOS-Apple_%7C_Intel-475569" alt="macOS, Apple i Intel">
  <img src="https://img.shields.io/badge/pregledač-računar_%7C_telefon-0F766E" alt="Rad u pregledaču, na računaru i telefonu">
  <img src="https://img.shields.io/badge/Android-u_probi-3DDC84?logo=android&logoColor=white" alt="Aplikacija za Android, u probi">
  <img src="https://img.shields.io/badge/server-Linux_%7C_Windows-15803D" alt="Server za Linux i Windows">
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white" alt="Python 3.14">
</p>

<p align="center">
  <a href="#mogućnosti">Mogućnosti</a> ·
  <a href="#u-pregledaču-i-na-telefonu">Pregledač i telefon</a> ·
  <a href="#kako-radi">Kako radi</a> ·
  <a href="#preuzimanje">Preuzimanje</a> ·
  <a href="#uputstva">Uputstva</a> ·
  <a href="#u-planu">U planu</a> ·
  <a href="#za-programere">Za programere</a>
</p>

![Kontrolna tabla sa brojem reklamacija po statusu, filterima i rokovima](docs/readme/kontrolna-tabla.png)

> [!NOTE]
> Verzija 0.9.0 je pripremljena za početak rada, a zvanično izdanje još nije objavljeno. Zakonski rokovi i dokumenti čekaju
> [pravnu proveru](docs/legal/ZAKONSKI-ROKOVI.md). Podaci na slikama su izmišljeni.

## Mogućnosti

| | |
|---|---|
| **Reklamacije** | Prijem, statusi, istorija svake promene, prilozi sa pregledom slika, PDF-a, Word-a i Excel-a u programu, video snimci, slanje robe na pregled |
| **Rokovi** | Računanje rokova za odgovor i rešavanje uz državne praznike, upozorenje pre isteka i posle njega, produženje uz saglasnost kupca |
| **Provere po zakonu** | Reklamacija se ne zatvara bez odgovora kupcu; upozorenje kada nedostaje saglasnost kupca ili datumi nisu ispravni |
| **Odgovor i poruka kupcu** | Gotova obrazloženja i predlozi, tekst SMS poruke sa podacima koje zakon traži i telom za vansudsko rešavanje prema mestu |
| **Dokumenti** | Potvrda o prijemu, odgovor kupcu i drugi, u PDF-u, latinicom ili ćirilicom |
| **Izveštaji** | Po periodu, prodavnici, zaposlenom i partneru, u PDF-u i Excel-u |
| **Više firmi** | Posebna numeracija, artikli, partneri i delatnosti za svaku firmu |
| **Korisnici i prava** | Šabloni po radnom mestu, pojedinačna prava, ograničenje na prodavnicu ili firmu |
| **Uvoz i izvoz** | Artikli i partneri iz Excel-a, izvoz svih podataka firme |
| **Evidencija aktivnosti** | Administrator vidi ko je šta uradio: nalog i prodavac, reklamacija, izbor perioda i korisnika |
| **Nadogradnja** | Iz programa, iz fajla ili sa interneta, uz rezervnu kopiju pre zamene i spisak novosti posle nje |
| **Pomoć** | Uputstvo za radno mesto prijavljenog korisnika i novosti, u samom programu |

<table>
  <tr>
    <td width="50%"><img src="docs/readme/nova-reklamacija.png" alt="Prozor za unos nove reklamacije"><br><sub><b>Unos reklamacije</b>: podaci prodavnice se popunjavaju sami</sub></td>
    <td width="50%"><img src="docs/readme/detalj-rukovodilac.png" alt="Reklamacija sa podacima, karticama i radnjama"><br><sub><b>Vođenje reklamacije</b>: sve radnje i istorija na jednom mestu</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/readme/potvrda.png" alt="Pregled potvrde o prijemu pre štampe"><br><sub><b>Dokumenti</b>: pregled pre štampe ili čuvanja u PDF-u</sub></td>
    <td width="50%"><img src="docs/readme/izvestaji.png" alt="Ekran sa izveštajima"><br><sub><b>Izveštaji</b>: izbor perioda, štampa i Excel</sub></td>
  </tr>
</table>

![Kartica Prilozi: spisak fajlova levo, slika oštećene gume desno](docs/readme/prilozi.png)

<p align="center"><sub><b>Prilozi</b>: slike, PDF, Word i Excel se vide odmah u programu, uz uvećanje i listanje strana</sub></p>

## U pregledaču i na telefonu

Firma koja ima server može da radi i bez programa na računaru. Podaci su isti, a uređaj odobrava administrator
jednokratnim kodom.

| | Program | Pregledač | Android aplikacija |
|---|---|---|---|
| Uređaj | Windows, macOS | računar ili telefon | telefon sa Androidom 9 ili novijim |
| Stanje | probni rad | probni rad | prva probna verzija |
| Unos reklamacija | B2C i B2B | B2C i B2B | samo B2C |
| Slike, statusi i odgovori | da | da | da |
| Pregled priloga | slike, PDF, Word, Excel; video u drugom programu | slike, PDF i video, ostalo se preuzima | slike i PDF |
| Slanje video snimka | da | da | ne |
| Poruka kupcu (SMS) | sastavlja je, kopira se | sastavlja je i otvara u porukama telefona | ne |
| Izveštaji | da | da | ne |
| Administracija | da | ne | ne |
| Bez veze sa serverom | pregled, a u prodavnici i unos B2C | ne | ne |

![Spisak reklamacija u pregledaču na računaru](docs/readme/veb-racunar.png)

<p align="center"><sub><b>Pregledač na računaru</b>: spisak, rokovi, pretraga i izveštaji</sub></p>

<table>
  <tr>
    <td width="41%" align="center"><img src="docs/readme/veb-telefon.png" alt="Rad u pregledaču na telefonu: spisak i jedna reklamacija"><br><sub><b>Pregledač na telefonu</b>: ništa se ne instalira</sub></td>
    <td width="59%" align="center"><img src="docs/readme/android.png" alt="Android aplikacija: početna, spisak i tok reklamacije"><br><sub><b>Android aplikacija</b> (u probi): početna sa najhitnijim reklamacijama, spisak i tok reklamacije</sub></td>
  </tr>
</table>

## Kako radi

Program može da radi na dva načina. Firma može da počne na jednom računaru, pa kasnije pređe na server.

```mermaid
flowchart LR
    subgraph A["Jedan računar"]
        P1["Program"] --> B1[("Šifrovana baza<br>na računaru")]
    end
    subgraph B["Više računara"]
        P2["Računar u prodavnici"] -- HTTPS --> S["Server u firmi"]
        P3["Računar u kancelariji"] -- HTTPS --> S
        P4["Pregledač ili telefon"] -- HTTPS --> S
        S --> B2[("PostgreSQL i<br>šifrovani prilozi")]
        S --> K[("Rezervne kopije")]
    end
```

| | Jedan računar | Server i više računara |
|---|---|---|
| Za koga | jedna prodavnica, jedan računar | više računara ili prodavnica |
| Internet | nije potreban | nije potreban ako su svi u istoj mreži |
| Kada nema veze sa serverom | ne odnosi se | pregled podataka; na računaru prodavnice i unos nove B2C reklamacije |

## Bezbednost podataka

- Baza i prilozi na računaru su šifrovani, a ključ je u sistemskom skladištu (Windows DPAPI, macOS Keychain).
- Administrator određuje koje prodavnice i firme korisnik vidi. To proverava i server, ne samo program.
- Program se zaključava posle neaktivnosti i tada sakriva sve prozore. Vreme određuje administrator.
- Nema podrazumevanih lozinki. Evidencija aktivnosti se ne može menjati iz programa.
- Rezervne kopije se prave automatski i pre svake nadogradnje baze, uz proveru ispravnosti.
- Veza sa serverom ide preko HTTPS-a, a prilozi su i na serveru šifrovani.
- Administrator vidi prijave i neuspele pokušaje sa IP adresom i može odmah da opozove uređaj.
- Android aplikacija se zaključava posle 2 minuta van upotrebe i otključava otiskom prsta ili PIN-om telefona.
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

### Pokretanje na jednom računaru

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

## U planu

| | |
|---|---|
| **Pre zvaničnog izdanja** | Pravna provera rokova i dokumenata, proba rada prodavnice bez interneta na Windows-u, početak rada u prodavnicama |
| **Telefon** | Aplikacija za Android: proba na pravim telefonima, pa podela zaposlenima ([odluka](docs/architecture/PREDLOG-TELEFON.md)) |
| **Verzija 1.0** | Instalacija za Windows i potpisan program, uz portable pakete |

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
| `android` | aplikacija za Android (Flutter), u probi |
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
