"""Čuvanje ključa baze van baze, u zaštićenom skladištu operativnog sistema.

* Windows: DPAPI (CryptProtectData, opseg tekućeg korisnika) – šifrovani ključ u Config/keys.
* macOS:   Keychain (Security.framework).
Ključ se nikada ne upisuje nezaštićen pored baze.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import time
from pathlib import Path
from typing import Protocol

log = logging.getLogger("reklamacije.keystore")
SERVICE = "rs.mj.dnevnikreklamacija"


class KeyStoreError(RuntimeError):
    pass


class KeyStore(Protocol):
    def get(self, name: str) -> bytes | None: ...
    def put(self, name: str, secret: bytes) -> None: ...
    def delete(self, name: str) -> None: ...


class MemoryKeyStore:
    """Samo za testove."""

    def __init__(self) -> None:
        self._data: dict[str, bytes] = {}

    def get(self, name: str) -> bytes | None:
        return self._data.get(name)

    def put(self, name: str, secret: bytes) -> None:
        if name in self._data:  # kao prava skladišta – inače testovi ne vide grešku
            raise KeyStoreError("Ključ već postoji; postojeći ključ se ne prepisuje.")
        self._data[name] = secret

    def delete(self, name: str) -> None:
        self._data.pop(name, None)


class MacKeychainKeyStore:
    _NOT_FOUND = -25300
    _DUPLICATE = -25299

    def __init__(self, service: str = SERVICE) -> None:
        self._service = service.encode()
        self._sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        self._cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        u32, vp = ctypes.c_uint32, ctypes.c_void_p
        self._sec.SecKeychainAddGenericPassword.argtypes = [vp, u32, ctypes.c_char_p, u32,
                                                            ctypes.c_char_p, u32, ctypes.c_char_p,
                                                            ctypes.POINTER(vp)]
        self._sec.SecKeychainFindGenericPassword.argtypes = [vp, u32, ctypes.c_char_p, u32,
                                                             ctypes.c_char_p, ctypes.POINTER(u32),
                                                             ctypes.POINTER(vp), ctypes.POINTER(vp)]
        self._sec.SecKeychainItemFreeContent.argtypes = [vp, vp]
        self._sec.SecKeychainItemDelete.argtypes = [vp]
        self._cf.CFRelease.argtypes = [vp]
        for f in ("SecKeychainAddGenericPassword", "SecKeychainFindGenericPassword",
                  "SecKeychainItemFreeContent", "SecKeychainItemDelete"):
            getattr(self._sec, f).restype = ctypes.c_int32

    def _find(self, name: str) -> tuple[bytes | None, ctypes.c_void_p]:
        acc = name.encode()
        length, data, item = ctypes.c_uint32(), ctypes.c_void_p(), ctypes.c_void_p()
        st = self._sec.SecKeychainFindGenericPassword(
            None, len(self._service), self._service, len(acc), acc,
            ctypes.byref(length), ctypes.byref(data), ctypes.byref(item))
        if st == self._NOT_FOUND:
            return None, item
        if st != 0:
            raise KeyStoreError(f"Čitanje ključa iz macOS Keychain-a nije uspelo (kod {st}).")
        try:
            secret = ctypes.string_at(data, length.value)
        finally:
            self._sec.SecKeychainItemFreeContent(None, data)
        return bytes.fromhex(secret.decode()), item

    def get(self, name: str) -> bytes | None:
        secret, item = self._find(name)
        if item:
            self._cf.CFRelease(item)
        return secret

    def put(self, name: str, secret: bytes) -> None:
        acc, pw = name.encode(), secret.hex().encode()
        st = self._sec.SecKeychainAddGenericPassword(
            None, len(self._service), self._service, len(acc), acc, len(pw), pw, None)
        if st == self._DUPLICATE:
            raise KeyStoreError("Ključ već postoji u Keychain-u; postojeći ključ se ne prepisuje.")
        if st != 0:
            raise KeyStoreError(f"Upis ključa u macOS Keychain nije uspeo (kod {st}).")

    def delete(self, name: str) -> None:
        _secret, item = self._find(name)
        if item:
            st = self._sec.SecKeychainItemDelete(item)
            self._cf.CFRelease(item)
            if st != 0:
                raise KeyStoreError(f"Brisanje ključa iz Keychain-a nije uspelo (kod {st}).")


class WindowsDpapiKeyStore:
    """Ključ šifrovan Windows DPAPI-jem (vezan za korisnički nalog). Testirano na CI-ju (Windows Server 2025,
    Windows 11 ARM64), ne na fizičkom računaru."""

    def __init__(self, folder: Path) -> None:
        from ctypes import wintypes

        self._folder = folder
        self._wt = wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        self._Blob = Blob
        self._crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)  # type: ignore[attr-defined]
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        p = ctypes.POINTER(Blob)
        self._crypt32.CryptProtectData.argtypes = [p, wintypes.LPCWSTR, p, ctypes.c_void_p,
                                                   ctypes.c_void_p, wintypes.DWORD, p]
        self._crypt32.CryptUnprotectData.argtypes = [p, ctypes.c_void_p, p, ctypes.c_void_p,
                                                     ctypes.c_void_p, wintypes.DWORD, p]
        self._kernel32.LocalFree.argtypes = [ctypes.c_void_p]

    def _call(self, fn_name: str, data: bytes) -> bytes:
        buf = ctypes.create_string_buffer(data, len(data))
        inp = self._Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out = self._Blob()
        fn = getattr(self._crypt32, fn_name)
        flags = 0x1  # CRYPTPROTECT_UI_FORBIDDEN
        if fn_name == "CryptProtectData":
            ok = fn(ctypes.byref(inp), "DnevnikReklamacija", None, None, None, flags, ctypes.byref(out))
        else:
            ok = fn(ctypes.byref(inp), None, None, None, None, flags, ctypes.byref(out))
        if not ok:
            raise KeyStoreError(f"Windows DPAPI greška {ctypes.get_last_error()}.")  # type: ignore[attr-defined]
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            self._kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))

    def _file(self, name: str) -> Path:
        return self._folder / f"{name}.dpapi"

    def get(self, name: str) -> bytes | None:
        f = self._file(name)
        if not f.exists():
            return None
        try:
            return self._call("CryptUnprotectData", f.read_bytes())
        except KeyStoreError as exc:  # npr. posle nasilne promene Windows lozinke – kao da ključa nema, ali fajl ostaje
            log.warning("Ključ %s ne može da se otključa: %s", name, exc)
            return None

    def put(self, name: str, secret: bytes) -> None:
        f = self._file(name)
        if self.get(name) is not None:
            raise KeyStoreError("Ključ već postoji; postojeći ključ se ne prepisuje.")
        if f.exists():  # nečitljiv se sklanja, ne briše
            f.rename(f.with_suffix(f".necitljiv-{time.time_ns()}"))
        self._folder.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_bytes(self._call("CryptProtectData", secret))
        os.replace(tmp, f)

    def delete(self, name: str) -> None:
        self._file(name).unlink(missing_ok=True)


def default_keystore(config_dir: Path) -> KeyStore:
    if sys.platform == "darwin":
        return MacKeychainKeyStore()
    if sys.platform == "win32":
        return WindowsDpapiKeyStore(config_dir / "keys")
    raise KeyStoreError("Bezbedno skladište ključeva nije podržano na ovom sistemu.")
