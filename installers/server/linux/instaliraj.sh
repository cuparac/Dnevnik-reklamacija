#!/bin/sh
# Instalacija servera Dnevnika reklamacija na Linux-u (Docker Compose, ADR-030).
# Pokreće se jednom, iz foldera paketa, kao root ili korisnik sa sudo pravima:
#   sudo ./instaliraj.sh
# Bez pitanja (npr. za proveru): DNEVNIK_ADRESE="server.firma.rs 192.168.1.10" DNEVNIK_BEZ_VLASNIKA=1
set -eu
cd "$(dirname "$0")"

greska() { echo "GREŠKA: $*" >&2; exit 1; }

docker compose version >/dev/null 2>&1 || greska "Docker sa „docker compose“ nije instaliran (https://docs.docker.com/engine/install/)."
[ "$(id -u)" = "0" ] || greska "Pokrenite kao root: sudo ./instaliraj.sh"

if [ -f .env ]; then
    echo "Podešavanja (.env) već postoje – lozinke se ne menjaju."
else
    nasumicno() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
    umask 077
    {
        echo "# Lozinke baze – napravio instaliraj.sh; čuvajte ovaj fajl (bez njega se server ne može pokrenuti)."
        echo "PG_LOZINKA=$(nasumicno)"
        echo "APP_LOZINKA=$(nasumicno)"
        echo "DNEVNIK_PORT=8443"
    } > .env
    umask 022
    echo "Napravljena su podešavanja sa nasumičnim lozinkama: .env (samo za root)."
fi

mkdir -p podaci/kljuc podaci/sertifikati podaci/kopije
chown -R 10001:10001 podaci
chmod 700 podaci podaci/kljuc podaci/sertifikati podaci/kopije

echo "Pravljenje slike servera (prvi put traje nekoliko minuta)…"
docker compose build

if [ ! -f podaci/kljuc/prilozi.kljuc ]; then
    docker compose run --rm --no-deps server dnevnik-server kljuc-priloga
fi

if [ ! -f podaci/sertifikati/server.crt ]; then
    adrese="${DNEVNIK_ADRESE:-}"
    if [ -z "$adrese" ]; then
        predlog="$(hostname) $(hostname -I 2>/dev/null | awk '{print $1}')"
        echo
        echo "Adrese pod kojima računari pristupaju serveru (ime računara, domen, IP), razdvojene razmakom."
        printf "Adrese [%s]: " "$predlog"
        read -r adrese
        [ -n "$adrese" ] || adrese="$predlog"
    fi
    imena=""
    for a in $adrese; do imena="$imena --ime $a"; done
    # shellcheck disable=SC2086
    docker compose run --rm --no-deps server dnevnik-server sertifikat $imena
fi

docker compose up -d
echo "Čekam da server proradi…"
i=0
until docker compose exec -T server python -c "import ssl,urllib.request as u;c=ssl.create_default_context(cafile='/podaci/sertifikati/ca.crt');c.check_hostname=False;u.urlopen('https://127.0.0.1:8443/api/v1/zdravlje',context=c,timeout=3)" >/dev/null 2>&1; do
    i=$((i + 1))
    [ "$i" -lt 60 ] || { docker compose logs --tail 50 server; greska "Server se nije pokrenuo (log je iznad)."; }
    sleep 2
done
echo "Server radi."

if [ -z "${DNEVNIK_BEZ_VLASNIKA:-}" ]; then
    echo
    echo "Nalog vlasnika platforme (ako već postoji, komanda to javlja i ništa ne menja):"
    docker compose exec server dnevnik-server vlasnik || true
fi

echo
docker compose exec -T server dnevnik-server sertifikat --otisak
cat <<'KRAJ'

Gotovo. Sledeće (detaljno u UPUTSTVO-SERVER.txt):
  * na računarima u programu: Podešavanja → Server, adresa https://<adresa servera>:8443,
    pa uporedite otisak sertifikata sa otiskom iznad;
  * ODMAH sačuvajte van ovog računara: .env, podaci/kljuc/prilozi.kljuc i podaci/sertifikati/ca.key
    (bez ključa priloga se prilozi iz rezervnih kopija ne mogu pročitati);
  * rezervne kopije baze su u podaci/kopije – redovno ih prenosite van ovog računara;
  * nove verzije sa GitHub izdanja: sudo ./nadogradi.sh (ili svake noći: sudo ./nadogradi.sh --automatski 03:00).
KRAJ
