import 'package:material_ui/material_ui.dart';

import 'api.dart';

String datum(String? s) => s == null || s.length < 10 ? '' : '${s.substring(8, 10)}.${s.substring(5, 7)}.${s.substring(0, 4)}';

/// Vreme kako ga je server napisao (po satu u Srbiji), bez preračunavanja po podešavanju telefona.
String vreme(String? s) => s == null || s.length < 16 ? datum(s) : '${datum(s)} ${s.substring(11, 16)}';
String zaServer(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

String dani(int n) {
  final a = n.abs();
  final rec = a % 10 == 1 && a % 100 != 11 ? 'dan' : 'dana';
  return n < 0 ? 'kasni $a $rec' : n == 0 ? 'danas' : 'još $a $rec';
}

const navy = Color(0xFF1F3A5F);

/// Iste boje rokova kao u programu i u pregledaču.
(Color, Color) bojeRoka(BuildContext c, int dana) {
  final tamno = Theme.of(c).brightness == Brightness.dark;
  if (dana < 0) return tamno ? (const Color(0xFF4A1D1D), const Color(0xFFFECACA)) : (const Color(0xFFFEE2E2), const Color(0xFF991B1B));
  if (dana <= 3) return tamno ? (const Color(0xFF45330F), const Color(0xFFFDE68A)) : (const Color(0xFFFEF3C7), const Color(0xFF92400E));
  return tamno ? (const Color(0xFF14402A), const Color(0xFFBBF7D0)) : (const Color(0xFFDCFCE7), const Color(0xFF166534));
}

ThemeData tema(Brightness b) {
  final tamno = b == Brightness.dark;
  final boje = ColorScheme.fromSeed(seedColor: navy, brightness: b).copyWith(primary: tamno ? null : navy);
  final podloga = tamno ? const Color(0xFF10151C) : const Color(0xFFF3F5F9), povrs = tamno ? const Color(0xFF1B232E) : Colors.white;
  OutlineInputBorder ivica(Color c, [double w = 1]) => OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide(color: c, width: w));
  const dugme = StadiumBorder();
  return ThemeData(
    colorScheme: boje,
    scaffoldBackgroundColor: podloga,
    // ovaj prelaz „nazad“ uvek prvo šalje aplikaciji; podrazumevani bi povlačenjem zatvorio i ekran ispod zaključanog
    pageTransitionsTheme: const PageTransitionsTheme(builders: {TargetPlatform.android: FadeForwardsPageTransitionsBuilder()}),
    appBarTheme: AppBarTheme(backgroundColor: podloga, foregroundColor: boje.onSurface, elevation: 0, scrolledUnderElevation: 0),
    cardTheme: CardThemeData(color: povrs, elevation: 0, margin: EdgeInsets.zero, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18))),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: povrs,
      border: ivica(boje.outlineVariant),
      enabledBorder: ivica(boje.outlineVariant),
      focusedBorder: ivica(boje.primary, 2),
    ),
    navigationBarTheme: NavigationBarThemeData(backgroundColor: povrs, elevation: 0, height: 68),
    bottomSheetTheme: BottomSheetThemeData(backgroundColor: podloga, showDragHandle: true),
    snackBarTheme: SnackBarThemeData(behavior: SnackBarBehavior.floating, shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14))),
    filledButtonTheme: FilledButtonThemeData(style: FilledButton.styleFrom(minimumSize: const Size.fromHeight(52), shape: dugme)),
    outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(minimumSize: const Size.fromHeight(50), shape: dugme, side: BorderSide(color: boje.outlineVariant))),
  );
}

/// Naslovi i oznake su već krupni ili istaknuti, pa uz uvećana slova na telefonu rastu manje od običnog teksta.
TextScaler uvecanje(BuildContext c, double najvise) => MediaQuery.textScalerOf(c).clamp(maxScaleFactor: najvise);

/// Razmak na kraju liste: sadržaj ide do ivice, ali poslednji red ostaje iznad linije za geste ili dugmadi telefona.
EdgeInsets okoListe(BuildContext c, {double dole = 16}) => EdgeInsets.fromLTRB(16, 8, 16, dole + MediaQuery.paddingOf(c).bottom);

/// Izbor koji se otvara odozdo, na dohvat palca.
Future<T?> odozdo<T>(BuildContext c, String naslov, List<Widget> Function(BuildContext) deca) => showModalBottomSheet<T>(
      context: c,
      isScrollControlled: true,
      useSafeArea: true,
      builder: (c) => SingleChildScrollView(
        padding: EdgeInsets.fromLTRB(20, 0, 20, 20 + MediaQuery.viewPaddingOf(c).bottom),
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(naslov, textScaler: uvecanje(c, 1.2), style: Theme.of(c).textTheme.titleLarge),
          const SizedBox(height: 16),
          ...deca(c),
        ]),
      ),
    );

