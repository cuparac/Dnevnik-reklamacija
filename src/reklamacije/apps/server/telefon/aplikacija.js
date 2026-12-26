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

async function zovi(putanja, telo) {
  let r;
  try {
    r = await fetch(API + putanja, {
      method: telo === undefined ? "GET" : "POST", credentials: "same-origin", cache: "no-store",
      headers: { "X-Dnevnik-Telefon": "1", ...(telo === undefined ? {} : { "Content-Type": "application/json" }) },
      body: telo === undefined ? undefined : JSON.stringify(telo),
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
  ja = null; filter = { ...POCETNO }; mesto = 0; prikaz++;
  document.querySelectorAll("dialog").forEach((d) => d.remove());
  ekran.replaceChildren();
}

async function odjavi(razlog) {
  kartice?.postMessage("odjava");
  zaboravi();
  ekranPrijave(razlog || "");
  try { await zovi("/odjava", {}); } catch { /* bez veze: prijava na serveru sama ističe posle 15 minuta */ }
}

function postavi(...delovi) { ekran.replaceChildren(...delovi); }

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

  postavi(brojke, h("div", { klasa: "filteri" }, pretraga, status,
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
  const slike = r.prilozi.filter((p) => p.slika), ostali = r.prilozi.filter((p) => !p.slika);
  const stanje = [
    h("section", { klasa: "kartica" },
      h("div", { klasa: "vrh" }, h("b", {}, statusTekst(r.status)), h("span", { klasa: "bledo" }, r.modul === "B2B" ? "Firma (B2B)" : "Potrošač (B2C)")),
      r.sme.statusi.length ? h("button", { klasa: "glavno", onclick: () => ekranStatusa(r) }, "Promeni status") : "",
      r.sme.izmena ? h("button", { klasa: "sporedno", onclick: () => ekranOdgovora(r) }, o.poslat ? "Izmeni odgovor" : "Upiši odgovor i odluku") : "",
      r.sme.izmena ? h("button", { klasa: "sporedno", onclick: () => ekranNapomene(r) }, "Dodaj napomenu") : ""),
    kartica("Rokovi", r.rokovi.length ? r.rokovi.map((x) => h("div", { klasa: "stavka vrh" },
      h("span", {}, `${x.vrsta}: ${datum(x.datum)}`),
      x.ispunjen ? h("span", { klasa: "oznaka uredu" }, `ispunjen ${datum(x.ispunjen)}`)
        : x.dana !== null ? h("span", { klasa: `oznaka ${bojaRoka(x.dana)}` }, dani(x.dana)) : "")) : h("p", { klasa: "bledo" }, "Nema rokova.")),
  ];
  const sadrzaj = [
    kartica("Kupac", podaci([["Ime / naziv", r.kupac.name], ["Telefon", veza("tel", r.kupac.phone)], ["E-mail", veza("mailto", r.kupac.email)],
      ["Adresa", [r.kupac.address, r.kupac.city].filter(Boolean).join(", ")]])),
    kartica(r.artikli.length > 1 ? "Artikli" : "Artikal", r.artikli.map((a) => h("div", { klasa: "stavka" }, h("b", {}, a.naziv),
      h("p", { klasa: "bledo" }, [a.sifra && `Šifra: ${a.sifra}`, `Količina: ${a.kolicina}`, a.serijski && `Serijski broj: ${a.serijski}`].filter(Boolean).join("\n")),
      a.opis ? h("p", {}, a.opis) : ""))),
    kartica("Reklamacija", podaci([["Primljena", vreme(r.primljena)], ["Način prijema", r.nacin_prijema], ["Pravno lice", r.pravno_lice],
      ["Prodavnica", r.prodavnica], ["Vrsta robe", r.vrsta_robe], ["Račun", r.racun], ["Kupljeno", datum(r.kupljeno)],
      ["Opis nedostatka", r.opis], ["Izjava potrošača", r.izjava], ["Zahtev", [r.zahtev, r.zahtev_napomena].filter(Boolean).join("\n")],
      ["Napomena zaposlenog", r.napomena]])),
    o.poslat || o.odluka ? kartica("Odgovor i odluka", podaci([["Odluka", ja.odluke[o.odluka]], ["Poslat", datum(o.poslat)],
      ["Kupac primio", datum(o.primljen)], ["Način dostavljanja", ja.dostave[o.dostava]], ["Obrazloženje", o.obrazlozenje],
      ["Predlog", o.predlog], ["Rešena", datum(r.resena)], ["Način rešavanja", r.nacin_resavanja]])) : "",
    r.prilozi.length ? kartica("Slike i prilozi",
      h("div", { klasa: "slike" }, slike.map((p) => h("button", { "aria-label": `Otvori sliku ${p.naziv}`, onclick: () => otvoriSliku(p) },
        h("img", { src: `${API}/prilozi/${p.id}`, alt: p.naziv, loading: "lazy" })))),
      ostali.length ? h("p", { klasa: "bledo" }, `Otvaraju se samo u programu: ${ostali.map((p) => p.naziv).join(", ")}`) : "") : "",
  ];
  const istorija = kartica("Istorija", r.istorija.map((x) => h("div", { klasa: "stavka" },
      h("b", {}, x.iz === x.u ? "Napomena" : statusTekst(x.u)), h("p", { klasa: "bledo" }, [vreme(x.kada), x.ko].filter(Boolean).join(" · ")),
      x.napomena ? h("p", {}, x.napomena) : "")));
  istorija.classList.add("istorija");
  // na telefonu jedna kolona (stanje, podaci, istorija), na računaru dve
  postavi(h("div", { klasa: "detalj" }, h("div", { klasa: "bok" }, stanje, istorija), h("div", { klasa: "sadrzaj" }, sadrzaj)));
}

function otvoriSliku(p) {
  const slika = h("img", { src: `${API}/prilozi/${p.id}`, alt: p.naziv, onclick: () => slika.classList.toggle("puna") });
  const d = h("dialog", { "aria-label": p.naziv }, h("div", {}, slika), h("button", { "aria-label": "Zatvori sliku", onclick: () => d.close() }, "✕"));
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  d.showModal();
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
  const o = r.odgovor;
  ekranIzmene("Odgovor i odluka", r, [
    polje("Datum slanja odgovora", h("input", { type: "date", name: "poslat", required: true, value: o.poslat || danas() })),
    polje("Datum kada je kupac primio odgovor (prazno = još nije)", h("input", { type: "date", name: "primljen", value: o.primljen || "" })),
    polje("Odluka", izbor("odluka", [["", "— izaberite —"], ...Object.entries(ja.odluke)], o.odluka)),
    polje("Način dostavljanja", izbor("dostava", [["", "— izaberite —"], ...Object.entries(ja.dostave)], o.dostava)),
    polje("Obrazloženje odluke", h("textarea", { name: "obrazlozenje", maxlength: 5000, value: o.obrazlozenje })),
    polje("Predlog: kako i do kada", h("textarea", { name: "predlog", maxlength: 5000, value: o.predlog })),
    h("p", { klasa: "bledo" }, "Ovde se upisuje odgovor koji je poslat kupcu; program ga ne šalje sam. Ako se reklamacija prihvata, upišite kako će biti rešena i do kada. Ako se ne prihvata ili se prihvata delimično, upišite obrazloženje."),
  ], "Sačuvaj odgovor", "odgovor",
  (v) => ({ ...v, primljen: v.primljen || null, odluka: v.odluka || null, dostava: v.dostava || null }), "Odgovor je sačuvan.");
}

function ekranNapomene(r) {
  ekranIzmene("Nova napomena", r, [
    polje("Napomena zaposlenog", h("textarea", { name: "tekst", required: true, maxlength: 2000 })),
    h("p", { klasa: "bledo" }, "Dopisuje se ispod postojeće napomene, sa vremenom i vašim imenom."),
  ], "Sačuvaj napomenu", "napomena", (v) => v, "Napomena je sačuvana.");
}

// ------------------------------------------------------------------ kretanje i zaključavanje
function idi() {
  if (!ja) return;
  document.querySelectorAll("dialog").forEach((d) => d.remove());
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
