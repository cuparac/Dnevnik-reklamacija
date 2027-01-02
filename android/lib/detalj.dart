import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'sesija.dart';
import 'zajednicko.dart';

class EkranReklamacije extends StatefulWidget {
  const EkranReklamacije(this.sesija, this.id, {super.key});
  final Sesija sesija;
  final String id;

  @override
  State<EkranReklamacije> createState() => _EkranReklamacijeState();
}

class _EkranReklamacijeState extends State<EkranReklamacije> {
  late Future<Mapa> _r = _citaj();
  final _slike = <String, Future<Uint8List>>{};
  bool _salje = false;

  Api get _api => widget.sesija.api;
  Mapa get _ja => widget.sesija.ja ?? const {};
  Future<Mapa> _citaj() async => await _api.zovi('/reklamacije/${widget.id}') as Mapa;

  @override
  void initState() {
    super.initState();
    widget.sesija.otkljucavanja.addListener(_osvezi);
  }

  @override
  void dispose() {
    widget.sesija.otkljucavanja.removeListener(_osvezi);
    super.dispose();
  }

  Future<void> _osvezi() async {
    final nova = _citaj();
    setState(() {
      _r = nova; // bez „=>“: setState ne sme da vrati Future
    });
    try {
      await nova;
    } catch (_) {} // grešku ispisuje ekran
  }

  Future<void> _otvori(Widget ekran) async {
    final uspeh = await Navigator.of(context).push(MaterialPageRoute<String>(builder: (_) => ekran));
    if (uspeh == null || !mounted) return;
    poruka(context, uspeh);
    await _osvezi();
  }

  Future<void> _dodajSlike(bool kamera) async {
    final u = await _api.zovi('/unos') as Mapa;
    final (slike, visak) = await widget.sesija.uredjaj.slikaj(kamera: kamera, px: u['slika_px'] as int, najvise: u['slika_najvise'] as int);
    if (slike.isEmpty) return;
    await _api.zovi('/reklamacije/${widget.id}/slike', {'slike': [for (final s in slike) base64Encode(s)]});
    if (!mounted) return;
    poruka(context, '${slike.length == 1 ? 'Slika je dodata.' : 'Dodato slika: ${slike.length}.'}${viskovi(visak, u['slika_najvise'] as int)}');
    await _osvezi();
  }