/// Red reklamacije na početnoj i na spisku: prvo kupac i koliko je dana ostalo.
class RedReklamacije extends StatelessWidget {
  const RedReklamacije(this.r, this.opis, this.otvori, {super.key});
  final Mapa r;
  final String opis;
  final VoidCallback otvori;

  @override
  Widget build(BuildContext context) {
    final rok = r['rok'] as Mapa?;
    final t = Theme.of(context).textTheme;
    String s(String k) => (r[k] as String?) ?? '';
    final ispod = MediaQuery.textScalerOf(context).scale(16) > 20; // pored uvećanog imena nema mesta za oznaku
    final oznaka = rok == null ? null : Oznaka(dani(rok['dana'] as int), dana: rok['dana'] as int);
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Card(
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: otvori,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Expanded(child: Text(s('kupac').isEmpty ? '—' : s('kupac'), textScaler: uvecanje(context, 1.4), style: t.titleMedium?.copyWith(fontWeight: FontWeight.w600))),
                if (oznaka != null && !ispod) ...[const SizedBox(width: 8), oznaka],
              ]),
              if (oznaka != null && ispod) Padding(padding: const EdgeInsets.symmetric(vertical: 6), child: oznaka),
              if (s('artikal').isNotEmpty) Padding(padding: const EdgeInsets.only(top: 2), child: Text(s('artikal'))),
              Padding(padding: const EdgeInsets.only(top: 4), child: Text(opis, style: t.bodySmall?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant))),
            ]),
          ),
        ),
      ),
    );
  }
}

void poruka(BuildContext c, String tekst) {
  ScaffoldMessenger.of(c)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(tekst)));
}

/// Nastavak poruke kada je izabrano više slika nego što može odjednom.
String viskovi(int visak, int najvise) => visak > 0 ? ' Nije dodato: $visak – odjednom može najviše $najvise.' : '';

String tekstGreske(Object g) => g is Greska ? g.poruka : 'Greška u aplikaciji. Pokušajte ponovo.';

class Oznaka extends StatelessWidget {
  const Oznaka(this.tekst, {super.key, this.dana});
  final String tekst;
  final int? dana;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final (pozadina, slova) = dana == null ? (s.secondaryContainer, s.onSecondaryContainer) : bojeRoka(context, dana!);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(color: pozadina, borderRadius: BorderRadius.circular(20)),
      child: Text(tekst, textScaler: uvecanje(context, 1.3), style: TextStyle(color: slova, fontSize: 13, fontWeight: FontWeight.w600)),
    );
  }
}

class Kartica extends StatelessWidget {
  const Kartica(this.naslov, this.deca, {super.key});
  final String naslov;
  final List<Widget> deca;

  @override
  Widget build(BuildContext context) => Card(
        margin: const EdgeInsets.only(bottom: 12),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            if (naslov.isNotEmpty) ...[Text(naslov, style: Theme.of(context).textTheme.titleMedium), const SizedBox(height: 8)],
            ...deca,
          ]),
        ),
      );
}

class Podatak extends StatelessWidget {
  const Podatak(this.naziv, this.vrednost, {super.key});
  final String naziv;
  final String? vrednost;

  @override
  Widget build(BuildContext context) {
    if (vrednost == null || vrednost!.isEmpty) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(naziv, style: Theme.of(context).textTheme.bodySmall),
        SelectableText(vrednost!),
      ]),
    );
  }
}

/// Dugme koje je isključeno dok radnja traje; grešku ispisuje iznad sebe.
class Radnja extends StatefulWidget {
  const Radnja(this.naziv, this.posao, {super.key, this.glavno = true, this.ikona});
  final String naziv;
  final Future<void> Function() posao;
  final bool glavno;
  final IconData? ikona;

  @override
  State<Radnja> createState() => _RadnjaState();
}

class _RadnjaState extends State<Radnja> {
  bool _radi = false;
  String? _greska;

  Future<void> _pokreni() async {
    setState(() {
      _radi = true;
      _greska = null;
    });
    try {
      await widget.posao();
    } catch (g) {
      if (g is! Greska || !g.obradjena) _greska = tekstGreske(g);
    }
    if (mounted) setState(() => _radi = false);
  }

