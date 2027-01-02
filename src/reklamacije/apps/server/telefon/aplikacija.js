// Dnevnik reklamacija u pregledaču, na telefonu i računaru (ADR-048, ADR-050). Bez spoljnih biblioteka.
// Podaci sa servera se u stranicu upisuju samo kao tekst (textContent) i nigde se ne čuvaju na uređaju.
"use strict";

const API = "/api/v1/telefon";
const ZAKLJUCAJ = 10 * 60 * 1000;   // neaktivnost posle koje se korisnik odjavljuje
const JAVI_SE = 5 * 60 * 1000;      // dok korisnik kuca dug tekst, server zna da je tu
const $ = (id) => document.getElementById(id);
const ekran = $("ekran");

const POCETNO = { grupa: "otvorene", tekst: "", status: "", prodavnica: "", modul: "" };
let ja = null;                      // prijavljeni korisnik i nazivi statusa
let filter = { ...POCETNO };
let dodir = Date.now(), zahtev = Date.now();
let prikaz = 0;                     // zakasneli odgovor ranijeg ekrana se ne prikazuje
let mesto = 0;                      // dokle je spisak bio pomeren
let nacrt = null;                   // započet unos nove reklamacije (samo u memoriji; briše se pri odjavi)

// ------------------------------------------------------------------ pomoćno
function h(tag, opis, ...deca) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(opis || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value") el.value = v;
    else el.setAttribute(k === "klasa" ? "class" : k, v === true ? "" : v);
  }
  el.append(...deca.flat(Infinity).filter((d) => d !== null && d !== undefined && d !== false && d !== ""));
  return el;
}
const datum = (s) => s ? s.slice(0, 10).split("-").reverse().join(".") : "";
const vreme = (s) => s ? new Date(s).toLocaleString("sr-Latn-RS", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "";
const danas = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const statusTekst = (s) => (ja && ja.statusi[s]) || s;

function dani(n) {
  const a = Math.abs(n), rec = a % 10 === 1 && a % 100 !== 11 ? "dan" : "dana";
  return n < 0 ? `kasni ${a} ${rec}` : n === 0 ? "danas" : `još ${a} ${rec}`;
}
const bojaRoka = (n) => n < 0 ? "istekao" : n <= 3 ? "uskoro" : "uredu";

let porukaSat = 0;
function poruka(tekst) {
  $("poruka").textContent = tekst;
  $("poruka").hidden = false;
  clearTimeout(porukaSat);
  porukaSat = setTimeout(() => { $("poruka").hidden = true; }, 4000);
}

class Greska extends Error {
  constructor(tekst, vrsta) { super(tekst); this.vrsta = vrsta; }
}

/** `telo` je objekat (JSON) ili fajl (šalje se kakav jeste). */
async function zovi(putanja, telo) {
  const fajl = telo instanceof Blob;
  let r;
  try {
    r = await fetch(API + putanja, {
      method: telo === undefined ? "GET" : "POST", credentials: "same-origin", cache: "no-store",
      headers: { "X-Dnevnik-Telefon": "1", ...(telo === undefined ? {} : { "Content-Type": fajl ? "application/octet-stream" : "application/json" }) },
      body: telo === undefined || fajl ? telo : JSON.stringify(telo),
    });
  } catch {
    $("veza").hidden = false;
    throw new Greska("Nema veze sa serverom. Pokušajte ponovo kada bude interneta.", "veza");
  }
  zahtev = Date.now();
  const d = await r.json().catch(() => null);
  if (d === null || r.status === 502 || r.status === 503 || r.status === 504) {
    $("veza").hidden = false;
    throw new Greska("Server trenutno ne radi. Pokušajte malo kasnije.", "veza");
  }
  $("veza").hidden = true;
  if (r.ok) return d;
  const g = new Greska(d.greska || "Proverite unete podatke.", d.vrsta);
  if (g.vrsta === "DeviceRevoked") { zaboravi(); ekranKoda(g.message); throw new Greska(g.message, "obradjeno"); }
  if (g.vrsta === "SessionExpired") {
    const bio = ja !== null;
    zaboravi();
    ekranPrijave(bio ? "Prijava je istekla. Prijavite se ponovo." : "");
    throw new Greska(g.message, "obradjeno");
  }
  throw g;
}

// Na računaru stranica može biti otvorena u više kartica pregledača, a prijava im je zajednička: rad u jednoj važi za
// sve (kartica koja miruje ne odjavljuje onu u kojoj se radi), a odjava u jednoj sklanja podatke i iz ostalih.
const kartice = "BroadcastChannel" in window ? new BroadcastChannel("dnevnik") : null;
let javljeno = 0;
function radi() {
  dodir = Date.now();
  if (kartice && dodir - javljeno > 5000) { javljeno = dodir; kartice.postMessage("radi"); }
}
if (kartice) kartice.onmessage = (e) => {
  if (!ja) return;
  if (e.data === "radi") dodir = Date.now();
  else if (e.data === "odjava") { zaboravi(); ekranPrijave("Odjavljeni ste u drugoj kartici pregledača."); }
};

function zaboravi() {
  ja = null; nacrt = null; filter = { ...POCETNO }; mesto = 0; prikaz++;
  document.querySelectorAll("dialog").forEach((d) => d.remove());
  ekran.replaceChildren();
}

async function odjavi(razlog) {
  kartice?.postMessage("odjava");
  zaboravi();
  ekranPrijave(razlog || "");
  try { await zovi("/odjava", {}); } catch { /* bez veze: prijava na serveru sama ističe posle 15 minuta */ }
}

function postavi(...delovi) { ekran.replaceChildren(...delovi.filter((d) => d !== "")); }

function zaglavlje(naslov, podnaslov, nazad) {
  document.title = nazad ? `${naslov} – Dnevnik reklamacija` : "Dnevnik reklamacija";
  $("zaglavlje").replaceChildren(
    ...(nazad ? [h("button", { klasa: "nazad", "aria-label": "Nazad", onclick: () => { location.hash = nazad; } }, "‹")] : []),
    h("h1", {}, naslov, podnaslov ? h("small", {}, podnaslov) : ""),
    h("button", { onclick: () => odjavi() }, "Odjava"));
}

/** Obrazac: dok traje slanje dugme je isključeno; greška se ispisuje iznad dugmeta. */
function obrazac(polja, dugme, posalji, klasa) {
  const greska = h("p", { klasa: "greska", role: "alert", hidden: true });
  const taster = h("button", { klasa: "glavno", type: "submit" }, dugme);
  const f = h("form", { klasa: klasa || "", autocomplete: "off" }, polja, greska, taster);
  f.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (taster.disabled) return;
    greska.hidden = true;
    taster.disabled = true;
    try {
      await posalji(Object.fromEntries(new FormData(f)));
    } catch (g) {
      if (g.vrsta !== "obradjeno") {
        greska.textContent = g instanceof Greska ? g.message : "Greška u programu. Osvežite stranicu.";
        greska.hidden = false;
      }
    } finally { taster.disabled = false; }
  });
  return f;
}
const polje = (naziv, el) => h("label", {}, naziv, el);
const izbor = (ime, stavke, izabrano, opis) =>
  h("select", { name: ime, ...opis }, stavke.map(([v, t]) => h("option", { value: v, selected: v === (izabrano || "") }, t)));

/** Učitavanje ekrana: „Učitavanje…“, greška sa dugmetom „Pokušaj ponovo“, bez mešanja starog i novog ekrana. */
async function ucitaj(putanja, crtaj, ponovo) {
  const moj = ++prikaz;
  postavi(h("p", { klasa: "ceka" }, "Učitavanje…"));
  try {
    const d = await putanja();
    if (moj === prikaz) crtaj(d);
  } catch (g) {
    if (moj !== prikaz || g.vrsta === "obradjeno") return;
    postavi(h("div", { klasa: "kartica" }, h("p", { klasa: "greska" }, g instanceof Greska ? g.message : "Greška u programu."),
      h("button", { klasa: "glavno", onclick: ponovo }, "Pokušaj ponovo")));
  }
}

// ------------------------------------------------------------------ odobravanje telefona i prijava
function okvirPrijave(naslov, ...delovi) {
  $("zaglavlje").replaceChildren();
  document.title = "Dnevnik reklamacija";
  postavi(h("div", { klasa: "prijava" }, h("img", { klasa: "znak", src: "ikonica-192.png", alt: "" }), h("h2", {}, naslov), delovi));
  if (matchMedia("(pointer: fine)").matches) ekran.querySelector("input")?.focus();  // na telefonu bi iskočila tastatura
}

/** Da administrator u spisku vidi da li je telefon ili računar. */
function sistemUredjaja() {
  const ua = navigator.userAgent;
  if (/android/i.test(ua)) return /mobile/i.test(ua) ? "Android (telefon)" : "Android (tablet)";
  if (/iphone/i.test(ua)) return "iPhone (telefon)";
  if (/ipad/i.test(ua) || (/macintosh/i.test(ua) && navigator.maxTouchPoints > 1)) return "iPad (tablet)";
  const s = /windows/i.test(ua) ? "Windows" : /macintosh/i.test(ua) ? "macOS" : /linux|cros/i.test(ua) ? "Linux" : "";
  return s ? `${s} (računar)` : "Pregledač";
}

function ekranKoda(razlog) {
  okvirPrijave("Odobravanje uređaja",
    razlog ? h("p", { klasa: "greska" }, razlog) : "",
    h("p", { klasa: "bledo" }, "Uređaj se odobrava jednom, u ovom pregledaču. Kod daje administrator, iz programa: Podešavanja → Server → kartica „Veb“."),
    obrazac([
      polje("Naziv uređaja (npr. „Prodavnica 1“)", h("input", { name: "naziv", required: true, maxlength: 150 })),
      polje("Kod", h("input", { name: "kod", required: true, maxlength: 40, autocapitalize: "characters", spellcheck: "false", placeholder: "XXXX-XXXX-XXXX" })),
    ], "Odobri ovaj uređaj", async (v) => {
      const d = await zovi("/registracija", { ...v, sistem: sistemUredjaja(), kolacic: true });
      ekranPrijave("");
      poruka(`Uređaj „${d.naziv}“ je odobren. Prijavite se.`);
    }, "kartica"));
}

function ekranPrijave(razlog) {
  okvirPrijave("Dnevnik reklamacija",
    razlog ? h("p", { klasa: "bledo" }, razlog) : "",
    obrazac([
      polje("Korisničko ime", h("input", { name: "korisnicko_ime", required: true, maxlength: 80, autocapitalize: "none", autocomplete: "username", spellcheck: "false" })),
      polje("Lozinka", h("input", { name: "lozinka", type: "password", required: true, maxlength: 200, autocomplete: "current-password" })),
    ], "Prijavi se", async (v) => {
      await zovi("/prijava", { ...v, kolacic: true });
      dodir = Date.now();
      await udji();
    }, "kartica"),
    h("p", { klasa: "bledo" }, "Isti nalog kao u programu."));
}

