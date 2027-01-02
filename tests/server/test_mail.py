"""ADR-036: slanje mejla – lokalni probni SMTP server sa STARTTLS i prijavom (bez interneta)."""

from __future__ import annotations

import base64
import socket
import socketserver
import ssl
import threading
from email import message_from_bytes
from email.policy import default

import pytest

from reklamacije.infrastructure import mail
from reklamacije.infrastructure.security.keystore import MemoryKeyStore
from reklamacije.infrastructure.server_db import certificates


class _Smtp(socketserver.StreamRequestHandler):
    def _send(self, line: str) -> None:
        self.wfile.write((line + "\r\n").encode())
        self.wfile.flush()

    def handle(self) -> None:
        srv = self.server
        assert isinstance(srv, _Server)
        tls = False
        self._send("220 proba ESMTP")
        rfile, conn = self.rfile, self.connection
        while True:
            raw = rfile.readline()
            if not raw:
                return
            cmd = raw.decode().strip()
            up = cmd.upper()
            srv.log.append(cmd if not up.startswith("AUTH") else "AUTH ...")
            if up.startswith("EHLO"):
                self.wfile.write(b"250-proba\r\n" + (b"250-STARTTLS\r\n" if not tls and srv.starttls else b"") +
                                 (b"250 AUTH PLAIN LOGIN\r\n" if tls else b"250 OK\r\n"))
                self.wfile.flush()
            elif up == "STARTTLS":
                self._send("220 kreni")
                conn = srv.ctx.wrap_socket(conn, server_side=True)
                self.connection = conn
                self.rfile, self.wfile = conn.makefile("rb"), conn.makefile("wb")
                rfile, tls = self.rfile, True
            elif up.startswith("AUTH PLAIN"):
                parts = cmd.split(" ", 2)
                data = parts[2] if len(parts) == 3 else ""
                if not data:
                    self._send("334 ")
                    data = rfile.readline().decode().strip()
                _z, user, pw = base64.b64decode(data).decode().split("\0")
                srv.auth.append((user, pw, tls))
                self._send("235 ok" if pw == srv.password else "535 5.7.8 pogresno")
            elif up.startswith("MAIL FROM") or up.startswith("RCPT TO"):
                self._send("250 ok")
            elif up == "DATA":
                self._send("354 salji")
                body = b""
                while (line := rfile.readline()) not in (b".\r\n", b""):
                    body += line
                srv.messages.append(body)
                self._send("250 primljeno")
            elif up == "QUIT":
                self._send("221 zbogom")
                return
            else:
                self._send("250 ok")


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, ctx: ssl.SSLContext, password: str, starttls: bool = True) -> None:
        super().__init__(("127.0.0.1", 0), _Smtp)
        self.ctx, self.password, self.starttls = ctx, password, starttls
        self.log: list[str] = []
        self.auth: list[tuple[str, str, bool]] = []
        self.messages: list[bytes] = []


@pytest.fixture
def smtp(tmp_path):
    folder = tmp_path / "sert"
    certificates.create(folder, ["localhost", "127.0.0.1"], "Probni mejl server")
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(folder / "server.crt", folder / "server.key")
    client_ctx = ssl.create_default_context(cafile=str(folder / "ca.crt"))
    srv = _Server(server_ctx, "abcdefghijklmnop")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, client_ctx
    srv.shutdown()
    srv.server_close()


def test_send_over_starttls_with_password_from_keystore(smtp, tmp_path):
    srv, client_ctx = smtp
    ks = MemoryKeyStore()
    port = srv.server_address[1]
    mail.save(tmp_path, mail.MailSettings("localhost", port, "firma@gmail.com"), ks, "stara lozinka")
    settings = mail.save(tmp_path, mail.MailSettings("localhost", port, "firma@gmail.com"), ks, "abcdefghijklmnop")  # nova preko stare
    assert mail.load(tmp_path) == settings
    assert "abcd" not in (tmp_path / mail.CONFIG_FILE).read_text()  # lozinka nije u fajlu
    mail.send(settings, ks, "kolega@firma.rs", "Kod za novi računar", "Kod: ABCD-EFGH-JKLM\nPort: 8443",
              ssl_context=client_ctx)
    assert srv.auth == [("firma@gmail.com", "abcdefghijklmnop", True)]  # prijava tek preko šifrovane veze
    msg = message_from_bytes(srv.messages[0], policy=default)
    assert msg["To"] == "kolega@firma.rs" and "Dnevnik reklamacija" in msg["From"]
    assert "ABCD-EFGH-JKLM" in msg.get_content() and msg["Subject"] == "Kod za novi računar"
    assert srv.log.index("STARTTLS") < srv.log.index("AUTH ...")  # lozinka tek posle šifrovanja


def test_wrong_password_and_no_tls_and_untrusted(smtp, tmp_path):
    srv, client_ctx = smtp
    ks = MemoryKeyStore()
    port = srv.server_address[1]
    settings = mail.save(tmp_path, mail.MailSettings("localhost", port, "firma@firma.rs"), ks, "pogresna")
    with pytest.raises(mail.MailError, match="lozinku za aplikacije"):
        mail.send(settings, ks, "kolega@firma.rs", "x", "y", ssl_context=client_ctx)
    with pytest.raises(mail.MailError, match="nije pouzdan"):  # sistem ne poznaje sertifikat probnog servera
        mail.send(settings, ks, "kolega@firma.rs", "x", "y", ssl_context=ssl.create_default_context())
    srv.starttls = False
    with pytest.raises(mail.MailError, match="STARTTLS"):
        mail.send(settings, ks, "kolega@firma.rs", "x", "y", ssl_context=client_ctx)
    assert srv.messages == []
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    with pytest.raises(mail.MailError, match="nije dostupan"):
        mail.send(mail.MailSettings("localhost", free, "firma@firma.rs"), ks, "kolega@firma.rs", "x", "y",
                  timeout=3, ssl_context=client_ctx)


def test_gmail_app_password_spaces_and_validation(tmp_path):
    """Google prikazuje lozinku za aplikacije u grupama od 4 – razmaci se uklanjaju samo za Gmail."""
    ks = MemoryKeyStore()
    mail.save(tmp_path, mail.MailSettings("smtp.gmail.com", 587, "firma@gmail.com"), ks, "abcd efgh ijkl mnop")
    assert ks.get(mail.PASSWORD_KEY) == b"abcdefghijklmnop"
    mail.save(tmp_path, mail.MailSettings("smtp.gmail.com", 587, "firma@gmail.com"), ks, None)  # lozinka ostaje
    assert ks.get(mail.PASSWORD_KEY) == b"abcdefghijklmnop"
    assert mail.suggest_server("Firma@GMAIL.com") == ("smtp.gmail.com", 587) and mail.suggest_server("a@firma.rs") is None
    for bad in (mail.MailSettings("smtp gmail", 587, "a@b.rs"), mail.MailSettings("smtp.gmail.com", 0, "a@b.rs"),
                mail.MailSettings("smtp.gmail.com", 587, "nije-adresa")):
        with pytest.raises(mail.MailError):
            mail.save(tmp_path, bad, ks, "x")
    with pytest.raises(mail.MailError, match="Adresa primaoca"):
        mail.check_address("kolega@firma")
    mail.remove(tmp_path, ks)
    assert mail.load(tmp_path) is None and ks.get(mail.PASSWORD_KEY) is None
    with pytest.raises(mail.MailError, match="Unesite lozinku"):
        mail.save(tmp_path, mail.MailSettings("smtp.gmail.com", 587, "firma@gmail.com"), ks, None)

