import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:image_picker/image_picker.dart';
import 'package:local_auth/local_auth.dart';

import 'snimanje.dart';

/// Šta aplikaciji treba od telefona. Izdvojeno da bi se ekrani testirali bez telefona.
abstract class Uredjaj {
  Future<String?> citaj(String kljuc);
  Future<void> pisi(String kljuc, String? vrednost);

  /// Da li telefon ima zaključavanje ekrana (otisak, lice, PIN ili šaru).
  Future<bool> imaZakljucavanje();
  Future<bool> otkljucaj();

  /// Slike smanjene na [px] po dužoj strani, kao JPEG, i koliko izabranih je izostavljeno jer ih je više od [najvise].
  Future<(List<Uint8List>, int)> slikaj({required bool kamera, required int px, required int najvise});

  /// Strane PDF-a kao slike; dokument ne napušta aplikaciju.
  Future<List<Uint8List>> straneDokumenta(Uint8List pdf);
}

class PraviUredjaj implements Uredjaj {
  static const _sef = FlutterSecureStorage();
  static const _kanal = MethodChannel('dnevnik/dokument');
  final _brava = LocalAuthentication();
  final _slike = ImagePicker();

  @override
  Future<String?> citaj(String kljuc) async {
    try {
      return await _sef.read(key: kljuc);
    } on PlatformException {
      return null; // sef je nečitljiv (npr. promenjeno zaključavanje telefona) – uređaj se ponovo odobrava
    }
  }

  @override
  Future<void> pisi(String kljuc, String? vrednost) => _sef.write(key: kljuc, value: vrednost);

  @override
  Future<bool> imaZakljucavanje() async {
    try {
      return await _brava.isDeviceSupported();
    } on PlatformException {
      return false;
    }
  }

  @override
  Future<bool> otkljucaj() async {
    try {
      return await _brava.authenticate(localizedReason: 'Otključajte Dnevnik reklamacija');
    } on Exception {
      return false;
    }
  }

  @override
  Future<(List<Uint8List>, int)> slikaj({required bool kamera, required int px, required int najvise}) async {
    final izabrane = kamera ? [?await _slike.pickImage(source: ImageSource.camera)] : await _slike.pickMultiImage();
    final out = <Uint8List>[];
    for (final s in izabrane) {
      // telefon sliku smanji, okrene i ponovo zapiše, a fajl obriše; mesto, vreme i telefon se prenose iz originala
      final original = await s.readAsBytes();
      final b = await _kanal.invokeMethod<Uint8List>('slika', {'putanja': s.path, 'px': px, 'zadrzi': out.length < najvise});
      if (b != null) out.add(saPodacimaOSnimanju(b, original));
    }
    return (out, izabrane.length - out.length);
  }

  @override
  Future<List<Uint8List>> straneDokumenta(Uint8List pdf) async =>
      (await _kanal.invokeListMethod<Uint8List>('strane', pdf)) ?? const [];
}
