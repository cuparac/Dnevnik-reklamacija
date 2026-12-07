"""Provera arhitekture binarnih fajlova u paketu (32-bitni Windows bez x64 delova, nativni ARM64)."""

import importlib.util
import struct
import sys
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "installers" / "pyinstaller" / "check_binaries.py"
_spec = importlib.util.spec_from_file_location("check_binaries", _PATH)
assert _spec is not None and _spec.loader is not None
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)


def pe(machine: int) -> bytes:
    head = bytearray(b"MZ" + b"\0" * 0x3E)
    struct.pack_into("<I", head, 0x3C, 0x40)
    return bytes(head) + b"PE\0\0" + struct.pack("<H", machine) + b"\0" * 32


def test_pe_mismatch_detected(tmp_path):
    (tmp_path / "app.exe").write_bytes(pe(0x014C))
    (tmp_path / "lib.dll").write_bytes(pe(0x8664))
    (tmp_path / "tekst.txt").write_text("nije binarni")
    problems = cb.check(tmp_path, "x86")
    assert problems == ["lib.dll: x64"]


def test_macho_thin_and_universal(tmp_path):
    (tmp_path / "thin").write_bytes(struct.pack("<II", 0xFEEDFACF, 0x0100000C) + b"\0" * 24)
    (tmp_path / "fat").write_bytes(struct.pack(">II", 0xCAFEBABE, 2) + struct.pack(">IIIII", 0x01000007, 3, 0, 0, 0)
                                   + struct.pack(">IIIII", 0x0100000C, 0, 0, 0, 0))
    assert cb.check(tmp_path, "arm64") == []
    assert cb.check(tmp_path, "x64") == ["thin: arm64"]


def test_running_interpreter_matches_itself():
    exe = Path(sys.executable).resolve()
    data = exe.read_bytes()[:4096]
    assert cb.pe_arch(data) is not None or cb.macho_archs(data) is not None
