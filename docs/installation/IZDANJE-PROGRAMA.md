# Izdanje programa za online nadogradnju – postupak vlasnika (ADR-031)

Program na računarima prihvata novu verziju preko interneta **samo** ako je izdanje na GitHub-u
objavljeno i potpisano ključem čiji je javni deo ugrađen u program. Izdanje potpisuje **CI**, ali tek
kada ga vi odobrite na GitHub-u (izmena ADR-031 od 11.12.2026). Ključ je tajna GitHub okruženja
„izdanje“; zato je **dvostepena prijava na GitHub obavezna** – ko preuzme vaš GitHub nalog, mogao
bi da odobri izdanje.

## 1. Priprema (jednom)

1. **Dvostepena prijava** na GitHub nalogu (Settings → Password and authentication → passkey ili
   aplikacija za kodove), ako već nije uključena.
2. **Okruženje „izdanje“**: repozitorijum → Settings → Environments → **New environment** → ime
   `izdanje` →
   * **Required reviewers**: dodajte sebe → Save protection rules;
   * **Deployment branches and tags**: „Selected branches and tags“ → Add rule → tip **Tag**,
     šablon `v*`.
3. **Ključ**: na svom Mac-u, u folderu projekta:
   ```
   uv run python installers/release/izdanje.py ci-kljuc
   ```
   Komanda ispiše dve vrednosti (ništa ne upisuje na disk):
   * **tajnu** – u okruženju `izdanje` → Environment secrets → **Add secret**, ime `IZDANJE_KLJUC`,
     vrednost = taj red. Posle toga zatvorite prozor terminala. Tajnu ne čuvajte nigde drugde: ako se
     izgubi, napravi se nova (odeljak 4);
   * **javni ključ** – pošaljite ga (nije tajna); upisuje se u program (`RELEASE_KEYS` u
     `src/reklamacije/infrastructure/release.py`). Od te verzije program prihvata izdanja iz CI-ja.

Računari koji već imaju program bez ugrađenog ključa tu verziju dobijaju **jednom** ručno
(„Nadogradi iz ZIP fajla…“); posle toga online.

## 2. Nova verzija

1. Povećajte verziju na **dva** mesta (moraju biti iste – proverava test): `version` u
   `pyproject.toml` i `__version__` u `src/reklamacije/__init__.py` (npr. `1.1.0`), pa `uv lock`.
2. Ako nova verzija programa ne radi sa starijim serverom ili server sa starijim programom: podignite
   `MIN_CLIENT_VERSION` u `src/reklamacije/apps/server/app.py` i prvo nadogradite server.
3. Commit i push, pa oznaka verzije **sa opisom izmena** (taj tekst računari prikazuju pre
   nadogradnje):
   ```
   git tag -a v1.1.0 -m "Novo u verziji 1.1.0: …"
   git push origin v1.1.0
   ```
4. CI (`portable`) gradi svih 5 platformi (oko 15–20 minuta), pa posao **izdanje** čeka vaše
   odobrenje: GitHub šalje obaveštenje; Actions → pokretanje → **Review deployments** → štiklirajte
   `izdanje` → **Approve and deploy**.
5. Posao potom: proveri da oznaka odgovara verziji programa, napravi opis izdanja sa kontrolnim
   zbirovima, potpiše ga, proveri potpis i pakete kao što će ih proveriti program i **objavi**
   izdanje (pet ZIP-ova, `IZDANJE.json`, `IZDANJE.json.sig`). Ako bilo šta ne uspe – ništa se ne
   objavljuje.

Od tog trenutka „Proveri nadogradnju“ na računarima nudi novu verziju. Ako izdanje ne odobrite
(**Reject**), ništa se ne objavljuje; oznaku možete obrisati.

## 3. Šta program proverava

* samo poslednje **objavljeno** izdanje (nacrti i pre-release se ne vide);
* potpis `IZDANJE.json` jednim od ugrađenih javnih ključeva; oznaka izdanja = verzija u opisu;
* verzija mora biti novija od instalirane; paket za platformu računara mora postojati;
* preuzeti ZIP mora imati tačno potpisanu veličinu i SHA-256;
* dalje kao nadogradnja iz ZIP-a (PAKET.json, platforma, putanje u paketu, kopija, zamena).

Ako bilo šta ne odgovara, program ne nadograđuje i kaže zašto.

## 4. Gubitak ili sumnja na krađu ključa ili GitHub naloga

* **Tajna obrisana ili izgubljena** (npr. greškom obrisana na GitHub-u): dok je stari javni ključ u
  programu, može se samo napraviti novi ključ (odeljak 1, korak 3) – nova verzija sa novim javnim
  ključem tada se jednom instalira ručno iz ZIP-a.
* **Sumnja da je GitHub nalog preuzet**: odmah promenite lozinku i dvostepenu prijavu, obrišite tajnu
  `IZDANJE_KLJUC`, proverite Releases (obrišite izdanje koje niste odobrili), napravite novi ključ i
  stari javni ključ izbacite iz programa; ta verzija se jednom instalira ručno iz ZIP-a.
* Administratori firmi i dalje sami biraju kada nadograđuju (nadogradnja je uvek na klik), a pre
  zamene se pravi kopija podataka.

## Za kasnije (odluka vlasnika 11.12.2026)

- **Ključ samo kod vlasnika** (jača zaštita – ne zavisi od GitHub naloga): `izdanje.py novi-kljuc`
  (šifrovan lozinkom) i `izdanje.py potpisi` već postoje; dodati jednu komandu
  (`izdanje.py objavi vX.Y.Z`) koja preuzme `IZDANJE.json` iz nacrta, potpiše ga, doda potpis i
  objavi izdanje (vlasnik upisuje samo lozinku ključa i GitHub token, koji se ne čuva). Prelazak bez
  ručne nadogradnje: izdanje potpisano CI ključem donosi novi javni ključ.
- **Rezervni ključ**: drugi ključ (USB u sefu / osoba od poverenja), njegov javni ključ ugrađen u
  program pored glavnog – gubitak ili krađa glavnog ključa bez ručne nadogradnje računara.
