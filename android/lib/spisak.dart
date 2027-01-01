import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'sesija.dart';
import 'zajednicko.dart';

const grupe = {'otvorene': 'Otvorene', 'istekao': 'Kasni', 'uskoro': 'Rok uskoro', 'sve': 'Sve'};

/// Spisak sa pretragom. [brojke] uz grupe čita početna, pa [osveziBrojke] osvežava i nju.
class EkranSpiska extends StatefulWidget {
  const EkranSpiska(this.sesija, this.brojke, this.otvori, this.osveziBrojke, {super.key});
  final Sesija sesija;
  final Mapa? brojke;
  final void Function(String id) otvori;
  final Future<void> Function() osveziBrojke;

  @override
  State<EkranSpiska> createState() => EkranSpiskaState();
}

class EkranSpiskaState extends State<EkranSpiska> {
  final _tekst = TextEditingController();
  final _redovi = <Mapa>[];
  String _grupa = 'otvorene';
  String? _status, _prodavnica;
  String? _greska;
  int _ukupno = 0, _strana = 1, _krug = 0;
  bool _imaJos = false, _ucitava = true;
  Timer? _sat;

  Mapa get _ja => widget.sesija.ja ?? const {};
  Map<String, String> get _statusi => (_ja['statusi'] as Map? ?? const {}).cast<String, String>();
  Map<String, String> get _prodavnice => {for (final p in (_ja['prodavnice'] as List? ?? const []).cast<Mapa>()) p['id'] as String: p['naziv'] as String};

  @override
  void initState() {
    super.initState();
    osvezi();
  }

  @override
  void dispose() {
    _sat?.cancel();
    _tekst.dispose();
    super.dispose();
  }

  Future<void> osvezi() => _trazi();

  /// Sa početne: samo ta grupa, bez ranije pretrage i filtera.
  void prikazi(String grupa) {
    _sat?.cancel();
    _tekst.clear();
    _status = _prodavnica = null;
    _grupa = grupa;
    _trazi();
  }

  Future<void> _trazi([int strana = 1]) async {
    final moj = ++_krug;
    setState(() {
      _ucitava = true;
      _greska = null;
    });
    try {
      final d = await widget.sesija.api.zovi('/pretraga', {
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

  void _filter({String? status, String? prodavnica}) {
    _status = status;
    _prodavnica = prodavnica;
    if (status != null) _grupa = 'sve';
    _trazi();
  }

  Future<void> _filteri() async {
    skloniFokus();
    var status = _status ?? '', prodavnica = _prodavnica ?? '';
    final da = await odozdo<bool>(context, 'Prikaži samo', (c) => [
          Izbor('Status', {'': 'Svi statusi', ..._statusi}, status, (v) => status = v ?? ''),
          if (_prodavnice.length > 1) Izbor('Prodavnica', {'': 'Sve prodavnice', ..._prodavnice}, prodavnica, (v) => prodavnica = v ?? ''),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Prikaži')),
        ]);
    if (da == true && mounted) _filter(status: status.isEmpty ? null : status, prodavnica: prodavnica.isEmpty ? null : prodavnica);
  }

  @override
  Widget build(BuildContext context) => RefreshIndicator(
        onRefresh: () => Future.wait([widget.osveziBrojke(), osvezi()]),
        child: ListView.builder(
          padding: const EdgeInsets.fromLTRB(16, 20, 16, 96),
          itemCount: _redovi.length + 2,
          itemBuilder: (context, i) => i == 0 ? _vrh() : i <= _redovi.length ? _red(_redovi[i - 1]) : _dno(),
        ),
      );

  Widget _vrh() {
    final boje = Theme.of(context).colorScheme;
    final okruglo = OutlineInputBorder(borderRadius: BorderRadius.circular(28), borderSide: BorderSide.none);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Reklamacije', textScaler: uvecanje(context, 1.2), style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w600)),
      const SizedBox(height: 16),
      TextField(
        controller: _tekst,
        maxLength: 100,
        textInputAction: TextInputAction.search,
        decoration: InputDecoration(
          prefixIcon: const Icon(Icons.search),
          suffixIcon: IconButton(tooltip: 'Status i prodavnica', icon: const Icon(Icons.tune), onPressed: _filteri),
          hintText: 'Broj, kupac, artikal…',
          counterText: '',
          border: okruglo,
          enabledBorder: okruglo,
        ),
        onChanged: (_) {
          _sat?.cancel();
          _sat = Timer(const Duration(milliseconds: 350), _trazi);
        },
      ),
      const SizedBox(height: 12),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        clipBehavior: Clip.none,
        child: Row(children: [
          for (final g in grupe.entries)
            Padding(
              padding: const EdgeInsets.only(right: 8),
              child: ChoiceChip(
                showCheckmark: false,
                shape: const StadiumBorder(),
                side: BorderSide.none,
                backgroundColor: Theme.of(context).cardTheme.color,
                selectedColor: boje.primary,
                labelStyle: TextStyle(color: _grupa == g.key ? boje.onPrimary : boje.onSurface, fontWeight: FontWeight.w500),
                label: Text('${g.value} ${widget.brojke?[g.key] ?? '–'}'),
                selected: _grupa == g.key,
                onSelected: (_) {
                  _grupa = g.key;
                  _status = null;
                  _trazi();
                },
              ),
            ),
        ]),
      ),
      if (_status != null || _prodavnica != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Wrap(spacing: 8, children: [
            if (_status != null)
              InputChip(label: Text(_statusi[_status] ?? _status!), deleteButtonTooltipMessage: 'Ukloni', onDeleted: () => _filter(prodavnica: _prodavnica)),
            if (_prodavnica != null)
              InputChip(label: Text(_prodavnice[_prodavnica] ?? ''), deleteButtonTooltipMessage: 'Ukloni', onDeleted: () => _filter(status: _status)),
          ]),
        ),
      Padding(
        padding: const EdgeInsets.symmetric(vertical: 12),
        child: Text(_greska == null && !_ucitava ? 'Pronađeno: $_ukupno' : '', style: Theme.of(context).textTheme.bodySmall),
      ),
    ]);
  }

  Widget _dno() {
    if (_ucitava) return const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()));
    if (_greska != null) {
      return Column(children: [
        Padding(padding: const EdgeInsets.all(16), child: Text(_greska!, textAlign: TextAlign.center)),
        FilledButton(onPressed: osvezi, child: const Text('Pokušaj ponovo')),
      ]);
    }
    if (_redovi.isEmpty) return const Padding(padding: EdgeInsets.all(24), child: Text('Nema reklamacija za ovaj izbor.', textAlign: TextAlign.center));
    return _imaJos ? OutlinedButton(onPressed: () => _trazi(_strana + 1), child: const Text('Prikaži još')) : const SizedBox.shrink();
  }

  Widget _red(Mapa r) => RedReklamacije(
      r,
      ['Br. ${r['broj']}', _statusi[r['status']] ?? r['status'], if (_prodavnice.length > 1) r['prodavnica']].whereType<String>().where((x) => x.isNotEmpty).join(' · '),
      () => widget.otvori(r['id'] as String));
}
