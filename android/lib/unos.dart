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
  final _obrazac = GlobalKey<FormState>();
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
    final nove = await widget.sesija.uredjaj.slikaj(kamera: kamera, px: u['slika_px'] as int, najvise: mesta);
    if (mounted) setState(() => _slike.addAll(nove));
  }

  Future<void> _sacuvaj(Mapa u) async {
    if (!_obrazac.currentState!.validate()) throw Greska('Popunite obavezna polja.');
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
          const Padding(padding: EdgeInsets.only(top: 8), child: Text('Kupcu dajte potvrdu o prijemu (Dokumenta → Napravi potvrdu o prijemu).')),
        ]),
        actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Otvori reklamaciju'))],
      ),
    );
    if (mounted) Navigator.of(context).pop(r['id'] as String);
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
          if (!otisao && !_sacuvano) _izadji();
        },
        child: Scaffold(
          appBar: AppBar(title: const Text('Nova reklamacija')),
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
    return SingleChildScrollView(
      keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
      padding: const EdgeInsets.all(12),
      child: Form(
        key: _obrazac,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Kartica('Prijem', [
            const SizedBox(height: 4),
            Izbor('Prodavnica', {for (final p in prodavnice) p['id'] as String: p['naziv'] as String}, _prodavnica, (v) => setState(() => _prodavnica = v), obavezno: true),
            Izbor('Način prijema', _parovi(u['prijemi']), _prijem, (v) => _prijem = v),
            Izbor('Vrsta robe/usluge', vrste, _vrsta, (v) => _vrsta = v),
            Text('Vreme prijema: ${vreme(u['sada'] as String)}', style: Theme.of(context).textTheme.bodySmall),
          ]),
          Kartica('Potrošač', [
            const SizedBox(height: 4),
            Polje('Ime i prezime', _p['ime']!, obavezno: true),
            Polje('Telefon', _p['telefon']!, vrsta: TextInputType.phone, najvise: 60, pomoc: 'Upišite telefon ili e-mail.'),
            Polje('E-mail', _p['email']!, vrsta: TextInputType.emailAddress),
            Polje('Adresa', _p['adresa']!),
            Polje('Mesto', _p['mesto']!, najvise: 100),
            Polje('Poštanski broj', _p['postanski']!, vrsta: TextInputType.number, najvise: 20),
          ]),
          Kartica('Artikli', [
            const SizedBox(height: 4),
            for (final a in _artikli) ...[
              Polje('Naziv artikla', a.naziv, obavezno: true),
              Polje('Šifra', a.sifra, najvise: 60),
              Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: Polje('Količina', a.kolicina, obavezno: true, najvise: 20, vrsta: const TextInputType.numberWithOptions(decimal: true))),
                const SizedBox(width: 10),
                Expanded(child: Polje('Cena (RSD)', a.cena, najvise: 20, vrsta: const TextInputType.numberWithOptions(decimal: true))),
              ]),
              Polje('Serijski broj', a.serijski, najvise: 500),
              if (_artikli.length > 1)
                TextButton(
                  onPressed: () => setState(() {
                    _artikli.remove(a);
                    WidgetsBinding.instance.addPostFrameCallback((_) => a.dispose());
                  }),
                  child: const Text('Ukloni ovaj artikal'),
                ),
              const Divider(),
            ],
            if (_artikli.length < 30) OutlinedButton(onPressed: () => setState(() => _artikli.add(_Artikal())), child: const Text('+ Još jedan artikal')),
          ]),
          Kartica('Reklamacija', [
            const SizedBox(height: 4),
            Polje('Račun / dokaz kupovine', _p['racun']!, obavezno: true),
            Dan('Datum kupovine', _kupljeno, (d) => setState(() => _kupljeno = d), obavezno: true),
            Izbor('Zahtev potrošača', _parovi(u['zahtevi']), _zahtev, (v) => _zahtev = v, obavezno: true),
            Polje('Obrazloženje zahteva', _p['zahtev_napomena']!, najvise: 2000, redova: 2),
            Polje('Opis nedostatka', _p['opis']!, obavezno: true, najvise: 5000, redova: 3),
            Polje('Izjava potrošača', _p['izjava']!, najvise: 5000, redova: 2),
            Polje('Napomena zaposlenog', _p['napomena']!, najvise: 2000, redova: 2),
            CheckboxListTile(contentPadding: EdgeInsets.zero, value: _odmah, onChanged: (v) => setState(() => _odmah = v ?? false), title: const Text('Rešeno odmah pri prijemu')),
          ]),
          Kartica('Slike', [
            Radnja('Slikaj', () => _slikaj(u, true), glavno: false, ikona: Icons.photo_camera),
            Radnja('Dodaj iz galerije', () => _slikaj(u, false), glavno: false, ikona: Icons.photo_library),
            if (_slike.isNotEmpty)
              GridView.count(
                crossAxisCount: 3, mainAxisSpacing: 8, crossAxisSpacing: 8, shrinkWrap: true, physics: const NeverScrollableScrollPhysics(),
                children: [
                  for (final s in _slike)
                    Stack(fit: StackFit.expand, children: [
                      Image.memory(s, fit: BoxFit.cover, cacheWidth: 360),
                      Align(
                        alignment: Alignment.topRight,
                        child: IconButton.filledTonal(tooltip: 'Ukloni sliku', icon: const Icon(Icons.close), onPressed: () => setState(() => _slike.remove(s))),
                      ),
                    ]),
                ],
              ),
          ]),
          Radnja('Sačuvaj reklamaciju', () => _sacuvaj(u)),
          const SizedBox(height: 24),
        ]),
      ),
    );
  }
}