async function udji() {
  ja = await zovi("/ja");
  if (ja.prodavci.length && !ja.prodavac) ekranProdavca(); else idi();
}

function ekranProdavca() {
  zaglavlje("Ko radi?", ja.firma);
  prikaz++;
  postavi(h("div", { klasa: "kartica" }, h("p", {}, "Izaberite svoje ime. Upisuje se uz izmene koje napravite."),
    ja.prodavci.map((ime) => h("button", {
      klasa: "sporedno", onclick: async () => {
        try { await zovi("/prodavac", { ime }); ja.prodavac = ime; idi(); } catch (g) { if (g.vrsta !== "obradjeno") poruka(g.message); }
      },
    }, ime))));
}

// ------------------------------------------------------------------ spisak
const GRUPE = [["otvorene", "Otvorene"], ["istekao", "Istekao rok"], ["uskoro", "Rok uskoro"], ["sve", "Sve"]];

function ekranSpiska() {
  zaglavlje("Reklamacije", [ja.prodavac || ja.ime, ja.firma].filter(Boolean).join(" · "));
  prikaz++;
  const brojke = h("div", { klasa: "grupe" });
  const rezultat = h("div", {});
  let krug = 0;

  const crtajBrojke = (b) => brojke.replaceChildren(...GRUPE.map(([g, naziv]) => h("button", {
    "aria-pressed": String(filter.grupa === g),
    onclick: () => { filter.grupa = g; filter.status = ""; ispisiStatus(); crtajBrojke(b); trazi(); },
  }, h("b", { klasa: g === "istekao" && b && b[g] ? "ima" : "" }, b ? String(b[g]) : "–"), naziv)));

  const status = izbor("status", [["", "Svi statusi"], ...Object.entries(ja.statusi)], filter.status, {
    "aria-label": "Status", onchange: () => { filter.status = status.value; if (status.value) filter.grupa = "sve"; osvezi(); },
  });
  const ispisiStatus = () => { status.value = filter.status; };
  let sat = 0;
  const pretraga = h("input", {
    type: "search", placeholder: "Broj, kupac, artikal, serijski broj…", "aria-label": "Pretraga", value: filter.tekst, maxlength: 100,
    oninput: () => { clearTimeout(sat); sat = setTimeout(() => { if (pretraga.isConnected) { filter.tekst = pretraga.value; trazi(); } }, 350); },
  });
  const prodavnica = izbor("prodavnica", [["", "Sve prodavnice"], ...ja.prodavnice.map((p) => [p.id, p.naziv])], filter.prodavnica, {
    "aria-label": "Prodavnica", onchange: () => { filter.prodavnica = prodavnica.value; trazi(); },
  });
  const modul = izbor("modul", [["", "Potrošači i firme"], ["B2C", "Potrošači (B2C)"], ["B2B", "Firme (B2B)"]], filter.modul, {
    "aria-label": "Vrsta reklamacija", onchange: () => { filter.modul = modul.value; trazi(); },
  });

  async function trazi(strana = 1) {
    const moj = ++krug;
    try {
      const d = await zovi("/pretraga", {
        tekst: filter.tekst, grupa: filter.grupa, status: filter.status || null, prodavnica: filter.prodavnica || null,
        modul: filter.modul || null, strana,
      });
      if (moj !== krug || !rezultat.isConnected) return;
      const redovi = d.redovi.map(red);
      if (strana === 1) rezultat.replaceChildren(h("p", { klasa: "bledo" }, `Pronađeno: ${d.ukupno}`),
        d.ukupno ? h("div", { klasa: "kolone", "aria-hidden": "true" }, ["Broj", "Kupac", "Artikal", "Primljena", "Rok", "Status"].map((x) => h("span", {}, x))) : "");
      else rezultat.querySelector(".jos")?.remove();
      rezultat.append(...redovi);
      if (!d.ukupno) rezultat.append(h("p", { klasa: "prazno" }, "Nema reklamacija za ovaj izbor."));
      if (d.ima_jos) rezultat.append(h("button", { klasa: "sporedno jos", onclick: () => trazi(strana + 1) }, "Prikaži još"));
      if (mesto) { scrollTo(0, mesto); mesto = 0; }
    } catch (g) {
      if (moj !== krug || g.vrsta === "obradjeno") return;
      if (strana > 1) { poruka(g.message); return; }
      rezultat.replaceChildren(h("p", { klasa: "greska" }, g.message),
        h("button", { klasa: "glavno", onclick: () => osvezi() }, "Pokušaj ponovo"));
    }
  }
  async function osvezi() {
    crtajBrojke(null);
    trazi();
    try { const b = await zovi("/pregled"); if (brojke.isConnected) crtajBrojke(b); } catch { /* poruka je već uz spisak */ }
  }

  postavi(h("div", { klasa: "radnje" },
      ja.unos || ja.unos_b2b ? h("button", { klasa: "glavno", onclick: () => { location.hash = "#/nova"; } }, nacrt ? "Nastavi započet unos" : "+ Nova reklamacija") : "",
      ja.izvestaji ? h("button", { klasa: "sporedno", onclick: () => { location.hash = "#/izvestaji"; } }, "Izveštaji") : ""),
    ja.upozorenje ? h("p", { klasa: "greska", role: "alert" }, ja.upozorenje) : "",
    brojke, h("div", { klasa: "filteri" }, pretraga, status,
    ja.prodavnice.length > 1 ? prodavnica : "", ja.moduli.length > 1 ? modul : ""), rezultat,
    h("p", { klasa: "prazno" }, `Ovaj uređaj: ${ja.uredjaj}`));
  rezultat.append(h("p", { klasa: "ceka" }, "Učitavanje…"));
  osvezi();
}

function red(r) {
  return h("a", { klasa: "kartica red", href: `#/r/${r.id}`, onclick: () => { mesto = scrollY; } },
    h("div", { klasa: "vrh" }, h("b", {}, r.broj), h("span", { klasa: "oznaka" }, statusTekst(r.status))),
    h("div", { klasa: "k-kupac" }, r.kupac || "—"),
    r.artikal ? h("div", { klasa: "bledo k-artikal" }, r.artikal) : "",
    h("div", { klasa: "bledo k-primljena" }, h("span", { klasa: "uz" }, "Primljena "), [datum(r.primljena), r.prodavnica].filter(Boolean).join(" · ")),
    r.rok ? h("span", { klasa: `oznaka k-rok ${bojaRoka(r.rok.dana)}` }, `${r.rok.vrsta}: ${datum(r.rok.datum)} (${dani(r.rok.dana)})`) : "");
}

// ------------------------------------------------------------------ jedna reklamacija
const kartica = (naslov, ...deca) => h("section", { klasa: "kartica" }, h("h2", {}, naslov), deca);
function podaci(parovi) {
  return h("dl", {}, parovi.filter(([, v]) => v).map(([n, v]) => [h("dt", {}, n), h("dd", {}, v)]));
}

function ekranReklamacije(id) {
  zaglavlje("Reklamacija", "", "#/");
  scrollTo(0, 0);
  ucitaj(() => zovi(`/reklamacije/${id}`), (r) => crtajReklamaciju(r), () => ekranReklamacije(id));
}