  @override
  Widget build(BuildContext context) {
    final naziv = _radi
        ? const SizedBox(width: 20, height: 20, child: CircularProgressIndicator(strokeWidth: 2))
        : Text(widget.naziv, textAlign: TextAlign.center);
    final radnja = _radi ? null : _pokreni;
    final ikona = widget.ikona == null || _radi ? null : Icon(widget.ikona);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (_greska != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Semantics(liveRegion: true, child: Text(_greska!, style: TextStyle(color: Theme.of(context).colorScheme.error, fontWeight: FontWeight.w600))),
          ),
        widget.glavno
            ? FilledButton.icon(onPressed: radnja, icon: ikona, label: naziv)
            : OutlinedButton.icon(onPressed: radnja, icon: ikona, label: naziv),
      ]),
    );
  }
}

/// Učitavanje sa servera: „Učitavanje…“, greška sa „Pokušaj ponovo“.
class Ucitaj<T> extends StatelessWidget {
  const Ucitaj({super.key, required this.buducnost, required this.ponovo, required this.crtaj});
  final Future<T> buducnost;
  final VoidCallback ponovo;
  final Widget Function(T) crtaj;

  @override
  Widget build(BuildContext context) => FutureBuilder<T>(
        future: buducnost,
        builder: (context, s) {
          if (s.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (s.hasError) {
            return Center(
              child: Padding(
                padding: const EdgeInsets.all(24),
                child: Column(mainAxisSize: MainAxisSize.min, children: [
                  Text(tekstGreske(s.error!), textAlign: TextAlign.center),
                  const SizedBox(height: 16),
                  FilledButton(onPressed: ponovo, child: const Text('Pokušaj ponovo')),
                ]),
              ),
            );
          }
          return crtaj(s.data as T);
        },
      );
}

/// Bez ovoga se tastatura vrati posle izbora i prekrije obrazac.
void skloniFokus() => FocusManager.instance.primaryFocus?.unfocus();

/// Proverava obrazac i dovodi na ekran prvo polje koje nije ispravno.
bool proveri(GlobalKey<FormState> obrazac) {
  final losa = obrazac.currentState!.validateGranularly();
  if (losa.isEmpty) return true;
  double vrh(FormFieldState<Object?> p) => (p.context.findRenderObject()! as RenderBox).localToGlobal(Offset.zero).dy;
  final prvo = losa.reduce((a, b) => vrh(b) < vrh(a) ? b : a);
  Scrollable.ensureVisible(prvo.context, alignment: 0.2, duration: const Duration(milliseconds: 250));
  return false;
}

const razmak = SizedBox(height: 12);

/// Obično polje obrasca; [obavezno] ispisuje grešku ako ostane prazno.
class Polje extends StatelessWidget {
  const Polje(this.naziv, this.c, {super.key, this.obavezno = false, this.najvise = 200, this.redova = 1, this.vrsta, this.pomoc});
  final String naziv;
  final TextEditingController c;
  final bool obavezno;
  final int najvise;
  final int redova;
  final TextInputType? vrsta;
  final String? pomoc;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: TextFormField(
          controller: c,
          minLines: redova,
          maxLines: redova == 1 ? 1 : redova + 5,
          maxLength: najvise,
          textInputAction: redova == 1 ? TextInputAction.next : null,
          keyboardType: vrsta ?? (redova > 1 ? TextInputType.multiline : null),
          textCapitalization: vrsta == null ? TextCapitalization.sentences : TextCapitalization.none,
          decoration: InputDecoration(labelText: obavezno ? '$naziv *' : naziv, helperText: pomoc, helperMaxLines: 3, counterText: ''),
          validator: (v) => obavezno && (v ?? '').trim().isEmpty ? 'Popunite ovo polje.' : null,
        ),
      );
}

class Izbor extends StatelessWidget {
  const Izbor(this.naziv, this.stavke, this.vrednost, this.promena, {super.key, this.obavezno = false});
  final String naziv;
  final Map<String, String> stavke;
  final String? vrednost;
  final ValueChanged<String?> promena;
  final bool obavezno;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: DropdownButtonFormField<String>(
          key: ValueKey(Object.hash(naziv, Object.hashAll(stavke.keys))),
          initialValue: stavke.containsKey(vrednost) ? vrednost : null,
          isExpanded: true,
          onTap: skloniFokus,
          decoration: InputDecoration(labelText: obavezno ? '$naziv *' : naziv),
          items: [for (final s in stavke.entries) DropdownMenuItem(value: s.key, child: Text(s.value, overflow: TextOverflow.ellipsis))],
          onChanged: promena,
          validator: (v) => obavezno && (v == null || v.isEmpty) ? 'Izaberite.' : null,
        ),
      );
}

