# Licence zavisnosti (provereno 06.12.2026, PyPI metapodaci)

| Paket | Licenca | Komercijalna distribucija u zatvorenom proizvodu |
|---|---|---|
| wxPython / wxWidgets | wxWindows Library Licence (LGPL-2.0+ sa izuzetkom) | Dozvoljena, i u binarnom obliku bez otvaranja koda |
| SQLAlchemy, Alembic, Mako | MIT | Da (zadržati obaveštenje o licenci) |
| ReportLab (open-source izdanje) | BSD | Da |
| openpyxl, et-xmlfile | MIT | Da |
| Pillow | MIT-CMU (HPND) | Da |
| mammoth 1.13.1 (ADR-055, pregled Word priloga); cobble 0.1.4 | BSD-2-Clause; cobble – BSD (po PyPI oznaci, paket ne nosi tekst licence) | Da, uz obaveštenje o licenci |
| charset-normalizer | MIT | Da |
| MarkupSafe | BSD-3-Clause | Da |
| typing-extensions | PSF-2.0 | Da |
| PyInstaller | GPL-2.0+ sa izuzetkom za bootloader | Da – izuzetak dozvoljava distribuciju zamrznutih aplikacija pod bilo kojom licencom |
| sqlcipher3-wheels / SQLCipher Community | zlib/libpng; SQLCipher BSD-stil | Da, uz navođenje autora (SQLCipher zahteva atribuciju) |
| pypdfium2 + PDFium (Faza 4) | BSD-3-Clause / Apache-2.0; ugrađene biblioteke PDFium-a pod svojim permisivnim licencama (FreeType – FTL, ICU – Unicode, libjpeg-turbo – IJG/BSD, libpng, zlib, OpenJPEG – BSD-2, Little CMS – MIT, Abseil – Apache-2.0, HarfBuzz – MIT…) | Da – tekstovi licenci su u `pypdfium2-*.dist-info/licenses` i moraju ići u THIRD-PARTY-NOTICES |
| Noto Sans (font) | SIL Open Font License 1.1 | Da – ugrađivanje i distribucija dozvoljeni; licenca (`OFL.txt`) ide uz font |
| pyright, nodejs-wheel-binaries | MIT | Samo razvoj, ne distribuira se |
| pytest | MIT | Samo razvoj, ne distribuira se |
| Python | PSF License | Da |
| truststore 0.10.5 (ADR-028, 7.4) – HTTPS ka serveru sa sertifikatima operativnog sistema; čist Python | MIT | Da (desktop program) |
| **Server (ADR-028, grupa `server`)** – samo na serveru, ne ulazi u desktop paket | | |
| FastAPI, pydantic, pydantic-core, anyio, annotated-types, annotated-doc, typing-inspection | MIT | Da |
| Starlette, Uvicorn, click, h11 | BSD-3-Clause | Da |
| psycopg 3 + psycopg-binary (ugrađeni libpq – PostgreSQL License, OpenSSL – Apache-2.0) | LGPL-3.0 | Da, kao nepromenjena biblioteka; ako se server isporučuje firmi, uz njega idu tekst LGPL-a i izvor/obaveštenje (biblioteka mora moći da se zameni) |
| cryptography 51.0.1 (ugrađeni OpenSSL – Apache-2.0) – šifrovanje priloga, ADR-029 | Apache-2.0 ili BSD-3-Clause | Da (samo server) |
| Pillow 13.0.0 – logo i slike (uz ReportLab, i na serveru) | MIT-CMU (HPND) | Da |
| pi-heif 1.4.0 – čitanje HEIC slika na serveru (ADR-063); ugrađeni libheif i libde265 | BSD-3-Clause; libheif i libde265 – LGPL-3.0 | Da, kao nepromenjena biblioteka, uz tekst LGPL-a i izvor. Patentna prava za HEVC nisu proverena – za pravnu proveru pre komercijalne distribucije |
| cffi | MIT | Da (samo server) |
| pycparser | BSD-3-Clause | Da (samo server) |
| PostgreSQL (baza servera) | PostgreSQL License (permisivna) | Da |
| Docker slike za Linux server (ADR-030, 7.6): `postgres:17`, `python:3.14-slim-trixie` (Debian), `uv` 0.13.13 u slici | PostgreSQL License; PSF + licence paketa Debian-a; uv – MIT ili Apache-2.0 | Slike preuzima i gradi računar firme (mi ih ne objavljujemo); paket servera nosi THIRD-PARTY-NOTICES za Python pakete servera |
| `ffmpeg` iz Debian-a, u slici servera (ADR-061) – smanjivanje video snimaka, pokreće se kao poseban program | GPL-2.0+ (Debian izdanje sa x264) | Preuzima ga računar firme od Debian-a pri gradnji slike; mi ga ne objavljujemo. Ako se jednom isporučuje gotova slika, uz nju idu tekst GPL-a i izvor. Patentna prava za H.264 nisu proverena – za pravnu proveru pre komercijalne distribucije |
| Docker slika `caddy:2.11.9-alpine` – HTTPS za pristup sa telefona (ADR-048) | Apache-2.0 + licence paketa Alpine-a | Slika se preuzima na računar firme samo ako se pristup uključi; mi je ne objavljujemo |
| PyInstaller bootloader u `dnevnik-server.exe` (Windows server) | GPL-2.0+ sa izuzetkom za bootloader | Da – licenca u THIRD-PARTY-NOTICES paketa servera |
| **Testovi servera (grupa `server-dev`)** – samo razvoj | | |
| pgembed (PostgreSQL 17 u okruženju projekta) | Apache-2.0 (GitHub; PyPI metapodaci bez licence) | Samo razvoj, ne distribuira se |
| httpx, httpcore, idna | BSD-3-Clause | Samo razvoj |
| certifi | MPL-2.0 | Samo razvoj |

THIRD-PARTY-NOTICES.txt je od Faze 5 u svakom Portable paketu i pravi se automatski pri build-u
(ADR-023). Wheel `sqlcipher3-wheels` ne sadrži tekst licence samog SQLCipher-a (Zetetic LLC,
BSD-stil, traži navođenje autora) – od Faze 6 pun tekst se čuva u repou
(`installers/pyinstaller/licenses/SQLCipher-LICENSE.md`, sa zvaničnog GitHub-a projekta) i
prilaže u obaveštenja. Ovo nije pravni savet; konačnu proveru treba da
potvrdi pravnik.
