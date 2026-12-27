import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'detalj.dart';
import 'sesija.dart';
import 'unos.dart';
import 'zajednicko.dart';

const grupe = {'otvorene': 'Otvorene', 'istekao': 'Istekao rok', 'uskoro': 'Rok uskoro', 'sve': 'Sve'};

class EkranSpiska extends StatefulWidget {
  const EkranSpiska(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<EkranSpiska> createState() => _EkranSpiskaState();
}

class _EkranSpiskaState extends State<EkranSpiska> {
  final _tekst = TextEditingController();
  final _redovi = <Mapa>[];
  Mapa? _brojke;
  String _grupa = 'otvorene';
  String? _status, _prodavnica;
  String? _greska;
  int _ukupno = 0, _strana = 1, _krug = 0;
  bool _imaJos = false, _ucitava = true;
  Timer? _sat;

  Mapa get _ja => widget.sesija.ja ?? const {};
  Api get _api => widget.sesija.api;

  @override
  void initState() {
    super.initState();
    _osvezi();
  }

  @override
  void dispose() {
    _sat?.cancel();
    _tekst.dispose();
    super.dispose();
  }

  Future<void> _osvezi() async {
    unawaited(_api.zovi('/pregled').then((b) {
      if (mounted) setState(() => _brojke = b as Mapa);
    }, onError: (_) {})); // poruka je već uz spisak
    await _trazi();
  }

  Future<void> _trazi([int strana = 1]) async {
    final moj = ++_krug;
    setState(() {
      _ucitava = true;
      _greska = null;
    });
    try {
      final d = await _api.zovi('/pretraga', {
        'tekst': _tekst.text, 'grupa': _grupa, 'status': _status, 'prodavnica': _prodavnica, 'strana': strana,
      }) as Mapa;
      if (moj != _krug || !mounted) return; // zakasneli odgovor ranije pretrage
      setState(() {
        if (strana == 1) _redovi.clear();
        _redovi.addAll((d['redovi'] as List).cast<Mapa>());
        _ukupno = d['ukupno'] as int;
        _imaJos = d['ima_jos'] as bool;
        _strana = strana;
        _ucitava = false;
      });
    } catch (g) {
      if (moj != _krug || !mounted) return;
      setState(() {
        _greska = tekstGreske(g);
        _ucitava = false;
      });
    }
  }

