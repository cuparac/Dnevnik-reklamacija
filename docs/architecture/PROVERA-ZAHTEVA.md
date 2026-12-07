# Provera zahteva vlasnika – stanje 06.12.2026 (dopunjeno posle svake faze; konačno stanje: odeljak „Stanje posle Faze 6“ na kraju)

Oznake: ✅ urađeno i testirano · 🟡 delimično · 📄 dokumentovano za kasniju fazu (tako je i
traženo) · ❌ nije urađeno, a trebalo je ili treba odluka.

Vlasnik je poslao 7 dokumenata: (1) glavni prompt, (2) lokalno čuvanje i offline,
(3) dodatni zahtev za lokalne podatke i sinhronizaciju, (4) zaštita, uređaji, prenosivost,
(5) vlasnik platforme, (6) završni arhitektonski zahtevi, (7) pluginovi i projektni skill.

## (1) Glavni prompt – obavezna Faza 1 (pogl. 3 i 21)

| Zahtev | Stanje | Dokaz / napomena |
|---|---|---|
| Provera Python verzija | ✅ | 3.13 / 3.14 / 3.15, KOMPATIBILNOST.md §1 |
| wxPython wheel za 5 arhitektura | ✅ | provereno na PyPI i u `uv.lock` |
| SQLAlchemy, SQLite, ReportLab, openpyxl, PyInstaller | ✅ | KOMPATIBILNOST.md §2 |
| Mogućnost nativnog Windows ARM64 build-a | 🟡 | paketi postoje za sve; **build nije napravljen** (nema Windows računara; CI pripremljen, nije pokrenut) |
| Mogućnost Windows x86 build-a | 🟡 | isto kao gore |
| Minimalna wxPython aplikacija | ✅ | `prototype_window.py`, pokrenuta (izvorni kod i zamrznuta verzija) |
| Veza sa SQLite bazom | ✅ | testovi `test_database.py` |
| Probni PDF i Excel | ✅ | testovi `test_documents.py` |
| Probni Portable build | 🟡 | ✅ macOS ARM64 (fizički), ✅ macOS Intel (samo Rosetta), ❌ 3 Windows paketa |
| Tabela kompatibilnosti sa traženim kolonama | ✅ | KOMPATIBILNOST.md |
| Netestirano jasno označeno | ✅ | KOMPATIBILNOST.md §3 |
| Struktura projekta | 🟡 | izmenjena (`src/` raspored, jedan spec umesto 5 foldera); obrazloženo u ADR-002, **čeka vašu saglasnost** |
| Zaključane verzije | ✅ | `pyproject.toml` + `uv.lock` |
| Izveštaj na kraju faze | ✅ | FAZA-1-IZVESTAJ.md |

## (1) Glavni prompt – ostala poglavlja (Faze 2–6)

| Poglavlje | Stanje |
|---|---|
| 5 multi-tenant, 7 firme/prodavnice, 8 numeracija, 9 B2C, 10 B2B, 11 statusi | 📄 Faza 2 (ADR-007, skill §8) |
| 12 zakonski rokovi – **istraživanje propisa** | ❌ još nije rađeno; prvi korak Faze 2, pre koda za rokove |
| 6 glavni prozor, 15 pretraga | ✅ Faza 3 – vidi odeljak „Stanje posle Faze 3“ |
| 13 dokumenti, 14 izveštaji | 📄 Faza 4; ❌ nedostaje slobodan font za distribuciju |
| 16 Portable: struktura `Data/` pored exe-a | zamenjeno kasnijim zahtevom (ADR-003) |
| 16.4 Nadogradnja ne briše podatke | 🟡 testirano premeštanje i brisanje foldera; zamena **novijom** verzijom nije testirana (postoji samo 0.1.0) |
| 17 baza i backup | 🟡 ✅ backup baze (Backup API, WAL, provera, rotacija); ❌ vraćanje iz kopije, backup priloga, Alembic – Faza 2 |
| 18 bezbednost | 📄 Faza 2 |
| 20 testovi (22 stavke) | 🟡 od relevantnih za Fazu 1 urađeni: PDF, Excel, backup, Portable režim (lokacija); ostalo uz Faze 2–5 |