function crtajReklamaciju(r) {
  zaglavlje(r.broj, r.kupac.name, "#/");
  const veza = (sema, v) => v ? h("a", { href: `${sema}:${v.replace(/[^\d+\w.@-]/g, "")}` }, v) : "";
  const o = r.odgovor;
  const slike = r.prilozi.filter((p) => p.slika), snimci = r.prilozi.filter((p) => p.video), ostali = r.prilozi.filter((p) => !p.slika && !p.video && !p.generisan);
  const izdati = r.prilozi.filter((p) => p.generisan), sme = r.sme.izmena, b2c = r.modul !== "B2B";
  const dugme = (naziv, radnja, glavno) => h("button", { klasa: glavno ? "glavno" : "sporedno", onclick: () => radnja(r) }, naziv);
  const naPregledu = r.pregled && !r.pregled.vraceno;
  const stanje = [
    h("section", { klasa: "kartica" },
      h("div", { klasa: "vrh" }, h("b", {}, statusTekst(r.status)), h("span", { klasa: "bledo" }, b2c ? "Potrošač (B2C)" : "Firma (B2B)")),
      naPregledu ? h("p", { klasa: "bledo" }, `Roba je na pregledu od ${datum(r.pregled.poslato)}: ${r.pregled.kuda}`) : "",
      r.sme.statusi.length ? dugme("Promeni status", ekranStatusa, true) : "",
      sme ? dugme(o.poslat ? "Izmeni odgovor" : "Upiši odgovor i odluku", ekranOdgovora) : "",
      sme ? dugme("Poruka kupcu (SMS)", ekranPoruke) : "",
      sme ? dugmadZaPriloge((fajlovi) => dodajPriloge(r, fajlovi)) : "",
      sme ? h("details", { open: matchMedia("(min-width: 900px)").matches }, h("summary", {}, "Još radnji"),
        dugme("Dodaj napomenu", ekranNapomene), dugme("Ispravi podatke", ekranIspravke),
        dugme(naPregledu ? "Roba je vraćena sa pregleda" : "Pošalji robu na pregled", ekranPregleda),
        b2c && o.primljen ? dugme("Izjašnjenje potrošača", ekranIzjasnjenja) : "",
        r.produzenje ? "" : dugme("Produži rok", ekranProduzenja),
        dugme(r.resena ? "Izmeni rešenje" : "Rešeno", ekranResavanja)) : ""),
    kartica("Dokumenta",
      r.potvrda ? h("p", { klasa: "bledo" }, `Potvrda o prijemu izdata ${vreme(r.potvrda)}`) : "",
      sme ? napraviDokument(r.id, "potvrda_prijema", "Potvrda o prijemu (PDF)") : "",
      sme && o.poslat && o.odluka ? napraviDokument(r.id, "odgovor", "Odgovor kupcu (PDF)") : "",
      sme && r.produzenje ? napraviDokument(r.id, "produzenje", "Produženje roka (PDF)") : "",
      sme && r.resena ? napraviDokument(r.id, "realizacija", "Realizacija (PDF)") : "",
      sme ? dugme("Zahtev za dokumentaciju…", ekranZahteva) : "",
      h("div", { klasa: "stavka" }, vezaPriloga(`/reklamacije/${r.id}/interni`, "Interni list (samo za firmu)")),
      izdati.map((p) => h("div", { klasa: "stavka" }, vezaPriloga(`/prilozi/${p.id}`, p.naziv)))),
    kartica("Rokovi", r.rokovi.length ? r.rokovi.map((x) => h("div", { klasa: "stavka vrh" },
      h("span", {}, `${x.vrsta}: ${datum(x.datum)}`),
      x.ispunjen ? h("span", { klasa: "oznaka uredu" }, `ispunjen ${datum(x.ispunjen)}`)
        : x.dana !== null ? h("span", { klasa: `oznaka ${bojaRoka(x.dana)}` }, dani(x.dana)) : "")) : h("p", { klasa: "bledo" }, "Nema rokova.")),
  ];
  const sadrzaj = [
    kartica("Kupac", podaci([["Ime / naziv", r.kupac.name], ["Telefon", veza("tel", r.kupac.phone)], ["E-mail", veza("mailto", r.kupac.email)],
      ["Adresa", [r.kupac.address, r.kupac.city].filter(Boolean).join(", ")]])),
    kartica(r.artikli.length > 1 ? "Artikli" : "Artikal", r.artikli.map((a) => h("div", { klasa: "stavka" }, h("b", {}, a.naziv),
      h("p", { klasa: "bledo" }, [a.sifra && `Šifra: ${a.sifra}`, `Količina: ${a.kolicina}`, a.cena && `Cena: ${a.cena} RSD`, a.nabavna && `Nabavna cena: ${a.nabavna} RSD`, a.serijski && `Serijski broj: ${a.serijski}`].filter(Boolean).join("\n")),
      a.opis ? h("p", {}, a.opis) : "",
      sme ? h("div", { klasa: "uredno" }, h("button", { klasa: "sporedno", onclick: () => ekranArtikla(r, a) }, "Izmeni"),
        r.artikli.length > 1 ? h("button", { klasa: "sporedno", onclick: () => ekranBrisanja(r, a) }, "Obriši") : "") : "")),
      sme ? h("button", { klasa: "sporedno", onclick: () => ekranArtikla(r, null) }, "+ Dodaj artikal") : "",
      r.obrisani.map((x) => h("div", { klasa: "stavka bledo" }, h("p", {}, `Obrisano: ${x.naziv} (${[vreme(x.kada), x.ko].filter(Boolean).join(", ")})`),
        x.razlog ? h("p", {}, `Razlog: ${x.razlog}`) : "",
        r.sme.vracanje ? h("button", { klasa: "sporedno", onclick: () => vratiArtikal(r, x) }, "Vrati artikal") : ""))),
    kartica("Reklamacija", podaci([["Primljena", vreme(r.primljena)], ["Način prijema", r.nacin_prijema], ["Pravno lice", r.pravno_lice],
      ["Prodavnica", r.prodavnica], ["Vrsta robe", r.vrsta_robe], [b2c ? "Račun" : "Faktura", r.racun], ["Otpremnica", r.otpremnica], ["Kupljeno", datum(r.kupljeno)], ["Isporučeno", datum(r.isporuceno)],
      ["Opis nedostatka", r.opis], ["Izjava potrošača", r.izjava], ["Zahtev", [r.zahtev, r.zahtev_napomena].filter(Boolean).join("\n")],
      ["Napomena zaposlenog", r.napomena]])),
    o.poslat || o.odluka ? kartica("Odgovor i odluka", podaci([["Odluka", ja.odluke[o.odluka]], ["Poslat", datum(o.poslat)],
      ["Kupac primio", datum(o.primljen)], ["Način dostavljanja", ja.dostave[o.dostava]], ["Obrazloženje", o.obrazlozenje],
      ["Predlog", o.predlog], ["Potrošač", r.izjasnjenje && `${r.izjasnjenje.saglasan ? "saglasan" : "nije saglasan"} (${datum(r.izjasnjenje.primljeno)})`]])) : "",
    r.produzenje ? kartica("Produžen rok", podaci([["Novi rok", datum(r.produzenje.rok)], ["Saglasnost kupca", datum(r.produzenje.saglasnost)], ["Razlog", r.produzenje.razlog]])) : "",
    r.resena ? kartica("Rešenje", podaci([["Rešena", datum(r.resena)], ["Način rešavanja", r.nacin_resavanja]])) : "",
    slike.length || snimci.length || ostali.length || r.snimci_u_obradi.length ? kartica("Slike i prilozi",
      r.snimci_u_obradi.map((s) => h("div", { klasa: "stavka vrh" }, h("p", { klasa: s.greska ? "greska" : "bledo" }, s.greska ? `${s.naziv}: ${s.greska}` : `${s.naziv}: server smanjuje snimak, pojaviće se ovde kada bude gotov.`),
        s.greska && s.moj ? h("button", { klasa: "sporedno malo", onclick: async () => { try { await zovi(`/snimci/${s.id}/odustani`, {}); ekranReklamacije(r.id); } catch (g) { poruka(g.message); } } }, "Skloni")
          : s.greska ? "" : h("button", { klasa: "sporedno malo", onclick: () => ekranReklamacije(r.id) }, "Osveži"))),
      h("div", { klasa: "slike" }, slike.map((p) => h("button", { "aria-label": `Otvori sliku ${p.naziv}`, onclick: () => otvoriSliku(p, r) },
        h("img", { src: `${API}/prilozi/${p.id}`, alt: p.naziv, loading: "lazy" })))),
      snimci.map((p) => h("div", { klasa: "stavka vrh" }, h("button", { klasa: "sporedno malo", onclick: () => otvoriSnimak(p) }, `▶ ${p.naziv} (${Math.max(1, Math.round(p.velicina / 1048576))} MB)`),
        sme ? h("button", { klasa: "sporedno malo", onclick: () => ekranUklanjanja(r, p) }, "Ukloni") : "")),
      ostali.map((p) => h("div", { klasa: "stavka vrh" }, vezaPriloga(`/prilozi/${p.id}`, p.naziv, !p.pdf),
        sme ? h("button", { klasa: "sporedno malo", onclick: () => ekranUklanjanja(r, p) }, "Ukloni") : ""))) : "",
  ];
  const istorija = kartica("Istorija", r.istorija.map((x) => h("div", { klasa: "stavka" },
      h("b", {}, x.iz === x.u ? "Napomena" : statusTekst(x.u)), h("p", { klasa: "bledo" }, [vreme(x.kada), x.ko].filter(Boolean).join(" · ")),
      x.napomena ? h("p", {}, x.napomena) : "")));
  istorija.classList.add("istorija");
  // na telefonu jedna kolona (stanje, podaci, istorija), na računaru dve
  postavi(h("div", { klasa: "detalj" }, h("div", { klasa: "bok" }, stanje, istorija), h("div", { klasa: "sadrzaj" }, sadrzaj)));
}

function otvoriSliku(p, r) {
  const slika = h("img", { src: `${API}/prilozi/${p.id}`, alt: p.naziv, onclick: () => slika.classList.toggle("puna") });
  const d = h("dialog", { "aria-label": p.naziv }, h("div", {}, slika), h("button", { "aria-label": "Zatvori sliku", onclick: () => d.close() }, "✕"),
    r.sme.izmena ? h("button", { klasa: "ukloni-sliku", onclick: () => { d.close(); ekranUklanjanja(r, p); } }, "Ukloni") : "");
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
}

/** Snimak se učitava tek na dodir, u delovima. */
function otvoriSnimak(p) {
  const greska = h("p", { klasa: "snimak-greska", role: "alert", hidden: true }, "Ovaj pregledač ne može da pusti snimak. Otvorite ga u programu na računaru.");
  const v = h("video", { src: `${API}/prilozi/${p.id}`, controls: true, playsinline: true, autoplay: true, onerror: () => { v.hidden = true; greska.hidden = false; } });
  const sat = setInterval(() => { if (!v.paused) radi(); }, 20000);  // dok snimak traje korisnik nije neaktivan
  const d = h("dialog", { "aria-label": p.naziv }, h("div", {}, v, greska), h("button", { "aria-label": "Zatvori snimak", onclick: () => d.close() }, "✕"));
  d.addEventListener("close", () => { clearInterval(sat); v.pause(); v.removeAttribute("src"); v.load(); d.remove(); });
  document.body.append(d);
  d.showModal();
}

/** Slika i PDF se otvaraju, a ostali fajlovi se preuzimaju i ostaju na uređaju – zato se prvo pita. */
function vezaPriloga(putanja, naziv, preuzima) {
  return h("a", { klasa: "prilog", href: API + putanja, target: preuzima ? null : "_blank", rel: "noopener", onclick: (e) => {
    if (preuzima && !confirm(`„${naziv}“ će se preuzeti i ostati sačuvan na ovom uređaju. Nastaviti?`)) e.preventDefault();
  } }, naziv);
}

// ------------------------------------------------------------------ izmene
function ekranIzmene(naslov, r, polja, dugme, putanja, telo, uspeh) {
  prikaz++;
  zaglavlje(naslov, r.broj);
  scrollTo(0, 0);
  const nazad = () => ekranReklamacije(r.id);
  postavi(obrazac(polja, dugme, async (v) => {
    const podatak = telo(v);
    if (!podatak) return;
    await zovi(`/reklamacije/${r.id}/${putanja}`, { ...podatak, verzija: r.verzija });
    poruka(uspeh);
    nazad();
  }, "kartica"), h("button", { klasa: "sporedno", onclick: nazad }, "Odustani"));
}

function ekranStatusa(r) {
  ekranIzmene("Promena statusa", r, [
    h("p", { klasa: "bledo" }, `Trenutno: ${statusTekst(r.status)}`),
    polje("Novi status", izbor("status", [["", "— izaberite —"], ...r.sme.statusi.map((s) => [s, statusTekst(s)])], "", { required: true })),
    polje("Napomena (za storniranje je obavezna)", h("textarea", { name: "napomena", maxlength: 2000 })),
  ], "Sačuvaj status", "status",
  (v) => v.status === "stornirana" && !confirm("Stornirati reklamaciju? Radnja se ne može poništiti.") ? null : v, "Status je promenjen.");
}

function ekranOdgovora(r) {
  ucitaj(() => zovi(`/reklamacije/${r.id}/gotovi-tekstovi`), (g) => crtajOdgovor(r, g), () => ekranOdgovora(r));
}