  Future<void> _dokument(String naziv, String putanja) async {
    final strane = await widget.sesija.uredjaj.straneDokumenta(await _api.fajl(putanja));
    if (mounted) await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => EkranStrana(naziv, strane)));
  }

  Future<void> _izdaj(String vrsta, String naziv) async {
    final d = await _api.zovi('/reklamacije/${widget.id}/dokument', {'vrsta': vrsta}) as Mapa;
    await _dokument(naziv, '/prilozi/${d['id']}');
    if (mounted) await _osvezi();
  }

  Future<void> _slikaj() async {
    final posao = await odozdo<bool>(context, 'Dodaj slike', (c) => [
          FilledButton.icon(onPressed: () => Navigator.pop(c, true), icon: const Icon(Icons.photo_camera), label: const Text('Slikaj')),
          const SizedBox(height: 10),
          OutlinedButton.icon(onPressed: () => Navigator.pop(c, false), icon: const Icon(Icons.photo_library_outlined), label: const Text('Dodaj iz galerije')),
        ]);
    if (posao == null || !mounted) return;
    setState(() => _salje = true);
    try {
      await _dodajSlike(posao);
    } catch (g) {
      if (mounted && (g is! Greska || !g.obradjena)) poruka(context, tekstGreske(g));
    }
    if (mounted) setState(() => _salje = false);
  }

  Future<void> _dokumenta(Mapa r) {
    final izmena = (r['sme'] as Mapa)['izmena'] as bool, o = r['odgovor'] as Mapa;
    final sve = [for (final p in (r['prilozi'] as List).cast<Mapa>()) if (p['slika'] != true) p];
    final potvrda = _imaPotvrdu(r), odgovor = izmena && o['poslat'] != null && o['odluka'] != null;
    return odozdo<void>(context, 'Dokumenta', (c) {
      Future<void> pa(Future<void> Function() posao) async {
        await posao();
        if (c.mounted) Navigator.pop(c);
      }

      return [
        for (final p in sve)
          p['pdf'] == true
              ? Radnja(p['naziv'] as String, () => _dokument(p['naziv'] as String, '/prilozi/${p['id']}'), glavno: false, ikona: Icons.picture_as_pdf_outlined)
              : Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text('${p['naziv']} (otvara se u programu ili u pregledaču)')),
        if (sve.isEmpty) const Padding(padding: EdgeInsets.only(bottom: 12), child: Text('Još nema dokumenata.')),
        if (izmena) Radnja(potvrda ? 'Napravi novu potvrdu o prijemu' : 'Napravi potvrdu o prijemu', () => pa(() => _izdaj('potvrda_prijema', 'Potvrda o prijemu')), glavno: !potvrda),
        if (odgovor) Radnja('Napravi odgovor kupcu', () => pa(() => _izdaj('odgovor', 'Odgovor kupcu')), glavno: potvrda),
      ];
    });
  }

  bool _imaPotvrdu(Mapa r) => r['potvrda'] != null;

  @override
  Widget build(BuildContext context) => FutureBuilder<Mapa>(
        future: _r,
        builder: (context, s) {
          final r = s.connectionState == ConnectionState.done && s.hasData ? s.data : null;
          return Scaffold(
            appBar: AppBar(actions: [
              IconButton(tooltip: 'Osveži', icon: const Icon(Icons.refresh), onPressed: _osvezi),
              if (r != null)
                IconButton(
                    tooltip: 'Svi podaci',
                    icon: const Icon(Icons.info_outline),
                    onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => EkranPodataka(r, _ja)))),
            ]),
            body: SafeArea(top: false, bottom: false, child: Ucitaj<Mapa>(buducnost: _r, ponovo: _osvezi, crtaj: _sadrzaj)),
            bottomNavigationBar: r == null ? null : _traka(r),
          );
        },
      );

  Widget _traka(Mapa r) {
    final sme = r['sme'] as Mapa;
    return TrakaRadnji([
      if ((sme['statusi'] as List).isNotEmpty) (Icons.swap_horiz, 'Status', () => _otvori(EkranStatusa(widget.sesija, r))),
      if (sme['izmena'] as bool) ...[
        (_salje ? Icons.hourglass_empty : Icons.photo_camera_outlined, 'Slikaj', _salje ? null : _slikaj),
        (Icons.edit_note, 'Beleška', () => _otvori(EkranNapomene(widget.sesija, r))),
      ],
      (Icons.description_outlined, 'Dokumenta', () => _dokumenta(r)),
    ]);
  }

  Mapa? _rok(Mapa r, String pocetak) => (r['rokovi'] as List).cast<Mapa>().where((x) => (x['vrsta'] as String).startsWith(pocetak)).firstOrNull;

  List<Widget> _koraci(Mapa r) {
    final o = r['odgovor'] as Mapa, status = r['status'] as String;
    final b2c = r['modul'] != 'B2B', izmena = (r['sme'] as Mapa)['izmena'] as bool;
    final zavrsena = status == 'zatvorena' || status == 'stornirana';
    final istorija = (r['istorija'] as List).cast<Mapa>();
    final odbijena = status == 'odbijena' || o['odluka'] == 'odbijena';
    final slika = (r['prilozi'] as List).where((p) => (p as Mapa)['slika'] == true).length;
    final odgovoreno = o['poslat'] != null, reseno = r['resena'] != null;
    final rokOdgovora = _rok(r, 'Odgovor'), rokResavanja = _rok(r, 'Rešavanje');
    // po novom zakonu rok za odgovor nema samo reklamacija rešena odmah pri prijemu (čl. 63); za ranije se rok unosi ručno
    final odmah = b2c && !odgovoreno && rokOdgovora == null && ((r['primljena'] as String?) ?? '').compareTo('2026-08-02') >= 0;
    final cekaOdgovor = !zavrsena && !odgovoreno && !odmah && !(reseno && rokOdgovora == null);
    final cekaResavanje = !zavrsena && !cekaOdgovor && !reseno && !odbijena;
    final cekaZatvaranje = !zavrsena && !cekaOdgovor && !cekaResavanje;
    final saglasan = (r['izjasnjenje'] as Mapa?)?['saglasan'] as bool?;
    String spoj(List<String?> x) => x.whereType<String>().where((y) => y.isNotEmpty).join(' · ');

    return [
      Korak('Primljena', Stanje.gotovo, opis: spoj([vreme(r['primljena'] as String?), istorija.isEmpty ? null : istorija.last['ko'] as String?])),
      if (b2c)
        Korak('Potvrda o prijemu', _imaPotvrdu(r) ? Stanje.gotovo : Stanje.ceka,
            opis: spoj([_imaPotvrdu(r) ? 'izdata ${datum(r['potvrda'] as String?)}' : 'nije izdata', if (slika > 0) 'slika: $slika']),
            dete: izmena && !_imaPotvrdu(r)
                ? Radnja('Napravi potvrdu', () => _izdaj('potvrda_prijema', 'Potvrda o prijemu'), glavno: false, ikona: Icons.description_outlined)
                : null),
      Korak('Odgovor kupcu', odgovoreno || odmah ? Stanje.gotovo : cekaOdgovor ? Stanje.sada : Stanje.ceka,
          opis: odgovoreno
              ? spoj(['poslat ${datum(o['poslat'] as String?)}', (_ja['odluke'] as Map? ?? const {})[o['odluka']] as String?,
                  if (saglasan != null) saglasan ? 'kupac je saglasan' : 'kupac nije saglasan'])
              : odmah ? 'nije potreban, rešeno odmah pri prijemu' : cekaOdgovor ? '' : 'nije upisan',
          rok: cekaOdgovor ? rokOdgovora : null,
          dete: !izmena
              ? null
              : odgovoreno
                  ? Align(alignment: Alignment.centerLeft, child: TextButton(style: TextButton.styleFrom(padding: const EdgeInsets.only(right: 12)), onPressed: () => _otvori(EkranOdgovora(widget.sesija, r)), child: const Text('Izmeni odgovor')))
                  : cekaOdgovor ? Radnja('Upiši odgovor', () => _otvori(EkranOdgovora(widget.sesija, r))) : null),
      Korak('Rešavanje', reseno ? Stanje.gotovo : cekaResavanje ? Stanje.sada : Stanje.ceka,
          opis: reseno
              ? spoj([datum(r['resena'] as String?), r['nacin_resavanja'] as String?])
              : odbijena ? 'reklamacija nije prihvaćena'
              : cekaResavanje && izmena ? 'Upisuje se u programu ili u pregledaču.' : '',
          rok: zavrsena || reseno || odbijena ? null : rokResavanja),
      Korak(status == 'stornirana' ? 'Stornirana' : 'Zatvaranje', zavrsena ? Stanje.gotovo : cekaZatvaranje ? Stanje.sada : Stanje.ceka,
          opis: zavrsena && istorija.isNotEmpty ? spoj([datum(istorija.first['kada'] as String?), istorija.first['ko'] as String?]) : '',
          dete: cekaZatvaranje && ((r['sme'] as Mapa)['statusi'] as List).isNotEmpty ? Radnja('Promeni status', () => _otvori(EkranStatusa(widget.sesija, r))) : null,
          poslednji: true),
    ];
  }

  Widget _sadrzaj(Mapa r) {
    final k = r['kupac'] as Mapa, statusi = _ja['statusi'] as Map? ?? const {};
    final artikli = (r['artikli'] as List).cast<Mapa>();
    final slike = [for (final p in (r['prilozi'] as List).cast<Mapa>()) if (p['slika'] == true) p];
    final t = Theme.of(context).textTheme, boje = Theme.of(context).colorScheme;
    String s(String kljuc) => (r[kljuc] as String?) ?? '';
    return RefreshIndicator(
      onRefresh: _osvezi,
      child: ListView(padding: const EdgeInsets.fromLTRB(16, 0, 16, 24), children: [
        Text((k['name'] as String?) ?? '—', textScaler: uvecanje(context, 1.2), style: t.headlineSmall?.copyWith(fontWeight: FontWeight.w600)),
        if (artikli.isNotEmpty) Text('${artikli.first['naziv']}${artikli.length > 1 ? ' i još ${artikli.length - 1}' : ''}', style: t.bodyLarge),
        const SizedBox(height: 8),
        Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Oznaka((statusi[r['status']] ?? r['status']) as String),
          Text('Br. ${r['broj']} · ${r['modul'] == 'B2B' ? 'firma' : 'potrošač'}', style: t.bodyMedium?.copyWith(color: boje.onSurfaceVariant)),
        ]),
        const SizedBox(height: 16),
        Kartica('', _koraci(r)),
        if (slike.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: GridView.count(
              padding: EdgeInsets.zero,
              crossAxisCount: 3, mainAxisSpacing: 8, crossAxisSpacing: 8, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
              children: [for (final p in slike) _slicica(p)],
            ),
          ),
        if (s('opis').isNotEmpty || s('zahtev').isNotEmpty)
          Kartica('', [Podatak('Opis nedostatka', s('opis')), Podatak('Zahtev', s('zahtev')), Podatak('Telefon', k['phone'] as String?), Podatak('Napomena zaposlenog', s('napomena'))]),
      ]),
    );
  }

  Widget _slicica(Mapa p) {
    final id = p['id'] as String;
    final bajtovi = _slike[id] ??= _api.fajl('/prilozi/$id');
    return FutureBuilder<Uint8List>(
      future: bajtovi,
      builder: (context, s) {
        if (s.hasError) {
          return IconButton(tooltip: 'Slika nije učitana. Pokušaj ponovo', icon: const Icon(Icons.refresh), onPressed: () => setState(() {
                    _slike.remove(id);
                  }));
        }
        if (!s.hasData) return const Center(child: CircularProgressIndicator());
        return Semantics(
          button: true,
          label: 'Otvori sliku ${p['naziv']}',
          child: InkWell(
            onTap: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => EkranStrana(p['naziv'] as String, [s.data!]))),
            child: ClipRRect(borderRadius: BorderRadius.circular(16), child: Image.memory(s.data!, fit: BoxFit.cover, cacheWidth: 360)),
          ),
        );
      },
    );
  }
}

