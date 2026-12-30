# Dnevnik reklamacija – vodič za instalaciju (korak po korak)

Jedan vodič za sve: program na jednom računaru, server i povezivanje računara. Detalji održavanja
servera su u `UPUTSTVO-SERVER.md`, a rad u programu u `docs/KORISNICKO-UPUTSTVO.md`.

**Izaberite način rada:**

| Način | Kada | Odeljci |
|---|---|---|
| **A. Samo jedan računar** (lokalni rad) | jedna prodavnica, jedan računar; najbrža proba | 1, 2 |
| **B. Server + više računara** | više računara ili prodavnica rade sa istim podacima | 1, 3, 4, 5 |

Za probu kod kuće: prvo uradite **A** na svom računaru (5 minuta), pa **B** sa serverom i jednim ili
dva računara – na kraju je spisak šta da probate (odeljak 6).

---

## 1. Preuzimanje paketa

**Posle izdanja v1:** GitHub repozitorijum → **Releases** → poslednje izdanje → **Assets**.

**Probni paketi (pre v1):** GitHub → **Actions** → posao **portable** (program) ili **server** →
poslednje uspešno pokretanje (zelena kvačica) → dole **Artifacts**. Za probne pakete morate biti
prijavljeni na GitHub; čuvaju se 14 dana (posle toga: **Run workflow** ponovo). Svaki artefakt se
preuzima kao ZIP u kome je paket – raspakujte ga jednom da dobijete sam paket.

| Računar | Paket programa |
|---|---|
| Windows 10/11, 64-bitni (većina) | `DnevnikReklamacija-Windows-x64-Portable.zip` |
| Windows 10, 32-bitni | `DnevnikReklamacija-Windows-x86-Portable.zip` |
| Windows na ARM procesoru (Snapdragon) | `DnevnikReklamacija-Windows-ARM64-Portable.zip` |
| Mac sa Apple procesorom (M1, M2…) | `DnevnikReklamacija-macOS-ARM64-Portable.zip` |
| Mac sa Intel procesorom | `DnevnikReklamacija-macOS-Intel-Portable.zip` |

Koji je Windows: Podešavanja → Sistem → O sistemu → „Tip sistema“ (64-bitni, x64 ili ARM).
macOS paketi se grade samo za izdanje (ručno pokretanje **portable** gradi samo Windows); za probu
na Mac-u izaberite pri **Run workflow** platforme „sve“.

| Server | Paket servera |
|---|---|
| Windows 10/11 ili Windows Server, **64-bitni x64** | `DnevnikServer-Windows-x64.zip` |
| Linux (x64 ili ARM64) sa Docker-om | `DnevnikServer-Linux.tar.gz` |

Server **ne radi** na Windows ARM i nije predviđen za macOS (Docker Desktop na Mac-u nije proban).

---

## 2. Program na jednom računaru (način A)

1. Raspakujte ZIP programa u stalni folder, npr. `C:\Programi\DnevnikReklamacija` ili
   `Dokumenti\DnevnikReklamacija` (ne u Preuzimanja – to se lako obriše). Administratorska prava
   nisu potrebna.
2. Pokrenite `DnevnikReklamacija.exe` (Mac: `DnevnikReklamacija.app`).
   * Windows: plavi prozor „Windows je zaštitio vaš računar“ → **Više informacija** → **Ipak pokreni**
     (program još nije digitalno potpisan).
   * Mac: prvi put desni klik na aplikaciju → **Open** → **Open**.
3. Prvo pokretanje → **Samo na ovom računaru**.
4. Upišite **naziv firme** i **administratora** (ime, korisničko ime, lozinka).
5. Program prikaže **ključ za oporavak** – zapišite ga ili odštampajte i čuvajte van računara. Bez
   njega se podaci ne mogu otvoriti na drugom računaru ili posle reinstalacije sistema.
6. U programu:
   * **Organizacija** → **pravno lice** (naziv, PIB, adresa, telefon, e-mail, logo) i **prodavnice**;
   * **Korisnici** → radnici: svako svoje korisničko ime; **šablon prava** po radnom mestu
     (npr. Poslovođa prodavnice, Prodavac / operater, Knjigovodstvo) – prava se popune sama, a po
     potrebi se štikliraju pojedinačno; **Opseg…** ograničava šta vidi (npr. samo svoju
     prodavnicu). Tabela šablona: `docs/KORISNICKO-UPUTSTVO.md`, odeljak 3;
   * **Podešavanja** → **Rezervne kopije**: automatska kopija je podrazumevano uključena (na 24 sata
     dok program radi); povremeno je prenesite na USB („Izvezi na spoljni disk…“);
   * po potrebi **Artikli** → uvoz šifarnika iz Excel-a, **Podešavanja** → praznici.