/** Gotovi tekstovi (ADR-066): izabran tekst se upiše u polje, a ono što je zaposleni sam dopisao ostaje. */
function crtajOdgovor(r, g) {
  const o = r.odgovor;
  const nova = { obrazlozenje: "", predlog: "" };
  const zameni = (el, novo) => {
    const staro = nova[el.name];
    el.value = staro && el.value.includes(staro) ? el.value.replace(staro, () => novo).trim() : [el.value.trim(), novo].filter(Boolean).join("\n");
    nova[el.name] = novo;
  };
  const obrazlozenje = h("textarea", { name: "obrazlozenje", maxlength: 5000, rows: 4, value: o.obrazlozenje });
  const predlog = h("textarea", { name: "predlog", maxlength: 5000, rows: 4, value: o.predlog });
  const spisak = (ime, stavke, opis) => izbor(ime, [["", "— izaberite gotov tekst —"], ...stavke.map((s) => [s.id, s.naziv])], "", opis);
  const gotovo = spisak("gotovo_obrazlozenje", g.obrazlozenja, { onchange: () => zameni(obrazlozenje, (g.obrazlozenja.find((s) => s.id === gotovo.value) || { tekst: "" }).tekst) });
  const upisiPredlog = () => {
    const s = g.predlozi.find((x) => x.id === gotovPredlog.value);
    zameni(predlog, s ? s.tekst.replace("{rok}", () => datum(rok.value) || g.crte) : "");
  };
  const gotovPredlog = spisak("gotov_predlog", g.predlozi, { onchange: upisiPredlog });
  const rok = h("input", { type: "date", name: "resicemo_do", value: g.rok, onchange: () => { if (gotovPredlog.value && predlog.value.includes(nova.predlog)) upisiPredlog(); } });
  const odluka = izbor("odluka", [["", "— izaberite —"], ...Object.entries(ja.odluke)], o.odluka, { onchange: () => {
    if (odluka.value === "odbijena") { if (nova.predlog) { gotovPredlog.value = ""; upisiPredlog(); } }
    else if (odluka.value && g.zahtev && !predlog.value.trim()) { gotovPredlog.value = g.zahtev; upisiPredlog(); }
  } });
  ekranIzmene("Odgovor i odluka", r, [
    polje("Datum slanja odgovora", h("input", { type: "date", name: "poslat", required: true, max: danas(), value: o.poslat || danas() })),
    polje("Datum kada je kupac primio odgovor (prazno = još nije)", h("input", { type: "date", name: "primljen", max: danas(), value: o.primljen || "" })),
    g.trazio ? h("p", {}, `Zahtev kupca: ${g.trazio}.`) : "",
    polje("Odluka", odluka),
    polje("Način dostavljanja", izbor("dostava", [["", "— izaberite —"], ...Object.entries(ja.dostave)], o.dostava)),
    g.teret ? h("p", { klasa: "bledo" }, g.teret) : "",
    g.raniji_zakon ? h("p", {}, g.raniji_zakon) : "",
    polje("Gotovo obrazloženje", gotovo), polje("Obrazloženje odluke", obrazlozenje),
    polje("Gotov predlog", gotovPredlog), polje("Rešićemo do", rok), polje("Predlog: kako i do kada", predlog),
    h("p", { klasa: "bledo" }, "Gotov tekst izaberite samo ako odgovara onome što je pregledom utvrđeno. Možete da ga menjate."),
    h("p", { klasa: "bledo" }, "Ovde se upisuje odgovor koji je poslat kupcu; program ga ne šalje sam. Ako se reklamacija prihvata, upišite kako će biti rešena i do kada. Ako se ne prihvata ili se prihvata delimično, upišite obrazloženje."),
  ], "Sačuvaj odgovor", "odgovor",
  (v) => ({ poslat: v.poslat, primljen: v.primljen || null, odluka: v.odluka || null, dostava: v.dostava || null, obrazlozenje: v.obrazlozenje, predlog: v.predlog }), "Odgovor je sačuvan.");
}

/** Isto kao without_diacritics u programu: sa kvačicama u jedan SMS staje 70 umesto 160 znakova. */
const bezKvacica = (t) => t.replace(/đ/g, "dj").replace(/Đ/g, "Dj").replace(/[„“”]/g, '"').replace(/[–—]/g, "-").replace(/…/g, "...")
  .normalize("NFD").replace(/[\u0300-\u036f]/g, "");

/** Isto kao sms_parts u programu: koliko SMS-ova operater šalje za ovaj tekst. */
const GSM = new Set("@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà");
const GSM_DUPLI = new Set("^{}\\[~]|€");
function brojSms(t) {
  const znaci = [...t];
  const gsm = znaci.every((z) => GSM.has(z) || GSM_DUPLI.has(z));
  const n = gsm ? znaci.reduce((s, z) => s + (GSM_DUPLI.has(z) ? 2 : 1), 0) : t.length;
  const [jedan, vise] = gsm ? [160, 153] : [70, 67];
  return n === 0 ? 0 : n <= jedan ? 1 : Math.ceil(n / vise);
}

/** Program sastavi poruku, a šalje je zaposleni sa telefona (ADR-059). */
function ekranPoruke(r) {
  zaglavlje("Poruka kupcu", r.broj);
  scrollTo(0, 0);
  ucitaj(() => zovi(`/reklamacije/${r.id}/poruke`), (d) => {
    const nadji = () => d.poruke.find((p) => p.vrsta === vrsta.value);
    const vrsta = izbor("vrsta", d.poruke.map((p) => [p.vrsta, p.naziv]), d.poruke[0].vrsta, { onchange: () => upisi() });
    const osvezi = async () => {
      const upit = `telo=${encodeURIComponent(telo ? telo.value : "")}${noviRok.value ? `&rok=${noviRok.value}` : ""}`;
      trazeno = upit;
      try {
        const novo = await zovi(`/reklamacije/${r.id}/poruke?${upit}`);
        if (trazeno !== upit) return;  // u međuvremenu je izabrano drugo
        d.poruke = novo.poruke;
        upisi();
      } catch (g) { poruka(g.message); }
    };
    let trazeno = "";
    const telo = d.tela.length ? izbor("telo", [["", "Samo adresa liste"], ...d.tela.map((t) => [t.id, t.naziv])], d.telo, { onchange: osvezi }) : null;
    const noviRok = h("input", { type: "date", name: "novi_rok", onchange: osvezi });
    const redRoka = polje("Novi rok", noviRok);
    const redTela = telo ? polje("Telo za vansudsko rešavanje", telo) : null;
    const kvacice = h("input", { type: "checkbox", name: "bez", checked: true, onchange: () => upisi() });
    const poljeTeksta = h("textarea", { name: "tekst", required: true, maxlength: d.najvise, rows: 11, oninput: () => osveziVezu() });
    const upozorenje = h("p", { klasa: "greska", role: "status" });
    const duzina = h("p", { klasa: "bledo", role: "status" });
    const telefon = d.telefon.replace(/[^\d+]/g, "");
    const veza = h("a", { klasa: "glavno", href: "#" }, "Otvori u porukama");
    // iPhone i Android različito odvajaju tekst od broja
    const osveziVezu = () => {
      const n = brojSms(poljeTeksta.value);
      duzina.textContent = `Znakova: ${poljeTeksta.value.length}, SMS: ${n}${n > d.delova ? ` – duže od ${d.delova}, skratite obrazloženje ili predlog` : n > 1 ? " (kupcu stiže kao jedna poruka)" : ""}`;
      veza.setAttribute("href", `sms:${telefon}${/iphone|ipad|macintosh/i.test(navigator.userAgent) ? "&" : "?"}body=${encodeURIComponent(poljeTeksta.value)}`);
    };
    const upisi = () => {
      const p = nadji();
      poljeTeksta.value = kvacice.checked ? bezKvacica(p.tekst) : p.tekst;
      upozorenje.textContent = p.upozorenje;
      upozorenje.hidden = !p.upozorenje;
      redRoka.hidden = !p.novi_rok;
      if (redTela) redTela.hidden = !p.spor;  // telo se navodi samo kod odbijanja i delimičnog prihvatanja
      osveziVezu();
    };
    const kopiraj = h("button", { type: "button", klasa: "sporedno", onclick: async () => {
      try { await navigator.clipboard.writeText(poljeTeksta.value); poruka("Tekst je kopiran."); } catch { poljeTeksta.select(); poruka("Označite tekst i kopirajte ga."); }
    } }, "Kopiraj tekst");
    upisi();
    const nazad = () => ekranReklamacije(r.id);
    postavi(obrazac([polje("Poruka", vrsta), upozorenje, redTela, redRoka, polje("Tekst (može da se menja)", poljeTeksta), duzina,
      h("label", { klasa: "kvacica" }, kvacice, "Bez kvačica (manje SMS poruka)"),
      h("p", { klasa: "bledo" }, telefon ? `Telefon kupca: ${d.telefon}` : "Kupac nema upisan telefon."),
      telefon && matchMedia("(pointer: coarse)").matches ? veza : "", kopiraj,
      h("p", { klasa: "bledo" }, "Poruku šaljete vi, sa svog telefona. Kada je pošaljete, upišite to u istoriju. Poruka je samo obaveštenje: odgovor na reklamaciju izdajte i dalje kao dokument.")],
    "Upiši da je poslata", async (v) => {
      await zovi(`/reklamacije/${r.id}/poruka`, { tekst: v.tekst, verzija: r.verzija });
      poruka("Upisano u istoriju.");
      nazad();
    }, "kartica"), h("button", { klasa: "sporedno", onclick: nazad }, "Odustani"));
  }, () => ekranPoruke(r));
}

function ekranNapomene(r) {
  ekranIzmene("Nova napomena", r, [
    polje("Napomena zaposlenog", h("textarea", { name: "tekst", required: true, maxlength: 2000 })),
    h("p", { klasa: "bledo" }, "Dopisuje se ispod postojeće napomene, sa vremenom i vašim imenom."),
  ], "Sačuvaj napomenu", "napomena", (v) => v, "Napomena je sačuvana.");
}

const dan = (name, naziv, value, opis) => polje(naziv, h("input", { type: "date", name, value: value || "", required: true, ...opis }));
const tekst = (name, naziv, value, opis) => polje(naziv, h("textarea", { name, maxlength: 2000, value: value || "", ...opis }));
const red1 = (name, naziv, value, opis) => polje(naziv, h("input", { name, value: value || "", maxlength: 200, ...opis }));

function ekranIspravke(r) {
  const b2c = r.modul !== "B2B";
  ekranIzmene("Ispravka podataka", r, [
    b2c ? red1("racun", "Račun / dokaz kupovine", r.racun, { required: true })
      : [red1("faktura", "Broj fakture", r.racun, { maxlength: 60 }), red1("otpremnica", "Broj otpremnice", r.otpremnica, { maxlength: 60 })],
    tekst("opis", "Opis nedostatka", r.opis, { required: true, maxlength: 5000 }),
    b2c ? tekst("izjava", "Izjava potrošača", r.izjava, { maxlength: 5000 }) : "",
    tekst("napomena", "Napomena zaposlenog", r.napomena, { maxlength: 10000 }),
    h("p", { klasa: "bledo" }, "Broj, datum prijema i podaci prodavnice i kupca se ne menjaju, kao ni u programu. Artikli se menjaju posebno."),
  ], "Sačuvaj ispravku", "ispravka", (v) => v, "Podaci su ispravljeni.");
}

function ekranArtikla(r, a) {
  const el = poljaArtikla(() => r.firma, r.modul === "B2B", a);
  ekranIzmene(a ? "Izmena artikla" : "Nov artikal", r, [el], "Sačuvaj artikal", "artikal",
    () => ({ ...el.podaci(), stavka: a ? a.id : null }), a ? "Artikal je izmenjen." : "Artikal je dodat.");
}

function ekranBrisanja(r, a) {
  ekranIzmene("Brisanje artikla", r, [h("p", {}, a.naziv), red1("razlog", "Razlog", "", { required: true }),
    h("p", { klasa: "bledo" }, "Ko je, kada i zašto obrisao artikal trajno ostaje u istoriji.")],
  "Obriši artikal", "artikal/brisanje", (v) => ({ ...v, stavka: a.id }), "Artikal je obrisan.");
}

