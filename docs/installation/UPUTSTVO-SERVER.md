# Server Dnevnika reklamacija – uputstvo za instalaciju i održavanje

Za vlasnika platforme i administratora računara na kome radi server (ADR-028, ADR-030).
Server čuva podatke firmi; računari sa programom „Dnevnik reklamacija“ rade preko njega.

## 1. Šta je potrebno

| | Linux | Windows |
|---|---|---|
| Računar | x64 ili ARM64, stalno uključen | **samo x64** (Windows ARM64 nije podržan), stalno uključen |
| Sistem | savremena distribucija sa Docker-om i `docker compose` | Windows 10/11 ili Windows Server, 64-bitni |
| Baza | PostgreSQL 17 dolazi u Docker-u (ništa posebno) | PostgreSQL 17 – zvanični instaler (postgresql.org) |
| Paket | `DnevnikServer-Linux.tar.gz` | `DnevnikServer-Windows-x64.zip` |
| Mreža | port 8443 (TCP) dostupan računarima u firmi | isto (pravilo zaštitnog zida pravi instalacija) |

**Gde je paket:** GitHub repozitorijum → **Releases** → izdanje verzije (npr. `v1.0.0`) → Assets.
Paket servera i program za računare iz istog izdanja su iste verzije. Kontrolni zbir paketa je u
`KONTROLNI-ZBIROVI.txt` istog izdanja (Windows: `Get-FileHash <paket>`; Linux: `sha256sum <paket>`).
Probni paketi pre izdanja: Actions → server → pokretanje → Artifacts (čuvaju se 14 dana).

Računar treba da ima **stalnu adresu** u mreži (rezervisana IP adresa u ruteru ili ime u DNS-u) –
računari pamte adresu servera.

## 2. Instalacija na Linux-u (Docker Compose)

