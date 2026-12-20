# Format izvoza podataka firme (verzija 1)

Izvoz kompletnih podataka jedne firme (tenanta) – za prelazak na drugi računar, arhivu ili
prenos podataka klijentu („klijent je vlasnik svojih podataka“). Pravi ga i uvozi
`core/services/transfer.py` (ADR-022). Izvoz i uvoz sme samo **administrator firme bez
ograničenja opsega**; oba se beleže u auditu (`podaci.izvezeni`, `podaci.uvezeni`).

> **Fajl nije šifrovan.** Sadrži lične podatke kupaca, priloge i korisnike sa heširanim
> lozinkama (`scrypt`, nikad lozinke u čistom tekstu). Program na to upozorava pre izvoza.

## Struktura ZIP fajla

```
manifest.json
data/<tabela>.json        jedna JSON lista objekata po tabeli (kolona → vrednost)
blobs/<uuid>              prilozi i logotipi, nešifrovani sadržaj (originalni bajtovi)
```

### manifest.json

| Polje | Značenje |
|---|---|
| `format` | uvek `"dnevnik-reklamacija-izvoz"` |
| `format_version` | `1` – menja se pri nekompatibilnoj promeni formata |
| `app_version` | verzija programa koji je napravio izvoz |
| `schema_revision` | Alembic revizija baze (npr. `"0003"`) – uvoz traži istu reviziju |
| `created_at` | vreme izvoza (ISO 8601, UTC) |
| `tenant` | `{"id": UUID, "name": naziv firme}` |
| `tables` | `{tabela: {"rows": broj, "sha256": heš JSON fajla}}` |
| `blobs` | `{uuid: {"sha256": heš sadržaja, "size": bajtova}}` |

### Tabele (redosled upisa pri uvozu)

`tenants` (samo ta firma), `users` (samo članovi firme), `tenant_users`, `business_entities`,
`stores`, `user_permissions`, `numbering_sequences`, `customers`, `suppliers`, `products`,
`complaints`, `complaint_items`, `complaint_status_history`, `complaint_documents`,
`complaint_deadlines`. Samo za evidenciju (ne uvozi se): `audit_logs`.

`tenant_users.permissions` (od 12.12.2026, ADR-032): pojedinačna prava korisnika, npr.
`"create,edit,export"`; `null` ili bez kolone (stariji izvoz) = prava šablona iz `role_code`. Izvoz
iz novije verzije (nova kolona, novi šabloni) ne uvozi se u stariju verziju programa.

Od 20.12.2026 (ADR-045): `stores.device_id` i `device_name` – pri uvozu se brišu, jer računar važi samo na serveru na kome je
registrovan.

Od 14.12.2026 (ADR-038): `tenant_users.sellers` (imena prodavaca naloga prodavnice, jedno po redu;
`null` = lični nalog), `complaints.seller_name`, `complaints.inspection_place`,
`complaints.inspection_sent_on`, `complaints.inspection_returned_on` i
`complaint_status_history.seller_name`. Stariji izvoz (bez ovih kolona) uvozi se kao i do sada.

Od 19.12.2026: `business_entities.activities` (ADR-041) i `products.business_entity_id`,
`customers.business_entity_id` (ADR-042; `null` = zajednički za sva pravna lica, odnosno potrošač).

Nisu deo izvoza: globalna podešavanja računara, zakonska pravila i praznici (zajednički za
sve firme), licence, uređaji, stanje sinhronizacije i obaveštenja (računaju se ponovo).

### Zapis vrednosti

| Tip kolone | JSON |
|---|---|
| UUID | tekst `"0193…"` |
| datum / datum i vreme | ISO 8601 tekst (`"2026-12-07"`, `"2026-12-07T09:00:00"`) |
| decimalni broj (količina, cena) | tekst `"10.000"` – bez gubitka preciznosti |
| JSON kolone (snimci podataka) | ugnežđeni objekat |
| ostalo | broj, tekst, `true/false`, `null` |

Veze se čuvaju kao u bazi: `complaint_documents.blob_id` i `business_entities.logo_ref`
upućuju na `blobs/<uuid>`.

## Uvoz

Pre bilo kakvog upisa proverava se ceo fajl: format i verzija formata, revizija šeme, prisustvo
svih tabela, SHA-256 svakog JSON fajla i svakog priloga, da su svi zapisi iste firme i da su
nazivi priloga UUID (nema putanja iz fajla). Neispravan fajl se odbija bez izmena.

* **Nova instalacija** (prvo pokretanje, „Uvezi postojeće podatke iz izvoza…“): moguće samo
  dok u programu nema nijednog korisnika. Prenose se firma, korisnici (sa istim lozinkama) i
  svi podaci; prijava je postojećim nalogom.
* **Ista firma** (Podešavanja → Rezervne kopije → „Uvezi podatke…“): pre uvoza se pravi
  rezervna kopija (`pre-uvoza`). Zapis se dodaje samo ako ga nema (po UUID); isti zapis se
  preskače; postojeći zapis koji se razlikuje se **ne menja** i prijavljuje se kao sukob.
  Zapis koji bi narušio integritet (npr. isto korisničko ime sa drugim ID-jem) se ne upisuje
  i prijavljuje se. Posle uvoza se brojači numeracije podižu iznad najvećeg uvezenog broja.
* Izvoz druge firme se ne može uvesti u postojeću firmu.
* Prilozi se upisuju u posebnu bazu priloga pre glavnih podataka; ako uvoz glavnih podataka
  ne uspe, neiskorišćeni prilozi se kasnije uklanjaju kao siročići (ADR-017).
