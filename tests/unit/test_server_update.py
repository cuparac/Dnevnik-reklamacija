"""Nadogradnja servera sa GitHub izdanja (ADR-037): opis izdanja, provera, preuzimanje, raspakivanje i
skripta nadogradi.sh (lažni Docker, bez interneta)."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

from reklamacije import __version__
from reklamacije.infrastructure import online_update, release, server_update
from reklamacije.infrastructure.update import UpdateError
from unit.test_online_update import API, CI, FakeGitHub

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "installers" / "server" / "linux" / "nadogradi.sh"


def _bump(version: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    return f"{major}.{minor}.{patch + 1}"


def _server_tar(files: dict[str, bytes] | None = None, extra: list[tarfile.TarInfo] | None = None) -> bytes:
    files = files if files is not None else {
        f"DnevnikServer/{n}": b"x" for n in server_update.REQUIRED} | {"DnevnikServer/app/src/a.py": b"print(1)"}
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for info in extra or []:
            tar.addfile(info)
    return buf.getvalue()


def _publish(gh: FakeGitHub, tmp: Path, version: str, server_tar: bytes) -> None:
    folder = tmp / f"izdanje-{version}-{os.urandom(3).hex()}"
    folder.mkdir()
    files = {"DnevnikReklamacija-Windows-x64-Portable.zip": b"w" * 100, "DnevnikServer-Linux.tar.gz": server_tar,
             "DnevnikServer-Windows-x64.zip": b"s" * 50}
    for n, b in files.items():
        (folder / n).write_bytes(b)
    manifest = release.build_manifest(version, "abc", folder)
    base = f"https://github.com/x/y/releases/download/v{version}/"
    assets = [{"name": release.MANIFEST_NAME, "browser_download_url": base + release.MANIFEST_NAME,
               "size": len(manifest)}] + [{"name": n, "browser_download_url": base + n, "size": len(b)}
                                          for n, b in files.items()]
    gh.files[base + release.MANIFEST_NAME] = manifest
    for n, b in files.items():
        gh.files[base + n] = b
    gh.files[API] = json.dumps({"tag_name": f"v{version}", "assets": assets, "author": CI,
                                "published_at": "2026-12-14T03:00:00Z", "body": "Ispravke"}).encode()


def test_manifest_lists_server_packages_separately(tmp_path):
    """Paketi servera su u „server_paketi“ – stariji programi čitaju samo „paketi“ i ne odbijaju opis."""
    folder = tmp_path / "dist"
    folder.mkdir()
    for n in ("DnevnikReklamacija-Windows-x64-Portable.zip", "DnevnikServer-Linux.tar.gz",
              "DnevnikServer-Windows-x64.zip", "KONTROLNI-ZBIROVI.txt"):
        (folder / n).write_bytes(n.encode())
    data = json.loads(release.build_manifest("1.2.3", "c", folder))
    assert set(data["paketi"]) == {"Windows-x64"}
    assert set(data["server_paketi"]) == {"Linux", "Windows-x64"}
    m = release.parse_manifest(json.dumps(data).encode())
    assert m.server_packages["Linux"].name == "DnevnikServer-Linux.tar.gz"
    data["server_paketi"]["Linux"]["fajl"] = "../zlo.tar.gz"
    with pytest.raises(UpdateError):
        release.parse_manifest(json.dumps(data).encode())
    del data["server_paketi"]  # starija izdanja bez paketa servera
    assert release.parse_manifest(json.dumps(data).encode()).server_packages == {}


def test_prepare_downloads_checks_and_extracts(tmp_path):
    gh = FakeGitHub()
    new = _bump(__version__)
    _publish(gh, tmp_path, new, _server_tar())
    offer = server_update.prepare(tmp_path / "nadogradnja", opener=gh, api_url=API)
    assert offer is not None and offer.version == new
    dest = tmp_path / "nadogradnja"
    assert (dest / "DnevnikServer" / "compose.yaml").is_file() and (dest / "NOVA-VERZIJA.txt").read_text() == new + "\n"
    assert not (dest / "DnevnikServer-Linux.tar.gz").exists()  # arhiv se briše posle raspakivanja
    assert not any("Portable" in u for u in gh.requests)  # server preuzima samo svoj paket
    # ista verzija → nema nadogradnje
    gh2 = FakeGitHub()
    _publish(gh2, tmp_path, __version__, _server_tar())
    assert server_update.prepare(tmp_path / "n2", opener=gh2, api_url=API) is None


def test_changed_or_unsafe_package_is_rejected(tmp_path):
    gh = FakeGitHub()
    new = _bump(__version__)
    _publish(gh, tmp_path, new, _server_tar())
    url = f"https://github.com/x/y/releases/download/v{new}/DnevnikServer-Linux.tar.gz"
    gh.files[url] = bytes(len(gh.files[url]))  # ista veličina, drugi sadržaj
    with pytest.raises(UpdateError, match="ne poklapa"):
        server_update.prepare(tmp_path / "a", opener=gh, api_url=API)
    assert not (tmp_path / "a" / "DnevnikServer").exists()

    link = tarfile.TarInfo("DnevnikServer/app/veza")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    for bad, why in ((_server_tar({"DnevnikServer/../../zlo.sh": b"x"}), "nedozvoljenu"),
                     (_server_tar({"/etc/zlo": b"x"}), "nedozvoljenu"),
                     (_server_tar({"Drugo/compose.yaml": b"x"}), "nedozvoljenu"),
                     (_server_tar(extra=[link]), "nedozvoljenu"),
                     (_server_tar({"DnevnikServer/compose.yaml": b"x"}), "nije potpun"),
                     (b"nije arhiv", "oštećen")):
        pkg = tmp_path / "paket.tar.gz"
        pkg.write_bytes(bad)
        with pytest.raises(UpdateError, match=why):
            server_update.extract(pkg, tmp_path / "b")
        assert not (tmp_path / "b" / "DnevnikServer").exists()
    assert not (tmp_path.parent / "zlo.sh").exists()


def test_cli_exit_codes(monkeypatch, capsys):
    from reklamacije.apps.server import cli

    monkeypatch.setattr(server_update, "check", lambda *a, **k: None)
    assert cli.main(["nadogradnja"]) == server_update.NO_UPDATE
    assert "najnovijoj verziji" in capsys.readouterr().out

    def offline(*a, **k):  # noqa: ANN002, ANN003
        raise UpdateError(online_update.OFFLINE)

    monkeypatch.setattr(server_update, "check", offline)
    assert cli.main(["nadogradnja"]) == 1
    assert "NIJE moguća" in capsys.readouterr().out


# ---------------------------------------------------------------- nadogradi.sh sa lažnim Docker-om
FAKE_DOCKER = r"""#!/bin/sh
echo "docker $*" >> "$FAKE_LOG"
case "$*" in
  "compose version") exit 0 ;;
  *"dnevnik-server nadogradnja --preuzmi"*)
    case "$FAKE_MODE" in
      nema) echo "Server je na najnovijoj verziji (1.0.0)."; exit 3 ;;
      greska) echo "Nadogradnja NIJE moguća: mreža"; exit 1 ;;
    esac
    mkdir -p podaci/nadogradnja && cp -R "$FAKE_NOVO" podaci/nadogradnja/DnevnikServer
    echo "2.0.0" > podaci/nadogradnja/NOVA-VERZIJA.txt
    echo "Novija verzija servera: 2.0.0"; exit 0 ;;
  *"dnevnik-server nadogradnja"*) echo "Novija verzija servera: 2.0.0"; exit 0 ;;
  *"dnevnik-server kopija"*) [ -z "$FAKE_BEZ_KOPIJE" ] || exit 1; echo "Rezervna kopija je napravljena"; exit 0 ;;
  "compose build") [ -z "$FAKE_BUILD_PADA" ] || exit 1; exit 0 ;;
  "compose exec -T server python -c"*) grep -q LOSE compose.yaml && exit 1; exit 0 ;;
  *) exit 0 ;;
