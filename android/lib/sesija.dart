import 'package:flutter/foundation.dart';

import 'api.dart';
import 'uredjaj.dart';

enum Faza { pokretanje, kod, prijava, zakljucano, prodavac, rad }

/// Stanje prijave. U sefu telefona su samo adresa, token uređaja i token prijave – nikad lozinka ni reklamacije.
class Sesija extends ChangeNotifier {
  Sesija(this.api, this.uredjaj, {DateTime Function()? sat}) : _sat = sat ?? DateTime.now {
    api.opozvano = _opozvano;
  }

  /// Koliko aplikacija sme da bude u pozadini pre zaključavanja.
  static const pauza = Duration(minutes: 2);

  final Api api;
  final Uredjaj uredjaj;
  final DateTime Function() _sat;
  Faza faza = Faza.pokretanje;
  Mapa? ja;
  String razlog = '';
  DateTime? _uPozadini;

  void _na(Faza f, [String poruka = '']) {
    faza = f;
    razlog = poruka;
    notifyListeners();
  }

  Future<void> pokreni() async {
    final adresa = await uredjaj.citaj('adresa');
    api.uredjaj = await uredjaj.citaj('uredjaj');
    if (adresa == null || api.uredjaj == null) return _na(Faza.kod);
    api.adresa = Uri.parse(adresa);
    api.prijava = await uredjaj.citaj('prijava');
    if (api.prijava == null) return _na(Faza.prijava);
    if (!await uredjaj.imaZakljucavanje()) return odjavi('Uključite zaključavanje ekrana telefona da ne biste stalno upisivali lozinku.');
    _na(Faza.zakljucano);
  }

  Future<void> registruj(String adresa, String naziv, String kod) async {
    api.adresa = adresaServera(adresa);
    api.uredjaj = null;
    api.prijava = null;
    final d = await api.zovi('/registracija', {'kod': kod.trim(), 'naziv': naziv.trim(), 'sistem': 'Android (aplikacija)'}) as Mapa;
    api.uredjaj = d['token_uredjaja'] as String;
    await uredjaj.pisi('adresa', api.adresa.toString());
    await uredjaj.pisi('uredjaj', api.uredjaj);
    _na(Faza.prijava, 'Uređaj „${d['naziv']}“ je odobren. Prijavite se.');
  }

  Future<void> prijavi(String ime, String lozinka) async {
    api.prijava = null;
    final d = await api.zovi('/prijava', {'korisnicko_ime': ime.trim(), 'lozinka': lozinka}) as Mapa;
    api.prijava = d['token'] as String;
    // bez zaključavanja ekrana na telefonu prijava se ne čuva
    if (await uredjaj.imaZakljucavanje()) await uredjaj.pisi('prijava', api.prijava);
    await _udji();
  }

  Future<void> _udji() async {
    final d = await api.zovi('/ja') as Mapa;
    ja = d;
    final trebaProdavac = (d['prodavci'] as List).isNotEmpty && ((d['prodavac'] as String?) ?? '').isEmpty;
    _na(trebaProdavac ? Faza.prodavac : Faza.rad);
  }

  Future<void> izaberiProdavca(String ime) async {
    await api.zovi('/prodavac', {'ime': ime});
    ja!['prodavac'] = ime;
    _na(Faza.rad);
  }

  void promeniProdavca() => _na(Faza.prodavac);

  /// Otključavanje otiskom, licem ili PIN-om telefona.
  Future<void> otkljucaj() async {
    if (!await uredjaj.otkljucaj()) return;
    _uPozadini = null;
    if (ja == null) {
      await _udji();
    } else {
      _na((ja!['prodavci'] as List).isNotEmpty && ((ja!['prodavac'] as String?) ?? '').isEmpty ? Faza.prodavac : Faza.rad);
      if (faza == Faza.rad) otkljucavanja.value++;
    }
  }

  /// Dok je telefon bio zaključan rokovi su možda istekli, pa ekrani na ovo ponovo čitaju podatke.
  final otkljucavanja = ValueNotifier(0);

  void uPozadinu() => _uPozadini ??= _sat();

  Future<void> izPozadine() async {
    final od = _uPozadini;
    _uPozadini = null;
    if (od == null || (faza != Faza.rad && faza != Faza.prodavac)) return;
    if (_sat().difference(od) < pauza) return;
    if (await uredjaj.imaZakljucavanje()) {
      _na(Faza.zakljucano);
    } else {
      await odjavi('Prijavite se ponovo.');
    }
  }

  Future<void> odjavi([String poruka = '']) async {
    final odjava = api.prijava == null ? null : api.zovi('/odjava', <String, dynamic>{});
    api.prijava = null; // ekran se sklanja odmah, ne čeka se mreža
    ja = null;
    _na(Faza.prijava, poruka);
    await uredjaj.pisi('prijava', null);
    try {
      await odjava;
    } on Greska {
      // bez veze: prijava na serveru sama ističe
    }
  }

  void _opozvano(Greska g) {
    ja = null;
    api.prijava = null;
    uredjaj.pisi('prijava', null);
    if (g.vrsta == 'DeviceRevoked') {
      api.uredjaj = null;
      uredjaj.pisi('uredjaj', null);
      _na(Faza.kod, g.poruka);
    } else {
      _na(Faza.prijava, 'Prijava je istekla. Prijavite se ponovo.');
    }
  }
}
