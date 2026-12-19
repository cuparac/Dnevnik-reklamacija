# Izdanje programa za online nadogradnju – postupak vlasnika (ADR-031)

Izdanje se pravi **bez ključa** (izmena ADR-031 od 11.12.2026): CI na GitHub-u gradi pakete i
objavljuje izdanje tek kada ga vi odobrite. Program preko interneta prihvata samo izdanje koje je
napravio taj CI posao (na GitHub-u autor `github-actions[bot]`), preuzeto preko HTTPS-a iz ovog
repozitorijuma, sa tačnom veličinom i kontrolnim zbirom (SHA-256) paketa.

Zaštita zato zavisi od vašeg GitHub naloga: ko ga preuzme, mogao bi da napravi i odobri izdanje.
**Dvostepena prijava na GitHub je obavezna.**

## 1. Priprema (jednom, oko 2 minuta)

1. **Dvostepena prijava** na GitHub nalogu (Settings → Password and authentication → passkey ili
   aplikacija za kodove), ako već nije uključena.
2. **Okruženje „izdanje“**: repozitorijum → Settings → Environments → **New environment** → ime
   `izdanje` →
   * **Required reviewers**: dodajte sebe → **Save protection rules**;
   * **Deployment branches and tags**: „Selected branches and tags“ → **Add deployment branch or tag
     rule** → tip **Tag**, šablon `v*`.

   Bez ovog koraka CI bi objavio izdanje **bez** vašeg odobrenja.

## 2. Nova verzija

1. Povećajte verziju na **dva** mesta (moraju biti iste – proverava test): `version` u
   `pyproject.toml` i `__version__` u `src/reklamacije/__init__.py` (npr. `1.1.0`), pa `uv lock`.
   Izmena bez nove verzije (npr. probni paket): povećajte `__revision__` u istom fajlu – po njemu program
   zna da je server noviji (ADR-040).
2. Ako nova verzija programa ne radi sa starijim serverom ili server sa starijim programom: podignite
   `MIN_CLIENT_VERSION` u `src/reklamacije/apps/server/app.py` i prvo nadogradite server.
3. Commit i push, pa oznaka verzije **sa opisom izmena** (taj tekst računari prikazuju pre
   nadogradnje):
   ```
   git tag -a v1.1.0 -m "Novo u verziji 1.1.0: …"
   git push origin v1.1.0
   ```
4. CI (`portable`) gradi svih 5 platformi i pakete servera (Linux, Windows x64 – sa testovima i
   probnom instalacijom, kao ručno pokretanje `server`), oko 20–30 minuta, pa posao **izdanje** čeka vaše
   odobrenje: GitHub šalje obaveštenje; Actions → pokretanje → **Review deployments** → štiklirajte
   `izdanje` → **Approve and deploy**.
5. Posao potom proveri da oznaka odgovara verziji programa, napravi `IZDANJE.json` (veličina i
   SHA-256 svakog paketa programa), proveri ga sa paketima i **objavi** izdanje: pet ZIP-ova programa,
   dva paketa servera, `IZDANJE.json` i `KONTROLNI-ZBIROVI.txt` (SHA-256 svih paketa, za ručnu proveru).
   Program za online nadogradnju koristi samo svoj ZIP; Linux server preuzima svoj paket
   (`nadogradi.sh`, ADR-037 – `IZDANJE.json` ima i `server_paketi`), Windows server ručno.
   Ako bilo šta ne uspe – ništa se ne objavljuje.

Od tog trenutka „Proveri nadogradnju“ na računarima nudi novu verziju. Ako izdanje odbijete
(**Reject**), ništa se ne objavljuje; oznaku možete obrisati.

**Ne objavljujte izdanje ručno** (Releases → Draft a new release): program takvo izdanje odbija.

## 3. Šta program proverava

* samo poslednje **objavljeno** izdanje ovog repozitorijuma (nacrti i pre-release se ne vide), preko
  HTTPS-a sa proverenim sertifikatom;
* izdanje je napravio CI (`github-actions[bot]`) i svi fajlovi su iz tog izdanja;
* oznaka izdanja = verzija u `IZDANJE.json`; verzija novija od instalirane; postoji paket za
  platformu računara; preuzeti ZIP ima tačnu veličinu i SHA-256;
* ako je u program ugrađen javni ključ (`RELEASE_KEYS`, za kasnije) – i potpis vlasnika;
* dalje kao nadogradnja iz ZIP-a (PAKET.json, platforma, putanje u paketu, kopija, zamena).

Ako bilo šta ne odgovara, program ne nadograđuje i kaže zašto. Nadogradnju uvek pokreće
administrator firme klikom, a pre zamene se pravi kopija podataka.

## 4. Sumnja da je GitHub nalog preuzet

Odmah promenite lozinku i dvostepenu prijavu (i opozovite tokene: Settings → Developer settings),
proverite Releases i obrišite izdanje koje niste odobrili, i proverite Actions i
`.github/workflows` (neodobrene izmene). Administratore firmi obavestite da ne nadograđuju dok ne
proverite.

## Za kasnije (odluka vlasnika 11.12.2026)

- **Ključ samo kod vlasnika** (jača zaštita – ne zavisi od GitHub naloga): `izdanje.py novi-kljuc`
  (šifrovan lozinkom) i `izdanje.py potpisi` već postoje, a program već zahteva potpis čim je javni
  ključ ugrađen (`RELEASE_KEYS`). Dodati jednu komandu (`izdanje.py objavi vX.Y.Z`) koja preuzme
  `IZDANJE.json` iz nacrta, potpiše ga, doda potpis i objavi izdanje. Prelazak bez ručne nadogradnje:
  izdanje iz CI-ja donosi javni ključ.
- **Rezervni ključ**: drugi ključ (USB u sefu / osoba od poverenja), njegov javni ključ ugrađen u
  program pored glavnog.
