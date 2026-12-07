# Licence zavisnosti (provereno 06.12.2026, PyPI metapodaci)

| Paket | Licenca | Komercijalna distribucija u zatvorenom proizvodu |
|---|---|---|
| wxPython / wxWidgets | wxWindows Library Licence (LGPL-2.0+ sa izuzetkom) | Dozvoljena, i u binarnom obliku bez otvaranja koda |
| SQLAlchemy, Alembic, Mako | MIT | Da (zadržati obaveštenje o licenci) |
| ReportLab (open-source izdanje) | BSD | Da |
| openpyxl, et-xmlfile | MIT | Da |
| Pillow | MIT-CMU (HPND) | Da |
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

THIRD-PARTY-NOTICES.txt je od Faze 5 u svakom Portable paketu i pravi se automatski pri build-u
(ADR-023). Wheel `sqlcipher3-wheels` ne sadrži tekst licence samog SQLCipher-a (Zetetic LLC,
BSD-stil, traži navođenje autora) – od Faze 6 pun tekst se čuva u repou
(`installers/pyinstaller/licenses/SQLCipher-LICENSE.md`, sa zvaničnog GitHub-a projekta) i
prilaže u obaveštenja. Ovo nije pravni savet; konačnu proveru treba da
potvrdi pravnik.