async function vratiArtikal(r, x) {
  if (!confirm(`Vratiti artikal „${x.naziv}“ u reklamaciju?`)) return;
  try {
    await zovi(`/reklamacije/${r.id}/artikal/vracanje`, { stavka: x.id, verzija: r.verzija });
    poruka("Artikal je vraćen.");
    ekranReklamacije(r.id);
  } catch (g) { if (g.vrsta !== "obradjeno") poruka(g.message); }
}

function ekranUklanjanja(r, p) {
  ekranIzmene("Uklanjanje priloga", r, [h("p", {}, p.naziv), red1("razlog", "Razlog", "", { required: true }),
    h("p", { klasa: "bledo" }, "Prilog se sklanja iz prikaza, a zapis o njemu ostaje.")],
  "Ukloni prilog", "prilozi/uklanjanje", (v) => ({ ...v, prilog: p.id }), "Prilog je uklonjen.");
}

function ekranPregleda(r) {
  const nazad = r.pregled && !r.pregled.vraceno;
  ekranIzmene(nazad ? "Roba vraćena sa pregleda" : "Slanje na pregled", r, [
    nazad ? h("p", { klasa: "bledo" }, `Na pregledu od ${datum(r.pregled.poslato)}: ${r.pregled.kuda}`)
      : red1("kuda", "Kuda je poslata", "", { required: true, placeholder: "npr. Servis Elektro, Magacin" }),
    dan("datum", nazad ? "Datum povratka" : "Datum slanja", danas(), { max: danas() }), tekst("napomena", "Napomena", "", { maxlength: 1000 }),
  ], "Sačuvaj", "pregled", (v) => v, "Upisano u istoriju.");
}

function ekranIzjasnjenja(r) {
  ekranIzmene("Izjašnjenje potrošača", r, [dan("primljeno", "Datum prijema izjašnjenja", danas(), { max: danas() }),
    polje("Potrošač", izbor("saglasan", [["", "— izaberite —"], ["da", "je saglasan sa predlogom"], ["ne", "nije saglasan"]], "", { required: true })),
    h("p", { klasa: "bledo" }, "Ako se potrošač ne izjasni u roku od 3 dana, smatra se da nije saglasan.")],
  "Sačuvaj izjašnjenje", "izjasnjenje", (v) => ({ ...v, saglasan: v.saglasan === "da" }), "Izjašnjenje je sačuvano.");
}

function ekranProduzenja(r) {
  ekranIzmene("Produženje roka", r, [dan("rok", "Novi rok", ""), dan("saglasnost", "Datum saglasnosti kupca", danas(), { max: danas() }),
    tekst("razlog", "Razlog produženja", r.pregled && !r.pregled.vraceno ? `Roba je na pregledu: ${r.pregled.kuda}.` : "", { required: true }),
    h("p", { klasa: "bledo" }, "Rok se može produžiti samo jednom, uz saglasnost kupca. Saglasnost tražite pre isteka roka: „Poruka kupcu (SMS)“, pa „Produženje roka“.")],
  "Produži rok", "produzenje", (v) => v.rok && !confirm(`Novi rok za rešavanje je ${datum(v.rok)}. Posle čuvanja se ne može menjati.\n\nSačuvati?`) ? null : v, "Rok je produžen.");
}

function ekranResavanja(r) {
  const b2c = r.modul !== "B2B";
  ekranIzmene("Rešavanje reklamacije", r, [dan("datum", "Datum rešavanja", r.resena || danas(), { max: danas() }),
    tekst("nacin", "Način rešavanja", r.nacin_resavanja, { required: true }),
    b2c ? red1("refundacija", "Broj računa refundacije", "", { maxlength: 100 }) : "",
    b2c ? h("p", { klasa: "bledo" }, "Ako je kupcu vraćen novac (ceo ili deo) ili je roba vraćena i zamenjena, izdaje se fiskalni račun „refundacija“. Njegov broj se upisuje uz način rešavanja.") : ""],
  "Sačuvaj rešenje", "resavanje", (v) => r.upozorenje_resavanja && !confirm(`${r.upozorenje_resavanja}\n\nIpak sačuvati rešenje?`) ? null : v, "Rešenje je sačuvano. Po potrebi promenite i status.");
}

function ekranZahteva(r) {
  prikaz++;
  zaglavlje("Zahtev za dokumentaciju", r.broj);
  scrollTo(0, 0);
  const nazad = () => ekranReklamacije(r.id);
  postavi(obrazac([tekst("tekst", "Šta kupac treba da dostavi", "", { required: true, maxlength: 3000 }), dan("do", "Dostaviti do", "", { required: false })],
    "Napravi PDF", async (v) => {
      const d = await zovi(`/reklamacije/${r.id}/dokument`, { vrsta: "dodatna_dokumentacija", tekst: v.tekst, do: v.do || null });
      postavi(h("div", { klasa: "kartica" }, h("p", {}, "Zahtev je napravljen i sačuvan uz reklamaciju."),
        h("a", { klasa: "glavno", href: `${API}/prilozi/${d.id}`, target: "_blank", rel: "noopener" }, "Otvori zahtev (PDF)")),
      h("button", { klasa: "sporedno", onclick: nazad }, "Nazad na reklamaciju"));
    }, "kartica"), h("button", { klasa: "sporedno", onclick: nazad }, "Odustani"));
}

// ------------------------------------------------------------------ slike i dokumenta
/** Mesto, vreme, telefon i ostali podaci o snimanju (EXIF) iz JPEG, HEIC, PNG ili WEBP slike, za već uspravljenu sliku: položaj postaje 1,
 * a umanjeni prikaz se izostavlja. null – slika ih nema ili nisu čitljivi. Isto rade photos.py i snimanje.dart. */
function podaciOSnimanju(b) {
  const jeste = (i, tekst) => [...tekst].every((z, n) => b[i + n] === z.charCodeAt(0));
  const zaglavlje = (i) => jeste(i, "II*\0") || jeste(i, "MM\0*");
  let start = -1;
  for (let i = 0; i + 14 < b.length && start < 0; i++) {
    if (b[i] !== 0x45 && b[i] !== 0x65) continue; // E ili e
    if (jeste(i, "Exif\0\0") && zaglavlje(i + 6)) start = i + 6;
    else if (jeste(i, "eXIf") && zaglavlje(i + 4)) start = i + 4;
    else if (jeste(i, "EXIF") && zaglavlje(i + 8)) start = i + 8;
  }
  if (start < 0) return null;
  try {
    const t = b.slice(start, start + 65536), v = new DataView(t.buffer), malo = t[0] === 0x49;
    const velicine = [0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8], prvi = v.getUint32(4, malo), redom = [prvi], vidjeni = new Set();
    let kraj = 8;
    while (redom.length) {
      const ifd = redom.pop();
      if (vidjeni.has(ifd)) continue;
      vidjeni.add(ifd);
      const posle = ifd + 2 + v.getUint16(ifd, malo) * 12;
      for (let e = ifd + 2; e < posle; e += 12) {
        const oznaka = v.getUint16(e, malo), vrsta = v.getUint16(e + 2, malo), vrednost = v.getUint32(e + 8, malo);
        const duzina = v.getUint32(e + 4, malo) * (velicine[vrsta] || 0);
        if (duzina > 4 && vrednost + duzina <= t.length) kraj = Math.max(kraj, vrednost + duzina);
        if (oznaka === 0x0112 && vrsta === 3 && ifd === prvi) v.setUint16(e + 8, 1, malo);
        else if ([0x8769, 0x8825, 0xA005].includes(oznaka) && vrednost < t.length) redom.push(vrednost);
      }
      v.setUint32(posle, 0, malo);
      kraj = Math.max(kraj, posle + 4);
    }
    return kraj <= 65000 ? t.slice(0, kraj) : null;
  } catch { return null; }
}

async function uBase64(fajl, naziv) {
  const url = await new Promise((uredu, greska) => {
    const citac = new FileReader();
    citac.onload = () => uredu(citac.result);
    citac.onerror = () => greska(new Greska(`„${naziv}“ ne može da se pročita.`));
    citac.readAsDataURL(fajl);
  });
  return url.slice(url.indexOf(",") + 1);
}

/** Smanjena JPEG slika sa podacima o snimanju iz originala (ADR-062); isto podešavanje firme kao u programu. */
async function pripremiSliku(fajl, px) {
  let slika;
  try { slika = await createImageBitmap(fajl, { imageOrientation: "from-image" }); } catch {
    throw new Greska(`„${fajl.name}“ nije slika koju pregledač može da otvori. Izaberite JPG ili PNG.`);
  }
  const najvise = px > 0 ? Math.max(px, 800) : 4000;
  const odnos = Math.min(1, najvise / Math.max(slika.width, slika.height));
  const platno = h("canvas", { klasa: "slicica" });
  platno.width = Math.max(1, Math.round(slika.width * odnos));
  platno.height = Math.max(1, Math.round(slika.height * odnos));
  const c = platno.getContext("2d");
  c.fillStyle = "#FFF";
  c.fillRect(0, 0, platno.width, platno.height);
  c.drawImage(slika, 0, 0, platno.width, platno.height);
  slika.close();
  let jpeg = await new Promise((uredu) => platno.toBlob(uredu, "image/jpeg", 0.85));
  if (!jpeg) throw new Greska(`„${fajl.name}“ ne može da se smanji. Zatvorite druge programe pa pokušajte ponovo.`);
  const snimanje = podaciOSnimanju(new Uint8Array(await fajl.arrayBuffer()));
  if (snimanje) {
    const n = snimanje.length + 8;
    jpeg = new Blob([jpeg.slice(0, 2), Uint8Array.of(0xFF, 0xE1, n >> 8, n & 255, 0x45, 0x78, 0x69, 0x66, 0, 0), snimanje, jpeg.slice(2)]);
  }
  const podaci = await uBase64(jpeg, fajl.name);
  // u memoriji ostaje samo mali prikaz – deset punih slika bi opteretilo stariji telefon
  const mali = h("canvas", { klasa: "slicica", role: "img", "aria-label": "Izabrana slika" }), m = Math.min(1, 240 / Math.max(platno.width, platno.height));
  mali.width = Math.max(1, platno.width * m); mali.height = Math.max(1, platno.height * m);
  mali.getContext("2d").drawImage(platno, 0, 0, mali.width, mali.height);
  platno.width = platno.height = 0;
  return { podaci, mali };
}

const VIDEO = [".mp4", ".mov", ".m4v", ".3gp", ".webm"];
const nastavak = (naziv) => (naziv.match(/\.[^.]+$/) || [""])[0].toLowerCase();

