import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:math';
import 'dart:typed_data';

import 'package:flutter/foundation.dart';

typedef Mapa = Map<String, dynamic>;

/// Poruka za korisnika; [vrsta] je tip greške sa servera ili „veza“.
class Greska implements Exception {
  Greska(this.poruka, [this.vrsta = '']);
  final String poruka;
  final String vrsta;

  bool get obradjena => vrsta == 'SessionExpired' || vrsta == 'DeviceRevoked';

  @override
  String toString() => poruka;
}

/// Samo HTTPS. Nešifrovana veza je moguća jedino u razvojnoj verziji, ka probnom serveru na računaru programera.
Uri adresaServera(String uneto) {
  var t = uneto.trim();
  if (!t.contains('://')) t = 'https://$t';
  final u = Uri.tryParse(t);
  if (u == null || u.host.isEmpty || u.userInfo.isNotEmpty) {
    throw Greska('Adresa servera nije ispravna. Upišite je kao u poruci sa kodom.');
  }
  final proba = kDebugMode && u.scheme == 'http' && (u.host == '10.0.2.2' || u.host == '127.0.0.1');
  if (u.scheme != 'https' && !proba) throw Greska('Adresa servera mora da počinje sa https://');
  return Uri(scheme: u.scheme, host: u.host, port: u.hasPort ? u.port : null);
}

String novaOznaka() {
  final r = Random.secure();
  final b = List<int>.generate(16, (_) => r.nextInt(256));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  final h = b.map((x) => x.toRadixString(16).padLeft(2, '0')).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-${h.substring(12, 16)}-${h.substring(16, 20)}-${h.substring(20)}';
}

/// Pristup serveru: isti `/api/v1/telefon` kao veb, sa tokenima u zaglavlju umesto u kolačićima.
class Api {
  Api({HttpClient? klijent}) : _http = klijent ?? HttpClient() {
    _http.connectionTimeout = const Duration(seconds: 15);
    _http.userAgent = 'DnevnikReklamacija-Android';
  }

  final HttpClient _http;
  Uri? adresa;
  String? uredjaj;
  String? prijava;

  /// Poziva se kada prijava ili odobrenje uređaja više ne važi.
  void Function(Greska g)? opozvano;

  Future<(int, Uint8List)> _posalji(String putanja, Object? telo) async {
    final a = adresa;
    if (a == null) throw Greska('Uređaj nije povezan sa serverom.');
    final token = prijava;
    try {
      final z = await _http.openUrl(telo == null ? 'GET' : 'POST', a.replace(path: '/api/v1/telefon$putanja'));
      z.followRedirects = false; // tokeni ne smeju da odu na drugu adresu
      z.headers.set('X-Dnevnik-Telefon', '1');
      if (uredjaj != null) z.headers.set('X-Dnevnik-Uredjaj', uredjaj!);
      if (token != null) z.headers.set('Authorization', 'Bearer $token');
      if (telo != null) {
        final b = utf8.encode(jsonEncode(telo));
        z.headers.contentType = ContentType('application', 'json', charset: 'utf-8');
        z.contentLength = b.length;
        z.add(b);
      }
      final o = await z.close().timeout(const Duration(seconds: 90));
      final sve = BytesBuilder(copy: false);
      await o.forEach(sve.add).timeout(const Duration(seconds: 90));
      return (o.statusCode, sve.takeBytes());
    } on HandshakeException {
      throw Greska('Sertifikat servera nije ispravan. Proverite adresu; ako je tačna, javite administratoru.', 'veza');
    } on Greska {
      rethrow;
    } catch (_) {
      throw Greska('Nema veze sa serverom. Pokušajte ponovo kada bude interneta.', 'veza');
    }
  }

  Never _odbijeno(int status, Uint8List telo, String? token) {
    Mapa? d;
    try {
      d = jsonDecode(utf8.decode(telo)) as Mapa;
    } catch (_) {}
    if (d == null || status == 502 || status == 503 || status == 504) {
      throw Greska('Server trenutno ne radi ili adresa nije tačna. Pokušajte malo kasnije.', 'veza');
    }
    final g = Greska((d['greska'] as String?) ?? 'Proverite unete podatke.', (d['vrsta'] as String?) ?? '');
    // zakasneli odgovor ranije prijave ne sme da odjavi novu
    if (g.obradjena && token == prijava) opozvano?.call(g);
    throw g;
  }

  Future<dynamic> zovi(String putanja, [Object? telo]) async {
    final token = prijava;
    final (status, b) = await _posalji(putanja, telo);
    if (status != 200) _odbijeno(status, b, token);
    try {
      return jsonDecode(utf8.decode(b));
    } on FormatException {
      throw Greska('Na ovoj adresi nije server Dnevnika reklamacija.', 'veza');
    }
  }

  Future<Uint8List> fajl(String putanja) async {
    final token = prijava;
    final (status, b) = await _posalji(putanja, null);
    if (status != 200) _odbijeno(status, b, token);
    return b;
  }
}
