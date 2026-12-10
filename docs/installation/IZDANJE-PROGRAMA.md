# Izdanje programa za online nadogradnju – postupak vlasnika (ADR-031)

Program na računarima prihvata novu verziju preko interneta **samo** ako je izdanje na GitHub-u
objavljeno i potpisano vašim ključem. Ključ je samo kod vas – ni GitHub ni CI ga nemaju.

## 1. Ključ za potpis (jednom)

Na svom Mac-u, u folderu projekta:
```
uv run --group server python installers/release/izdanje.py novi-kljuc ~/Documents/DnevnikIzdanja/izdanja-kljuc.pem
```
* Zadajte lozinku (najmanje 12 znakova) – njome je ključ šifrovan.
* Komanda ispiše **javni ključ** (64 znaka). On nije tajna: upisuje se u program
  (`RELEASE_KEYS` u `src/reklamacije/infrastructure/release.py`) i od te verzije program prihvata
  izdanja potpisana ovim ključem.
* **Odmah** napravite kopiju fajla ključa i zapišite lozinku na sigurno mesto (npr. USB u sefu,
  menadžer lozinki). Ne stavljajte ključ na GitHub, u mejl ni u nešifrovan oblak.

Ako se ključ izgubi ili procuri: napravite novi ključ, novi javni ključ upišite u program (stari
uklonite ako je procureo) i tu verziju računari moraju **jednom** dobiti ručno („Nadogradi iz ZIP
fajla…“). Posle toga online nadogradnja ponovo radi.

## 2. Nova verzija

1. Povećajte verziju na **dva** mesta (moraju biti iste – proverava test): `version` u
   `pyproject.toml` i `__version__` u `src/reklamacije/__init__.py` (npr. `0.2.0`), pa `uv lock`.
2. Ako nova verzija programa ne radi sa starijim serverom ili server sa starijim programom: podignite
   `MIN_CLIENT_VERSION` u `src/reklamacije/apps/server/app.py` i prvo nadogradite server.
3. Commit i push, pa oznaka verzije:
   ```
   git tag v0.2.0
   git push origin v0.2.0
   ```
4. CI (`portable`) gradi svih 5 platformi, pa pravi **nacrt izdanja** (Releases) sa pet ZIP-ova i
   fajlom `IZDANJE.json` (kontrolni zbirovi). Nacrt program ne vidi.

## 3. Potpis i objava

1. Na GitHub-u: Releases → nacrt `v0.2.0` → preuzmite `IZDANJE.json`.
2. Potpišite ga:
   ```
   uv run --group server python installers/release/izdanje.py potpisi ~/Downloads/IZDANJE.json --kljuc ~/Documents/DnevnikIzdanja/izdanja-kljuc.pem
   ```
   Komanda prikaže verziju i pakete, traži lozinku ključa i upis `POTPIŠI`; pravi
   `IZDANJE.json.sig` pored `IZDANJE.json`.
3. Provera (opciono, sa preuzetim ZIP-ovima u folderu):
   `uv run python installers/release/izdanje.py proveri ~/Downloads/IZDANJE.json --zipovi ~/Downloads`
4. Na GitHub-u: Edit nacrta → dodajte `IZDANJE.json.sig` → umesto teksta nacrta upišite šta je novo
   (taj tekst računari prikazuju pre nadogradnje) → **Publish release**. Ne označavajte „pre-release“.

Od tog trenutka „Proveri nadogradnju“ na računarima nudi novu verziju.

## 4. Šta program proverava

* samo poslednje **objavljeno** izdanje (nacrti i pre-release se ne vide);
* potpis `IZDANJE.json` jednim od ugrađenih javnih ključeva; oznaka izdanja = verzija u opisu;
* verzija mora biti novija od instalirane; paket za platformu računara mora postojati;
* preuzeti ZIP mora imati tačno potpisanu veličinu i SHA-256;
* dalje kao nadogradnja iz ZIP-a (PAKET.json, platforma, putanje u paketu, kopija, zamena).

Ako bilo šta ne odgovara, program ne nadograđuje i kaže zašto.
