import 'dart:convert';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'sesija.dart';
import 'zajednicko.dart';

class _Artikal {
  final naziv = TextEditingController(), sifra = TextEditingController(), kolicina = TextEditingController(text: '1');
  final cena = TextEditingController(), serijski = TextEditingController();

  Mapa podaci() => {'naziv': naziv.text, 'sifra': sifra.text, 'kolicina': kolicina.text, 'cena': cena.text, 'serijski': serijski.text};
  void dispose() {
    for (final c in [naziv, sifra, kolicina, cena, serijski]) {
      c.dispose();
    }
  }
}

/// Nova reklamacija potrošača (B2C). Vraća oznaku sačuvane reklamacije.
class EkranUnosa extends StatefulWidget {
  const EkranUnosa(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<EkranUnosa> createState() => _EkranUnosaState();
}

class _EkranUnosaState extends State<EkranUnosa> {
  late Future<Mapa> _podaci = _citaj();
  static const _koraci = ['Kupac', 'Roba', 'Reklamacija'];
  final _obrasci = [for (final _ in _koraci) GlobalKey<FormState>()];
  final _dugmad = [for (final _ in _koraci) GlobalKey()]; // dugme pamti slanje i grešku i kada pređe ispod polja
  final _klizac = ScrollController();
  int _korak = 0;
  final _oznaka = novaOznaka(); // ista pri ponovnom slanju, pa prekid veze ne pravi drugu reklamaciju
  final _p = {
    for (final k in ['ime', 'telefon', 'email', 'adresa', 'mesto', 'postanski', 'racun', 'zahtev_napomena', 'opis', 'izjava', 'napomena']) k: TextEditingController(),
  };
  final _artikli = [_Artikal()];
  final _slike = <Uint8List>[];
  String? _prodavnica, _vrsta, _prijem = 'licno', _zahtev;
  DateTime? _kupljeno;
  bool _odmah = false, _sacuvano = false;

  Future<Mapa> _citaj() async => await widget.sesija.api.zovi('/unos') as Mapa;

  @override
  void dispose() {
    _klizac.dispose();
    for (final c in _p.values) {
      c.dispose();
    }
    for (final a in _artikli) {
      a.dispose();
    }
    super.dispose();
  }

  bool get _zapoceto => _slike.isNotEmpty || _p.values.any((c) => c.text.isNotEmpty) || _artikli.any((a) => a.naziv.text.isNotEmpty);

  Future<void> _slikaj(Mapa u, bool kamera) async {
    final mesta = (u['slika_najvise'] as int) - _slike.length;
    if (mesta <= 0) throw Greska('Dodato je najviše slika (${u['slika_najvise']}).');
    final (nove, visak) = await widget.sesija.uredjaj.slikaj(kamera: kamera, px: u['slika_px'] as int, najvise: mesta);
    if (!mounted) return;
    setState(() => _slike.addAll(nove));
    if (visak > 0) poruka(context, viskovi(visak, u['slika_najvise'] as int).trim());
  }

