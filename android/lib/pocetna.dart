import 'dart:async';

import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'detalj.dart';
import 'sesija.dart';
import 'spisak.dart';
import 'unos.dart';
import 'zajednicko.dart';

const _danUNedelji = ['Ponedeljak', 'Utorak', 'Sreda', 'Četvrtak', 'Petak', 'Subota', 'Nedelja'];
const _mesec = ['januar', 'februar', 'mart', 'april', 'maj', 'jun', 'jul', 'avgust', 'septembar', 'oktobar', 'novembar', 'decembar'];

/// Početna, spisak i nalog, sa menijem pri dnu.
class Glavni extends StatefulWidget {
  const Glavni(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<Glavni> createState() => _GlavniState();
}

class _GlavniState extends State<Glavni> {
  final _spisak = GlobalKey<EkranSpiskaState>();
  Mapa? _brojke;
  List<Mapa> _hitne = const [];
  String? _greska;
  bool _ucitava = true;
  int _kartica = 0, _krug = 0;
  bool _zakljucano = false;

  Api get _api => widget.sesija.api;
  Mapa get _ja => widget.sesija.ja ?? const {};

  @override
  void initState() {
    super.initState();
    widget.sesija.addListener(_otkljucano);
    _osvezi();
  }

  @override
  void dispose() {
    widget.sesija.removeListener(_otkljucano);
    super.dispose();
  }

  /// Dok je telefon bio zaključan rokovi su možda istekli, pa se posle otključavanja sve čita ponovo.
  void _otkljucano() {
    final faza = widget.sesija.faza;
    if (_zakljucano && faza == Faza.rad) _sve();
    _zakljucano = faza == Faza.zakljucano;
  }

  /// Od izmene 55 server prvo šalje najhitnije; stariji počinje od najnovijih, pa se zbog njega čita i poslednja strana.
  Future<List<Mapa>> _grupa(String grupa) async {
    Future<Mapa> strana(int n) async => await _api.zovi('/pretraga', {'tekst': '', 'grupa': grupa, 'strana': n}) as Mapa;
    final d = await strana(1);
    final redovi = (d['redovi'] as List).cast<Mapa>();
    if (d['ima_jos'] != true || redovi.isEmpty) return redovi;
    final kraj = await strana(((d['ukupno'] as int) / redovi.length).ceil());
    return [...redovi, ...(kraj['redovi'] as List).cast<Mapa>()];
  }

  Future<void> _osvezi() async {
    final moj = ++_krug;
    try {
      final (b, kasni, uskoro) = await (_api.zovi('/pregled'), _grupa('istekao'), _grupa('uskoro')).wait;
      if (moj != _krug || !mounted) return;
      final sve = {for (final r in [...kasni, ...uskoro]) if (r['rok'] != null) r['id']: r}.values.toList()
        ..sort((a, b) => ((a['rok'] as Mapa)['dana'] as int).compareTo((b['rok'] as Mapa)['dana'] as int));
      setState(() {
        _brojke = b as Mapa;
        _hitne = sve.take(5).toList();
        _greska = null;
        _ucitava = false;
      });
    } on ParallelWaitError<Object?, (AsyncError?, AsyncError?, AsyncError?)> catch (g) {
      if (moj != _krug || !mounted) return;
      setState(() {
        _greska = tekstGreske((g.errors.$1 ?? g.errors.$2 ?? g.errors.$3)!.error);
        _ucitava = false;
      });
    }
  }

  Future<void> _sve() => Future.wait([_osvezi(), ?_spisak.currentState?.osvezi()]);

