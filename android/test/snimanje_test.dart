import 'dart:io';
import 'dart:typed_data';

import 'package:dnevnik_reklamacija/snimanje.dart';
import 'package:flutter_test/flutter_test.dart';

/// Broj iz glavnog spiska EXIF podataka, ili null.
int? broj(Uint8List t, int oznaka) {
  final v = ByteData.sublistView(t), red = t[0] == 0x49 ? Endian.little : Endian.big, ifd = v.getUint32(4, red);
  for (var e = ifd + 2, n = v.getUint16(ifd, red); n > 0; n--, e += 12) {
    if (v.getUint16(e, red) == oznaka) return v.getUint16(e + 2, red) == 3 ? v.getUint16(e + 8, red) : v.getUint32(e + 8, red);
  }
  return null;
}

void main() {
  for (final naziv in ['a.jpg', 'a.heic']) {
    test('podaci o snimanju ostaju: $naziv', () {
      final original = File('test/slike/$naziv').readAsBytesSync();
      final mala = Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xD9]);
      final nova = saPodacimaOSnimanju(mala, original);
      final p = podaciOSnimanju(nova)!;
      expect(nova.sublist(0, 4), [0xFF, 0xD8, 0xFF, 0xE1]);
      expect(nova.sublist(nova.length - 2), [0xFF, 0xD9]);
      expect((nova[4] << 8) + nova[5], p.length + 8);
      expect(broj(p, 0x0112), 1); // slika je već uspravna
      expect(broj(p, 0x8825), isNotNull); // mesto
      final tekst = String.fromCharCodes(p);
      for (final deo in ['Telefon 1', '2026:12:28 10:00:00']) {
        expect(tekst, contains(deo));
      }
    });
  }

  test('slika bez podataka ili sa oštećenim podacima ostaje ispravna', () {
    final mala = Uint8List.fromList([0xFF, 0xD8, 0xFF, 0xD9]);
    expect(saPodacimaOSnimanju(mala, mala), mala);
    final losa = Uint8List.fromList([...'Exif\x00\x00II*\x00'.codeUnits, 0xF0, 0xFF, 0xFF, 0x7F, 0, 0, 0, 0]);
    expect(saPodacimaOSnimanju(mala, losa), mala);
  });
}