/// Svi podaci reklamacije, za čitanje.
class EkranPodataka extends StatelessWidget {
  const EkranPodataka(this.r, this.ja, {super.key});
  final Mapa r, ja;

  @override
  Widget build(BuildContext context) {
    final o = r['odgovor'] as Mapa, k = r['kupac'] as Mapa;
    final b2c = r['modul'] != 'B2B';
    final statusi = ja['statusi'] as Map? ?? const {};
    final sitno = Theme.of(context).textTheme.bodySmall;
    String s(String kljuc) => (r[kljuc] as String?) ?? '';
    return Scaffold(
      appBar: AppBar(title: Text('Reklamacija ${r['broj']}')),
      body: SafeArea(top: false, bottom: false, child: ListView(padding: okoListe(context), children: [
      Kartica('Rokovi', [
        if ((r['rokovi'] as List).isEmpty) const Text('Nema rokova.'),
        for (final x in (r['rokovi'] as List).cast<Mapa>())
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              Text('${x['vrsta']}: ${datum(x['datum'] as String)}'),
              if (x['ispunjen'] != null) Oznaka('ispunjen ${datum(x['ispunjen'] as String)}', dana: 99)
              else if (x['dana'] != null) Oznaka(dani(x['dana'] as int), dana: x['dana'] as int),
            ]),
          ),
      ]),
      Kartica('Kupac', [
        Podatak('Ime / naziv', k['name'] as String?),
        Podatak('Telefon', k['phone'] as String?),
        Podatak('E-mail', k['email'] as String?),
        Podatak('Adresa', [k['address'], k['city']].whereType<String>().where((x) => x.isNotEmpty).join(', ')),
      ]),
      Kartica('Artikli', [
        for (final a in (r['artikli'] as List).cast<Mapa>())
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(a['naziv'] as String, style: const TextStyle(fontWeight: FontWeight.w600)),
              Text([
                if ('${a['sifra'] ?? ''}'.isNotEmpty) 'Šifra: ${a['sifra']}',
                'Količina: ${a['kolicina']}',
                if ('${a['cena'] ?? ''}'.isNotEmpty) 'Cena: ${a['cena']} RSD',
                if ('${a['serijski'] ?? ''}'.isNotEmpty) 'Serijski broj: ${a['serijski']}',
              ].join('\n'), style: sitno),
              if ('${a['opis'] ?? ''}'.isNotEmpty) Text(a['opis'] as String),
            ]),
          ),
      ]),
      Kartica('Reklamacija', [
        Podatak('Primljena', vreme(r['primljena'] as String?)),
        Podatak('Prodavnica', s('prodavnica')),
        Podatak('Pravno lice', s('pravno_lice')),
        Podatak('Način prijema', s('nacin_prijema')),
        Podatak('Vrsta robe', s('vrsta_robe')),
        Podatak(b2c ? 'Račun' : 'Faktura', s('racun')),
        Podatak('Kupljeno', datum(r['kupljeno'] as String?)),
        Podatak('Opis nedostatka', s('opis')),
        Podatak('Izjava potrošača', s('izjava')),
        Podatak('Zahtev', [s('zahtev'), s('zahtev_napomena')].where((x) => x.isNotEmpty).join('\n')),
        Podatak('Napomena zaposlenog', s('napomena')),
      ]),
      if (o['poslat'] != null || o['odluka'] != null)
        Kartica('Odgovor i odluka', [
          Podatak('Odluka', (ja['odluke'] as Map? ?? const {})[o['odluka']] as String?),
          Podatak('Poslat', datum(o['poslat'] as String?)),
          Podatak('Kupac primio', datum(o['primljen'] as String?)),
          Podatak('Način dostavljanja', (ja['dostave'] as Map? ?? const {})[o['dostava']] as String?),
          Podatak('Obrazloženje', o['obrazlozenje'] as String?),
          Podatak('Predlog', o['predlog'] as String?),
        ]),
      Kartica('Istorija', [
        for (final x in (r['istorija'] as List).cast<Mapa>())
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text((x['iz'] == x['u'] ? 'Napomena' : statusi[x['u']] ?? x['u']) as String, style: const TextStyle(fontWeight: FontWeight.w600)),
              Text([vreme(x['kada'] as String?), x['ko']].whereType<String>().where((y) => y.isNotEmpty).join(' · '), style: sitno),
              if ('${x['napomena'] ?? ''}'.isNotEmpty) Text(x['napomena'] as String),
            ]),
          ),
      ]),
      ])),
    );
  }
}

