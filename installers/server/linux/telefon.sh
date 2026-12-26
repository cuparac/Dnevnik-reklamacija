#!/bin/sh
# Reklamacije na telefonu preko interneta (ADR-048). Iz foldera servera:
#   sudo ./telefon.sh ukljuci telefon.vasa-firma.rs   – uključuje (domen mora da pokazuje na ovu mrežu, port 443)
#   sudo ./telefon.sh stanje                          – da li je uključeno i da li radi
#   sudo ./telefon.sh iskljuci                        – isključuje; server i računari rade kao i pre
# Posle promene adresa u sertifikatu servera (dnevnik-server sertifikat) ponovo pokrenuti „ukljuci“.
set -eu
cd "$(dirname "$0")"

greska() { echo "GREŠKA: $*" >&2; exit 1; }

[ "$(id -u)" = "0" ] || greska "Pokrenite kao root: sudo ./telefon.sh"
[ -f .env ] && [ -f podaci/sertifikati/ca.crt ] || greska "Ovo nije folder instaliranog servera (nema .env ili sertifikata)."
docker compose version >/dev/null 2>&1 || greska "Docker sa „docker compose“ nije dostupan."

vrednost() { sed -n "s/^$1=//p" .env | tail -n 1; }
# podesi IME VREDNOST: menja jedan red u .env, ostalo (lozinke) ostaje; prazna vrednost briše red
podesi() {
    umask 077
    { grep -v "^$1=" .env || true; [ -z "$2" ] || echo "$1=$2"; } > .env.novo
    chown --reference=.env .env.novo
    chmod 600 .env.novo
    mv .env.novo .env
    umask 022
}

case "${1:-}" in
    ukljuci)
        domen="$(echo "${2:-}" | tr 'A-Z' 'a-z')"
        [ "$(printf '%s\n' "$domen" | wc -l)" -eq 1 ] && echo "$domen" | grep -Eq '^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$|^localhost$' \
            || greska "Upišite domen, bez https:// – npr. sudo ./telefon.sh ukljuci telefon.vasa-firma.rs"
        # ime iz sertifikata servera, za proveru veze Caddy → server
        ime="$(docker compose exec -T server python -c "
from cryptography import x509
c = x509.load_pem_x509_certificate(open('/podaci/sertifikati/server.crt', 'rb').read())
print(c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value[0].value)")" \
            || greska "Server ne radi – prvo: sudo docker compose up -d"
        podesi TELEFON_DOMEN "$domen"
        podesi TELEFON_SERVER_IME "$ime"
        podesi COMPOSE_PROFILES telefon
        docker compose up -d --no-deps server  # server prikazuje ovu adresu uz kod za telefon
        docker compose up -d --no-deps --force-recreate telefon || greska "Caddy se nije pokrenuo (razlog je iznad; najčešće je port 443 zauzet)."
        echo "Uključeno. Sertifikat za $domen stiže obično za manje od minuta (ako domen i port 443 vode do ovog servera)."
        echo "Provera sa telefona, preko mobilnog interneta: https://$domen"
        echo "Ako se ne otvara: sudo docker compose logs --tail 50 telefon"
        ;;
    iskljuci)
        docker compose --profile telefon rm --stop --force telefon >/dev/null
        podesi COMPOSE_PROFILES ""
        podesi TELEFON_DOMEN ""
        docker compose up -d --no-deps server
        echo "Pristup sa telefona je isključen. Zatvorite i port 443 na ruteru."
        ;;
    stanje)
        if [ "$(vrednost COMPOSE_PROFILES)" = "telefon" ]; then
            echo "Pristup sa telefona: uključen, https://$(vrednost TELEFON_DOMEN)"
            docker compose ps telefon
        else
            echo "Pristup sa telefona: isključen"
        fi
        ;;
    *) greska "Navedite: ukljuci <domen>, iskljuci ili stanje" ;;
esac
