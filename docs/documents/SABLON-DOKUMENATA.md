# Šablon izgleda dokumenata – format fajla (verzija 1)

Šablon menja izgled dokumenata reklamacije (potvrda o prijemu, odgovor, produženje roka, zahtev za
dokumentaciju, realizacija, interni list) za **jedno pravno lice**. Uvozi se u programu:
**Organizacija → izaberite pravno lice → Šablon dokumenata… → Uvezi šablon…** (samo administrator
firme). Pre primene se prikazuje primer dokumenta. Već izdati dokumenti se ne menjaju.

Fajl je običan tekst u formatu JSON (kodiranje UTF-8), najviše 64 KB. Najlakše je da u programu
sačuvate **primer šablona**, izmenite ga u bilo kom uređivaču teksta (Notepad, TextEdit) i uvezete.

## Primer

```json
{
  "format": "dnevnik-reklamacija-sablon",
  "verzija": 1,
  "naziv": "Zeleni šablon firme",
  "opis": "slobodan tekst za ljude – program ga ne koristi",
  "boja": "#14532D",
  "velicina_slova": 10,
  "logo": { "polozaj": "desno", "visina_mm": 20 },
  "zaglavlje": {
    "prikazi_pib_mb": true,
    "prikazi_kontakt": true,
    "napomena": "Radno vreme službe za reklamacije: radnim danima 8–16 h"
  },
  "podnozje": "Hvala što kupujete kod nas",
  "dokumenti": {
    "potvrda_prijema": {
      "naslov": "",
      "uvod": "Poštovani {kupac}, potvrđujemo da smo {datum_prijema} primili vašu reklamaciju broj {broj}.",
      "zakljucak": "Za sva pitanja pozovite nas ili pišite na adresu iz zaglavlja."
    },
    "odgovor": { "naslov": "", "uvod": "", "zakljucak": "Srdačan pozdrav," }
  }
}
```

## Polja

| Polje | Vrednost | Podrazumevano |
|---|---|---|
| `format` | obavezno, tačno `dnevnik-reklamacija-sablon` | – |
| `verzija` | obavezno, `1` | – |
| `naziv` | naziv šablona (do 120 znakova), prikazuje se u programu | prazno |
| `opis` | beleška za ljude (do 2000 znakova), program je ne koristi | prazno |
| `boja` | boja naslova, linija i zaglavlja tabela, oblik `#RRGGBB` | `#1F3A5F` (tamnoplava) |
| `velicina_slova` | osnovna veličina slova, 8–12 (ostali tekst se srazmerno menja) | `9.5` |
| `logo.polozaj` | `levo`, `desno` ili `bez` (logo se ne prikazuje) | `levo` |
| `logo.visina_mm` | najveća visina logotipa u milimetrima, 10–35 (širok logo je niži, da stane u širinu) | `18` |
| `zaglavlje.prikazi_pib_mb` | `true`/`false` – PIB i matični broj u zaglavlju | `true` |
| `zaglavlje.prikazi_kontakt` | `true`/`false` – telefon, e-mail, sajt u zaglavlju | `true` |
| `zaglavlje.napomena` | red teksta ispod zaglavlja (do 300 znakova) | prazno |
| `podnozje` | tekst dodat u podnožje svake strane (do 200 znakova) | prazno |
| `dokumenti.<vrsta>.naslov` | zamenjuje naslov dokumenta (do 120 znakova) | podrazumevani naslov |
| `dokumenti.<vrsta>.uvod` | pasus na početku sadržaja (do 1500 znakova) | – |
| `dokumenti.<vrsta>.zakljucak` | pasus pre potpisa (do 1500 znakova) | – |

Vrste dokumenata (`<vrsta>`): `potvrda_prijema`, `odgovor`, `produzenje`,
`dodatna_dokumentacija`, `realizacija`, `interni`. Izostavljeno polje = podrazumevana vrednost.

**Oznake u tekstu** (uvod i zaključak): `{broj}` – broj reklamacije, `{datum_prijema}`,
`{kupac}` – ime kupca/partnera, `{datum}` – današnji datum. Ostale vitičaste zagrade ostaju
doslovno.

## Pravila
- Provera je stroga: nepoznato polje, pogrešna vrsta vrednosti ili vrednost van opsega daje
  poruku sa nazivom polja i šablon se ne uvozi.
- Šablon je samo podatak – nema formula, makroa ni koda.
- Zakonski sadržaj (rokovi, osnov iz zakona, izjašnjenje potrošača, potpisi) šablon ne može da
  ukloni ni izmeni; može samo da doda tekst i promeni naslov.
- Ako je za pravno lice izabrana ćirilica, tekstovi iz šablona se takođe preslovljavaju.
- **Vrati podrazumevani izgled** briše šablon pravnog lica. **Izvezi trenutni šablon** čuva
  šablon koji je u upotrebi (npr. za prenos na drugo pravno lice).
- Šablon se čuva u bazi uz pravno lice (`business_entities.document_style`) i prenosi se
  izvozom/uvozom podataka firme.