/// Slika ili strane dokumenta, sa uvećavanjem prstima.
class EkranStrana extends StatelessWidget {
  const EkranStrana(this.naziv, this.strane, {super.key});
  final String naziv;
  final List<Uint8List> strane;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(naziv, overflow: TextOverflow.ellipsis)),
        body: SafeArea(
          top: false,
          child: InteractiveViewer(
            maxScale: 6,
            child: Center(
              child: strane.length == 1
                  ? Image.memory(strane.single, semanticLabel: naziv)
                  : ListView(children: [for (final s in strane) Padding(padding: const EdgeInsets.only(bottom: 8), child: Image.memory(s))]),
            ),
          ),
        ),
      );
}

// ------------------------------------------------------------------ izmene
abstract class _Izmena extends StatefulWidget {
  const _Izmena(this.sesija, this.r, {super.key});
  final Sesija sesija;
  final Mapa r;
}

abstract class _IzmenaState<T extends _Izmena> extends State<T> {
  final obrazac = GlobalKey<FormState>();
  String get naslov;
  String get dugme;
  String get putanja;
  String get uspeh;
  List<Widget> polja();
  Future<Mapa?> telo();

  Future<void> _sacuvaj() async {
    if (!proveri(obrazac)) return;
    final t = await telo();
    if (t == null) return;
    await widget.sesija.api.zovi('/reklamacije/${widget.r['id']}/$putanja', {...t, 'verzija': widget.r['verzija']});
    if (mounted) Navigator.of(context).pop(uspeh);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(naslov)),
        body: SafeArea(
          child: SingleChildScrollView(
            keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
            padding: const EdgeInsets.all(16),
            child: Form(key: obrazac, autovalidateMode: AutovalidateMode.onUserInteractionIfError, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [...polja(), Radnja(dugme, _sacuvaj)])),
          ),
        ),
      );
}