7. Probajte: **+ Nova reklamacija** → sačuvajte → dvoklik na red → **Dokumenti / štampa** →
   potvrda o prijemu.

Podaci su u `%LOCALAPPDATA%\MJ\DnevnikReklamacija` (Mac: `~/Library/Application Support/MJ/DnevnikReklamacija`),
šifrovani. Folder programa možete obrisati ili zameniti novom verzijom – podaci ostaju.

**Čist početak posle probe** (samo probne verzije, pre v1): Podešavanja → **Program** → **Resetuj
program…** → upišite `RESETUJ`.

---

## 3. Server (način B)

### 3.1 Pre instalacije

* Računar je **stalno uključen** i ima **stalnu adresu** u mreži (u ruteru rezervišite IP adresu za
  njega, npr. `192.168.1.50`), ili ime u DNS-u.
* Zapišite tu adresu – računari se na nju povezuju (u programu: adresa `192.168.1.50`, port `8443`).
* **Server na internetu** (iznajmljeni server, VPS): port 8443 ne otvarajte za ceo internet. Najbolje
  **VPN** (npr. WireGuard) – računari se povezuju preko VPN adrese servera; ako VPN nije moguć,
  zaštitni zid servera neka pušta port 8443 samo sa javnih IP adresa firme. Ako je server van Srbije,
  to je pitanje za pravnika (L9 u `docs/legal/ZASTITA-PODATAKA-O-LICNOSTI.md`).
* Preporuka: šifrovan disk servera (Windows BitLocker, Linux LUKS).

### 3.2 Windows x64

1. Instalirajte **PostgreSQL 17** (https://www.postgresql.org/download/windows/ → Download the
   installer → verzija 17, Windows x86-64). U instalaciji: zapamtite **lozinku korisnika postgres**;
   port ostavite **5432**; „Stack Builder“ na kraju nije potreban (odštiklirajte).
2. Raspakujte `DnevnikServer-Windows-x64.zip`, npr. u `Preuzimanja\DnevnikServer`.
3. Start → upišite **PowerShell** → desni klik → **Pokreni kao administrator**.
4. Uđite u raspakovani folder i pokrenite instalaciju:
   ```
   cd $HOME\Downloads\DnevnikServer
   powershell -ExecutionPolicy Bypass -File .\instaliraj.ps1
   ```
5. Skripta pita:
   * **lozinku korisnika postgres** (iz koraka 1);
   * **adrese servera** – predlaže ime računara i IP; Enter prihvata predlog. Dopišite razmakom sve
     adrese preko kojih će računari pristupati (npr. VPN adresu ili domen). Za probu na istom
     računaru dodajte i `localhost`;
   * **nalog vlasnika platforme** – korisničko ime, ime i lozinka. Ovim nalogom (vi) pravite kod za
     prelazak firme; ne koristi se za svakodnevni rad u firmi.
6. Na kraju ispiše **otisak sertifikata** (32 para znakova) – **zapišite ga** ili fotografišite.
7. Provera: Start → **Planer zadataka** (Task Scheduler) → zadaci **Dnevnik reklamacija - server**
   (pokrenut) i **Dnevnik reklamacija - kopija** (svaki dan u 02:00).

Instalacija sama otvara port 8443 u zaštitnom zidu za mreže **Domen** i **Privatna**. Ako je mreža
servera označena kao **Javna**, računari ne mogu da se povežu – promenite je u Privatnu (Podešavanja →
Mreža i internet → svojstva mreže).

Program je u `C:\Program Files\DnevnikServer`, podaci, kopije, sertifikati, ključ i logovi u
`C:\ProgramData\DnevnikServer`.

### 3.3 Linux (Docker) – primer: Ubuntu Server

