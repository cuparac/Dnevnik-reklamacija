import 'package:flutter/foundation.dart';
import 'package:material_ui/material_ui.dart';

import 'api.dart';
import 'prijava.dart';
import 'sesija.dart';
import 'spisak.dart';
import 'uredjaj.dart';
import 'zajednicko.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  // tekst greške može da sadrži podatke kupca, pa u dnevnik telefona ide samo u razvojnoj verziji
  if (kReleaseMode) debugPrint = (String? _, {int? wrapWidth}) {};
  runApp(Aplikacija(Sesija(Api(), PraviUredjaj())));
}

class Aplikacija extends StatefulWidget {
  const Aplikacija(this.sesija, {super.key});
  final Sesija sesija;

  @override
  State<Aplikacija> createState() => _AplikacijaState();
}

class _AplikacijaState extends State<Aplikacija> with WidgetsBindingObserver {
  final _navigator = GlobalKey<NavigatorState>();
  Sesija get _s => widget.sesija;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _s.addListener(_promena);
    _s.pokreni();
  }

  @override
  void dispose() {
    _s.removeListener(_promena);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _promena() {
    if (_s.faza == Faza.kod || _s.faza == Faza.prijava) {
      _navigator.currentState?.popUntil((r) => r.isFirst); // tuđi podaci ne ostaju ispod prijave
    } else if (_s.faza == Faza.zakljucano) {
      skloniFokus();
      skloniTastaturu();
    }
    setState(() {});
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.paused || state == AppLifecycleState.hidden) _s.uPozadinu();
    if (state == AppLifecycleState.resumed) _s.izPozadine();
  }

  /// Dok je zaključano, „nazad“ ne sme da menja ekran ispod.
  @override
  Future<bool> didPopRoute() async => _s.faza == Faza.zakljucano;

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'Dnevnik reklamacija',
        debugShowCheckedModeBanner: false,
        navigatorKey: _navigator,
        theme: tema(Brightness.light),
        darkTheme: tema(Brightness.dark),
        locale: const Locale.fromSubtags(languageCode: 'sr', scriptCode: 'Latn'),
        supportedLocales: const [Locale.fromSubtags(languageCode: 'sr', scriptCode: 'Latn')],
        localizationsDelegates: GlobalMaterialLocalizations.delegates,
        builder: (context, ekran) {
          final zakljucano = _s.faza == Faza.zakljucano;
          return Stack(children: [
            // započet unos ostaje sačuvan ispod, ali se ne vidi i ne čita
            Offstage(offstage: zakljucano, child: ExcludeFocus(excluding: zakljucano, child: ekran!)),
            if (zakljucano) Positioned.fill(child: EkranZakljucan(_s)),
          ]);
        },
        home: switch (_s.faza) {
          Faza.kod => EkranKoda(_s),
          Faza.prijava => EkranPrijave(_s),
          Faza.prodavac => EkranProdavca(_s),
          _ => _s.ja == null ? const Scaffold(body: Center(child: CircularProgressIndicator())) : EkranSpiska(_s),
        },
      );
}
