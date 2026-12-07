"""Heširanje lozinki (scrypt iz standardne biblioteke)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

from reklamacije.core.errors import ValidationError

N, R, P = 2**15, 8, 1


def validate_password(password: str, min_length: int = 1) -> None:
    """Pravilo bira administrator firme (ADR-025): najmanja dužina, podrazumevano bilo koja neprazna lozinka.

    Prazna lozinka nikad nije dozvoljena – to bi bilo isto što i nalog bez lozinke.
    """
    if not password:
        raise ValidationError("Lozinka ne može biti prazna.")
    if len(password) < min_length:
        raise ValidationError(f"Lozinka mora imati najmanje {min_length} znakova (pravilo firme).")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=N, r=R, p=P, maxmem=64 * 1024 * 1024)
    enc = base64.b64encode
    return f"scrypt${N}${R}${P}${enc(salt).decode()}${enc(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    dk = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), n=int(n), r=int(r),
                        p=int(p), maxmem=64 * 1024 * 1024)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))