1. Instalirajte Docker (https://docs.docker.com/engine/install/) – uz njega dolazi `docker compose`.
2. Raspakujte paket u folder gde će server stalno biti, npr. `/opt`:
   ```
   sudo tar -xzf DnevnikServer-Linux.tar.gz -C /opt
   cd /opt/DnevnikServer
   sudo ./instaliraj.sh
   ```
3. Skripta: pravi nasumične lozinke baze (`.env`), ključ priloga, gradi sliku servera (prvi put nekoliko
   minuta), pita za **adrese servera** (predlaže ime računara i IP – dopišite i domen ako postoji),
   pravi sertifikat, pokreće server i bazu, pa pita za **nalog vlasnika platforme**.
4. Na kraju ispisuje **otisak sertifikata** – zapišite ga (potreban je pri povezivanju računara).

Server se sam pokreće posle restarta računara (Docker `restart: unless-stopped`).

Korisne komande (iz `/opt/DnevnikServer`):
```
sudo docker compose ps                         # da li radi
sudo docker compose logs --tail 100 server     # log servera
sudo docker compose exec server dnevnik-server kod-prelaska
sudo docker compose exec server dnevnik-server kopija        # ručna rezervna kopija
sudo docker compose exec server dnevnik-server sertifikat --otisak
```

## 3. Instalacija na Windows-u x64

1. Instalirajte **PostgreSQL 17** zvaničnim instalerom (https://www.postgresql.org/download/windows/).
   Zapamtite lozinku korisnika `postgres` koju zadate. Port ostavite 5432. Stack Builder nije potreban.
2. Raspakujte `DnevnikServer-Windows-x64.zip` (npr. u Preuzimanja).
3. Otvorite **PowerShell kao administrator** (desni klik → Pokreni kao administrator), uđite u
   raspakovani folder i pokrenite:
   ```
   powershell -ExecutionPolicy Bypass -File .\instaliraj.ps1
   ```
4. Skripta pita lozinku korisnika `postgres`, pravi bazu `dnevnik` sa posebnim nalogom i nasumičnom
   lozinkom, kopira program u `C:\Program Files\DnevnikServer`, podatke drži u
   `C:\ProgramData\DnevnikServer` (pristup samo administratorima), pita za **adrese servera**, pravi
   sertifikat, otvara port u zaštitnom zidu (mreže Domen i Privatna), pravi dva zadatka u
   **Planeru zadataka** i pita za **nalog vlasnika platforme**.
5. Na kraju ispisuje **otisak sertifikata** – zapišite ga.

Zadaci u Planeru zadataka (Task Scheduler):
* **Dnevnik reklamacija - server** – pokreće se sa Windows-om (i bez prijavljenog korisnika); ako
  server stane, ponovo se pokreće posle 10 sekundi;
* **Dnevnik reklamacija - kopija** – svaki dan u 02:00 rezervna kopija baze.

Logovi: `C:\ProgramData\DnevnikServer\logovi\server.log` i `kopije.log`.
Komande (u novom PowerShell-u kao administrator): `dnevnik-server kod-prelaska`,
`dnevnik-server kopija`, `dnevnik-server sertifikat --otisak`.

## 4. Povezivanje računara

1. Na računaru u programu: prvo pokretanje → „Sa serverom firme…“, ili Podešavanja → Server.
2. Adresa servera (IP adresa ili ime, mora biti jedna od navedenih pri instalaciji) i port `8443` – u
   posebnim poljima; po potrebi i rezervne adrese (npr. javna adresa za rad van firme).
3. Program prikaže **otisak sertifikata**. Uporedite ga sa zapisanim otiskom – svih 32 para znakova.
   Ako se **ne poklapa**, ne povezujte se (neko se možda predstavlja kao server) i proverite adresu.
4. Dalje kao i ranije: kod za povezivanje računara (pozivni kod iz programa vlasnika/administratora firme)
   ili **prelazak firme** sa lokalnog rada (kod `dnevnik-server kod-prelaska`, pa u programu
   Podešavanja → Rezervne kopije → Prebaci firmu na server…).

Otisak se pita samo jednom po računaru. Obnova sertifikata ili nova adresa ne menjaju otisak.

**Više adresa (ADR-035):** računar može imati i rezervne adrese istog servera (npr. javnu adresu ili VPN
za rad van firme) – Podešavanja → Server → **Adrese servera…**. Svaka adresa mora biti u sertifikatu
(§8). Postupak: `VODIC-ZA-INSTALACIJU.md` §6a.

**Server dobija novu IP adresu (ADR-060):** prvo novu adresu dodajte u sertifikat (§8), pa je na svakom računaru administrator upiše kao
glavnu: Podešavanja → Server → **Adrese servera…**. Računar se ne povezuje ponovo i ne treba mu nov kod, a stara adresa ostaje kao rezervna.
Najlakše je dok server još radi i na staroj adresi. Ako se adresa promeni ranije, administrator na tom računaru može da se prijavi bez veze
samo ako se na njemu već prijavljivao. Zato na računarima držite i rezervnu adresu.

## 5. Rezervne kopije

* Automatski po **rasporedu** – podrazumevano svaki dan, čuva se poslednjih **14** automatskih
  (Linux: provera odmah po pokretanju pa na 24 h; Windows: u 02:00). Raspored birate sami:
  `dnevnik-server podesi-kopije --svakih-dana 7 --cuvaj 8` (kopija jednom nedeljno, čuva se 8 – oko
  2 meseca unazad); bez opcija komanda prikazuje trenutni raspored. Ručne kopije (`dnevnik-server
  kopija`) se ne brišu same.
* Svaka kopija se posle izrade proverava; uz nju je fajl `.sha256` (kontrolni zbir).
* Pre svake nadogradnje šeme baze kopija se pravi sama (nadogradnja ne počinje ako kopija ne uspe).
* Kopije su u `podaci/kopije` (Linux, u folderu servera) odnosno `C:\ProgramData\DnevnikServer\kopije`.
* **Jedna kopija = jedan fajl** `dnevnik-auto-DATUM-VREME.kopija` (ADR-034): u njemu je cela baza i
  **samo prilozi dodati posle prethodne kopije** (šifrovani, kao u bazi). Stariji prilozi su u ranijim
  kopijama – svaki prilog se čuva jednom. Kada se najstarija kopija briše, njeni prilozi koji su još
  potrebni prelaze u najstariju preostalu kopiju (zato je ona najveća). Vraćanje koristi izabranu
  kopiju i ranije kopije iz istog foldera – **na spoljni disk uvek prenesite ceo folder `kopije`**, i ne
  brišite pojedinačne kopije ručno.
* **Provera svih kopija** (ADR-034): jednom nedeljno automatski (uz dnevni zadatak kopija) proverava se
  svaka kopija u folderu – kontrolni zbir, čitljivost baze i da su prilozi dostupni u ranijim kopijama.
  Ako nađe problem, ponavlja se svaki dan dok se ne reši. Ručno: `dnevnik-server proveri-kopije`.
  Ishod poslednje provere prikazuje `dnevnik-server zauzece`. Ako je neka kopija oštećena, odmah
  napravite novu ručnu kopiju i proverite disk.
* **Video snimci** (ADR-061) najviše povećavaju zauzeće: minut u Full HD ima do 31 MB, a u HD do 16 MB, i čuva se jednom u bazi i jednom
  u kopijama. Snimak koji još čeka obradu je u `podaci/snimci` i nije u kopiji. Kada na disku ostane manje od 3 GB, server ne prima nove
  snimke. Server na Windows-u ne smanjuje snimke, nego čuva original (do 2 GB).
* Zauzeće (baza, prilozi, kopije, slobodan disk, poslednja provera): `dnevnik-server zauzece`.

**Kopije na istom računaru ne štite od kvara diska, krađe ili ransomware-a.** Redovno (npr. nedeljno)
prenesite kopije na spoljni disk ili drugi računar – to je odgovornost firme.

**Ključevi – sačuvajte ih odmah po instalaciji, van servera i odvojeno od kopija baze:**
* ključ priloga – Linux `podaci/kljuc/prilozi.kljuc`, Windows `C:\ProgramData\DnevnikServer\kljuc\prilozi.kljuc`.
  Prilozi su u bazi šifrovani: **bez ključa se prilozi iz kopije ne mogu pročitati**;
* podešavanja sa lozinkama baze – Linux `.env`, Windows `C:\ProgramData\DnevnikServer\dnevnik-server.env`;
* sertifikaciono telo – `ca.key` i `ca.crt` iz foldera `sertifikati` (bez njih novi sertifikat traži
  ponovnu potvrdu otiska na svim računarima).

## 6. Vraćanje iz rezervne kopije

Vraćanje **zamenjuje sve podatke na serveru** stanjem iz kopije; pre vraćanja se pravi kopija
trenutnog stanja. Računari posle vraćanja dobijaju podatke iz kopije pri sledećoj sinhronizaciji.
Može da se vrati i kopija napravljena pre nadogradnje servera: baza se sama nadogradi kada se server pokrene (od izmene 49).

Linux:
```
cd /opt/DnevnikServer
sudo docker compose stop server kopije
sudo docker compose run --rm server dnevnik-server vrati /podaci/kopije/<ime kopije>.kopija
sudo docker compose up -d
```
Windows (PowerShell kao administrator):
```
Stop-ScheduledTask 'Dnevnik reklamacija - server'; Stop-Process -Name dnevnik-server -Force
dnevnik-server vrati C:\ProgramData\DnevnikServer\kopije\<ime kopije>.kopija
Start-ScheduledTask 'Dnevnik reklamacija - server'
```
Komanda traži da upišete `VRATI`.

**Novi računar (kvar starog ili prelazak na jači)**: instalirajte server po ovom uputstvu, zaustavite
ga, vratite fajl ključa priloga i folder `sertifikati` iz sačuvane kopije na isto mesto, prenesite
**ceo folder `kopije`** (sve kopije – stariji prilozi su u ranijim) u folder kopija novog servera, pa vratite kopiju
baze kao iznad. Vraćanje prvo proverava kontrolne zbirove kopije i svih njenih priloga; posle baze
upisuje sadržaj priloga. Ako je ključ priloga izgubljen, podaci se vraćaju, ali prilozi ostaju nečitljivi.

## 7. Nadogradnja servera

Novi paket je u novom izdanju na GitHub-u (Releases). Prvo nadogradite server, pa računare (ako
server traži noviju verziju programa, računari to kažu i nude nadogradnju).

* Linux – **sa GitHub izdanja** (ADR-037), iz foldera servera:
  * `sudo ./nadogradi.sh` – proveri, pa uz potvrdu nadogradi: kopija baze, zamena programa (`.env` i
    `podaci` ostaju), nova slika, pokretanje i provera; ako nova verzija ne proradi, vraća prethodnu;
  * `sudo ./nadogradi.sh --proveri` – samo provera; `--stanje` – automatika i poslednji zapisi;
  * `sudo ./nadogradi.sh --automatski 03:00` – svake noći u 03:00 (ako postoji novija verzija);
    `--automatski iskljuci`. Ishod: `podaci/nadogradnja.log`.

  Radi samo sa objavljenim izdanjima (`IZDANJE-PROGRAMA.md`). Ako `nadogradi.sh` vrati prethodnu
  verziju, a ni ona ne proradi (šema baze već nadograđena): `sudo docker compose run --rm server
  dnevnik-server vrati /podaci/kopije/<kopija pre nadogradnje>`, pa `sudo docker compose up -d`.
* Linux – ručno (paket bez interneta, ili prvi put kada stari paket nema `nadogradi.sh`): raspakujte
  novi paket preko postojećeg foldera (`.env` i `podaci` ostaju), pa `sudo docker compose up -d --build`.
  Šema baze se nadograđuje pri pokretanju, sa kopijom pre toga.
* Windows: raspakujte novi paket i ponovo pokrenite `instaliraj.ps1` kao administrator – zaustavlja
  stari server, menja program, nadograđuje šemu (sa kopijom) i ponovo pokreće server. Lozinke, ključ,
  sertifikat i kopije ostaju.

## 8. Sertifikat – nova adresa ili obnova

Sertifikat servera važi 825 dana; sertifikaciono telo firme 10 godina.
Administrator dobija upozorenje 60 dana pre isteka. Za obnovu ili novu adresu:
Linux `sudo docker compose exec server dnevnik-server sertifikat --ime <adresa> [--ime <adresa> …]`
pa `sudo docker compose restart server`; Windows `dnevnik-server sertifikat --ime …` pa ponovo
pokrenite zadatak servera. Navedite **sve** adrese (stari spisak se zamenjuje). Otisak ostaje isti.

Ako firma ima domen i sertifikat izdat za njega (npr. od komercijalnog izdavaoca), stavite
`server.crt` (sa lancem) i `server.key` u folder `sertifikati` – računari mu veruju bez potvrde otiska.

## 9. Bezbednost

* Pristup sa telefona (odeljak 10) otvara samo adrese za telefon, preko porta 443.
* Server ne sme biti dostupan sa interneta bez potrebe; ako firma radi sa udaljenih lokacija, koristite
  VPN. Port baze (5432) se ne otvara (Linux: baza nije van Docker-a; Windows: instaler PostgreSQL-a ga
  ne otvara u zaštitnom zidu).
* Fajlovi sa lozinkama i ključevima imaju pristup samo za administratore; ne šaljite ih mejlom.
* Preporuka: šifrovan disk servera (Windows BitLocker, Linux LUKS) – štiti bazu, kopije i privremene
  fajlove pri prelasku firme ako računar ili disk bude ukraden.
* Opoziv računara (izgubljen laptop): u programu Podešavanja → Server → Računari → Opozovi; računar
  gubi pristup pri sledećem povezivanju, a bez veze najviše 7 dana (ADR-028).
* **Nalog vlasnika platforme** se preko mreže prijavljuje samo sa samog servera; spolja ga server
  odbija kao pogrešnu lozinku (bez provere lozinke – nalog se ne može ni pogađati ni zaključati), a
  pokušaj upisuje u evidenciju. Komande `dnevnik-server …` rade kao i do sada. Ako vlasniku treba
  prijava sa drugog računara, navedite njegove adrese (zarezom; može i mreža, npr. `10.0.0.0/24`):
  - Linux: u `.env` red `VLASNIK_ADRESE=192.168.1.10`, pa `sudo docker compose up -d`;
  - Windows: u fajl podešavanja servera red `DNEVNIK_SERVER_VLASNIK_ADRESE=192.168.1.10`, pa
    ponovo pokrenite servis.
  Navodite samo adrese u mreži firme ili VPN-u (adresa se ne može lažirati preko TCP-a, ali računar sa
  tom adresom mora biti pouzdan). Neispravna adresa – server se ne pokreće i kaže koja je.

## 10. Pristup sa telefona (ADR-048, samo Linux server)

Isključen je dok ga ne uključite. Ispred servera se tada pokreće Caddy (zvanična Docker slika), koji ka internetu propušta
samo stranicu za telefon. Računari i dalje rade preko porta 8443, kao i do sada.

**Šta treba pre uključivanja**

1. **Javna IP adresa.** Uporedite WAN adresu u ruteru sa adresom koju pokazuje neki sajt „koja je moja IP adresa“. Ako
   nisu iste, provajder deli adresu na više korisnika – zatražite od njega javnu IP adresu. Bez toga telefon spolja ne radi.
2. **Domen.** Može poddomen domena firme (npr. `telefon.vasa-firma.rs`, A zapis na javnu adresu) ili besplatno DDNS ime
   (npr. `ime.duckdns.org`). Kod kućnog interneta se adresa menja, pa neka je ruter ili server redovno osvežava.
3. **Ruter:** prosledite TCP port **443** na lokalnu adresu servera. Port 80 nije potreban. Port 8443 zbog telefona ne otvarajte.

**Uključivanje**, iz foldera servera:

```bash
sudo ./telefon.sh ukljuci telefon.vasa-firma.rs
```

Sertifikat (Let's Encrypt) se uzima i obnavlja sam. Ime domena se pritom upisuje u javne spiskove sertifikata, pa neka u njemu
ne bude ništa poverljivo. Proverite sa telefona **preko mobilnog interneta** (ne preko Wi-Fi-ja): `https://telefon.vasa-firma.rs`.
Zatim odobrite telefon kodom iz programa (Podešavanja → Server → Veb → Kod za veb…).

* Stanje: `sudo ./telefon.sh stanje`; isključivanje: `sudo ./telefon.sh iskljuci` (i zatvorite port na ruteru).
* Ne otvara se: `sudo docker compose logs --tail 50 telefon`. Najčešće: domen ne pokazuje na vašu adresu, port 443 nije
  prosleđen ili ga na serveru koristi drugi program.
* Radi preko mobilnog interneta, a ne radi na Wi-Fi-ju iste mreže: ruter ne propušta vezu na sopstvenu javnu adresu.
  Koristite mobilni internet ili u ruteru podesite da domen iznutra vodi na lokalnu adresu servera.
* Posle promene adresa u sertifikatu servera (odeljak 8) ponovo pokrenite `ukljuci`.
* Fajl `.env` i folder `podaci` ostaju isti; nadogradnja servera čuva i ovo podešavanje.
