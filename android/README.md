# Dnevnik reklamacija – aplikacija za Android

Radi sa serverom iz ovog repozitorijuma (ADR-048 i ADR-054), preko iste adrese kao rad u pregledaču.

```
source ../alati-android/okruzenje.sh
flutter analyze
flutter test
flutter build apk --release --target-platform android-arm,android-arm64
```

Komande se pokreću iz ovog foldera; `alati-android` (Flutter, Android SDK, Java) nije u repozitorijumu.

`flutter build apk` daje samo probni APK, koji se ne deli. APK za telefone pravi vlasnik:

```
zsh android/napravi-apk.sh
```

Prvi put nastaje ključ u `~/DnevnikKljuc` (van projekta). Lozinka se upisuje svaki put i nigde se ne čuva. Pre svake nove
verzije povećati `version` u `pubspec.yaml` (i broj posle `+`), inače telefon ne prihvata nadogradnju.
