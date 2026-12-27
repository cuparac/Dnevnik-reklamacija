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

  Api get _api => widget.sesija.api;
  Mapa get _ja => widget.sesija.ja ?? const {};
  Future<Mapa> _citaj() async => await _api.zovi('/reklamacije/${widget.id}') as Mapa;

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
    final slike = await widget.sesija.uredjaj.slikaj(kamera: kamera, px: u['slika_px'] as int, najvise: u['slika_najvise'] as int);
    if (slike.isEmpty) return;
    await _api.zovi('/reklamacije/${widget.id}/slike', {'slike': [for (final s in slike) base64Encode(s)]});
    if (!mounted) return;
    poruka(context, slike.length == 1 ? 'Slika je dodata.' : 'Dodato slika: ${slike.length}.');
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

  @override
  Widget build(BuildContext context) => Ucitaj<Mapa>(
        buducnost: _r,
        ponovo: _osvezi,
        crtaj: _sadrzaj,
      ).uOkviru(_r, _osvezi);

  Widget _sadrzaj(Mapa r) {
    final sme = (r['sme'] as Mapa);
    final izmena = sme['izmena'] as bool;
    final o = r['odgovor'] as Mapa;
    final k = r['kupac'] as Mapa;
    final b2c = r['modul'] != 'B2B';
    final prilozi = (r['prilozi'] as List).cast<Mapa>();
    final slike = [for (final p in prilozi) if (p['slika'] == true) p];
    final dokumenta = [for (final p in prilozi) if (p['slika'] != true) p];
    final statusi = _ja['statusi'] as Map? ?? const {};
    final sitno = Theme.of(context).textTheme.bodySmall;
    String s(String kljuc) => (r[kljuc] as String?) ?? '';

    return ListView(padding: const EdgeInsets.all(12), children: [
      Kartica('', [
        Row(children: [Oznaka((statusi[r['status']] ?? r['status']) as String), const Spacer(), Text(b2c ? 'Potrošač (B2C)' : 'Firma (B2B)', style: sitno)]),
        const SizedBox(height: 8),
        if ((sme['statusi'] as List).isNotEmpty) Radnja('Promeni status', () => _otvori(EkranStatusa(widget.sesija, r))),
        if (izmena) ...[
          Radnja(o['poslat'] != null ? 'Izmeni odgovor' : 'Upiši odgovor i odluku', () => _otvori(EkranOdgovora(widget.sesija, r)), glavno: false),
          Radnja('Slikaj', () => _dodajSlike(true), glavno: false, ikona: Icons.photo_camera),
          Radnja('Dodaj slike iz galerije', () => _dodajSlike(false), glavno: false, ikona: Icons.photo_library),
          Radnja('Dodaj napomenu', () => _otvori(EkranNapomene(widget.sesija, r)), glavno: false),
        ],
      ]),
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
          Podatak('Odluka', (_ja['odluke'] as Map? ?? const {})[o['odluka']] as String?),
          Podatak('Poslat', datum(o['poslat'] as String?)),
          Podatak('Kupac primio', datum(o['primljen'] as String?)),
          Podatak('Način dostavljanja', (_ja['dostave'] as Map? ?? const {})[o['dostava']] as String?),
          Podatak('Obrazloženje', o['obrazlozenje'] as String?),
          Podatak('Predlog', o['predlog'] as String?),
        ]),
      Kartica('Dokumenta', [
        if (izmena) Radnja('Napravi potvrdu o prijemu', () => _izdaj('potvrda_prijema', 'Potvrda o prijemu'), glavno: false, ikona: Icons.description),
        if (izmena && o['poslat'] != null && o['odluka'] != null)
          Radnja('Napravi odgovor kupcu', () => _izdaj('odgovor', 'Odgovor kupcu'), glavno: false, ikona: Icons.description),
        for (final p in dokumenta)
          p['pdf'] == true
              ? Radnja(p['naziv'] as String, () => _dokument(p['naziv'] as String, '/prilozi/${p['id']}'), glavno: false)
              : Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text('${p['naziv']} (otvara se u programu ili u pregledaču)', style: sitno)),
        if (dokumenta.isEmpty && !izmena) const Text('Nema dokumenata.'),
      ]),
      if (slike.isNotEmpty)
        Kartica('Slike', [
          GridView.count(
            crossAxisCount: 3, mainAxisSpacing: 8, crossAxisSpacing: 8, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
            children: [for (final p in slike) _slicica(p)],
          ),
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
    ]);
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
            child: ClipRRect(borderRadius: BorderRadius.circular(8), child: Image.memory(s.data!, fit: BoxFit.cover, cacheWidth: 360)),
          ),
        );
      },
    );
  }
}

extension on Ucitaj<Mapa> {
  /// Broj reklamacije u naslovu čim se učita; povlačenje nadole osvežava.
  Widget uOkviru(Future<Mapa> r, Future<void> Function() osvezi) => Scaffold(
        appBar: AppBar(
          title: FutureBuilder<Mapa>(future: r, builder: (_, s) => Text(s.hasData ? s.data!['broj'] as String : 'Reklamacija')),
          actions: [IconButton(tooltip: 'Osveži', icon: const Icon(Icons.refresh), onPressed: osvezi)],
        ),
        body: this,
      );
}

/// Slika ili strane dokumenta, sa uvećavanjem prstima.
class EkranStrana extends StatelessWidget {
  const EkranStrana(this.naziv, this.strane, {super.key});
  final String naziv;
  final List<Uint8List> strane;

  @override
  Widget build(BuildContext context) => Scaffold(
        appBar: AppBar(title: Text(naziv, overflow: TextOverflow.ellipsis)),
        body: InteractiveViewer(
          maxScale: 6,
          child: Center(
            child: strane.length == 1
                ? Image.memory(strane.single, semanticLabel: naziv)
                : ListView(children: [for (final s in strane) Padding(padding: const EdgeInsets.only(bottom: 8), child: Image.memory(s))]),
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
    if (!obrazac.currentState!.validate()) return;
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
            child: Form(key: obrazac, child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [...polja(), Radnja(dugme, _sacuvaj)])),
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