esac
"""


def _server_dir(tmp: Path) -> tuple[Path, Path, dict[str, str]]:
    shell = shutil.which("dash") or shutil.which("sh")
    if sys.platform == "win32" or shell is None:
        pytest.skip("skripta za Linux server")
    srv = tmp / "server"
    (srv / "podaci" / "kopije").mkdir(parents=True)
    (srv / "app").mkdir()
    (srv / "app" / "staro.py").write_text("staro")
    (srv / ".env").write_text("PG_LOZINKA=tajna\n")
    (srv / "podaci" / "kopije" / "k.kopija").write_text("kopija")
    (srv / "compose.yaml").write_text("stara verzija\n")
    (srv / "VERZIJA.txt").write_text("1.0.0\n")
    shutil.copy(SCRIPT, srv / "nadogradi.sh")
    novo = tmp / "novo"
    (novo / "app").mkdir(parents=True)
    (novo / "app" / "novo.py").write_text("novo")
    (novo / "compose.yaml").write_text("nova verzija\n")
    (novo / "VERZIJA.txt").write_text("2.0.0\n")
    (novo / "nadogradi.sh").write_text(SCRIPT.read_text() + "# nova\n")
    bin_dir = tmp / "bin"
    bin_dir.mkdir()
    for name, body in (("docker", FAKE_DOCKER), ("id", "#!/bin/sh\necho 0\n"), ("chown", "#!/bin/sh\nexit 0\n"),
                       ("sleep", "#!/bin/sh\nexit 0\n")):
        (bin_dir / name).write_text(body)
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_LOG": str(tmp / "docker.log"),
           "FAKE_NOVO": str(novo), "FAKE_MODE": "", "FAKE_BEZ_KOPIJE": "", "FAKE_BUILD_PADA": "",
           "DNEVNIK_CEKANJE": "2"}
    return srv, Path(shell), env


def _run(shell: Path, srv: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(shell), str(srv / "nadogradi.sh"), *args], env=env, capture_output=True,
                          text=True, timeout=60, check=False)


def test_script_updates_and_keeps_env_and_data(tmp_path):
    srv, shell, env = _server_dir(tmp_path)
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "nadograđen na verziju 2.0.0" in r.stdout
    assert (srv / "compose.yaml").read_text() == "nova verzija\n" and (srv / "VERZIJA.txt").read_text() == "2.0.0\n"
    assert (srv / "app" / "novo.py").exists() and not (srv / "app" / "staro.py").exists()
    assert (srv / ".env").read_text() == "PG_LOZINKA=tajna\n" and (srv / "podaci" / "kopije" / "k.kopija").exists()
    assert (srv / ".prethodna" / "compose.yaml").read_text() == "stara verzija\n"  # za ručno vraćanje
    assert (srv / "nadogradi.sh").read_text().endswith("# nova\n")
    log = (tmp_path / "docker.log").read_text()
    assert log.index("dnevnik-server kopija") < log.index("compose build") < log.index("compose up -d")
    assert "image tag dnevnik-server:lokalno dnevnik-server:prethodna" in log
    assert not (srv / "podaci" / "nadogradnja").exists() and not (srv / "podaci" / ".nadogradnja-u-toku").exists()
    assert "nadograđen" in (srv / "podaci" / "nadogradnja.log").read_text()


def test_script_rolls_back_when_new_version_does_not_start(tmp_path):
    srv, shell, env = _server_dir(tmp_path)
    (Path(env["FAKE_NOVO"]) / "compose.yaml").write_text("LOSE\n")
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 1
    assert "Prethodna verzija radi" in r.stdout
    assert (srv / "compose.yaml").read_text() == "stara verzija\n" and (srv / "app" / "staro.py").exists()
    assert "image tag dnevnik-server:prethodna dnevnik-server:lokalno" in (tmp_path / "docker.log").read_text()


def test_script_changes_nothing_without_update_backup_or_answer(tmp_path):
    srv, shell, env = _server_dir(tmp_path)
    env["FAKE_MODE"] = "nema"
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 0 and "najnovijoj verziji" in r.stdout
    env["FAKE_MODE"] = "greska"
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 1 and "ništa nije promenjeno" in r.stderr
    env["FAKE_MODE"], env["FAKE_BEZ_KOPIJE"] = "", "1"
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 1 and "Rezervna kopija nije napravljena" in r.stderr
    env["FAKE_BEZ_KOPIJE"] = ""
    r = subprocess.run([str(shell), str(srv / "nadogradi.sh")], env=env, input="n\n", capture_output=True,
                       text=True, timeout=60, check=False)
    assert r.returncode == 0 and "otkazana" in r.stdout
    assert (srv / "compose.yaml").read_text() == "stara verzija\n"
    assert "compose build" not in (tmp_path / "docker.log").read_text()
    # dve nadogradnje u isto vreme nisu moguće
    (srv / "podaci" / ".nadogradnja-u-toku").mkdir()
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 1 and "već u toku" in r.stderr
    lock = srv / "podaci" / ".nadogradnja-u-toku" / "proces"
    lock.write_text(f"{os.getpid()}\n")  # proces radi
    assert "već u toku" in _run(shell, srv, env, "--proveri").stderr
    gone = subprocess.Popen(["true"])
    gone.wait()
    lock.write_text(f"{gone.pid}\n")  # ostalo posle nestanka struje
    assert "već u toku" not in _run(shell, srv, env, "--proveri").stderr and not lock.parent.exists()


def test_script_build_failure_rolls_back_and_bad_options(tmp_path):
    srv, shell, env = _server_dir(tmp_path)
    env["FAKE_BUILD_PADA"] = "1"
    r = _run(shell, srv, env, "--da")
    assert r.returncode == 1 and "Prethodna verzija radi" in r.stdout
    assert (srv / "compose.yaml").read_text() == "stara verzija\n"
    r = _run(shell, srv, env, "--automatski", "25:00")
    assert r.returncode == 1 and "SS:MM" in r.stderr
    units = tmp_path / "systemd"
    units.mkdir()
    (tmp_path / "bin" / "systemctl").write_text('#!/bin/sh\necho "systemctl $*" >> "$FAKE_LOG"\n')
    (tmp_path / "bin" / "systemctl").chmod(0o755)
    env["DNEVNIK_SYSTEMD"] = str(units)
    r = _run(shell, srv, env, "--automatski", "03:00")
    assert r.returncode == 0 and "svaki dan u 03:00" in r.stdout
    assert "OnCalendar=*-*-* 03:00:00" in (units / "dnevnik-nadogradnja.timer").read_text()
    assert f"ExecStart={srv.resolve()}/nadogradi.sh --da" in (units / "dnevnik-nadogradnja.service").read_text()
    assert "systemctl enable --now dnevnik-nadogradnja.timer" in (tmp_path / "docker.log").read_text()
    r = _run(shell, srv, env, "--automatski", "iskljuci")
    assert r.returncode == 0 and not any(units.iterdir())
    r = _run(shell, srv, env, "--nesto")
    assert r.returncode == 1 and "Nepoznata opcija" in r.stderr
    env["PATH"] = env["PATH"].replace(str(tmp_path / "bin") + os.pathsep, "")
    r = _run(shell, srv, env, "--da")  # bez root-a (pravi „id“)
    if os.geteuid() != 0:  # type: ignore[attr-defined]
        assert r.returncode == 1 and "root" in r.stderr


# ---------------------------------------------------------------- telefon.sh (ADR-048)
def test_phone_access_is_switched_on_and_off_without_touching_passwords(tmp_path):
    srv, shell, env = _server_dir(tmp_path)
    (srv / "podaci" / "sertifikati").mkdir()
    (srv / "podaci" / "sertifikati" / "ca.crt").write_text("ca")
    shutil.copy(SCRIPT.parent / "telefon.sh", srv / "telefon.sh")
    docker = tmp_path / "bin" / "docker"
    docker.write_text(docker.read_text().replace('case "$*" in\n', 'case "$*" in\n  *x509*) echo 192.168.1.50; exit 0 ;;\n', 1))

    def run(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run([str(shell), str(srv / "telefon.sh"), *args], env=env, capture_output=True, text=True,
                              timeout=60, check=False)

    for bad in ("", "https://a.rs", "a.rs/x", "a.rs\nPG_LOZINKA=x", "a b.rs"):
        assert run("ukljuci", bad).returncode == 1, bad
    assert (srv / ".env").read_text() == "PG_LOZINKA=tajna\n"
    for domain in ("stari.firma.rs", "Telefon.Firma.rs"):
        r = run("ukljuci", domain)
        assert r.returncode == 0, r.stdout + r.stderr
    assert (srv / ".env").read_text() == ("PG_LOZINKA=tajna\nTELEFON_DOMEN=telefon.firma.rs\n"
                                          "TELEFON_SERVER_IME=192.168.1.50\nCOMPOSE_PROFILES=telefon\n")
    assert (srv / ".env").stat().st_mode & 0o777 == 0o600
    assert "https://telefon.firma.rs" in run("stanje").stdout
    # nadogradnja servera ponovo pokreće i pristup sa telefona (novi Caddyfile)
    assert _run(shell, srv, env, "--da").returncode == 0
    assert "up -d --no-deps --force-recreate telefon" in (tmp_path / "docker.log").read_text().split("compose build")[1]
    assert run("iskljuci").returncode == 0
    assert (srv / ".env").read_text() == "PG_LOZINKA=tajna\nTELEFON_SERVER_IME=192.168.1.50\n"


def test_internet_access_is_limited_to_phone_addresses():
    caddy = (SCRIPT.parent / "Caddyfile").read_text("utf-8")
    assert "@telefon path /telefon /telefon/* /api/v1/telefon/*\n" in caddy
    assert caddy.count("reverse_proxy") == 1 and "insecure" not in caddy and "tls_trust_pool" in caddy
    # veći zahtev (slike) samo na adresama reklamacija, a sve ostalo do 1 MB
    assert "@slike path /api/v1/telefon/reklamacije /api/v1/telefon/reklamacije/*\n" in caddy
    assert "@snimci path_regexp ^/api/v1/telefon/snimci/[0-9a-f]+/deo$\n" in caddy  # ADR-061: delovi snimka
    assert [caddy.count(f"max_size {x}\n") for x in ("9MiB", "25MB", "1MB")] == [1, 1, 1] and caddy.count("import ka_serveru") == 3
    # zapisi: samo greške, bez podataka o posetiocu
    assert "level ERROR" in caddy and "request delete" in caddy and "lb_try_duration 30s" in caddy
