"""Proverava da su SVI izvršni fajlovi i biblioteke u paketu za ciljanu arhitekturu.

    python installers/pyinstaller/check_binaries.py <folder paketa> <x86|x64|arm64>

Windows: zaglavlje PE (.exe, .dll, .pyd) – npr. 32-bitni paket ne sme da sadrži x64 DLL.
macOS: Mach-O (jedna arhitektura ili „universal“ koji sadrži ciljanu). Vraća 1 ako nešto ne valja.
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

PE_MACHINE = {0x014C: "x86", 0x8664: "x64", 0xAA64: "arm64", 0xA641: "arm64ec"}
MACHO_CPU = {7: "x86", 0x01000007: "x64", 12: "arm", 0x0100000C: "arm64"}
MACHO_THIN = {0xFEEDFACE, 0xFEEDFACF, 0xCEFAEDFE, 0xCFFAEDFE}
MACHO_FAT = {0xCAFEBABE, 0xCAFEBABF}


def pe_arch(data: bytes) -> str | None:
    if data[:2] != b"MZ" or len(data) < 0x40:
        return None
    off = struct.unpack_from("<I", data, 0x3C)[0]
    if data[off:off + 4] != b"PE\0\0":
        return None
    return PE_MACHINE.get(struct.unpack_from("<H", data, off + 4)[0], "nepoznato")


def macho_archs(data: bytes) -> set[str] | None:
    if len(data) < 8:
        return None
    magic_be = struct.unpack_from(">I", data)[0]
    if magic_be in MACHO_FAT:
        n = struct.unpack_from(">I", data, 4)[0]
        if n > 30:  # Java .class ima isti „magic“
            return None
        step = 20 if magic_be == 0xCAFEBABE else 32
        return {MACHO_CPU.get(struct.unpack_from(">I", data, 8 + i * step)[0], "nepoznato") for i in range(n)}
    if magic_be in MACHO_THIN:
        endian = ">" if magic_be in (0xFEEDFACE, 0xFEEDFACF) else "<"
        return {MACHO_CPU.get(struct.unpack_from(endian + "I", data, 4)[0], "nepoznato")}
    return None


def check(folder: Path, target: str) -> list[str]:
    problems: list[str] = []
    checked = 0
    for f in folder.rglob("*"):
        if not f.is_file() or f.is_symlink():
            continue
        with f.open("rb") as fh:
            head = fh.read(4096)
        arch = pe_arch(head)
        if arch is not None:
            checked += 1
            if arch != target:
                problems.append(f"{f.relative_to(folder)}: {arch}")
            continue
        archs = macho_archs(head)
        if archs is not None:
            checked += 1
            if target not in archs:
                problems.append(f"{f.relative_to(folder)}: {', '.join(sorted(archs))}")
    if checked == 0:
        problems.append("nijedan binarni fajl nije pronađen – pogrešan folder?")
    print(f"Provereno binarnih fajlova: {checked}, za {target}: {checked - len(problems)}")
    return problems


def main() -> int:
    folder, target = Path(sys.argv[1]), sys.argv[2]
    problems = check(folder, target)
    for p in problems:
        print("POGREŠNA ARHITEKTURA:", p)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
