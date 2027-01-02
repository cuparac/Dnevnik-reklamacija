import 'dart:convert';
import 'dart:io';

import 'package:dnevnik_reklamacija/api.dart';
import 'package:dnevnik_reklamacija/main.dart';
import 'package:dnevnik_reklamacija/sesija.dart';
import 'package:dnevnik_reklamacija/uredjaj.dart';
import 'package:dnevnik_reklamacija/zajednicko.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

class ProbniUredjaj implements Uredjaj {
  final sef = <String, String>{};
  bool brava = true, otkljucano = true;
  (List<Uint8List>, int) slike = (const [], 0);
  @override
  Future<String?> citaj(String kljuc) async => sef[kljuc];
  @override
  Future<void> pisi(String kljuc, String? v) async => v == null ? sef.remove(kljuc) : sef[kljuc] = v;
  @override
  Future<bool> imaZakljucavanje() async => brava;
  @override
  Future<bool> otkljucaj() async => otkljucano;
  @override
  Future<(List<Uint8List>, int)> slikaj({required bool kamera, required int px, required int najvise}) async => slike;
  @override
  Future<List<Uint8List>> straneDokumenta(Uint8List pdf) async => [];
}

class ProbniApi extends Api {
  final pozivi = <(String, Object?)>[];
  final odgovori = <String, Object Function(Object?)>{};
  @override
  Future<dynamic> zovi(String putanja, [Object? telo]) async {
    pozivi.add((putanja, telo));
    final r = odgovori[putanja]?.call(telo) ?? <String, dynamic>{};
    if (r is Greska) {
      if (r.obradjena) opozvano?.call(r);
      throw r;
    }
    return r;
  }
}

Mapa ja({List<String> prodavci = const [], String? prodavac}) => {
      'ime': 'Ana', 'firma': 'Firma A', 'uredjaj': 'Proba', 'prodavac': prodavac, 'prodavci': prodavci, 'unos': true,
      'prodavnice': <Mapa>[], 'moduli': ['B2C'], 'statusi': <String, dynamic>{'primljena': 'Primljena'},
      'odluke': <String, dynamic>{}, 'dostave': <String, dynamic>{},
    };

(Sesija, ProbniApi, ProbniUredjaj) nova({DateTime Function()? sat}) {
  final api = ProbniApi(), u = ProbniUredjaj();
  api.odgovori['/registracija'] = (_) => {'ok': true, 'naziv': 'Proba', 'token_uredjaja': 'U1'};
  api.odgovori['/prijava'] = (_) => {'ok': true, 'token': 'P1'};
  api.odgovori['/ja'] = (_) => ja();
  api.odgovori['/pregled'] = (_) => {'otvorene': 1, 'istekao': 0, 'uskoro': 0, 'sve': 1};
  api.odgovori['/pretraga'] = (_) => {
        'ukupno': 1, 'ima_jos': false,
        'redovi': [
          <String, dynamic>{'id': 'x', 'broj': '1/26', 'modul': 'B2C', 'status': 'primljena', 'primljena': '2026-12-20T10:00:00',
            'kupac': 'Petar Petrović', 'prodavnica': 'Centar', 'artikal': 'Fen', 'rok': {'datum': '2026-12-26', 'vrsta': 'Odgovor', 'dana': -1}},
        ],
      };
  return (Sesija(api, u, sat: sat), api, u);
}

