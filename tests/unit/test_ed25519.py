# pyright: reportMissingImports=false
# (cryptography je u grupi „server“ – CI za desktop je ne instalira)
"""Ed25519 (RFC 8032) u čistom Python-u – provera potpisa izdanja (ADR-031)."""

from __future__ import annotations

import os

import pytest

from reklamacije.infrastructure.security import ed25519

# RFC 8032, odeljak 7.1 (TEST 1, 2, 3): tajni ključ, javni ključ, poruka, potpis
RFC_8032 = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25b"
     "f5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b"
     "2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c"
     "15e9716ed28dc027beceea1ec40a"),
]


@pytest.mark.parametrize(("secret", "public", "message", "signature"), RFC_8032)
def test_rfc8032_vectors(secret, public, message, signature):
    seed, pub, msg, sig = (bytes.fromhex(x) for x in (secret, public, message, signature))
    assert ed25519.public_key(seed) == pub
    assert ed25519.sign(seed, msg) == sig
    assert ed25519.verify(pub, msg, sig)


def test_rejects_tampering_and_garbage():
    seed = os.urandom(32)
    pub = ed25519.public_key(seed)
    msg = b'{"verzija": "0.2.0"}'
    sig = ed25519.sign(seed, msg)
    assert ed25519.verify(pub, msg, sig)
    assert not ed25519.verify(pub, msg + b" ", sig)
    for i in (0, 31, 32, 63):  # svaki deo potpisa
        bad = bytearray(sig)
        bad[i] ^= 1
        assert not ed25519.verify(pub, msg, bytes(bad))
    assert not ed25519.verify(ed25519.public_key(os.urandom(32)), msg, sig)
    # S >= L (nekanonski potpis) se odbija
    s = int.from_bytes(sig[32:], "little") + ed25519._L
    if s < 2**256:
        assert not ed25519.verify(pub, msg, sig[:32] + s.to_bytes(32, "little"))
    assert not ed25519.verify(pub[:31], msg, sig)
    assert not ed25519.verify(pub, msg, sig[:63])
    assert not ed25519.verify(b"\xff" * 32, msg, sig)


def test_matches_cryptography():
    crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    from cryptography.hazmat.primitives import serialization

    for _ in range(5):
        seed, msg = os.urandom(32), os.urandom(200)
        key = crypto.Ed25519PrivateKey.from_private_bytes(seed)
        pub = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        assert ed25519.public_key(seed) == pub
        assert ed25519.verify(pub, msg, key.sign(msg))
        assert ed25519.sign(seed, msg) == key.sign(msg)  # Ed25519 je deterministički