## (2) i (3) Lokalno čuvanje, offline, sinhronizacija

| Zahtev | Stanje |
|---|---|
| Lokacija `%LOCALAPPDATA%\MJ\DnevnikReklamacija` / `~/Library/Application Support/MJ/...` | ✅ implementirano i testirano (Windows putanja testirana simulacijom, ne na Windows-u) |
| Ne pored exe-a, ne Desktop/Downloads, bez admin prava | ✅ |
| Brisanje/premeštanje Portable foldera ne dira podatke | ✅ testirano na macOS-u |
| Provera upisa, bez tihog premeštanja | ✅ test `test_not_writable_raises_clear_error` |
| Zaštita, a ne samo skrivanje foldera | 🟡 dozvole 700 na macOS-u; enkripcija – ADR-006 čeka odluku |
| Backup Backup API-jem uz WAL | ✅ test `test_backup_includes_wal_data` |
| Kompletna lokalna kopija priloga, offline pregled, pretraga, izveštaji | 📄 Faze 2–4 |
| Prikaz statusa veze | 🟡 statusna traka prikazuje „Lokalni režim – server nije podešen“; Online/Offline/Sinhronizacija – serverska faza |
| Priprema za sinhronizaciju (UUID, verzije, red izmena, konflikti) | 📄 ADR-010; UUID v7 proveren u Python 3.14 |
| 11 test-scenarija iz dokumenta (3) | 📄 većina zahteva reklamacije i priloge (Faza 2–5); urađeni: 7 (premeštanje foldera), delimično 8 i 9 |
| Offline režim samo za pregled | ❌ kontradikcija bez servera – ADR-011 čeka odluku |

## (4) Zaštita, uređaji, prenosivost

| Zahtev | Stanje |
|---|---|
| Enkripcija baze | 🟡 SQLCipher testiran samostalno na macOS ARM64; nije u aplikaciji; ADR-006 |
| Enkripcija priloga, čuvanje ključeva (DPAPI/Keychain) | ❌ samo predlog; nije testirano |
| Zaključavanje posle neaktivnosti, ograničen offline pristup | 📄 Faza 2 / serverska faza |
| Upravljanje uređajima | 📄 serverska faza (šema u Fazi 2) |
| Slobodan prostor na disku | ✅ osnovna provera pri pokretanju; upozorenje u GUI-ju za malo prostora |
| Integritet baze pri pokretanju | ✅ |
| Integritet priloga, nema nepotpunog čuvanja | 📄 Faza 2 (predlog: prilozi u transakcionoj SQLCipher bazi) |
| Izvoz/uvoz kompletnih podataka | 📄 Faza 4 |
| Neizmenjiv audit | 📄 ADR-009 (append-only trigeri + heš lanac) |
| Oporavak: čuvanje oštećene baze | 📄 Faza 2; ✅ backup ne pravi kopiju od oštećene baze (test) |

## (5) i (6) Vlasnik platforme, uloge, komercijalizacija

| Zahtev | Stanje |
|---|---|
| Platform Owner odvojen od Tenant Administratora, bez podrazumevanog pristupa podacima | 📄 ADR-008, skill §1 |
| Uloge Manager / Operator / Read Only, ovlašćenja po pravnom licu, prodavnici i B2B/B2C | 📄 ADR-008 |
| Bez podrazumevanih lozinki i backdoor-a, bezbedno kreiranje vlasničkog naloga | 📄 ADR-008 (u kodu do sada nema nikakvih naloga) |
| Licence/pretplate odvojene od logike | 📄 ADR-008, skill §8 |
| Git repozitorijum | 🟡 `git init` urađen; **nijedan commit** (commit samo na vaš zahtev) |
| Redovna rezervna kopija koda, nezavisnost od jednog računara | ❌ nema udaljenog repozitorijuma; CI ne može da radi bez GitHub-a (ili druge usluge) |
| Provera licenci | ✅ LICENCE-ZAVISNOSTI.md (nije pravni savet) |
| Dokumentovan build za sve platforme | 🟡 README + `portable.yml`; Windows postupak nije isproban |
| Pravna usklađenost sa zaštitom podataka | 📄 za pravnu proveru; tehnika je ne garantuje |