  Future<void> _otvori(String id) async {
    skloniFokus(); // inače se tastatura vrati sa spiskom
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => EkranReklamacije(widget.sesija, id)));
    if (mounted && widget.sesija.ja != null) await _sve();
  }

  Future<void> _nova() async {
    skloniFokus();
    final id = await Navigator.of(context).push(MaterialPageRoute<String>(builder: (_) => EkranUnosa(widget.sesija)));
    if (id != null && mounted) await _otvori(id);
  }

  void _na(int kartica) {
    skloniFokus();
    setState(() => _kartica = kartica);
  }

  void _prikazi(String grupa) {
    _na(1);
    _spisak.currentState?.prikazi(grupa);
  }

  @override
  Widget build(BuildContext context) => PopScope(
        canPop: _kartica == 0,
        onPopInvokedWithResult: (otisao, _) {
          if (!otisao) _na(0);
        },
        child: Scaffold(
          body: SafeArea(
            bottom: false,
            child: IndexedStack(index: _kartica, children: [
              _pocetna(),
              EkranSpiska(widget.sesija, _brojke, _otvori, _osvezi, key: _spisak),
              _Nalog(widget.sesija),
            ]),
          ),
          floatingActionButton: _kartica == 1 && _ja['unos'] == true
              ? FloatingActionButton.extended(onPressed: _nova, icon: const Icon(Icons.add), label: const Text('Nova'))
              : null,
          bottomNavigationBar: NavigationBar(selectedIndex: _kartica, onDestinationSelected: _na, destinations: const [
            NavigationDestination(icon: Icon(Icons.home_outlined), selectedIcon: Icon(Icons.home), label: 'Početna'),
            NavigationDestination(icon: Icon(Icons.list_alt), label: 'Spisak'),
            NavigationDestination(icon: Icon(Icons.person_outline), selectedIcon: Icon(Icons.person), label: 'Nalog'),
          ]),
        ),
      );

  Widget _pocetna() {
    final t = Theme.of(context).textTheme, boje = Theme.of(context).colorScheme;
    final sada = DateTime.now();
    final ko = ((_ja['prodavac'] as String?) ?? '').isEmpty ? _ja['ime'] : _ja['prodavac'];
    final (crvena, naCrvenoj) = bojeRoka(context, -1);
    final (zuta, naZutoj) = bojeRoka(context, 1);
    return RefreshIndicator(
      onRefresh: _sve,
      child: ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 24), children: [
        Text('${_danUNedelji[sada.weekday - 1]}, ${sada.day}. ${_mesec[sada.month - 1]}', style: t.bodyMedium?.copyWith(color: boje.onSurfaceVariant)),
        Text('Dobar dan, $ko', textScaler: uvecanje(context, 1.2), style: t.headlineSmall?.copyWith(fontWeight: FontWeight.w600)),
        const SizedBox(height: 20),
        IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            _plocica('istekao', 'Istekao rok', crvena, naCrvenoj),
            const SizedBox(width: 10),
            _plocica('uskoro', 'Rok uskoro', zuta, naZutoj),
          ]),
        ),
        const SizedBox(height: 10),
        IntrinsicHeight(
          child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            _plocica('otvorene', 'Otvorene', boje.secondaryContainer, boje.onSecondaryContainer),
            const SizedBox(width: 10),
            _ja['unos'] == true
                ? _Plocica(const Icon(Icons.add, size: 34), 'Nova reklamacija', boje.primary, boje.onPrimary, _nova)
                : _plocica('sve', 'Sve', boje.surfaceContainerHighest, boje.onSurface),
          ]),
        ),
        const SizedBox(height: 24),
        Text('Prvo uradite', textScaler: uvecanje(context, 1.4), style: t.titleMedium?.copyWith(fontWeight: FontWeight.w600)),
        const SizedBox(height: 10),
        if (_ucitava)
          const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))
        else if (_greska != null) ...[
          Padding(padding: const EdgeInsets.symmetric(vertical: 16), child: Text(_greska!, textAlign: TextAlign.center)),
          FilledButton(onPressed: _sve, child: const Text('Pokušaj ponovo')),
        ] else if (_hitne.isEmpty)
          Kartica('', [Row(children: [Icon(Icons.check_circle_outline, color: boje.primary), const SizedBox(width: 12), const Expanded(child: Text('Nijedan rok ne ističe u naredna tri dana.'))])])
        else
          for (final r in _hitne)
            RedReklamacije(r, 'Br. ${r['broj']} · ${(r['rok'] as Mapa)['vrsta'] == 'Odgovor' ? 'odgovoriti kupcu' : 'rešiti reklamaciju'} do ${datum((r['rok'] as Mapa)['datum'] as String)}',
                () => _otvori(r['id'] as String)),
      ]),
    );
  }

  Widget _plocica(String grupa, String naziv, Color pozadina, Color slova) => _Plocica(
      Text('${_brojke?[grupa] ?? '–'}', textScaler: uvecanje(context, 1.2), style: const TextStyle(fontSize: 30, height: 1.15, fontWeight: FontWeight.w600)), naziv, pozadina, slova, () => _prikazi(grupa));
}

class _Plocica extends StatelessWidget {
  const _Plocica(this.vrh, this.naziv, this.pozadina, this.slova, this.dodir);
  final Widget vrh;
  final String naziv;
  final Color pozadina, slova;
  final VoidCallback dodir;

  @override
  Widget build(BuildContext context) => Expanded(
        child: Material(
          color: pozadina,
          borderRadius: BorderRadius.circular(20),
          clipBehavior: Clip.antiAlias,
          child: Semantics(
            button: true,
            child: InkWell(
              onTap: dodir,
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: DefaultTextStyle.merge(
                  style: TextStyle(color: slova, fontWeight: FontWeight.w500),
                  child: IconTheme.merge(
                    data: IconThemeData(color: slova),
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [vrh, const SizedBox(height: 4), Text(naziv, textScaler: uvecanje(context, 1.3))]),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
}

class _Nalog extends StatelessWidget {
  const _Nalog(this.sesija);
  final Sesija sesija;

  @override
  Widget build(BuildContext context) {
    final ja = sesija.ja ?? const <String, dynamic>{};
    final prodavci = (ja['prodavci'] as List?) ?? const [];
    return ListView(padding: const EdgeInsets.fromLTRB(16, 20, 16, 24), children: [
      Text('Nalog', textScaler: uvecanje(context, 1.2), style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w600)),
      const SizedBox(height: 20),
      Kartica('', [
        Podatak('Korisnik', ja['ime'] as String?),
        Podatak('Ko radi', ja['prodavac'] as String?),
        Podatak('Firma', ja['firma'] as String?),
        Podatak('Ovaj uređaj', ja['uredjaj'] as String?),
      ]),
      if (prodavci.isNotEmpty) OutlinedButton.icon(onPressed: sesija.promeniProdavca, icon: const Icon(Icons.people_outline), label: const Text('Promeni ko radi')),
      const SizedBox(height: 8),
      OutlinedButton.icon(onPressed: sesija.odjavi, icon: const Icon(Icons.logout), label: const Text('Odjava')),
    ]);
  }
}