void main() {
  test('adresa servera: samo https, bez lozinke u adresi', () {
    expect(adresaServera(' reklamacije.firma.rs/telefon/ ').toString(), 'https://reklamacije.firma.rs');
    expect(adresaServera('https://firma.rs:8444/x?y=1').toString(), 'https://firma.rs:8444');
    for (final losa in ['', 'http://firma.rs', 'https://a:b@firma.rs', 'ftp://x']) {
      expect(() => adresaServera(losa), throwsA(isA<Greska>()), reason: losa);
    }
  });

  test('datumi, dani i oznaka', () {
    expect(datum('2026-12-07'), '07.12.2026');
    expect(vreme('2026-12-07T09:05:00+01:00'), '07.12.2026 09:05'); // ne preračunava se po telefonu
    expect(zaServer(DateTime(2026, 1, 5)), '2026-01-05');
    expect([dani(-1), dani(0), dani(1), dani(5), dani(11), dani(21)], ['kasni 1 dan', 'danas', 'još 1 dan', 'još 5 dana', 'još 11 dana', 'još 21 dan']);
    expect(novaOznaka(), matches(RegExp(r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$')));
    expect(novaOznaka(), isNot(novaOznaka()));
  });

  test('u sefu su samo adresa i tokeni; lozinka nikad', () async {
    final (s, _, u) = nova();
    await s.pokreni();
    expect(s.faza, Faza.kod);
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    expect(s.faza, Faza.prijava);
    await s.prijavi('ana', 'tajna-lozinka');
    expect(s.faza, Faza.rad);
    expect(u.sef, {'adresa': 'https://firma.rs', 'uredjaj': 'U1', 'prijava': 'P1'});
  });

  test('zaključava se posle 2 minuta u pozadini, a ne ranije', () async {
    var sada = DateTime(2026);
    final (s, _, u) = nova(sat: () => sada);
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    s.uPozadinu();
    sada = sada.add(const Duration(seconds: 90));
    await s.izPozadine();
    expect(s.faza, Faza.rad); // npr. slikanje kamerom
    s.uPozadinu();
    sada = sada.add(const Duration(minutes: 3));
    await s.izPozadine();
    expect(s.faza, Faza.zakljucano);
    u.otkljucano = false;
    await s.otkljucaj();
    expect(s.faza, Faza.zakljucano);
    u.otkljucano = true;
    await s.otkljucaj();
    expect(s.faza, Faza.rad);
  });

  test('ponovno pokretanje traži otključavanje; bez zaključavanja telefona prijava se ne čuva', () async {
    final (s, _, u) = nova();
    u.sef.addAll({'adresa': 'https://firma.rs', 'uredjaj': 'U1', 'prijava': 'P1'});
    await s.pokreni();
    expect((s.faza, s.ja), (Faza.zakljucano, null));
    final (t, _, v) = nova();
    v.brava = false;
    await t.registruj('firma.rs', 'Proba', 'AAAA');
    await t.prijavi('ana', 'x');
    expect(v.sef.containsKey('prijava'), isFalse);
  });

  test('opozvan uređaj briše pristup, istekla prijava samo prijavu', () async {
    final (s, api, u) = nova();
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    api.odgovori['/pregled'] = (_) => Greska('Istekla', 'SessionExpired');
    await expectLater(api.zovi('/pregled'), throwsA(isA<Greska>()));
    expect((s.faza, s.ja, u.sef['uredjaj'], u.sef['prijava']), (Faza.prijava, null, 'U1', null));
    await s.prijavi('ana', 'x');
    api.odgovori['/pregled'] = (_) => Greska('Uređaj nije odobren', 'DeviceRevoked');
    await expectLater(api.zovi('/pregled'), throwsA(isA<Greska>()));
    expect((s.faza, s.razlog, u.sef.containsKey('uredjaj')), (Faza.kod, 'Uređaj nije odobren', false));
  });

  test('pravi HTTP: tokeni u zaglavlju, bez preusmeravanja, razumljive greške', () async {
    HttpOverrides.global = null; // okruženje za testove inače ne pušta prave zahteve
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final zaglavlja = <String, String?>{};
    server.listen((z) async {
      await z.drain<void>();
      zaglavlja[z.uri.path] = '${z.headers.value('x-dnevnik-telefon')} ${z.headers.value('x-dnevnik-uredjaj')} ${z.headers.value('authorization')}';
      switch (z.uri.path) {
        case '/api/v1/telefon/skok':
          z.response.statusCode = 302;
          z.response.headers.set('location', '/uhvacen');
        case '/api/v1/telefon/istekla':
          z.response.statusCode = 401;
          z.response.write(jsonEncode({'greska': 'x', 'vrsta': 'SessionExpired'}));
        case '/api/v1/telefon/pao':
          z.response.statusCode = 502;
        default:
          z.response.headers.contentType = ContentType.json;
          z.response.write(jsonEncode({'tekst': 'šđčćž'}));
      }
      await z.response.close();
    });
    var opozvano = 0;
    final api = Api()
      ..adresa = Uri.parse('http://127.0.0.1:${server.port}')
      ..uredjaj = 'U'
      ..prijava = 'P'
      ..opozvano = (_) => opozvano++;
    expect(await api.zovi('/ok', {'a': 'š'}), {'tekst': 'šđčćž'});
    expect(zaglavlja['/api/v1/telefon/ok'], '1 U Bearer P');
    await expectLater(api.zovi('/skok'), throwsA(isA<Greska>()));
    expect(zaglavlja.containsKey('/uhvacen'), isFalse);
    await expectLater(api.zovi('/pao'), throwsA(isA<Greska>().having((g) => g.poruka, 'poruka', contains('Server trenutno ne radi'))));
    final stara = api.zovi('/istekla');
    api.prijava = 'NOVA'; // zakasneli odgovor ranije prijave ne odjavljuje novu
    await expectLater(stara, throwsA(isA<Greska>()));
    expect(opozvano, 0);
    await expectLater(api.zovi('/istekla'), throwsA(isA<Greska>()));
    expect(opozvano, 1);
    await server.close(force: true);
    await expectLater(api.zovi('/ok'), throwsA(isA<Greska>().having((g) => g.poruka, 'poruka', contains('Nema veze'))));
  });

  testWidgets('zaključan ekran sakriva reklamacije; odjava ih sklanja', (t) async {
    var sada = DateTime(2026);
    final (s, api, u) = nova(sat: () => sada);
    await t.pumpWidget(Aplikacija(s));
    await t.pumpAndSettle();
    expect(find.text('Odobravanje uređaja'), findsOneWidget);
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    expect(find.text('Petar Petrović'), findsOneWidget);
    expect(find.text('kasni 1 dan'), findsOneWidget);
    expect(find.text('Br. 1/26 · odgovoriti kupcu do 26.12.2026'), findsOneWidget);
    u.otkljucano = false;
    s.uPozadinu();
    sada = sada.add(const Duration(minutes: 5));
    await s.izPozadine();
    await t.pumpAndSettle();
    expect(find.text('Zaključano'), findsOneWidget);
    expect(find.text('Petar Petrović'), findsNothing);
    u.otkljucano = true;
    api.odgovori['/pregled'] = (_) => {'otvorene': 7, 'istekao': 5, 'uskoro': 0, 'sve': 7};
    await t.tap(find.text('Otključaj'));
    await t.pumpAndSettle();
    expect(find.text('Petar Petrović'), findsOneWidget);
    expect(find.text('5'), findsOneWidget); // rok istekao dok je bilo zaključano
    await s.odjavi();
    await t.pumpAndSettle();
    expect(find.text('Prijavi se'), findsOneWidget);
    expect(find.text('Petar Petrović', skipOffstage: false), findsNothing);
  });

  testWidgets('promena statusa: šalje verziju, vraća se i osvežava prikaz', (t) async {
    var sada = DateTime(2026);
    final (s, api, _) = nova(sat: () => sada);
    var status = 'primljena', verzija = 3;
    api.odgovori['/ja'] = (_) => ja()..['statusi'] = {'primljena': 'Primljena', 'u_obradi': 'U obradi'};
    api.odgovori['/reklamacije/x'] = (_) => <String, dynamic>{
          'id': 'x', 'broj': '1/26', 'modul': 'B2C', 'status': status, 'verzija': verzija, 'primljena': '2026-12-20T10:00:00',
          'kupac': <String, dynamic>{'name': 'Petar Petrović'}, 'rokovi': <Mapa>[{'vrsta': 'Odgovor na reklamaciju', 'datum': '2026-12-28', 'dana': 3}], 'artikli': <Mapa>[], 'prilozi': <Mapa>[], 'istorija': <Mapa>[],
          'odgovor': <String, dynamic>{}, 'sme': <String, dynamic>{'izmena': true, 'statusi': status == 'primljena' ? ['u_obradi'] : <String>[]},
        };
    api.odgovori['/reklamacije/x/status'] = (telo) {
      if ((telo! as Map)['verzija'] != verzija) return Greska('Reklamacija je u međuvremenu izmenjena.');
      status = 'u_obradi';
      verzija++;
      return {'ok': true};
    };
    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    await t.tap(find.text('Petar Petrović'));
    await t.pumpAndSettle();
    expect(find.text('Upiši odgovor'), findsOneWidget); // sledeći korak je odgovor, ne zatvaranje
    api.pozivi.clear();
    s.uPozadinu();
    sada = sada.add(const Duration(hours: 11));
    await s.izPozadine();
    await s.otkljucaj();
    await t.pumpAndSettle();
    expect(api.pozivi.where((p) => p.$1 == '/reklamacije/x'), hasLength(1)); // posle otključavanja rok nije od juče
    await t.tap(find.text('Status'));
    await t.pumpAndSettle();
    await t.tap(find.text('Sačuvaj status'));
    await t.pumpAndSettle();
    expect(find.text('Izaberite.'), findsOneWidget);
    await t.tap(find.text('Novi status *'));
    await t.pumpAndSettle();
    await t.tap(find.text('U obradi').last);
    await t.pumpAndSettle();
    verzija = 4; // neko drugi je u međuvremenu izmenio reklamaciju
    await t.tap(find.text('Sačuvaj status'));
    await t.pumpAndSettle();
    expect(find.text('Reklamacija je u međuvremenu izmenjena.'), findsOneWidget);
    verzija = 3;
    await t.tap(find.text('Sačuvaj status'));
    await t.pump();
    await t.pump(const Duration(seconds: 1));
    expect(find.text('Status je promenjen.'), findsOneWidget);
    expect(find.text('U obradi'), findsOneWidget);
    expect(find.text('Status'), findsNothing);
    expect(find.textContaining('Greška'), findsNothing);
  });

  testWidgets('unos u tri koraka: prazna polja, „nazad“ na prethodni korak, ništa se ne gubi', (t) async {
    final (s, api, u) = nova();
    u.slike = (const [], 3);
    api.odgovori['/unos'] = (_) => {
          'sada': '2026-12-20T10:00:00', 'slika_px': 1600, 'slika_najvise': 5,
          'prijemi': [['licno', 'Lično']], 'zahtevi': [['zamena', 'Zamena']],
          'prodavnice': [<String, dynamic>{'id': 'p', 'naziv': 'Centar', 'vrste': [['ostala', 'Ostala roba']]}],
        };
    Finder polje(String naziv) => find.ancestor(of: find.text(naziv), matching: find.byType(TextFormField));
    Future<void> dodirni(String tekst) async {
      await t.tap(find.text(tekst));
      await t.pumpAndSettle();
    }

    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    await dodirni('Spisak');
    await t.showKeyboard(find.byType(TextField).first);
    await dodirni('Nova');
    expect(find.text('Korak 1 od 3'), findsOneWidget);
    await t.drag(find.byType(SingleChildScrollView).last, const Offset(0, -900));
    await t.pumpAndSettle();
    await dodirni('Dalje');
    expect(polje('Ime i prezime *').hitTestable(), findsOneWidget); // ekran skače na prvo prazno polje
    Finder greska() => find.descendant(of: polje('Ime i prezime *'), matching: find.text('Popunite ovo polje.'));
    expect(greska(), findsOneWidget);
    await t.enterText(polje('Ime i prezime *'), 'Petar');
    await t.pumpAndSettle();
    expect(greska(), findsNothing);
    // položen telefon sa tastaturom: polje u koje se piše ostaje vidljivo
    addTearDown(t.view.reset);
    t.view.physicalSize = const Size(914, 411) * t.view.devicePixelRatio;
    t.view.viewInsets = FakeViewPadding(bottom: 260 * t.view.devicePixelRatio);
    await t.showKeyboard(polje('Ime i prezime *'));
    await t.pumpAndSettle();
    expect(polje('Ime i prezime *').hitTestable(), findsOneWidget);
    t.view.reset();
    await t.pumpAndSettle();
    expect(find.text('Petar'), findsOneWidget);
    await dodirni('Dalje');
    expect(find.text('Upišite telefon ili e-mail kupca.'), findsOneWidget);
    await t.enterText(polje('Telefon'), '060');
    await dodirni('Dalje');
    expect(find.text('Korak 2 od 3'), findsOneWidget);
    await t.enterText(polje('Naziv artikla *'), 'Guma');
    await t.pumpAndSettle();
    await t.ensureVisible(find.text('Dodaj iz galerije'));
    await t.pumpAndSettle();
    await dodirni('Dodaj iz galerije');
    expect(find.text('Nije dodato: 3 – odjednom može najviše 5.'), findsOneWidget);
    await t.pump(const Duration(seconds: 5)); // poruka nestane
    await t.pumpAndSettle();
    await t.binding.handlePopRoute(); // dugme ili gest „nazad“
    await t.pumpAndSettle();
    expect(find.text('Korak 1 od 3'), findsOneWidget);
    expect(find.text('Petar'), findsOneWidget);
    await dodirni('Dalje');
    expect(find.text('Guma'), findsOneWidget);
    await dodirni('Dalje');
    expect(find.text('Korak 2 od 3'), findsOneWidget); // nema računa ni datuma
    expect(api.pozivi.any((p) => p.$1 == '/reklamacije'), isFalse);
    await t.tap(find.byTooltip('Zatvori'));
    await t.pumpAndSettle();
    await dodirni('Odbaci');
    expect(find.text('Petar Petrović'), findsOneWidget);
    expect(t.testTextInput.isVisible, isFalse);
  });

  testWidgets('dugme pamti grešku i kada se tastatura zatvori tokom slanja', (t) async {
    final (s, api, _) = nova();
    api.odgovori['/unos'] = (_) => {
          'sada': '2026-12-20T10:00:00', 'slika_px': 1600, 'slika_najvise': 5,
          'prijemi': [['licno', 'Lično']], 'zahtevi': [['zamena', 'Zamena']],
          'prodavnice': [<String, dynamic>{'id': 'p', 'naziv': 'Centar', 'vrste': [['ostala', 'Ostala roba']]}],
        };
    Finder polje(String naziv) => find.ancestor(of: find.text(naziv), matching: find.byType(TextFormField));
    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    await t.tap(find.text('Spisak'));
    await t.pumpAndSettle();
    await t.tap(find.text('Nova'));
    await t.pumpAndSettle();
    await t.enterText(polje('Ime i prezime *'), 'Petar');
    await t.tap(find.text('Dalje'));
    await t.pumpAndSettle();
    expect(find.text('Upišite telefon ili e-mail kupca.'), findsOneWidget);
    addTearDown(t.view.reset);
    t.view.physicalSize = const Size(914, 411) * t.view.devicePixelRatio;
    t.view.viewInsets = FakeViewPadding(bottom: 260 * t.view.devicePixelRatio);
    await t.pumpAndSettle();
    expect(find.text('Upišite telefon ili e-mail kupca.', skipOffstage: false), findsOneWidget); // dugme je sada ispod polja
    t.view.reset();
    await t.pumpAndSettle();
    expect(find.text('Upišite telefon ili e-mail kupca.'), findsOneWidget);
  });

  testWidgets('meni pri dnu: pločica otvara grupu, „nazad“ vraća na početnu', (t) async {
    final (s, api, _) = nova();
    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    api.pozivi.clear();
    await t.tap(find.text('Istekao rok'));
    await t.pumpAndSettle();
    expect((api.pozivi.single.$2! as Map)['grupa'], 'istekao');
    expect(find.text('Pronađeno: 1'), findsOneWidget);
    await t.binding.handlePopRoute();
    await t.pumpAndSettle();
    expect(find.text('Dobar dan, Ana'), findsOneWidget);
  });

  testWidgets('dok je zaključano, gest „nazad“ ne zatvara ekran ispod', (t) async {
    var sada = DateTime(2026);
    final (s, api, u) = nova(sat: () => sada);
    api.odgovori['/reklamacije/x'] = (_) => <String, dynamic>{
          'id': 'x', 'broj': '1/26', 'modul': 'B2C', 'status': 'primljena', 'verzija': 1, 'kupac': <String, dynamic>{'name': 'Petar Petrović'},
          'rokovi': <Mapa>[], 'artikli': <Mapa>[], 'prilozi': <Mapa>[], 'istorija': <Mapa>[], 'odgovor': <String, dynamic>{},
          'sme': <String, dynamic>{'izmena': true, 'statusi': <String>[]},
        };
    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('ana', 'x');
    await t.pumpAndSettle();
    await t.tap(find.text('Petar Petrović'));
    await t.pumpAndSettle();
    u.otkljucano = false;
    s.uPozadinu();
    sada = sada.add(const Duration(minutes: 5));
    await s.izPozadine();
    await t.pumpAndSettle();
    Future<void> gest(String m, [Object? x]) => t.binding.defaultBinaryMessenger.handlePlatformMessage(
        'flutter/backgesture', const StandardMethodCodec().encodeMethodCall(MethodCall(m, x)), (_) {});
    final dodir = {'touchOffset': [5.0, 300.0], 'progress': 0.5, 'swipeEdge': 0};
    await gest('startBackGesture', dodir);
    await gest('updateBackGestureProgress', dodir);
    await gest('commitBackGesture');
    await t.pumpAndSettle();
    u.otkljucano = true;
    await t.tap(find.text('Otključaj'));
    await t.pumpAndSettle();
    expect(find.text('Odgovor kupcu'), findsOneWidget); // ista reklamacija je i dalje otvorena
  });

  testWidgets('prodavnički nalog prvo bira ko radi', (t) async {
    final (s, api, _) = nova();
    api.odgovori['/ja'] = (_) => ja(prodavci: ['Mira', 'Zoran']);
    await t.pumpWidget(Aplikacija(s));
    await s.registruj('firma.rs', 'Proba', 'AAAA');
    await s.prijavi('prodavnica', 'x');
    await t.pumpAndSettle();
    await t.tap(find.text('Zoran'));
    await t.pumpAndSettle();
    expect(api.pozivi.any((p) => p.$1 == '/prodavac' && (p.$2 as Map)['ime'] == 'Zoran'), isTrue);
    expect(find.text('Dobar dan, Zoran'), findsOneWidget);
  });
}
