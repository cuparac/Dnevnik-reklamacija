"""Podaci o snimanju fotografije (EXIF): mesto, vreme, telefon – prenos u smanjenu sliku (ADR-062)."""

from __future__ import annotations

import struct

PNG = b"\x89PNG\r\n\x1a\n"
_SIZES = (0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8)  # bajtova po vrednosti, za svaku vrstu EXIF podatka


def read_tiff(data: bytes) -> bytes:
    """EXIF iz JPEG-a ili PNG-a (bez oznake „Exif“); prazno ako ga nema."""
    try:
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 4 <= len(data) and data[i] == 0xFF and data[i + 1] not in (0xD9, 0xDA):
                size = struct.unpack(">H", data[i + 2:i + 4])[0]
                if data[i + 1] == 0xE1 and data[i + 4:i + 10] == b"Exif\0\0":
                    return data[i + 10:i + 2 + size]
                i += 2 + size
        elif data.startswith(PNG):
            i = 8
            while i + 8 <= len(data):
                size, kind = struct.unpack(">I4s", data[i:i + 8])
                if kind == b"eXIf":
                    return data[i + 8:i + 8 + size]
                i += 12 + size
    except struct.error:
        pass
    return b""


def tiff_orientation(t: bytes) -> int:
    try:
        endian = {b"II": "<", b"MM": ">"}[t[:2]]
        (ifd,) = struct.unpack(endian + "I", t[4:8])
        (count,) = struct.unpack(endian + "H", t[ifd:ifd + 2])
        for n in range(count):
            e = ifd + 2 + n * 12
            tag, typ = struct.unpack(endian + "HH", t[e:e + 4])
            if tag == 0x0112 and typ == 3:
                (value,) = struct.unpack(endian + "H", t[e + 8:e + 10])
                return value if 1 <= value <= 8 else 1
    except (KeyError, struct.error):
        pass
    return 1


def jpeg_orientation(data: bytes) -> int:
    """EXIF položaj (1–8) iz JPEG-a; 1 ako ga nema ili nije čitljiv."""
    return tiff_orientation(read_tiff(data)) if data[:2] == b"\xff\xd8" else 1


def upright_exif(tiff: bytes) -> bytes:
    """Mesto, vreme, uređaj i ostali podaci o snimanju, za već uspravljenu sliku: položaj postaje 1, a umanjeni prikaz
    starog položaja se izostavlja. Prazno ako EXIF nije čitljiv. Isto rade ``aplikacija.js`` i ``snimanje.dart``."""
    try:
        t = bytearray(tiff)
        endian = {b"II": "<", b"MM": ">"}[bytes(t[:2])]
        (first,) = struct.unpack_from(endian + "I", t, 4)
        end, todo, seen = 8, [first], set()
        while todo:
            ifd = todo.pop()
            if ifd in seen:
                continue
            seen.add(ifd)
            (count,) = struct.unpack_from(endian + "H", t, ifd)
            after = ifd + 2 + count * 12
            for e in range(ifd + 2, after, 12):
                tag, typ, n, value = struct.unpack_from(endian + "HHII", t, e)
                size = n * (_SIZES[typ] if typ < len(_SIZES) else 0)
                if size > 4 and value + size <= len(t):
                    end = max(end, value + size)
                if tag == 0x0112 and typ == 3 and ifd == first:
                    struct.pack_into(endian + "H", t, e + 8, 1)
                elif tag in (0x8769, 0x8825, 0xA005) and value < len(t):  # podaci o snimanju, GPS
                    todo.append(value)
            struct.pack_into(endian + "I", t, after, 0)
            end = max(end, after + 4)
    except (KeyError, struct.error, OverflowError):  # OverflowError: položaj veći od 2 GB na 32-bitnom Windows-u
        return b""
    return bytes(t[:end]) if end <= 65000 else b""


def with_exif(jpeg: bytes | None, tiff: bytes) -> bytes | None:
    exif = upright_exif(tiff) if jpeg and tiff else b""
    if not jpeg or not exif:
        return jpeg
    return jpeg[:2] + b"\xff\xe1" + struct.pack(">H", len(exif) + 8) + b"Exif\0\0" + exif + jpeg[2:]
