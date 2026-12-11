# pyright: reportMissingImports=false
# (cryptography je u grupi „server“ – CI za desktop je ne instalira)
"""Izdanje programa za online nadogradnju (ADR-031, izmena 11.12.2026) – alat vlasnika i CI-ja.

Redovan način: izdanje potpisuje CI, tek kada vlasnik odobri posao „izdanje“ na GitHub-u
(okruženje ``izdanje`` sa obaveznim odobrenjem; ključ je tajna tog okruženja).

    # jednom: ključ za CI – ispiše tajnu za GitHub (okruženje „izdanje“, tajna IZDANJE_KLJUC)
    # i javni ključ za program (RELEASE_KEYS); ništa ne upisuje na disk
    uv run python installers/release/izdanje.py ci-kljuc

    # CI posle odobrenja: potpis ključem iz promenljive IZDANJE_KLJUC (bez lozinke)
    python installers/release/izdanje.py potpisi-ci IZDANJE.json

Ključ samo kod vlasnika (za kasnije – jači način, potpis na računaru vlasnika):

    # jednom: ključ za potpis (čuva se šifrovan lozinkom, sa kopijom van računara – NIKAD na GitHub)
    uv run --group server python installers/release/izdanje.py novi-kljuc ~/Documents/izdanja-kljuc.pem

    # CI posle izrade svih platformi: opis izdanja sa kontrolnim zbirovima ZIP-ova
    python installers/release/izdanje.py opis --verzija 0.2.0 --commit <sha> --folder dist --izlaz IZDANJE.json

    # vlasnik: potpis opisa preuzetog iz nacrta izdanja (pravi IZDANJE.json.sig pored njega)
    uv run --group server python installers/release/izdanje.py potpisi IZDANJE.json --kljuc ~/Documents/izdanja-kljuc.pem

    # provera potpisa ugrađenim ključevima (i zbirova ZIP-ova, ako je dat folder)
    uv run python installers/release/izdanje.py proveri IZDANJE.json [--zipovi dist]

Ključ je Ed25519; za šifrovanje fajla ključa koristi se ``cryptography`` (grupa „server“ – samo na
računaru vlasnika, ne ulazi u program). Program proverava potpis bez tog paketa.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from reklamacije.infrastructure import release  # noqa: E402
from reklamacije.infrastructure.security import ed25519  # noqa: E402
from reklamacije.infrastructure.update import UpdateError  # noqa: E402

MIN_PASSWORD = 12
ENV_CI_KEY = "IZDANJE_KLJUC"


def _crypto():  # type: ignore[no-untyped-def]
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519 as crypto_ed
    except ImportError:
        raise SystemExit("Potreban je paket cryptography: pokrenite sa „uv run --group server python …“.") from None
    return serialization, crypto_ed


def new_key(path: Path) -> int:
    serialization, crypto_ed = _crypto()
    if path.exists():
        print(f"Fajl {path} već postoji – ključ se ne prepisuje.")
        return 1
    p1 = getpass.getpass(f"Lozinka za ključ (najmanje {MIN_PASSWORD} znakova): ")
    if len(p1) < MIN_PASSWORD:
        print("Lozinka je prekratka.")
        return 1
    if p1 != getpass.getpass("Ponovite lozinku: "):
        print("Lozinke se ne poklapaju.")
        return 1
    seed = os.urandom(32)
    key = crypto_ed.Ed25519PrivateKey.from_private_bytes(seed)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.BestAvailableEncryption(p1.encode("utf-8")))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(pem)
    print(f"Ključ za potpis izdanja je napravljen: {path}\n"
          "ODMAH napravite kopiju (npr. USB u sefu) – bez ključa nova izdanja se ne mogu potpisati.\n"
          "Ne stavljajte ga na GitHub, u oblak bez šifrovanja ni u mejl.\n\n"
          f"Javni ključ (nije tajna – ugrađuje se u program, RELEASE_KEYS):\n{ed25519.public_key(seed).hex()}")
    return 0


def _load_seed(path: Path) -> bytes:
    serialization, crypto_ed = _crypto()
    password = getpass.getpass("Lozinka ključa za potpis: ").encode("utf-8")
    try:
        key = serialization.load_pem_private_key(path.read_bytes(), password=password)
    except (OSError, ValueError, TypeError) as exc:
        raise SystemExit("Ključ nije moguće otvoriti (pogrešna lozinka ili fajl).") from exc
    if not isinstance(key, crypto_ed.Ed25519PrivateKey):
        raise SystemExit("Fajl ne sadrži Ed25519 ključ.")
    return key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                             serialization.NoEncryption())


def ci_key() -> int:
    seed = os.urandom(32)
    print("Ključ za potpis izdanja u CI-ju je napravljen (nigde nije sačuvan).\n\n"
          "1) TAJNA – kopirajte je na GitHub: Settings → Environments → izdanje → Environment secrets →\n"
          f"   Add secret, ime {ENV_CI_KEY}, vrednost (jedan red):\n\n"
          f"{seed.hex()}\n\n"
          "   Ne šaljite je nikome i nigde je ne čuvajte; posle kopiranja zatvorite ovaj prozor.\n"
          "   U okruženju „izdanje“ mora biti uključeno „Required reviewers“ (vi) – inače CI objavljuje\n"
          "   izdanje bez vašeg odobrenja.\n\n"
          "2) JAVNI KLJUČ – nije tajna, pošaljite ga da se ugradi u program (RELEASE_KEYS):\n\n"
          f"{ed25519.public_key(seed).hex()}")
    return 0


def sign_ci(manifest_path: Path) -> int:
    raw = os.environ.get(ENV_CI_KEY, "").strip()
    try:
        seed = bytes.fromhex(raw)
    except ValueError:
        seed = b""
    if len(seed) != 32:
        print(f"Nema ključa za potpis: tajna {ENV_CI_KEY} nije postavljena u okruženju „izdanje“ "
              "(ili nije ispravna).")
        return 1
    data = manifest_path.read_bytes()
    try:
        m = release.parse_manifest(data)
    except UpdateError as exc:
        print(exc)
        return 1
    if ed25519.public_key(seed).hex() not in release.RELEASE_KEYS:
        print("Ključ iz CI-ja NIJE ugrađen u program (RELEASE_KEYS) – program ne bi prihvatio izdanje. "
              "Izdanje se ne potpisuje.")
        return 1
    manifest_path.with_name(release.SIGNATURE_NAME).write_text(release.sign_manifest(seed, data),
                                                               encoding="ascii")
    print("Izdanje je potpisano.\n" + _summary(m))
    return 0


def _summary(m: release.ReleaseManifest) -> str:
    lines = [f"Izdanje {m.tag} (commit {m.commit[:7] or '?'}, napravljeno {m.created})"]
    lines += [f"  {t:15} {p.name}  {p.size / 1048576:.1f} MB  sha256 {p.sha256[:16]}…" for t, p in m.packages.items()]
    return "\n".join(lines)


def sign(manifest_path: Path, key_path: Path) -> int:
    data = manifest_path.read_bytes()
    try:
        m = release.parse_manifest(data)
    except UpdateError as exc:
        print(exc)
        return 1
    print(_summary(m))
    seed = _load_seed(key_path)
    pub = ed25519.public_key(seed).hex()
    if pub not in release.RELEASE_KEYS:
        print("\nPAŽNJA: ovaj ključ NIJE ugrađen u program (RELEASE_KEYS) – program neće prihvatiti potpis.")
    if input("\nPotpisati ovo izdanje? Upišite POTPIŠI: ").strip() != "POTPIŠI":
        print("Potpis je otkazan.")
        return 1
    out = manifest_path.with_name(release.SIGNATURE_NAME)
    out.write_text(release.sign_manifest(seed, data), encoding="ascii")
    print(f"Potpis: {out}\nDodajte ga izdanju na GitHub-u (uz IZDANJE.json), pa objavite izdanje.")
    return 0


def describe(version: str, commit: str, folder: Path, out: Path) -> int:
    try:
        data = release.build_manifest(version, commit, folder)
    except UpdateError as exc:
        print(exc)
        return 1
    out.write_bytes(data)
    print(_summary(release.parse_manifest(data)))
    return 0


def check(manifest_path: Path, zips: Path | None) -> int:
    data = manifest_path.read_bytes()
    sig_path = manifest_path.with_name(release.SIGNATURE_NAME)
    try:
        m = release.verify_manifest(data, sig_path.read_text(encoding="ascii") if sig_path.exists() else "")
    except UpdateError as exc:
        print(exc)
        return 1
    print("Potpis je ispravan.\n" + _summary(m))
    bad = 0
    for target, p in m.packages.items() if zips else ():
        assert zips is not None
        f = zips / p.name
        ok = f.is_file() and f.stat().st_size == p.size and release.sha256_file(f) == p.sha256
        bad += not ok
        print(f"  {target:15} {'OK' if ok else 'NE POKLAPA SE / NEMA FAJLA'}")
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="izdanje", description="Izdanja programa (ADR-031)")
    sub = p.add_subparsers(dest="komanda", required=True)
    sub.add_parser("ci-kljuc")
    ci = sub.add_parser("potpisi-ci")
    ci.add_argument("opis", type=Path)
    k = sub.add_parser("novi-kljuc")
    k.add_argument("fajl", type=Path)
    o = sub.add_parser("opis")
    o.add_argument("--verzija", required=True)
    o.add_argument("--commit", default="")
    o.add_argument("--folder", type=Path, required=True)
    o.add_argument("--izlaz", type=Path, required=True)
    s = sub.add_parser("potpisi")
    s.add_argument("opis", type=Path)
    s.add_argument("--kljuc", type=Path, required=True)
    c = sub.add_parser("proveri")
    c.add_argument("opis", type=Path)
    c.add_argument("--zipovi", type=Path)
    a = p.parse_args(argv)
    if a.komanda == "ci-kljuc":
        return ci_key()
    if a.komanda == "potpisi-ci":
        return sign_ci(a.opis)
    if a.komanda == "novi-kljuc":
        return new_key(a.fajl)
    if a.komanda == "opis":
        return describe(a.verzija.removeprefix("v"), a.commit, a.folder, a.izlaz)
    if a.komanda == "potpisi":
        return sign(a.opis, a.kljuc)
    return check(a.opis, a.zipovi)


if __name__ == "__main__":
    sys.exit(main())