Komande ispod su za **Ubuntu Server** (proba na kućnom serveru); na drugim Linux sistemima razlikuje
se samo instalacija Docker-a (https://docs.docker.com/engine/install/).

**1. Adresa servera.** U ruteru rezervišite stalnu IP adresu za server. Trenutna adresa:
```bash
hostname -I
```

**2. Docker** (sa zvaničnog spiska paketa Docker-a; ako se nešto razlikuje, važi
https://docs.docker.com/engine/install/ubuntu/):
```bash
sudo apt update && sudo apt install -y ca-certificates curl
```
```bash
sudo install -m 0755 -d /etc/apt/keyrings && sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc && sudo chmod a+r /etc/apt/keyrings/docker.asc
```
```bash
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
```
```bash
sudo apt update && sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```
Provera (ispiše verziju):
```bash
sudo docker compose version
```

**3. Paket na server.** Na svom računaru raspakujte preuzeti artefakt (ZIP u kome je
`DnevnikServer-Linux.tar.gz`) i prebacite paket na server (korisnik i adresa – vaši):
```bash
scp DnevnikServer-Linux.tar.gz korisnik@192.168.1.50:~
```

**4. Instalacija** (na serveru):
```bash
sudo tar -xzf ~/DnevnikServer-Linux.tar.gz -C /opt && cd /opt/DnevnikServer && sudo ./instaliraj.sh
```
Skripta gradi server (prvi put nekoliko minuta) i pita:
* **adrese servera** – IP adresa iz koraka 1, može i ime računara, razdvojeno razmakom
  (npr. `192.168.1.50 kucni-server`); računari se povezuju samo na ove adrese;
* **nalog vlasnika platforme** – kao u 3.2, korak 5.

Na kraju ispiše **otisak sertifikata** – zapišite ga.

**5. Provera** (u `/opt/DnevnikServer`) – rade `baza`, `server` i `kopije`:
```bash
sudo docker compose ps
```
Prva ručna kopija i provera kopija:
```bash
sudo docker compose exec server dnevnik-server kopija
```
```bash
sudo docker compose exec server dnevnik-server proveri-kopije
```

**Zaštitni zid:** Docker otvara port 8443 **mimo pravila `ufw`** – pravilo poput
`ufw allow from 192.168.1.0/24` ga ne ograničava. Kod kuće ili u firmi iza rutera: u ruteru **ne
prosleđujte** port 8443 na internet (server je tada dostupan samo u lokalnoj mreži). Za server na
internetu – VPN ili zaštitni zid ispred servera (3.1).

### 3.4 Odmah posle instalacije – sačuvajte van servera

Na USB ili drugo sigurno mesto (ne mejlom), odvojeno od kopija baze:

| Šta | Windows | Linux (`/opt/DnevnikServer`) |
|---|---|---|
| ključ priloga (bez njega prilozi iz kopije su nečitljivi) | `C:\ProgramData\DnevnikServer\kljuc\prilozi.kljuc` | `podaci/kljuc/prilozi.kljuc` |
| podešavanja sa lozinkama baze | `C:\ProgramData\DnevnikServer\dnevnik-server.env` | `.env` |
| sertifikaciono telo | `C:\ProgramData\DnevnikServer\sertifikati\ca.key` i `ca.crt` | `podaci/sertifikati/ca.key` i `ca.crt` |

I zapišite: adresu servera, otisak sertifikata, nalog vlasnika platforme.

**Linux – kako ih preneti:** na serveru spakujte sva četiri fajla u jedan:
```bash
sudo tar -czf ~/dnevnik-kljucevi.tar.gz -C /opt/DnevnikServer .env podaci/kljuc/prilozi.kljuc podaci/sertifikati/ca.key podaci/sertifikati/ca.crt && sudo chown $USER ~/dnevnik-kljucevi.tar.gz
```
na svom računaru ga preuzmite (pa prebacite na USB):
```bash
scp korisnik@192.168.1.50:~/dnevnik-kljucevi.tar.gz .
```
i na serveru obrišite paket iz svog foldera:
```bash
rm ~/dnevnik-kljucevi.tar.gz
```

### 3.5 Komande servera

Windows: PowerShell **kao administrator**. Linux: u `/opt/DnevnikServer` ispred komande
`sudo docker compose exec server` (npr. `sudo docker compose exec server dnevnik-server kopija`).

| Komanda | Šta radi |
|---|---|
| `dnevnik-server kod-prelaska` | kod za prelazak firme na server (traži nalog vlasnika platforme; važi 7 dana) |
| `dnevnik-server kopija` | ručna rezervna kopija (jedan fajl: baza + prilozi dodati posle prethodne kopije) |
| `dnevnik-server podesi-kopije --svakih-dana 7 --cuvaj 8` | raspored automatskih kopija (bez opcija – prikaže trenutni) |
| `dnevnik-server zauzece` | zauzeće: baza, prilozi, rezervne kopije, slobodan disk, poslednja provera kopija |
| `dnevnik-server proveri-kopije` | provera svih kopija (automatski i jednom nedeljno) |
| `dnevnik-server sertifikat --otisak` | ponovo ispiše otisak sertifikata |
| `dnevnik-server nadogradnja` | da li na GitHub-u postoji novija verzija servera |

Nadogradnja servera (Linux, iz foldera servera, bez `docker compose exec`): `sudo ./nadogradi.sh`
(proveri i nadogradi), `sudo ./nadogradi.sh --automatski 03:00` (svake noći), `--stanje` – odeljak 8.

---

## 4. Prva firma na serveru

Firma se pravi na jednom računaru (kao u načinu A), pa se cela prebaci na server – sa korisnicima,
reklamacijama i prilozima.

1. Na **računaru 1** uradite odeljak 2 (firma, administrator, ključ za oporavak, organizacija,
   korisnici). Ako firma već radi lokalno – ništa ne pravite ponovo.
2. Na **serveru** napravite kod za prelazak: `dnevnik-server kod-prelaska` → upišite nalog vlasnika
   platforme → zapišite kod (`XXXX-XXXX-XXXX`).
3. Na računaru 1: **Podešavanja** → **Rezervne kopije** → okvir „Podaci firme“ → **Prebaci firmu na
   server…**:
   * **Adresa servera**: samo IP adresa ili ime (npr. `192.168.1.50`) – jedna od adresa iz instalacije;
   * **Port**: `8443` (već upisan);
   * **Rezervne adrese** (opciono): npr. javna adresa za rad van firme (6a);
   * **Kod za prelazak** iz koraka 2;
   * **Naziv ovog računara** (npr. „Kancelarija – PC1“);
   * vaša lozinka administratora.
4. Program prikaže **otisak sertifikata** – uporedite ga sa zapisanim, znak po znak. Samo ako se
   potpuno poklapa → **Poklapa se**. Ako se ne poklapa → **Ne poklapa se** i proverite adresu.
5. Program napravi rezervnu kopiju, pošalje podatke (napredak na ekranu), ponovo se pokrene i radi sa
   serverom. Statusna traka dole: **„Na vezi sa serverom“** i vreme poslednje sinhronizacije.

---

## 5. Ostali računari

1. Na **računaru 1** (administrator firme): **Podešavanja** → **Server** → **Računari** → **Kod za novi računar…**
   (važi 24 sata, jedan kod za jedan računar). Kod ne morate prepisivati:
   * **Kopiraj kod** / **Kopiraj poruku** (kod, adresa i port) → nalepite u Viber, WhatsApp, mejl…;
   * **Otvori u mejl programu…** – otvara vaš mejl program sa napisanom porukom;
   * **Kome** + **Pošalji** – program sam šalje mejl, ako je podešen (Podešavanja → **Mejl**; za Gmail:
     `smtp.gmail.com`, port `587` i **lozinka za aplikacije** – Google nalog → Bezbednost → Prijava u dva
     koraka → Lozinke za aplikacije; proverite dugmetom **Pošalji probni mejl…**).

   Otisak sertifikata ne ide u poruku – recite ga kolegi telefonom.
2. Na **novom računaru**: raspakujte program (odeljak 2, koraci 1–2) → prvo pokretanje → **Sa serverom
   firme…**:
   * **Adresa servera** (npr. `192.168.1.50`), **Port** (`8443`), po potrebi **Rezervne adrese** (6a),
     **Naziv ovog računara**;
   * **Imam**: „kod računara (od administratora firme)“ → **Kod** iz koraka 1 → **Poveži**.
3. Potvrdite **otisak sertifikata** (kao u odeljku 4, korak 4).
4. Prijava korisnikom firme. Prvo preuzimanje podataka traje od nekoliko sekundi do par minuta
   (zavisi od broja reklamacija i priloga); prozor pokazuje napredak (podaci u %, pa prilozi
   „n od ukupno“).

**Korisnici** se dodaju jednom (u programu, deo **Korisnici**) i važe na svim računarima.
**Uređaji firme**: Podešavanja → Server – spisak i **opoziv** (npr. ukraden
laptop; računar gubi pristup pri sledećem povezivanju, a bez veze najviše posle 7 dana).

Bez veze sa serverom program je **samo za pregled** (najviše 7 dana od poslednje veze); izmene su
moguće čim se veza vrati.

---

## 6. Proba – šta proveriti

Detaljan spisak sa očekivanim rezultatima: `docs/testiranje/WINDOWS-RUCNA-PROVERA.md`.

**Jedan računar (A):** nova reklamacija (B2C i B2B), status, odgovor, prilog (slika, PDF), potvrda o
prijemu i odgovor (pregled, štampa, PDF), izveštaj u Excel, ručna kopija i vraćanje, zaključavanje
posle neaktivnosti, telefon/e-mail u pogrešnom polju (K3).

**Server (B):** stavke **S1–S12**:

* prelazak firme (S1) i odbijen otisak koji se ne poklapa (S2);
* kod za novi računar (S3), povezivanje računara 2 (S4); izmena na jednom vidi se na drugom (S5);
* isti zapis istovremeno na dva računara (S6);
* bez veze: samo pregled, izmena nije sačuvana, a na računaru prodavnice radi nova reklamacija (S7, S13), povratak veze (S8), prijava bez veze (S9);
* opoziv računara (S10), kopija servera i vraćanje (S11), restart računara sa serverom (S12).

Zatim **O1–O4** (provera nadogradnje).

**Kratak niz odmah posle instalacije servera** (pre unosa pravih podataka):
1. ručna kopija i provera kopija (3.3 korak 5 / Windows: `dnevnik-server kopija`, `dnevnik-server proveri-kopije`);
2. nekoliko reklamacija sa fotografijama sa telefona i PDF-om (B2C i B2B);
3. zauzeće: `dnevnik-server zauzece` (baza, prilozi, kopije, poslednja provera);
4. rad na računaru bez veze sa serverom (isključite mrežu) – samo pregled, a na računaru prodavnice i unos nove reklamacije; vraćanje veze;
5. nova ručna kopija – druga kopija je mala (sadrži samo nove priloge).

**Posle probe:** kada su svi računari nadograđeni, administrator u programu bira Podešavanja → Program → **Obriši sve
probne reklamacije…** Server pre toga pravi rezervnu kopiju. Dugme postoji do kraja 3. januara 2027.

**Kada nešto ne radi:** zapišite broj stavke i tačnu poruku (ili slika ekrana). Logovi bez ličnih
podataka: na računaru `%LOCALAPPDATA%\MJ\DnevnikReklamacija\Logs`, na serveru
`C:\ProgramData\DnevnikServer\logovi` (Linux: `sudo docker compose logs --tail 200 server`).

---

## 6a. Pristup van lokalne mreže (dve adrese)

Računar koji se nosi (laptop) u firmi koristi lokalnu adresu servera, a spolja javnu. Mnogi ruteri iz
lokalne mreže ne propuštaju vezu na sopstvenu javnu adresu, pa program pamti **više adresa istog
servera** i sam bira onu koja radi (ADR-035).

**Preporuka:** za prave podatke firme – **VPN** (server nije izložen internetu; vodič 3.1). Javna
adresa je jednostavnija, ali port 8443 je tada dostupan celom internetu (automatski skeneri ga nađu
za nekoliko sati); zaštite servera: povezivanje novog računara samo kodom administratora,
zaključavanje posle pogrešnih lozinki, vlasnik platforme spolja odbijen, šifrovana veza sa otiskom.

**Javna adresa – koraci:**
1. **Ime umesto IP adrese:** kućna/poslovna javna adresa se često menja – napravite besplatno DDNS ime
   (npr. `moj-server.duckdns.org`) i podesite da ga ruter ili server osvežava (uputstvo DDNS servisa).
2. **Ruter:** prosledite TCP port **8443** na lokalnu IP adresu servera (port forwarding).
3. **Sertifikat:** dodajte novu adresu – navedite **sve** adrese (stari spisak se zamenjuje), npr.:
   ```bash
   cd /opt/DnevnikServer && sudo docker compose exec server dnevnik-server sertifikat --ime 192.168.1.50 --ime moj-server.duckdns.org
   ```
   ```bash
   sudo docker compose restart server
   ```
   Otisak ostaje isti – računari ne potvrđuju ponovo.
4. **U programu** (administrator firme, na svakom računaru koji radi i spolja): Podešavanja → Server →
   **Adrese servera…** → u „Rezervne adrese“ upišite `moj-server.duckdns.org` (port je u posebnom
   polju, `8443`) →
   **Sačuvaj**. Ako ste u firmi, program kaže da javna adresa „sada ne odgovara“ – to je očekivano;
   potvrdite čuvanje.
5. **Provera:** laptop van firme (npr. preko mobilnog interneta) → prijava → dole u statusnoj traci
   „Na vezi sa serverom (moj-server.duckdns.org:8443)“. U firmi ponovo lokalna adresa.

Program koristi adresu koja je poslednja radila; ako server na njoj ne odgovara (nekoliko sekundi),
proba ostale. Kada je zahtev već poslat serveru, ne ponavlja ga na drugoj adresi. Glavna adresa (ona
sa kojom je računar povezan) se ne menja.

**VPN umesto javne adrese:** isti postupak, samo je rezervna adresa VPN adresa servera (npr. Tailscale
`100.x.y.z` ili WireGuard) – i nju dodajte u sertifikat (korak 3).

---

## 7. Česti problemi

| Problem | Rešenje |
|---|---|
| „Server nije dostupan na toj adresi“ | Da li server radi (3.2 korak 7 / 3.3 korak 5); da li su adresa i port (8443) tačni; isti mrežni opseg ili VPN; Windows mreža „Privatna“ (3.2); zaštitni zid / ruter. Brza provera u pregledaču: `https://<adresa>:8443/api/v1/zdravlje` (pregledač će upozoriti na sertifikat – to je očekivano). |
| „Sertifikat servera nije pouzdan (proverite adresu servera…)“ | Najčešće računar koristi adresu koja nije navedena pri instalaciji – koristite navedenu ili dodajte novu (`UPUTSTVO-SERVER.md` §8, 6a korak 3). |
| Van firme „Server nije dostupan ni na jednoj adresi“ | Rezervna (javna) adresa nije upisana u programu (6a korak 4), ruter ne prosleđuje port 8443 ili se javna adresa promenila (DDNS). |
| Otisak se ne poklapa | Ne povezujte se. Proverite adresu (da li je to vaš server) i ponovo ispišite otisak na serveru (3.5). |
| „Kod nije ispravan, već je iskorišćen ili je istekao“ | Napravite novi kod (kod računara važi 24 h, kod za prelazak 7 dana). |
| Prijava vlasnika platforme sa drugog računara odbijena | Namerno – samo sa samog servera ili odobrenih adresa (`UPUTSTVO-SERVER.md` §9). Za rad u firmi koristite korisnike firme. |
| Program traži noviju verziju | Server je noviji od programa – Podešavanja → Program → **Proveri nadogradnju** ili novi ZIP. |
| Windows ne da da se pokrene | „Više informacija → Ipak pokreni“ (odeljak 2). |

---

## 8. Kasnije

* **Nadogradnja**: prvo server, pa računari.
  * **Server (Ubuntu):** jednom ručno postavite paket koji ima `nadogradi.sh` (raspakujte preko foldera
    servera, `sudo docker compose up -d --build`). Posle toga bez prenošenja fajlova – kada je na GitHub-u
    objavljeno novo izdanje: `sudo ./nadogradi.sh` (pita pa nadogradi), ili jednom
    `sudo ./nadogradi.sh --automatski 03:00` i server se nadograđuje sam svake noći. Šta je bilo:
    `sudo ./nadogradi.sh --stanje`. Ako nova verzija ne proradi, skripta sama vraća prethodnu.
  * **Računari:** Podešavanja → Program → **Proveri nadogradnju** ili **Nadogradi iz ZIP fajla…**.
  * Nadogradnja sa GitHub-a radi samo sa **objavljenim izdanjem** (`IZDANJE-PROGRAMA.md`); paketi iz
    pojedinačnih pokretanja CI-ja (Actions → Artifacts) i dalje se prenose ručno.
* **Rezervne kopije servera**: podrazumevano svaki dan, čuva se 14 (menja se:
  `dnevnik-server podesi-kopije`); svih kopija se proverava jednom nedeljno. Najmanje jednom nedeljno
  prenesite **ceo folder kopija** van servera (spoljni disk, drugi računar).
* **Vraćanje iz kopije, novi server posle kvara, sertifikat, bezbednost**: `UPUTSTVO-SERVER.md`.