class EkranStatusa extends _Izmena {
  const EkranStatusa(super.sesija, super.r, {super.key});
  @override
  State<EkranStatusa> createState() => _EkranStatusaState();
}

class _EkranStatusaState extends _IzmenaState<EkranStatusa> {
  final _napomena = TextEditingController();
  String? _status;
  @override
  String get naslov => 'Promena statusa';
  @override
  String get dugme => 'Sačuvaj status';
  @override
  String get putanja => 'status';
  @override
  String get uspeh => 'Status je promenjen.';

  @override
  void dispose() {
    _napomena.dispose();
    super.dispose();
  }

  @override
  List<Widget> polja() {
    final nazivi = widget.sesija.ja?['statusi'] as Map? ?? const {};
    return [
      Padding(padding: const EdgeInsets.only(bottom: 16), child: Text('Trenutno: ${nazivi[widget.r['status']] ?? widget.r['status']}')),
      Izbor('Novi status', {for (final s in ((widget.r['sme'] as Mapa)['statusi'] as List).cast<String>()) s: '${nazivi[s] ?? s}'}, _status,
          (v) => setState(() => _status = v), obavezno: true),
      Polje('Napomena', _napomena, najvise: 2000, redova: 3, obavezno: _status == 'stornirana', pomoc: 'Za storniranje je obavezna.'),
    ];
  }

