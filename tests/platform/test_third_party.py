"""THIRD-PARTY-NOTICES se pravi iz instaliranih paketa i sadrži sve komponente programa."""

import importlib.util
from pathlib import Path

_PATH = Path(__file__).resolve().parents[2] / "installers" / "pyinstaller" / "third_party.py"
_spec = importlib.util.spec_from_file_location("third_party", _PATH)
assert _spec is not None and _spec.loader is not None
third_party = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(third_party)
write_notices = third_party.write_notices


def test_notices_list_all_runtime_components(tmp_path):
    text = write_notices(tmp_path).read_text(encoding="utf-8")
    head = text.split("=" * 78)[0]
    for name in ("wxPython", "SQLAlchemy", "alembic", "reportlab", "openpyxl", "sqlcipher3-wheels",
                 "pypdfium2", "pillow", "mammoth", "cobble", "pyinstaller", "Noto Sans", "Python"):
        assert name in head, name
    assert "pytest" not in head  # razvojni alati nisu deo paketa
    assert "SIL OPEN FONT LICENSE" in text.upper()
    assert "PYTHON SOFTWARE FOUNDATION LICENSE VERSION 2" in text.upper()
    assert "pdfium.txt" in text  # licence biblioteka u PDFium-u
    assert "ZETETIC LLC" in text  # SQLCipher – tekst licence nije u wheel-u, prilaže se iz repoa