/** Slika se smanjuje; dokument (i HEIC koji pregledač ne ume da otvori) ide ceo, ako je vrsta dozvoljena. */
async function pripremiPrilog(f, d) {
  const n = nastavak(f.name);
  if (f.type.startsWith("video/") || VIDEO.includes(n)) {
    if (!f.size) throw new Greska(`„${f.name}“ je prazan.`);
    return { video: true, naziv: f.name || "Snimak", fajl: f, podaci: "" };
  }
  if (f.type.startsWith("image/") || [".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic"].includes(n)) {
    try { return { slika: true, naziv: f.name, ...(await pripremiSliku(f, d.slika_px)) }; } catch (g) { if (n !== ".heic") throw g; }
  }
  if (!d.fajlovi.includes(n)) throw new Greska(`„${f.name}“ nije podržan. Dodajte PDF, Word, Excel, tekst ili sliku.`);
  if (f.size > d.fajl_najvise) throw new Greska(`„${f.name}“ je veći od ${Math.round(d.fajl_najvise / 1048576)} MB. Dodajte ga u programu na računaru.`);
  if (!f.size) throw new Greska(`„${f.name}“ je prazan.`);
  return { slika: false, naziv: f.name, podaci: await uBase64(f, f.name) };
}

/** „Slikaj“ i „Snimi“ (samo telefon), „Izaberi slike“ i „Dodaj dokument“. */
function dugmadZaPriloge(primi) {
  const biraj = (naziv, opis) => {
    const ulaz = h("input", { type: "file", hidden: true, ...opis, onchange: async () => {
      const fajlovi = [...ulaz.files];
      ulaz.value = "";
      if (fajlovi.length) await primi(fajlovi);
    } });
    return [ulaz, h("button", { type: "button", klasa: "sporedno", onclick: () => ulaz.click() }, naziv)];
  };
  const dodirom = matchMedia("(pointer: coarse)").matches;
  return h("div", { klasa: "uredno" }, dodirom ? biraj("Slikaj", { accept: "image/*", capture: "environment" }) : "",
    dodirom ? biraj("Snimi video", { accept: "video/*", capture: "environment" }) : "",
    biraj(dodirom ? "Izaberi slike i snimke" : "Dodaj slike i snimke", { accept: "image/*,video/*", multiple: true }), biraj("Dodaj dokument", { multiple: true }));
}

/** Snimak ide u delovima: posle kratkog prekida veze nastavlja se od mesta gde je stao, a isti fajl i kasnije. */
async function posaljiSnimak(id, p) {
  const ukupno = p.fajl.size, mb = (n) => Math.max(1, Math.round(n / 1048576));
  let poslato = 0, budan = null;
  const javi = () => { radi(); poruka(`Šaljem snimak: ${Math.floor(poslato * 100 / ukupno)}% od ${mb(ukupno)} MB. Ne zatvarajte stranicu.`); };
  const uporno = async (fn) => {
    for (const cekaj of [1, 3, 5, 10, 15, 0]) {
      try { return await fn(); } catch (g) {
        if (g.vrsta !== "veza" || !cekaj) throw g;
        await new Promise((dalje) => setTimeout(dalje, cekaj * 1000));
      }
    }
  };
  javi();
  const sat = setInterval(javi, 3000);
  try { budan = await navigator.wakeLock?.request("screen"); } catch { /* ekran može da se ugasi; slanje se tada nastavlja kasnije */ }
  try {
    const d = await zovi(`/reklamacije/${id}/snimak`, { naziv: p.fajl.name || "snimak", velicina: ukupno });
    poslato = d.primljeno;
    while (poslato < ukupno) {
      const deo = p.fajl.slice(poslato, poslato + d.deo);
      poslato = (await uporno(() => zovi(`/snimci/${d.id}/deo?od=${poslato}`, deo))).primljeno;
      javi();
    }
    await uporno(() => zovi(`/snimci/${d.id}/kraj`, {}));
  } finally {
    clearInterval(sat);
    budan?.release().catch(() => {});
  }
}

async function dodajPriloge(r, fajlovi) {
  const moj = prikaz;
  let dodato = 0, snimaka = 0;
  try {
    const d = await zovi("/unos");
    for (const f of fajlovi) {  // jedan po jedan: prekid veze ne poništava već poslate
      poruka(`Šaljem ${dodato + 1} od ${fajlovi.length}…`);
      const p = await pripremiPrilog(f, d);
      if (p.video) { await posaljiSnimak(r.id, p); snimaka++; }
      else if (p.slika) await zovi(`/reklamacije/${r.id}/slike`, { slike: [p.podaci] });
      else await zovi(`/reklamacije/${r.id}/prilozi`, { fajlovi: [{ naziv: p.naziv, sadrzaj: p.podaci }] });
      dodato++;
    }
    poruka(snimaka ? "Poslato. Server smanjuje snimak, a ovde će se pojaviti kada bude gotov." : dodato === 1 ? "Prilog je dodat." : `Dodato priloga: ${dodato}.`);
  } catch (g) {
    if (g.vrsta === "obradjeno") return;
    poruka(`${dodato ? `Dodato ${dodato} od ${fajlovi.length}. ` : ""}${g instanceof Greska ? g.message : "Prilog nije dodat."}`);
  }
  if (dodato && moj === prikaz) ekranReklamacije(r.id);
}

/** PDF pravi server; otvara se posebnim dodirom, jer pregledači blokiraju prozor koji se otvori sam. */
function napraviDokument(id, vrsta, naziv) {
  const mesto = h("div", {});
  const dugme = h("button", { klasa: "sporedno", onclick: async () => {
    dugme.disabled = true;
    dugme.textContent = "Pravim PDF…";
    try {
      const d = await zovi(`/reklamacije/${id}/dokument`, { vrsta });
      mesto.replaceChildren(h("a", { klasa: "glavno", href: `${API}/prilozi/${d.id}`, target: "_blank", rel: "noopener" }, `Otvori: ${naziv}`),
        h("p", { klasa: "bledo" }, "Sačuvano uz reklamaciju. Iz otvorenog dokumenta možete da štampate ili pošaljete kupcu."));
    } catch (g) {
      dugme.disabled = false;
      dugme.textContent = naziv;
      if (g.vrsta !== "obradjeno") poruka(g instanceof Greska ? g.message : "PDF nije napravljen.");
    }
  } }, naziv);
  mesto.append(dugme);
  return mesto;
}

// ------------------------------------------------------------------ nova reklamacija (ADR-051, ADR-052)
const obavezno = (naziv, el) => h("label", {}, naziv, h("span", { klasa: "zvezdica", "aria-hidden": "true" }, " *"), el);

function ekranUnosa() {
  zaglavlje("Nova reklamacija", ja.prodavac || ja.ime, "#/");
  scrollTo(0, 0);
  if (nacrt) { prikaz++; postavi(nacrt); return; }
  ucitaj(() => zovi("/unos"), (d) => { nacrt = obrazacUnosa(d, !d.prodavnice.length); postavi(nacrt); }, ekranUnosa);
}

/** Polje sa predlozima sa servera dok se kuca. */
function saPredlozima(ulaz, trazi, prikazi, izaberi) {
  const predlozi = h("div", { klasa: "predlozi" });
  let sat = 0, krug = 0;
  ulaz.addEventListener("input", () => {
    clearTimeout(sat);
    const moj = ++krug;
    sat = setTimeout(async () => {
      if (ulaz.value.trim().length < 2) { predlozi.replaceChildren(); return; }
      try {
        const nadjeni = await trazi(ulaz.value.trim());
        if (moj !== krug) return;
        predlozi.replaceChildren(...nadjeni.map((x) => h("button", { type: "button", onclick: () => { krug++; predlozi.replaceChildren(); izaberi(x); } }, prikazi(x))));
      } catch { /* bez predloga se upisuje ručno */ }
    }, 300);
  });
  return predlozi;
}

/** Polja jednog artikla; `podaci()` vraća ono što server očekuje. */
function poljaArtikla(firma, b2b, a) {
  const unos = (name, opis) => h("input", { name, ...opis });
  let izabran = a && a.artikal_id ? { id: a.artikal_id, sifra: a.sifra } : null;  // ručna izmena šifre raskida vezu
  const v = a || { naziv: "", sifra: "", serijski: "", kolicina: "1", cena: "", nabavna: "", opis: "" };
  const naziv = unos("a_naziv", { required: true, maxlength: 200, value: v.naziv });
  const sifra = unos("a_sifra", { maxlength: 60, value: v.sifra });
  const el = h("div", { klasa: "artikal" },
    obavezno("Naziv artikla (kucajte naziv ili šifru)", naziv),
    saPredlozima(naziv, (tekst) => zovi("/artikli", { firma: firma(), tekst }), (x) => [x.naziv, x.sifra ? h("small", {}, ` ${x.sifra}`) : ""],
      (x) => { naziv.value = x.naziv; sifra.value = x.sifra; izabran = x; }),
    h("div", { klasa: "dva" }, polje("Šifra", sifra), polje("Količina", unos("a_kolicina", { value: v.kolicina, inputmode: "decimal", maxlength: 20 })),
      polje("Cena (RSD)", unos("a_cena", { value: v.cena, inputmode: "decimal", maxlength: 20 })),
      b2b ? polje("Nabavna cena (RSD)", unos("a_nabavna", { value: v.nabavna, inputmode: "decimal", maxlength: 20 })) : ""),
    polje("Serijski brojevi (jedan po redu)", h("textarea", { name: "a_serijski", klasa: "nisko", maxlength: 2000, value: v.serijski })),
    a ? polje("Opis nedostatka ovog artikla", h("textarea", { name: "a_opis", klasa: "nisko", maxlength: 2000, value: v.opis })) : "");
  el.podaci = () => {
    const p = (n) => el.querySelector(`[name=a_${n}]`)?.value || "";
    return { naziv: p("naziv"), sifra: p("sifra"), serijski: p("serijski"), kolicina: p("kolicina"), cena: p("cena"), nabavna: p("nabavna"),
      opis: p("opis"), artikal_id: izabran && izabran.sifra === p("sifra") ? izabran.id : null };
  };
  return el;
}

