#!/bin/sh
# Nadogradnja servera Dnevnika reklamacija sa GitHub izdanja (ADR-037). Iz foldera servera:
#   sudo ./nadogradi.sh                       – proveri i (uz potvrdu) nadogradi sada
#   sudo ./nadogradi.sh --proveri             – samo proveri da li postoji novija verzija
#   sudo ./nadogradi.sh --da                  – nadogradi bez pitanja (koristi ga noćni zadatak)
#   sudo ./nadogradi.sh --automatski 03:00    – automatska nadogradnja svake noći u 03:00
#   sudo ./nadogradi.sh --automatski iskljuci – isključuje automatsku nadogradnju
#   sudo ./nadogradi.sh --stanje              – automatika, poslednja nadogradnja
# Proveru izdanja i preuzimanje radi kontejner servera (izdanje iz GitHub CI-ja, veličina i SHA-256);
# ova skripta pravi kopiju baze, menja fajlove (.env i podaci ostaju), gradi sliku, pokreće server i
# proverava ga – ako server ne proradi, vraća prethodnu verziju.
set -eu
cd "$(dirname "$0")"
DIR="$(pwd)"
NOVO="podaci/nadogradnja"
STARO=".prethodna"
ZAKLJUCAN="podaci/.nadogradnja-u-toku"
DNEVNIK="podaci/nadogradnja.log"
JEDINICA="dnevnik-nadogradnja"
SYSTEMD="${DNEVNIK_SYSTEMD:-/etc/systemd/system}"
SLIKA="dnevnik-server"

greska() { echo "GREŠKA: $*" >&2; exit 1; }
poruka() { echo "$(date '+%d.%m.%Y %H:%M:%S')  $*" | tee -a "$DNEVNIK"; }
# pokreni <komanda…>: ispis ide na ekran i u log; vraća izlazni kod same komande
pokreni() {
    izlaz="$(mktemp)"
    set +e
    "$@" >"$izlaz" 2>&1
    k=$?
    set -e
    tee -a "$DNEVNIK" <"$izlaz"
    rm -f "$izlaz"
    return "$k"
}

[ "$(id -u)" = "0" ] || greska "Pokrenite kao root: sudo ./nadogradi.sh"
[ -f .env ] && [ -d podaci ] || greska "Ovo nije folder instaliranog servera (nema .env i podaci) – pokrenite iz foldera servera."
docker compose version >/dev/null 2>&1 || greska "Docker sa „docker compose“ nije dostupan."

# ------------------------------------------------------------------ automatika (systemd tajmer)
automatski() {
    if [ "$1" != "iskljuci" ]; then
        echo "$1" | grep -Eq '^([01][0-9]|2[0-3]):[0-5][0-9]$' || greska "Vreme upišite kao SS:MM (npr. 03:00) ili „iskljuci“."
    fi
    command -v systemctl >/dev/null 2>&1 || greska "Automatska nadogradnja traži systemd (Ubuntu Server ga ima)."
    if [ "$1" = "iskljuci" ]; then
        systemctl disable --now "$JEDINICA.timer" >/dev/null 2>&1 || true
        rm -f "$SYSTEMD/$JEDINICA.timer" "$SYSTEMD/$JEDINICA.service"
        systemctl daemon-reload
        echo "Automatska nadogradnja je isključena."
        return 0
    fi
    cat > "$SYSTEMD/$JEDINICA.service" <<KRAJ
[Unit]
Description=Dnevnik reklamacija – nadogradnja servera (ADR-037)
After=docker.service network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=$DIR/nadogradi.sh --da
KRAJ
    cat > "$SYSTEMD/$JEDINICA.timer" <<KRAJ
[Unit]
Description=Dnevnik reklamacija – noćna nadogradnja servera

[Timer]
OnCalendar=*-*-* $1:00
Persistent=true

[Install]
WantedBy=timers.target
KRAJ
    systemctl daemon-reload
    systemctl enable --now "$JEDINICA.timer" >/dev/null
    echo "Automatska nadogradnja je uključena: svaki dan u $1 (ako postoji novija verzija)."
    echo "Ishod: $DIR/$DNEVNIK   Isključivanje: sudo ./nadogradi.sh --automatski iskljuci"
}

stanje() {
    echo "Verzija: $(cat VERZIJA.txt 2>/dev/null || echo nepoznata)"
    if command -v systemctl >/dev/null 2>&1 && systemctl is-enabled "$JEDINICA.timer" >/dev/null 2>&1; then
        echo "Automatska nadogradnja: uključena"
        systemctl list-timers "$JEDINICA.timer" --no-pager 2>/dev/null | sed -n 2p || true
    else
        echo "Automatska nadogradnja: isključena"
    fi
    if [ -f "$DNEVNIK" ]; then
        echo "Poslednji zapisi ($DNEVNIK):"
        tail -n 5 "$DNEVNIK"
    fi
}

# ------------------------------------------------------------------ provera zdravlja servera
zdrav() {
    i=0
    until docker compose exec -T server python -c "import ssl,urllib.request as u;c=ssl.create_default_context(cafile='/podaci/sertifikati/ca.crt');c.check_hostname=False;u.urlopen('https://127.0.0.1:8443/api/v1/zdravlje',context=c,timeout=3)" >/dev/null 2>&1; do
        i=$((i + 1))
        [ "$i" -lt "${DNEVNIK_CEKANJE:-60}" ] || return 1
        sleep 2
    done
    return 0
}