class Dan extends StatelessWidget {
  const Dan(this.naziv, this.vrednost, this.promena, {super.key, this.obavezno = false});
  final String naziv;
  final DateTime? vrednost;
  final ValueChanged<DateTime?> promena;
  final bool obavezno;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: FormField<DateTime>(
          key: ValueKey(vrednost),
          initialValue: vrednost,
          validator: (v) => obavezno && v == null ? 'Izaberite datum.' : null,
          builder: (f) => InkWell(
            onTap: () async {
              skloniFokus();
              final sada = DateTime.now();
              final d = await showDatePicker(context: context, initialDate: vrednost ?? sada, firstDate: DateTime(2000), lastDate: sada);
              if (d != null) promena(d);
            },
            child: InputDecorator(
              isEmpty: vrednost == null,
              decoration: InputDecoration(
                labelText: obavezno ? '$naziv *' : naziv,
                errorText: f.errorText,
                suffixIcon: vrednost != null && !obavezno
                    ? IconButton(tooltip: 'Obriši datum', icon: const Icon(Icons.clear), onPressed: () => promena(null))
                    : const Icon(Icons.calendar_today),
              ),
              child: vrednost == null ? null : Text(datum(zaServer(vrednost!))),
            ),
          ),
        ),
      );
}

enum Stanje { gotovo, sada, ceka }

/// Jedan korak toka reklamacije, sa linijom do sledećeg.
class Korak extends StatelessWidget {
  const Korak(this.naziv, this.stanje, {super.key, this.opis = '', this.rok, this.dete, this.poslednji = false});
  final String naziv, opis;
  final Stanje stanje;
  final Mapa? rok;
  final Widget? dete;
  final bool poslednji;

  @override
  Widget build(BuildContext context) {
    final boje = Theme.of(context).colorScheme, t = Theme.of(context).textTheme;
    final (ikona, boja, glas) = switch (stanje) {
      Stanje.gotovo => (Icons.check_circle, boje.primary, 'urađeno'),
      Stanje.sada => (Icons.radio_button_checked, boje.primary, 'sledeće'),
      Stanje.ceka => (Icons.radio_button_unchecked, boje.outline, 'nije urađeno'),
    };
    return IntrinsicHeight(
      child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Column(children: [
          Icon(ikona, color: boja, size: 24, semanticLabel: glas),
          if (!poslednji) Expanded(child: Container(width: 2, margin: const EdgeInsets.symmetric(vertical: 4), color: boje.outlineVariant)),
        ]),
        const SizedBox(width: 14),
        Expanded(
          child: Padding(
            padding: EdgeInsets.only(top: 1, bottom: poslednji ? 0 : 18),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(naziv, textScaler: uvecanje(context, 1.4), style: t.titleMedium?.copyWith(fontWeight: stanje == Stanje.ceka ? FontWeight.w400 : FontWeight.w600)),
              if (opis.isNotEmpty) Text(opis, style: t.bodyMedium?.copyWith(color: boje.onSurfaceVariant)),
              if (rok != null)
                Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    if (rok!['dana'] != null) Oznaka(dani(rok!['dana'] as int), dana: rok!['dana'] as int),
                    Text('do ${datum(rok!['datum'] as String)}'),
                  ]),
                ),
              if (dete != null) Padding(padding: const EdgeInsets.only(top: 6), child: dete),
            ]),
          ),
        ),
      ]),
    );
  }
}

/// Radnje pri dnu ekrana, na dohvat palca.
class TrakaRadnji extends StatelessWidget {
  const TrakaRadnji(this.radnje, {super.key});
  final List<(IconData, String, VoidCallback?)> radnje;

  @override
  Widget build(BuildContext context) => Material(
        color: Theme.of(context).navigationBarTheme.backgroundColor,
        child: SafeArea(
          top: false,
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 8),
            child: Row(children: [
              for (final (ikona, naziv, posao) in radnje)
                Expanded(
                  child: TextButton(
                    onPressed: posao,
                    style: TextButton.styleFrom(
                        padding: const EdgeInsets.symmetric(vertical: 8),
                        foregroundColor: Theme.of(context).colorScheme.onSurface,
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16))),
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      Icon(ikona, size: 26),
                      const SizedBox(height: 2),
                      // četiri natpisa moraju da stanu i kada su slova na telefonu uvećana
                      MediaQuery.withClampedTextScaling(maxScaleFactor: 1.3, child: Text(naziv, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 12))),
                    ]),
                  ),
                ),
            ]),
          ),
        ),
      );
}
