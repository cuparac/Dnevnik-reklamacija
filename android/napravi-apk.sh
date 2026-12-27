#!/bin/zsh
# Potpisani APK za telefone (ADR-054). Pokreće ga vlasnik: zsh android/napravi-apk.sh
# Ključ je van projekta. Lozinku traže Google i Java alati; ona se nigde ne čuva i ne ispisuje.
set -e
koren="${0:A:h}"
kljuc="${DNEVNIK_KLJUC:-$HOME/DnevnikKljuc/dnevnik-android.p12}"
source "$koren/../alati-android/okruzenje.sh"
alati="$ANDROID_HOME/build-tools/36.0.0"
cd "$koren"

if [[ ! -e "$kljuc" ]]; then
  echo "Pravi se ključ za potpis: $kljuc"
  echo "Smislite lozinku (najmanje 12 znakova) i sačuvajte je. Bez ključa i lozinke nema nadogradnje aplikacije."
  echo "Dok kucate, slova se ne vide. Lozinka se traži dva puta."
  mkdir -p -m 700 "${kljuc:h}"
  keytool -genkeypair -storetype PKCS12 -keystore "$kljuc" -alias dnevnik -keyalg RSA -keysize 4096 \
    -validity 12000 -dname "CN=Dnevnik reklamacija, O=MJ, C=RS"
  chmod 600 "$kljuc"
fi

verzija=$(sed -n 's/^version: *\([0-9.]*\).*/\1/p' pubspec.yaml)
izlaz="$koren/../dist/DnevnikReklamacija-Android-$verzija.apk"
echo "Pravi se aplikacija $verzija (oko minut)…"
flutter build apk --release --target-platform android-arm,android-arm64
mkdir -p "${izlaz:h}"
rm -f "$izlaz"
greska=$(mktemp); trap 'rm -f "$greska"' EXIT
echo "Upišite lozinku ključa:"
"$alati/apksigner" sign --ks "$kljuc" --ks-key-alias dnevnik --out "$izlaz" build/app/outputs/flutter-apk/app-release.apk 2>"$greska" || {
  rm -f "$izlaz"
  if grep -q "password was incorrect" "$greska"; then echo "GREŠKA: pogrešna lozinka ključa. Pokrenite komandu ponovo."
  else cat "$greska"; echo "GREŠKA: APK nije potpisan."; fi
  exit 1
}
rm -f "$izlaz.idsig"
if "$alati/apksigner" verify --print-certs "$izlaz" | grep -q "CN=Android Debug"; then
  rm -f "$izlaz"; echo "GREŠKA: APK nije potpisan vašim ključem."; exit 1
fi
(cd android && ./gradlew --stop >/dev/null 2>&1) || true
echo "GOTOVO: ${izlaz:A}"
echo "Sačuvajte kopiju foldera ${kljuc:h} na USB-u, a lozinku na drugom mestu."