# ------------------------------------------------------------------ vraćanje prethodne verzije
vrati_prethodnu() {
    poruka "Vraćam prethodnu verziju…"
    for f in "$STARO"/*; do
        [ -e "$f" ] || continue
        ime="$(basename "$f")"
        rm -rf "./$ime"
        cp -a "$f" "./$ime"
    done
    docker image tag "$SLIKA:prethodna" "$SLIKA:lokalno" 2>/dev/null || true
    pokreni docker compose up -d || true
    if zdrav; then
        poruka "Prethodna verzija radi. Nadogradnja NIJE urađena – pošaljite vlasniku programa log iznad i ovaj fajl: $DNEVNIK"
    else
        poruka "Ni prethodna verzija se ne pokreće. Ako je šema baze već nadograđena, vratite kopiju pre nadogradnje (UPUTSTVO-SERVER §7): sudo docker compose run --rm server dnevnik-server vrati /podaci/kopije/<kopija>"
    fi
}

case "${1:-}" in
    --automatski) [ -n "${2:-}" ] || greska "Navedite vreme (npr. 03:00) ili „iskljuci“."; automatski "$2"; exit 0 ;;
    --stanje) stanje; exit 0 ;;
    ""|--da|--proveri) ;;
    *) greska "Nepoznata opcija: $1 (pogledajte početak ove skripte)" ;;
esac

# jedna nadogradnja u isto vreme (ručna i noćna)
# shortcut: posle nestanka struje isti broj procesa može da ima neki drugi program; tada važi poruka o brisanju foldera
if [ -f "$ZAKLJUCAN/proces" ] && ! kill -0 "$(cat "$ZAKLJUCAN/proces")" 2>/dev/null; then
    rm -rf "$ZAKLJUCAN"  # prekinuta nadogradnja (npr. nestanak struje)
fi
mkdir "$ZAKLJUCAN" 2>/dev/null || greska "Nadogradnja je već u toku (ako nije: obrišite folder $ZAKLJUCAN)."
trap 'rm -rf "$ZAKLJUCAN"' EXIT
echo $$ > "$ZAKLJUCAN/proces"
trap 'exit 1' INT TERM

if [ "${1:-}" = "--proveri" ]; then
    docker compose run --rm --no-deps -T server dnevnik-server nadogradnja || [ $? -eq 3 ]
    exit 0
fi

rm -rf "$NOVO"
mkdir -p "$NOVO"
chown 10001:10001 "$NOVO"
poruka "Provera nove verzije servera (GitHub izdanja)…"
kod=0
# 0 – preuzeto i provereno, 3 – nema novije verzije, ostalo – greška
pokreni docker compose run --rm --no-deps -T server dnevnik-server nadogradnja --preuzmi /podaci/nadogradnja || kod=$?
if [ "$kod" = "3" ]; then
    rm -rf "$NOVO"
    exit 0
fi
[ "$kod" = "0" ] && [ -f "$NOVO/NOVA-VERZIJA.txt" ] && [ -f "$NOVO/DnevnikServer/compose.yaml" ] || { rm -rf "$NOVO"; greska "Nova verzija nije preuzeta (razlog je iznad; ništa nije promenjeno)."; }
NOVA="$(cat "$NOVO/NOVA-VERZIJA.txt")"

if [ "${1:-}" != "--da" ]; then
    printf "Nadograditi server na verziju %s? Server neće raditi oko minut. [d/N] " "$NOVA"
    read -r odgovor || odgovor=""
    case "$odgovor" in d|D|da|DA|Da) ;; *) rm -rf "$NOVO"; echo "Nadogradnja je otkazana."; exit 0 ;; esac
fi

poruka "Rezervna kopija baze pre nadogradnje…"
pokreni docker compose run --rm -T server dnevnik-server kopija || { rm -rf "$NOVO"; greska "Rezervna kopija nije napravljena – nadogradnja NIJE urađena (ništa nije promenjeno)."; }

poruka "Čuvam trenutnu verziju (za vraćanje)…"
rm -rf "$STARO"
mkdir "$STARO"
for f in "$NOVO"/DnevnikServer/*; do
    ime="$(basename "$f")"
    [ -e "./$ime" ] && cp -a "./$ime" "$STARO/$ime"
done
docker image tag "$SLIKA:lokalno" "$SLIKA:prethodna" 2>/dev/null || true

poruka "Postavljam verziju $NOVA (.env i podaci se ne diraju)…"
for f in "$NOVO"/DnevnikServer/*; do
    ime="$(basename "$f")"
    case "$ime" in .env|podaci) continue ;; esac
    # novi fajl pod privremenim imenom, pa zamena preimenovanjem (i ova skripta – ona koja radi ostaje čitljiva)
    rm -rf "./$ime.novo"
    cp -a "$f" "./$ime.novo"
    rm -rf "./$ime.staro"
    [ -e "./$ime" ] && mv "./$ime" "./$ime.staro"
    mv "./$ime.novo" "./$ime"
    rm -rf "./$ime.staro"
done
rm -rf "$NOVO"

poruka "Pravljenje nove slike servera…"
if ! pokreni docker compose build || ! pokreni docker compose up -d; then
    poruka "Nova slika nije napravljena ili server nije pokrenut."
    vrati_prethodnu
    exit 1
fi
if ! zdrav; then
    docker compose logs --tail 50 server 2>&1 | tee -a "$DNEVNIK" || true
    poruka "Nova verzija se nije pokrenula."
    vrati_prethodnu
    exit 1
fi
if grep -q '^COMPOSE_PROFILES=telefon' .env; then  # novi Caddyfile se čita tek u novom kontejneru
    pokreni docker compose up -d --no-deps --force-recreate telefon || poruka "Pristup sa telefona se nije pokrenuo: sudo docker compose logs telefon"
fi
poruka "Server je nadograđen na verziju $NOVA i radi."