  Future<void> _otvori(String id) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => EkranReklamacije(widget.sesija, id)));
    if (mounted && widget.sesija.ja != null) await _osvezi();
  }

  Future<void> _nova() async {
    final id = await Navigator.of(context).push(MaterialPageRoute<String>(builder: (_) => EkranUnosa(widget.sesija)));
    if (id != null && mounted) {
      await _otvori(id);
    } else if (mounted && widget.sesija.ja != null) {
      await _osvezi();
    }
  }

  @override
  Widget build(BuildContext context) {
    final prodavnice = (_ja['prodavnice'] as List? ?? const []).cast<Mapa>();
    final ko = (_ja['prodavac'] as String?) ?? '';
    return Scaffold(
      appBar: AppBar(
        title: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('Reklamacije'),
          Text([ko.isEmpty ? _ja['ime'] : ko, _ja['firma']].whereType<String>().where((x) => x.isNotEmpty).join(' · '),
              style: const TextStyle(fontSize: 13), overflow: TextOverflow.ellipsis),
        ]),
        actions: [IconButton(tooltip: 'Odjava', icon: const Icon(Icons.logout), onPressed: widget.sesija.odjavi)],
      ),
      floatingActionButton: _ja['unos'] == true
          ? FloatingActionButton.extended(onPressed: _nova, icon: const Icon(Icons.add), label: const Text('Nova reklamacija'))
          : null,
      body: RefreshIndicator(
        onRefresh: _osvezi,
        child: ListView.builder(
          padding: const EdgeInsets.fromLTRB(12, 12, 12, 96),
          itemCount: _redovi.length + 2,
          itemBuilder: (context, i) => i == 0 ? _vrh(prodavnice) : i <= _redovi.length ? _red(_redovi[i - 1]) : _dno(),
        ),
      ),
    );
  }

  Widget _vrh(List<Mapa> prodavnice) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final g in grupe.entries)
            ChoiceChip(
              label: Text('${g.value} (${_brojke?[g.key] ?? '–'})'),
              selected: _grupa == g.key,
              onSelected: (_) {
                _grupa = g.key;
                _status = null;
                _trazi();
              },
            ),
        ]),
        razmak,
        TextField(
          controller: _tekst,
          maxLength: 100,
          textInputAction: TextInputAction.search,
          decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Broj, kupac, artikal, serijski broj…', counterText: ''),
          onChanged: (_) {
            _sat?.cancel();
            _sat = Timer(const Duration(milliseconds: 350), _trazi);
          },
        ),
        razmak,
        Izbor('Status', {'': 'Svi statusi', ...(_ja['statusi'] as Map? ?? const {}).cast<String, String>()}, _status ?? '', (v) {
          _status = v == null || v.isEmpty ? null : v;
          if (_status != null) _grupa = 'sve';
          _trazi();
        }),
        if (prodavnice.length > 1)
          Izbor('Prodavnica', {'': 'Sve prodavnice', for (final p in prodavnice) p['id'] as String: p['naziv'] as String}, _prodavnica ?? '', (v) {
            _prodavnica = v == null || v.isEmpty ? null : v;
            _trazi();
          }),
        if (_greska == null && !_ucitava) Padding(padding: const EdgeInsets.only(bottom: 8), child: Text('Pronađeno: $_ukupno')),
      ]);

  Widget _dno() {
    if (_ucitava) return const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()));
    if (_greska != null) {
      return Column(children: [
        Padding(padding: const EdgeInsets.all(16), child: Text(_greska!, textAlign: TextAlign.center)),
        FilledButton(onPressed: _osvezi, child: const Text('Pokušaj ponovo')),
      ]);
    }
    if (_redovi.isEmpty) return const Padding(padding: EdgeInsets.all(24), child: Text('Nema reklamacija za ovaj izbor.', textAlign: TextAlign.center));
    return Column(children: [
      if (_imaJos) OutlinedButton(onPressed: () => _trazi(_strana + 1), child: const Text('Prikaži još')),
      Padding(padding: const EdgeInsets.all(16), child: Text('Ovaj uređaj: ${_ja['uredjaj'] ?? ''}', style: Theme.of(context).textTheme.bodySmall)),
    ]);
  }

  Widget _red(Mapa r) {
    final rok = r['rok'] as Mapa?;
    final sitno = Theme.of(context).textTheme.bodySmall;
    final statusi = _ja['statusi'] as Map? ?? const {};
    return Card(
      margin: const EdgeInsets.only(bottom: 10),
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: () => _otvori(r['id'] as String),
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(child: Text(r['broj'] as String, style: const TextStyle(fontWeight: FontWeight.w700))),
              const SizedBox(width: 8),
              Oznaka((statusi[r['status']] ?? r['status']) as String),
            ]),
            const SizedBox(height: 4),
            Text((r['kupac'] as String?)?.isNotEmpty == true ? r['kupac'] as String : '—'),
            if ((r['artikal'] as String?)?.isNotEmpty == true) Text(r['artikal'] as String, style: sitno),
            Text(['Primljena ${datum(r['primljena'] as String?)}', r['prodavnica']].whereType<String>().where((x) => x.isNotEmpty).join(' · '), style: sitno),
            if (rok != null)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Oznaka('${rok['vrsta']}: ${datum(rok['datum'] as String)} (${dani(rok['dana'] as int)})', dana: rok['dana'] as int),
              ),
          ]),
        ),
      ),
    );
  }
}