## (7) Pluginovi i projektni skill

| Zahtev | Stanje |
|---|---|
| Procena Superpowers, Security Guidance, Context7, Code Review, Pyright LSP | ✅ ALATI-ZA-RAZVOJ.md (poreklo, održavanje, dozvole, rizici) |
| Ništa neprovereno nije instalirano | ✅ ništa nije instalirano |
| Skill `.claude/skills/dnevnik-reklamacija/SKILL.md` | ✅ |
| Skill sprečava odstupanje bez obrazloženja | ✅ pravilo 0; `CLAUDE.md` ga učitava u svakoj sesiji |
| Bez povećanja troška | ✅ Security Guidance odbijen; pravilo upisano u skill |

## Odluke vlasnika (06.12.2026)
Odobreno: struktura (ADR-002), enkripcija (ADR-006), lokalni režim (ADR-011), font Noto Sans
(ADR-013 – ugrađen i testiran), Pyright (ADR-014 – u projektu; globalna instalacija za
pyright-lsp i izmena PATH-a nisu urađene), prvi commit i GitHub repozitorijum.

## Stanje posle Faze 3 (06.12.2026)

| Zahtev (glavni prompt) | Stanje | Gde |
|---|---|---|
| §6 moderan izgled, bočni meni, kartice, boje statusa | ✅ | `main_frame.py`, `widgets.py`, `theme.py` |
| §6 gornja traka: firma (ako ih je više), pravno lice, B2B/B2C, prodavnica + „sve prodavnice“ | ✅ | `main_frame.py` |
| §6 kontrolna tabla: 8 brojki (klik filtrira tabelu) | ✅ | `views/complaints.py` |
| §6 tabela sa sortiranjem, filterima, pretragom, velikim brojem zapisa | ✅ | virtuelna tabela, stranice po 100; izmereno na 10.000 reklamacija: pretraga 7–75 ms |
| §6 potvrde pre radnji, srpska latinica, DD.MM.GGGG, RSD, priprema za ćirilicu | ✅ | `widgets.confirm`, `presenters.py`, `i18n.py` (testovi) |
| §7 pravna lica (sa logom) i prodavnice (numeracija, aktivna/neaktivna) | ✅ | Organizacija |
| §9/§10 unos B2C i B2B, partneri sa ugovorenim rokovima | ✅ | `complaint_dialogs.py`, Poslovni partneri |
| §11 statusi, istorija, odgovori, izjašnjenje, produženje, rešavanje, prilozi | ✅ | detalj reklamacije |
| §15 pretraga: broj, kupac, pravno lice, prodavnica, artikal, serijski broj, datum prijema, datum kupovine, status, istekli rokovi | ✅ | filter traka + gornja traka |
| Korisnici, uloge, opseg prava | ✅ | Korisnici |
| Obaveštenja i podsetnici | ✅ | Obaveštenja (broj u meniju) |
| Podešavanja, praznici, zakonska pravila (pregled), rezervne kopije, bezbednost/audit | ✅ | Podešavanja |
| Prvo pokretanje, prijava, zaključavanje, promena lozinke | ✅ | `dialogs.py` (ADR-018) |
| §13 dokumenti, štampa, §14 izveštaji, izvoz podataka | ✅ Faza 4 (vidi ispod) |
| Windows i macOS Intel | 🟡 pripremljeno, nije testirano |

## Stanje posle Faze 4 (07.12.2026)