/** Izbor poslovnog partnera, uz unos novog (ko ima pravo na šifarnik). */
function izborPartnera(firma, sme) {
  let izabran = null;
  const ulaz = h("input", { name: "p_trazi", required: true, maxlength: 100, autocomplete: "off" });
  const info = h("p", { klasa: "bledo" }, "Kucajte naziv ili PIB, pa izaberite partnera sa spiska.");
  const uzmi = (p) => {
    izabran = p;
    ulaz.value = p.naziv;
    const rok = (n) => n ? `${n}` : "–";
    info.textContent = [p.pib && `PIB ${p.pib}`, p.mesto, `ugovoreno: odgovor ${rok(p.odgovor)} / rešavanje ${rok(p.resavanje)} ${p.radni ? "radnih" : "kalendarskih"} dana`].filter(Boolean).join(" · ");
  };
  ulaz.addEventListener("input", () => { izabran = null; info.textContent = "Izaberite partnera sa spiska."; });
  const predlozi = saPredlozima(ulaz, (tekst) => zovi("/partneri", { firma: firma(), tekst }), (p) => [p.naziv, h("small", {}, ` ${[p.pib, p.mesto].filter(Boolean).join(" · ")}`)], uzmi);
  const u = (n, naziv, opis) => polje(naziv, h("input", { name: `p_${n}`, maxlength: 200, ...opis }));
  const greska = h("p", { klasa: "greska", role: "alert", hidden: true });
  const nov = h("details", { klasa: "stavka" }, h("summary", {}, "Novi partner"), h("div", { klasa: "dva" },
    u("naziv", "Naziv"), u("pib", "PIB", { inputmode: "numeric", maxlength: 9 }), u("maticni", "Matični broj", { inputmode: "numeric", maxlength: 8 }),
    u("adresa", "Adresa"), u("mesto", "Mesto", { maxlength: 100 }), u("postanski", "Poštanski broj", { maxlength: 10 }), u("osoba", "Kontakt osoba"),
    u("telefon", "Telefon", { type: "tel", maxlength: 50 }), u("email", "E-mail", { inputmode: "email", autocapitalize: "none" }),
    u("rok_odgovor", "Ugovoren rok za odgovor (dana)", { type: "number", min: 1, max: 365 }), u("rok_resavanje", "Ugovoren rok za rešavanje (dana)", { type: "number", min: 1, max: 365 }),
    polje("Vrsta dana", izbor("p_dani", [["calendar", "Kalendarski"], ["working", "Radni"]], "calendar"))),
  greska, h("button", { type: "button", klasa: "sporedno", onclick: async (e) => {
    const taster = e.currentTarget, v = {};
    nov.querySelectorAll("[name]").forEach((x) => { v[x.name.slice(2)] = x.value.trim(); });
    greska.hidden = true;
    taster.disabled = true;
    try {
      const telo = { ...v, firma: firma(), rok_odgovor: Number(v.rok_odgovor) || null, rok_resavanje: Number(v.rok_resavanje) || null };
      const d = await zovi("/partneri/novi", telo);
      uzmi({ id: d.id, naziv: v.naziv, pib: v.pib, mesto: v.mesto, odgovor: telo.rok_odgovor, resavanje: telo.rok_resavanje, radni: v.dani === "working" });
      nov.querySelectorAll("input").forEach((x) => { x.value = ""; });
      nov.open = false;
      poruka("Partner je sačuvan.");
    } catch (g) {
      if (g.vrsta !== "obradjeno") { greska.textContent = g instanceof Greska ? g.message : "Partner nije sačuvan."; greska.hidden = false; }
    } finally { taster.disabled = false; }
  } }, "Sačuvaj partnera"));
  const el = h("div", {}, obavezno("Poslovni partner", ulaz), predlozi, info, sme ? nov : "");
  el.partner = () => izabran;
  el.ponisti = () => { izabran = null; ulaz.value = ""; info.textContent = "Kucajte naziv ili PIB, pa izaberite partnera sa spiska."; };
  return el;
}

function obrazacUnosa(d, b2b) {
  const oznaka = crypto.randomUUID();  // ponovljeno slanje posle prekida veze ne pravi drugu reklamaciju
  const unos = (name, opis) => h("input", { name, ...opis });
  const mesta = b2b ? d.firme : d.prodavnice;
  const vise = !b2b && d.prodavnice.some((x) => x.firma !== d.prodavnice[0].firma);
  const vrsta = h("select", { name: "vrsta_robe" });
  const gde = h("select", { name: "gde", onchange: () => { ispisiVrste(); partner?.ponisti(); } }, mesta.map((p) => h("option", { value: p.id }, vise ? `${p.naziv} (${p.firma})` : p.naziv)));
  if (!b2b && mesta.some((p) => p.id === filter.prodavnica)) gde.value = filter.prodavnica;
  const firma = () => b2b ? gde.value : mesta.find((p) => p.id === gde.value).firma_id;
  const partner = b2b ? izborPartnera(firma, d.novi_partner) : null;
  const ispisiVrste = () => {
    const bilo = vrsta.value || "ostalo";
    vrsta.replaceChildren(...mesta.find((p) => p.id === gde.value).vrste.map(([v, t]) => h("option", { value: v }, t)));
    vrsta.value = bilo;
    if (vrsta.selectedIndex < 0) vrsta.value = "ostalo";
    if (vrsta.selectedIndex < 0) vrsta.selectedIndex = 0;
  };
  ispisiVrste();

  // artikli
  const artikli = h("div", {});
  const osveziUkloni = () => artikli.querySelectorAll(".ukloni").forEach((b) => { b.hidden = artikli.children.length < 2; });
  const dodajArtikal = () => {
    const polja = poljaArtikla(firma, b2b, null);
    const el = h("div", { klasa: "stavka" }, polja,
      h("button", { type: "button", klasa: "sporedno ukloni", onclick: () => { el.remove(); osveziUkloni(); } }, "Ukloni artikal"));
    el.podaci = polja.podaci;
    artikli.append(el);
    osveziUkloni();
  };
  dodajArtikal();

  // slike i dokumenti
  const prilozi = [];
  const spisak = h("div", { klasa: "slike" }), dokumenti = h("div", {}), stanjePriloga = h("p", { klasa: "greska", role: "alert", hidden: true });
  let priprema = Promise.resolve();
  const primi = (fajlovi) => priprema = priprema.then(async () => {
    stanjePriloga.hidden = true;
    for (const f of fajlovi) {
      try {
        if (prilozi.length >= d.slika_najvise) throw new Greska(`Uz unos ide najviše ${d.slika_najvise} priloga. Ostale dodajte posle čuvanja.`);
        const p = await pripremiPrilog(f, d);
        prilozi.push(p);
        const skloni = { type: "button", onclick: () => { prilozi.splice(prilozi.indexOf(p), 1); el.remove(); } };
        const el = p.slika ? h("div", { klasa: "izabrana" }, p.mali, h("button", { ...skloni, "aria-label": "Ukloni sliku" }, "✕"))
          : h("div", { klasa: "stavka vrh" }, h("span", {}, p.naziv), h("button", { ...skloni, klasa: "sporedno malo" }, "Ukloni"));
        (p.slika ? spisak : dokumenti).append(el);
      } catch (g) {
        stanjePriloga.textContent = g instanceof Greska ? g.message : `„${f.name}“ nije dodat.`;
        stanjePriloga.hidden = false;
      }
    }
  });

  const odbaci = () => !(f.zapoceto || prilozi.length) || confirm("Odbaciti unos? Upisani podaci i prilozi se brišu.");
  const prebaci = (na) => { if (na !== b2b && odbaci()) { nacrt = obrazacUnosa(d, na); postavi(nacrt); } };
  const primljena = obavezno("Datum i vreme prijema", unos("primljena", { type: "datetime-local", required: true, value: d.sada }));
  const f = obrazac([
    d.prodavnice.length && d.firme.length ? h("div", { klasa: "prekidac", role: "group", "aria-label": "Vrsta reklamacije" },
      [[false, "Potrošač (B2C)"], [true, "Firma (B2B)"]].map(([v, t]) => h("button", { type: "button", "aria-pressed": String(v === b2b), onclick: () => prebaci(v) }, t))) : "",
    h("section", { klasa: "kartica" }, h("h2", {}, "Prijem"), h("div", { klasa: "dva" },
      polje(b2b ? "Pravno lice" : "Prodavnica", gde), primljena,
      b2b ? "" : polje("Način prijema", izbor("nacin_prijema", d.prijemi, "licno")), polje("Vrsta robe/usluge", vrsta))),
    b2b ? h("section", { klasa: "kartica" }, h("h2", {}, "Poslovni partner"), partner)
      : h("section", { klasa: "kartica" }, h("h2", {}, "Potrošač"), h("div", { klasa: "dva" },
        obavezno("Ime i prezime", unos("ime", { required: true, maxlength: 200 })),
        obavezno("Telefon (ili e-mail)", unos("telefon", { type: "tel", maxlength: 50 })),
        polje("E-mail", unos("email", { inputmode: "email", autocapitalize: "none", maxlength: 200 })),
        polje("Adresa", unos("adresa", { maxlength: 200 })), polje("Mesto (izaberite ili upišite)", unos("mesto", { maxlength: 100, list: "mesta" })),
        h("datalist", { id: "mesta" }, (d.mesta || []).map((m) => h("option", { value: m }))),
        polje("Poštanski broj", unos("postanski", { inputmode: "numeric", maxlength: 10 }))),
      h("p", { klasa: "bledo" }, "Unosite samo podatke potrebne za komunikaciju sa potrošačem. Prema mestu se kupcu navodi telo za vansudsko rešavanje spora; ako je mesto prazno, uzima se mesto prodavnice.")),
    h("section", { klasa: "kartica" }, h("h2", {}, "Artikli"), artikli,
      h("button", { type: "button", klasa: "sporedno", onclick: dodajArtikal }, "+ Još jedan artikal")),
    h("section", { klasa: "kartica" }, h("h2", {}, "Reklamacija"), b2b ? h("div", { klasa: "dva" },
      polje("Broj fakture", unos("faktura", { maxlength: 60 })), polje("Broj otpremnice", unos("otpremnica", { maxlength: 60 })),
      polje("Datum isporuke", unos("isporuceno", { type: "date", max: d.sada.slice(0, 10) })),
      polje("Rok za odgovor (dana; prazno = iz ugovora)", unos("rok_odgovor", { type: "number", min: 1, max: 365 })),
      polje("Rok za rešavanje (dana; prazno = iz ugovora)", unos("rok_resavanje", { type: "number", min: 1, max: 365 }))) : h("div", { klasa: "dva" },
      obavezno("Račun / dokaz kupovine", unos("racun", { required: true, maxlength: 200 })),
      obavezno("Datum kupovine", unos("kupljeno", { type: "date", required: true, max: d.sada.slice(0, 10) })),
      obavezno("Zahtev potrošača", izbor("zahtev", [["", "— izaberite —"], ...d.zahtevi], "", { required: true })),
      polje("Obrazloženje zahteva", unos("zahtev_napomena", { maxlength: 2000 }))),
      obavezno("Opis nedostatka", h("textarea", { name: "opis", required: true, maxlength: 5000 })),
      b2b ? "" : polje("Izjava potrošača", h("textarea", { name: "izjava", maxlength: 5000 })),
      polje("Napomena zaposlenog", h("textarea", { name: "napomena", maxlength: 2000 })),
      b2b ? "" : h("label", { klasa: "kvacica" }, h("input", { type: "checkbox", name: "odmah" }), "Rešeno odmah pri prijemu")),
    h("section", { klasa: "kartica" }, h("h2", {}, "Slike i dokumenta"), dugmadZaPriloge(primi), stanjePriloga, spisak, dokumenti),
  ], "Sačuvaj reklamaciju", async (v) => {
    await priprema;
    if (prilozi.reduce((n, p) => n + p.podaci.length, 0) > 22e6) throw new Greska("Prilozi su zajedno preveliki. Uklonite nekoliko, pa ih dodajte posle čuvanja.");
    if (b2b && !partner.partner()) throw new Greska("Izaberite poslovnog partnera sa spiska.");
    const telo = Object.fromEntries(Object.entries(v).filter(([k]) => !k.startsWith("a_") && !k.startsWith("p_") && k !== "gde"));
    Object.assign(telo, { oznaka, artikli: [...artikli.children].map((a) => a.podaci()), slike: prilozi.filter((p) => p.slika).map((p) => p.podaci),
      fajlovi: prilozi.filter((p) => !p.slika && !p.video).map((p) => ({ naziv: p.naziv, sadrzaj: p.podaci })) });
    if (b2b) Object.assign(telo, { firma: gde.value, partner: partner.partner().id, isporuceno: v.isporuceno || null,
      rok_odgovor: Number(v.rok_odgovor) || null, rok_resavanje: Number(v.rok_resavanje) || null });
    else Object.assign(telo, { prodavnica: gde.value, zahtev: v.zahtev || null, kupljeno: v.kupljeno || null, odmah: v.odmah === "on" });
    const r = await zovi(b2b ? "/reklamacije/b2b" : "/reklamacije", telo);
    nacrt = null;
    // snimci idu posle čuvanja, svaki za sebe: prekid slanja ne dira već sačuvanu reklamaciju
    const nisu = [];
    for (const p of prilozi.filter((x) => x.video)) {
      try { await posaljiSnimak(r.id, p); } catch (g) {
        if (g.vrsta === "obradjeno") throw g;
        nisu.push(p.naziv);
      }
    }
    if (prilozi.filter((x) => x.video).length > nisu.length) r.napomene.push("Snimak je poslat. Uz reklamaciju će se pojaviti kada ga server smanji.");
    if (nisu.length) r.napomene.push(`Reklamacija je sačuvana, ali snimak nije poslat (${nisu.join(", ")}). Dodajte ga iz otvorene reklamacije.`);
    sacuvana(r);
  }, "unos");
  f.addEventListener("input", () => { f.zapoceto = true; });
  f.append(h("button", { type: "button", klasa: "sporedno", onclick: () => {
    if (!odbaci()) return;
    nacrt = null;
    location.hash = "#/";
  } }, "Odustani"));
  return f;
}

