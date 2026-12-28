import 'dart:typed_data';

const _velicine = [0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8];

/// Mesto, vreme, telefon i ostali podaci o snimanju (EXIF) iz JPEG, HEIC, PNG ili WEBP slike, za već uspravljenu sliku:
/// položaj postaje 1, a umanjeni prikaz se izostavlja. Isto rade photos.py i aplikacija.js (ADR-062).
Uint8List? podaciOSnimanju(Uint8List b) {
  bool jeste(int i, String tekst) {
    if (i + tekst.length > b.length) return false;
    for (var n = 0; n < tekst.length; n++) {
      if (b[i + n] != tekst.codeUnitAt(n)) return false;
    }
    return true;
  }

  bool zaglavlje(int i) => jeste(i, 'II*\x00') || jeste(i, 'MM\x00*');
  var start = -1;
  for (var i = 0; i + 14 < b.length && start < 0; i++) {
    if (b[i] != 0x45 && b[i] != 0x65) continue;
    if (jeste(i, 'Exif\x00\x00') && zaglavlje(i + 6)) {
      start = i + 6;
    } else if (jeste(i, 'eXIf') && zaglavlje(i + 4)) {
      start = i + 4;
    } else if (jeste(i, 'EXIF') && zaglavlje(i + 8)) {
      start = i + 8;
    }
  }
  if (start < 0) return null;
  try {
    final t = Uint8List.fromList(b.sublist(start, start + 65536 < b.length ? start + 65536 : b.length));
    final v = ByteData.sublistView(t);
    final red = t[0] == 0x49 ? Endian.little : Endian.big;
    final prvi = v.getUint32(4, red);
    final redom = [prvi], vidjeni = <int>{};
    var kraj = 8;
    while (redom.isNotEmpty) {
      final ifd = redom.removeLast();
      if (!vidjeni.add(ifd)) continue;
      final posle = ifd + 2 + v.getUint16(ifd, red) * 12;
      for (var e = ifd + 2; e < posle; e += 12) {
        final oznaka = v.getUint16(e, red), vrsta = v.getUint16(e + 2, red), vrednost = v.getUint32(e + 8, red);
        final duzina = v.getUint32(e + 4, red) * (vrsta < _velicine.length ? _velicine[vrsta] : 0);
        if (duzina > 4 && vrednost + duzina <= t.length && vrednost + duzina > kraj) kraj = vrednost + duzina;
        if (oznaka == 0x0112 && vrsta == 3 && ifd == prvi) {
          v.setUint16(e + 8, 1, red);
        } else if (const [0x8769, 0x8825, 0xA005].contains(oznaka) && vrednost < t.length) {
          redom.add(vrednost);
        }
      }
      v.setUint32(posle, 0, red);
      if (posle + 4 > kraj) kraj = posle + 4;
    }
    return kraj <= 65000 ? t.sublist(0, kraj) : null;
  } on RangeError {
    return null;
  }
}

/// Smanjena JPEG slika sa podacima o snimanju iz originala.
Uint8List saPodacimaOSnimanju(Uint8List jpeg, Uint8List original) {
  final p = podaciOSnimanju(original);
  if (p == null) return jpeg;
  final n = p.length + 8;
  return (BytesBuilder(copy: false)
        ..add(jpeg.sublist(0, 2))
        ..add([0xFF, 0xE1, n >> 8, n & 255, ...'Exif\x00\x00'.codeUnits])
        ..add(p)
        ..add(jpeg.sublist(2)))
      .takeBytes();
}