  @override
  Future<Mapa?> telo() async {
    if (_status == 'stornirana') {
      final da = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('Stornirati reklamaciju?'),
          content: const Text('Radnja se ne može poništiti.'),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Odustani')),
            TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Storniraj')),
          ],
        ),
      );
      if (da != true) return null;
    }
    return {'status': _status, 'napomena': _napomena.text};
  }
}

class EkranOdgovora extends _Izmena {
  const EkranOdgovora(super.sesija, super.r, {super.key});
  @override
  State<EkranOdgovora> createState() => _EkranOdgovoraState();
}

class _EkranOdgovoraState extends _IzmenaState<EkranOdgovora> {
  late final Mapa _o = widget.r['odgovor'] as Mapa;
  late DateTime? _poslat = DateTime.tryParse('${_o['poslat']}') ?? DateTime.now();
  late DateTime? _primljen = DateTime.tryParse('${_o['primljen']}');
  late String? _odluka = _o['odluka'] as String?, _dostava = _o['dostava'] as String?;
  late final _obrazlozenje = TextEditingController(text: _o['obrazlozenje'] as String?);
  late final _predlog = TextEditingController(text: _o['predlog'] as String?);
  @override
  String get naslov => 'Odgovor i odluka';
  @override
  String get dugme => 'Sačuvaj odgovor';
  @override
  String get putanja => 'odgovor';
  @override
  String get uspeh => 'Odgovor je sačuvan.';

  @override
  void dispose() {
    _obrazlozenje.dispose();
    _predlog.dispose();
    super.dispose();
  }

  @override
  List<Widget> polja() {
    Map<String, String> sa(String k) => {'': '— izaberite —', ...(widget.sesija.ja?[k] as Map? ?? const {}).cast<String, String>()};
    return [
      Dan('Datum slanja odgovora', _poslat, (d) => setState(() => _poslat = d), obavezno: true),
      Dan('Kupac primio odgovor (prazno = još nije)', _primljen, (d) => setState(() => _primljen = d)),
      Izbor('Odluka', sa('odluke'), _odluka ?? '', (v) => _odluka = v),
      Izbor('Način dostavljanja', sa('dostave'), _dostava ?? '', (v) => _dostava = v),
      Polje('Obrazloženje odluke', _obrazlozenje, najvise: 5000, redova: 3),
      Polje('Predlog: kako i do kada', _predlog, najvise: 5000, redova: 3),
      const Padding(
        padding: EdgeInsets.only(bottom: 12),
        child: Text('Ovde se upisuje odgovor koji je poslat kupcu; aplikacija ga ne šalje. Ako se reklamacija prihvata, upišite kako će biti '
            'rešena i do kada. Ako se ne prihvata ili se prihvata delimično, upišite obrazloženje.'),
      ),
    ];
  }

  @override
  Future<Mapa?> telo() async => {
        'poslat': zaServer(_poslat!), 'primljen': _primljen == null ? null : zaServer(_primljen!),
        'odluka': (_odluka ?? '').isEmpty ? null : _odluka, 'dostava': (_dostava ?? '').isEmpty ? null : _dostava,
        'obrazlozenje': _obrazlozenje.text, 'predlog': _predlog.text,
      };
}

class EkranNapomene extends _Izmena {
  const EkranNapomene(super.sesija, super.r, {super.key});
  @override
  State<EkranNapomene> createState() => _EkranNapomeneState();
}

class _EkranNapomeneState extends _IzmenaState<EkranNapomene> {
  final _tekst = TextEditingController();
  @override
  String get naslov => 'Nova napomena';
  @override
  String get dugme => 'Sačuvaj napomenu';
  @override
  String get putanja => 'napomena';
  @override
  String get uspeh => 'Napomena je sačuvana.';

  @override
  void dispose() {
    _tekst.dispose();
    super.dispose();
  }

  @override
  List<Widget> polja() => [
        Polje('Napomena zaposlenog', _tekst, najvise: 2000, redova: 4, obavezno: true,
            pomoc: 'Dopisuje se ispod postojeće napomene, sa vremenom i vašim imenom.'),
      ];
  @override
  Future<Mapa?> telo() async => {'tekst': _tekst.text};
}