function sacuvana(r) {
  prikaz++;
  zaglavlje("Sačuvano", "", "#/");
  scrollTo(0, 0);
  postavi(h("div", { klasa: "kartica" },
    h("p", {}, "Reklamacija je sačuvana pod brojem"), h("p", { klasa: "veliki" }, r.broj),
    r.napomene.map((n) => h("p", { klasa: "bledo" }, n)),
    h("p", {}, "Kupcu dajte potvrdu o prijemu:"),
    napraviDokument(r.id, "potvrda_prijema", "Potvrda o prijemu (PDF)"),
    h("button", { klasa: "sporedno", onclick: () => { location.hash = `#/r/${r.id}`; } }, "Otvori reklamaciju"),
    h("button", { klasa: "sporedno", onclick: () => { ekranUnosa(); } }, "Unesi još jednu")));
}
addEventListener("beforeunload", (e) => { if (nacrt && nacrt.zapoceto) e.preventDefault(); });

// ------------------------------------------------------------------ izveštaji (ADR-052)
function periodi() {
  const [g, m] = danas().split("-").map(Number);
  const d = (y, mes, dn) => new Date(Date.UTC(y, mes, dn)).toISOString().slice(0, 10);
  return { ova_godina: ["Ova godina", d(g, 0, 1), d(g, 11, 31)], prosla_godina: ["Prošla godina", d(g - 1, 0, 1), d(g - 1, 11, 31)],
    ovaj_mesec: ["Ovaj mesec", d(g, m - 1, 1), d(g, m, 0)], prosli_mesec: ["Prošli mesec", d(g, m - 2, 1), d(g, m - 1, 0)],
    proizvoljno: ["Proizvoljan period"] };
}

function ekranIzvestaja() {
  zaglavlje("Izveštaji", ja.firma, "#/");
  scrollTo(0, 0);
  ucitaj(() => zovi("/izvestaji"), crtajIzvestaje, ekranIzvestaja);
}

function crtajIzvestaje(d) {
  if (!d.firme.length) { postavi(h("p", { klasa: "prazno" }, "Nemate pravo na izveštaje.")); return; }
  const P = periodi();
  const rezultat = h("div", {});
  const firma = izbor("firma", d.firme.map((f) => [f.id, f.naziv]), d.firme[0].id, { onchange: () => osvezi() });
  const modul = h("select", { name: "modul", onchange: () => osvezi() }), vrsta = h("select", { name: "vrsta", onchange: () => rezultat.replaceChildren() });
  const od = h("input", { type: "date", name: "od", required: true, value: P.ova_godina[1] }), doo = h("input", { type: "date", name: "do", required: true, value: P.ova_godina[2] });
  const period = izbor("period", Object.entries(P).map(([k, v]) => [k, v[0]]), "ova_godina", { onchange: () => {
    if (P[period.value][1]) [od.value, doo.value] = P[period.value].slice(1);
  } });
  for (const x of [od, doo]) x.addEventListener("input", () => { period.value = "proizvoljno"; });
  const prodavnice = h("div", { klasa: "stavka" });
  const trenutna = () => d.firme.find((f) => f.id === firma.value);
  const izaberi = (el, stavke) => { const bilo = el.value; el.replaceChildren(...stavke.map(([v, t]) => h("option", { value: v }, t))); if (stavke.some(([v]) => v === bilo)) el.value = bilo; };
  const osvezi = () => {
    rezultat.replaceChildren();
    izaberi(modul, trenutna().moduli.map((m) => [m, m === "B2C" ? "Potrošači (B2C)" : "Firme (B2B)"]));
    izaberi(vrsta, d.vrste[modul.value]);
    const p = modul.value === "B2C" ? trenutna().prodavnice : [];
    prodavnice.replaceChildren(p.length > 1 ? h("details", {}, h("summary", {}, "Prodavnice (podrazumevano sve)"),
      p.map((x) => h("label", { klasa: "kvacica" }, h("input", { type: "checkbox", value: x.id, checked: true }), x.naziv))) : "");
    prodavnice.hidden = p.length < 2;
  };
  osvezi();
  const f = obrazac([h("div", { klasa: "dva" }, d.firme.length > 1 ? polje("Pravno lice", firma) : "", polje("Reklamacije", modul), polje("Izveštaj", vrsta),
    polje("Period", period), polje("Od", od), polje("Do", doo)), prodavnice], "Prikaži", async () => {
    const kucice = [...prodavnice.querySelectorAll("input")], izabrane = kucice.filter((k) => k.checked).map((k) => k.value);
    if (kucice.length && !izabrane.length) throw new Greska("Izaberite bar jednu prodavnicu.");
    const z = { vrsta: vrsta.value, firma: firma.value, modul: modul.value, od: od.value, do: doo.value,
      prodavnice: izabrane.length === kucice.length ? [] : izabrane };
    rezultat.replaceChildren(h("p", { klasa: "ceka" }, "Pravim izveštaj…"));
    try { const r = await zovi("/izvestaji", z); if (rezultat.isConnected) crtajIzvestaj(rezultat, r, z); } catch (g) { rezultat.replaceChildren(); throw g; }
  }, "kartica siroka");
  f.addEventListener("change", () => rezultat.replaceChildren());  // PDF i Excel uvek odgovaraju onome što je prikazano
  postavi(f, rezultat);
}

function crtajIzvestaj(mesto, r, z) {
  const upit = new URLSearchParams();
  for (const [k, v] of Object.entries(z)) for (const x of [v].flat()) upit.append(k, x);  // samo oznake i datumi, bez ličnih podataka
  const celija = (tag, tekst, i) => h(tag, { klasa: r.kolone[i].broj ? "broj" : "" }, tekst);
  const red = (tag, x) => h("tr", {}, x.map((v, i) => celija(tag, v, i)));
  mesto.replaceChildren(h("section", { klasa: "kartica siroka" }, h("h2", {}, r.naslov), h("p", { klasa: "bledo" }, r.podnaslov),
    r.redovi.length ? h("div", { klasa: "uredno" }, h("a", { klasa: "glavno", href: `${API}/izvestaji/pdf?${upit}`, target: "_blank", rel: "noopener" }, "PDF"),
      h("a", { klasa: "glavno", href: `${API}/izvestaji/excel?${upit}` }, "Excel")) : "",
    r.sazetak.length ? h("p", {}, r.sazetak.map(([k, v]) => `${k}: ${v}`).join(" · ")) : "",
    r.redovi.length ? h("div", { klasa: "tabela", tabindex: "0", role: "region", "aria-label": r.naslov }, h("table", {}, h("thead", {}, red("th", r.kolone.map((k) => k.naziv))),
      h("tbody", {}, r.redovi.map((x) => red("td", x))), r.zbir ? h("tfoot", {}, red("td", r.zbir)) : ""))
      : h("p", { klasa: "prazno" }, "Nema podataka za izabrani period."),
    r.ukupno_redova > r.redovi.length ? h("p", { klasa: "bledo" }, `Prikazano prvih ${r.redovi.length} od ${r.ukupno_redova} redova. Ceo izveštaj je u PDF-u i Excel-u.`) : "",
    r.napomene.map((n) => h("p", { klasa: "bledo" }, n))));
}

// ------------------------------------------------------------------ kretanje i zaključavanje
function idi() {
  if (!ja) return;
  document.querySelectorAll("dialog").forEach((d) => d.remove());
  if (location.hash === "#/nova" && (ja.unos || ja.unos_b2b)) { ekranUnosa(); return; }
  if (location.hash === "#/izvestaji" && ja.izvestaji) { ekranIzvestaja(); return; }
  const m = /^#\/r\/([0-9a-f-]{36})$/.exec(location.hash);
  if (m) ekranReklamacije(m[1]); else ekranSpiska();
}
addEventListener("hashchange", idi);

function proveri() {
  if (!ja) return;
  const sada = Date.now();
  if (sada - dodir >= ZAKLJUCAJ) { odjavi("Zaključano zbog neaktivnosti. Prijavite se ponovo."); return; }
  if (dodir > zahtev && sada - zahtev >= JAVI_SE) { zahtev = sada; zovi("/pregled").catch(() => {}); }
}
for (const vrsta of ["pointerdown", "keydown", "input"]) addEventListener(vrsta, () => { proveri(); if (ja) radi(); }, true);
addEventListener("scroll", () => { if (ja) radi(); }, { passive: true });
document.addEventListener("visibilitychange", () => { if (!document.hidden) proveri(); });
addEventListener("pageshow", (e) => { if (e.persisted) location.reload(); });  // „nazad“ posle odjave ne vraća podatke
addEventListener("online", () => { $("veza").hidden = true; });
setInterval(proveri, 15000);

async function pocni() {
  try {
    if (!(await zovi("/stanje")).odobren) { ekranKoda(""); return; }
    await udji();
  } catch (g) {
    if (g.vrsta === "obradjeno") return;
    postavi(h("div", { klasa: "kartica" }, h("p", { klasa: "greska" }, g.message),
      h("button", { klasa: "glavno", onclick: pocni }, "Pokušaj ponovo")));
  }
}
pocni();
