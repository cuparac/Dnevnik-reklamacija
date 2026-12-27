# Dnevnik reklamacija – aplikacija za Android

Radi sa serverom iz ovog repozitorijuma (ADR-048 i ADR-054), preko iste adrese kao rad u pregledaču.

```
source ../alati-android/okruzenje.sh
flutter analyze
flutter test
flutter build apk --release --target-platform android-arm,android-arm64
```

Komande se pokreću iz ovog foldera; `alati-android` (Flutter, Android SDK, Java) nije u repozitorijumu.

Bez `android/key.properties` (ključ vlasnika, nikad u repozitorijumu) nastaje samo probni APK, koji se ne deli.