| Zahtev (glavni prompt) | Stanje | Gde |
|---|---|---|
| §13 potvrda o prijemu, odgovor, obaveštenje o produženju roka, zahtev za dodatnu dokumentaciju, dokument o realizaciji | ✅ | `core/documents/templates.py`, detalj → „Dokumenti / štampa…“ |
| §13 interni izveštaji (interni list reklamacije), evidencija reklamacija | ✅ | interni list; Izveštaji → Evidencija reklamacija |
| §13 profesionalan PDF, latinica i ćirilica, Unicode font, podaci pravnog lica i prodavnice na svakom dokumentu | ✅ | `infrastructure/documents/pdf.py`, pismo po pravnom licu (ADR-022) |
| §13 pregled pre štampe, štampa direktno iz programa | ✅ (macOS) | `apps/desktop/pdf_preview.py` (pypdfium2); štampa na fizičkom štampaču **nije isprobana** – proveren je sistemski dijalog i PDF |
| Izdati dokument sačuvan uz reklamaciju, audit, datum potvrde u evidenciji | ✅ | `DocumentService.issue` |
| §14 izveštaji po periodu, prodavnici, artiklu, kupcu, statusu; prihvaćene/odbijene; istekli rokovi; prosečno vreme rešavanja; po zaposlenom; poređenje godina | ✅ | `core/services/reports.py`, stranica Izveštaji |
| §14 izvoz u PDF i Excel, izbor perioda | ✅ | Izveštaji (brzi izbor perioda ili od–do) |
| Izvoz kompletnih podataka firme (verzionisan, dokumentovan, sa prilozima i vezama), kontrolisan uvoz bez dupliranja | ✅ | `core/services/transfer.py`, `docs/database/IZVOZ-FORMAT.md` |
| Windows i macOS Intel | 🟡 pripremljeno, nije testirano (macOS Intel paket nije ponovo napravljen u Fazi 4) |


## Stanje posle Faze 5 i 6 (07.12.2026) – konačno

Gornje tabele (1)–(7) su stanje iz Faze 1; mnoge stavke označene 📄/❌ urađene su u kasnijim
fazama – važi ova tabela.

| Zahtev | Stanje | Gde / napomena |
|---|---|---|
| Portable ZIP za 5 platformi (§16.5) | ✅ macOS ARM64 (fizički), 🟡 macOS Intel (Rosetta 2), 🟡 Windows x86/x64/ARM64 (CI virtuelne mašine) | FAZA-5-IZVESTAJ, KOMPATIBILNOST |
| Faza 5: čista instalacija | ✅ | smoke/GUI provera iz raspakovanog ZIP-a sa praznim folderom podataka (macOS lokalno, Windows na CI-ju) |
| Faza 5: nadogradnja (§16.4) | ✅ | migracija + kopija pre migracije (testovi); stvarna provera Faza 3 → trenutna verzija (TEHNICKI-IZVESTAJ §4.3) |
| Faza 5: prenos podataka | ✅ | izvoz/uvoz firme (`test_transfer`), kopija na drugi računar uz ključ za oporavak (`test_backup`) |
| 20 testiranje – 22 obavezna testa | ✅ | mapa u TEHNICKI-IZVESTAJ §4.2 |
| Oštećena baza: ponuditi oporavak iz kopije | ✅ Faza 6 | ADR-024 (ranije samo poruka i izlaz) |
| Enkripcija, ključ u Keychain/DPAPI | ✅ macOS / 🟡 Windows DPAPI | DPAPI test prošao na CI-ju (x64, x86, ARM64), nije na fizičkom računaru |
| THIRD-PARTY-NOTICES u paketu | ✅ | uključujući pun tekst licence SQLCipher-a (Faza 6) |
| Zahtevi vlasnika posle ručne provere na Windows-u | ✅ macOS / 🟡 Windows (čeka novi CI paket) | ADR-025: lozinka po pravilu administratora, datumi sa tačkama i kalendarom, obavezna polja „*“, izmena artikala, šifarnik i uvoz iz Excel-a, šablon dokumenata |
| Faza 6: testovi, ispravke, dokumentacija, korisničko uputstvo, README, tehnički izveštaj | ✅ | FAZA-6-IZVESTAJ |
| §23 uputstva: pokretanje, backup/restore, nadogradnja; kompatibilnost; ograničenja | ✅ | KORISNICKO-UPUTSTVO (u paketu UPUTSTVO.txt), KOMPATIBILNOST, TEHNICKI-IZVESTAJ §6 |
| Potpisivanje paketa | ❌ | odluka vlasnika (kupovina sertifikata) |
| Pravna provera rokova i tekstova, zaštita podataka o ličnosti | ❌ | za pravnika (N1–N7) |
| Fizički Windows računar | ❌ | nije dostupan – preporuka pre prodaje |