  Future<void> _sacuvaj(Mapa u) async {
    if (!proveri(_obrasci[_korak])) throw Greska('Popunite obavezna polja.');
    if (_slike.fold(0, (n, s) => n + s.length) > 16000000) throw Greska('Slike su zajedno prevelike. Uklonite nekoliko, pa ih dodajte posle čuvanja.');
    final r = await widget.sesija.api.zovi('/reklamacije', {
      'oznaka': _oznaka, 'prodavnica': _prodavnica, 'primljena': u['sada'], 'nacin_prijema': _prijem, 'vrsta_robe': _vrsta,
      'zahtev': _zahtev, 'kupljeno': _kupljeno == null ? null : zaServer(_kupljeno!), 'odmah': _odmah,
      for (final e in _p.entries) e.key: e.value.text,
      'artikli': [for (final a in _artikli) a.podaci()],
      'slike': [for (final s in _slike) base64Encode(s)],
    }) as Mapa;
    if (!mounted) return;
    setState(() => _sacuvano = true);
    await showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (c) => AlertDialog(
        title: const Text('Reklamacija je sačuvana'),
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Broj: ${r['broj']}', style: Theme.of(c).textTheme.titleLarge),
          for (final n in (r['napomene'] as List)) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$n')),
          const Padding(padding: EdgeInsets.only(top: 8), child: Text('Kupcu dajte potvrdu o prijemu: otvorite reklamaciju i dodirnite „Napravi potvrdu“.')),
        ]),
        actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Otvori reklamaciju'))],
      ),
    );
    if (mounted) Navigator.of(context).pop(r['id'] as String);
  }

  Future<void> _dalje() async {
    if (!proveri(_obrasci[_korak])) throw Greska('Popunite obavezna polja.');
    if (_korak == 0 && _p['telefon']!.text.trim().isEmpty && _p['email']!.text.trim().isEmpty) throw Greska('Upišite telefon ili e-mail kupca.');
    _na(_korak + 1);
  }

  void _na(int korak) {
    skloniFokus();
    setState(() => _korak = korak);
    if (_klizac.hasClients) _klizac.jumpTo(0);
  }

  Future<void> _izadji() async {
    final da = !_zapoceto ||
        await showDialog<bool>(
              context: context,
              builder: (c) => AlertDialog(
                title: const Text('Odbaciti unos?'),
                content: const Text('Upisani podaci i slike se brišu.'),
                actions: [
                  TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Nastavi unos')),
                  TextButton(onPressed: () => Navigator.pop(c, true), child: const Text('Odbaci')),
                ],
              ),
            ) ==
            true;
    if (da && mounted) Navigator.of(context).pop();
  }

  @override
  Widget build(BuildContext context) => PopScope<String>(
        canPop: _sacuvano,
        onPopInvokedWithResult: (otisao, _) {
          if (otisao || _sacuvano) return;
          _korak > 0 ? _na(_korak - 1) : _izadji(); // „nazad“ vraća na prethodni korak
        },
        child: Scaffold(
          appBar: _tesno(context) ? null : AppBar(
            leading: IconButton(tooltip: 'Zatvori', icon: const Icon(Icons.close), onPressed: _izadji),
            title: const Text('Nova reklamacija'),
          ),
          body: SafeArea(
            child: Ucitaj<Mapa>(buducnost: _podaci, ponovo: () => setState(() {
                  _podaci = _citaj();
                }), crtaj: _obrazacUnosa),
          ),
        ),
      );

  Map<String, String> _parovi(Object? x) => {for (final s in (x as List).cast<List<dynamic>>()) '${s[0]}': '${s[1]}'};

  Widget _obrazacUnosa(Mapa u) {
    final prodavnice = (u['prodavnice'] as List).cast<Mapa>();
    _prodavnica ??= prodavnice.first['id'] as String;
    final vrste = _parovi(prodavnice.firstWhere((p) => p['id'] == _prodavnica)['vrste']);
    if (!vrste.containsKey(_vrsta)) _vrsta = vrste.keys.first;
    final boje = Theme.of(context).colorScheme, tekst = Theme.of(context).textTheme;
    final poslednji = _korak == _koraci.length - 1, tesno = _tesno(context);
    final dugmad = Padding(
      padding: EdgeInsets.fromLTRB(tesno ? 0 : 16, 4, tesno ? 0 : 16, 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        if (_korak > 0)
          Padding(
            padding: const EdgeInsets.only(right: 8, bottom: 4),
            child: TextButton(style: TextButton.styleFrom(minimumSize: const Size(84, 52)), onPressed: () => _na(_korak - 1), child: const Text('Nazad')),
          ),
        Expanded(child: poslednji ? Radnja('Sačuvaj', () => _sacuvaj(u), key: _dugmad[_korak]) : Radnja('Dalje', _dalje, key: _dugmad[_korak])),
      ]),
    );
    return Column(children: [
      Expanded(
        child: SingleChildScrollView(
          controller: _klizac,
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 16),
          child: Form(
            key: _obrasci[_korak],
            autovalidateMode: AutovalidateMode.onUserInteractionIfError, // greška nestaje čim se polje popuni
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Row(children: [
                for (var i = 0; i < _koraci.length; i++)
                  Expanded(
                    child: Container(
                      height: 5,
                      margin: EdgeInsets.only(right: i < _koraci.length - 1 ? 6 : 0),
                      decoration: BoxDecoration(color: i <= _korak ? boje.primary : boje.outlineVariant, borderRadius: BorderRadius.circular(5)),
                    ),
                  ),
              ]),
              const SizedBox(height: 16),
              Text('Korak ${_korak + 1} od ${_koraci.length}', style: tekst.bodyMedium?.copyWith(color: boje.onSurfaceVariant)),
              Text(_koraci[_korak], textScaler: uvecanje(context, 1.2), style: tekst.headlineSmall?.copyWith(fontWeight: FontWeight.w600)),
              const SizedBox(height: 16),
              ...switch (_korak) { 0 => _kupac(u, prodavnice), 1 => _roba(u, vrste), _ => _reklamacija(u) },
              if (tesno) dugmad,
            ]),
          ),
        ),
      ),
      if (!tesno) dugmad,
    ]);
  }

  /// Položen telefon sa otvorenom tastaturom: naslov i dugmad ustupaju mesto polju u koje se piše.
  static bool _tesno(BuildContext c) => MediaQuery.sizeOf(c).height - MediaQuery.viewInsetsOf(c).bottom < 320;

  List<Widget> _kupac(Mapa u, List<Mapa> prodavnice) => [
        Polje('Ime i prezime', _p['ime']!, obavezno: true),
        Polje('Telefon', _p['telefon']!, vrsta: TextInputType.phone, najvise: 50, pomoc: 'Upišite telefon ili e-mail.'),
        Polje('E-mail', _p['email']!, vrsta: TextInputType.emailAddress),
        Polje('Adresa', _p['adresa']!),
        Polje('Mesto', _p['mesto']!, najvise: 100),
        Polje('Poštanski broj', _p['postanski']!, vrsta: TextInputType.number, najvise: 10),
        if (prodavnice.length > 1)
          Izbor('Prodavnica', {for (final p in prodavnice) p['id'] as String: p['naziv'] as String}, _prodavnica, (v) => setState(() => _prodavnica = v), obavezno: true),
        Izbor('Način prijema', _parovi(u['prijemi']), _prijem, (v) => _prijem = v),
        Text([if (prodavnice.length == 1) prodavnice.single['naziv'], 'Vreme prijema: ${vreme(u['sada'] as String)}'].join(' · '), style: Theme.of(context).textTheme.bodySmall),
      ];

  List<Widget> _roba(Mapa u, Map<String, String> vrste) => [
        Izbor('Vrsta robe/usluge', vrste, _vrsta, (v) => _vrsta = v),
        for (final a in _artikli) ...[
          Polje('Naziv artikla', a.naziv, obavezno: true),
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Polje('Količina', a.kolicina, obavezno: true, najvise: 20, vrsta: const TextInputType.numberWithOptions(decimal: true))),
            const SizedBox(width: 10),
            Expanded(child: Polje('Cena (RSD)', a.cena, najvise: 20, vrsta: const TextInputType.numberWithOptions(decimal: true))),
          ]),
          Polje('Šifra', a.sifra, najvise: 60),
          Polje('Serijski broj', a.serijski, najvise: 2000),
          if (_artikli.length > 1)
            TextButton(
              onPressed: () => setState(() {
                _artikli.remove(a);
                WidgetsBinding.instance.addPostFrameCallback((_) => a.dispose());
              }),
              child: const Text('Ukloni ovaj artikal'),
            ),
        ],
        if (_artikli.length < 30)
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(onPressed: () => setState(() => _artikli.add(_Artikal())), icon: const Icon(Icons.add), label: const Text('Još jedan artikal')),
          ),
        const SizedBox(height: 8),
        Polje('Račun / dokaz kupovine', _p['racun']!, obavezno: true),
        Dan('Datum kupovine', _kupljeno, (d) => setState(() => _kupljeno = d), obavezno: true),
        Kartica('Slike', [
          Radnja('Slikaj', () => _slikaj(u, true), glavno: false, ikona: Icons.photo_camera_outlined),
          Radnja('Dodaj iz galerije', () => _slikaj(u, false), glavno: false, ikona: Icons.photo_library_outlined),
          if (_slike.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: GridView.count(
                padding: EdgeInsets.zero,
                crossAxisCount: 3, mainAxisSpacing: 8, crossAxisSpacing: 8, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
                children: [
                  for (final s in _slike)
                    Stack(fit: StackFit.expand, children: [
                      ClipRRect(borderRadius: BorderRadius.circular(16), child: Image.memory(s, fit: BoxFit.cover, cacheWidth: 360)),
                      Align(
                        alignment: Alignment.topRight,
                        child: IconButton.filledTonal(tooltip: 'Ukloni sliku', icon: const Icon(Icons.close), onPressed: () => setState(() => _slike.remove(s))),
                      ),
                    ]),
                ],
              ),
            ),
        ]),
      ];

  List<Widget> _reklamacija(Mapa u) => [
        Izbor('Zahtev potrošača', _parovi(u['zahtevi']), _zahtev, (v) => _zahtev = v, obavezno: true),
        Polje('Opis nedostatka', _p['opis']!, obavezno: true, najvise: 5000, redova: 3),
        Polje('Obrazloženje zahteva', _p['zahtev_napomena']!, najvise: 2000, redova: 2),
        Polje('Izjava potrošača', _p['izjava']!, najvise: 5000, redova: 2),
        Polje('Napomena zaposlenog', _p['napomena']!, najvise: 2000, redova: 2),
        CheckboxListTile(contentPadding: EdgeInsets.zero, value: _odmah, onChanged: (v) => setState(() => _odmah = v ?? false), title: const Text('Rešeno odmah pri prijemu')),
      ];
}
