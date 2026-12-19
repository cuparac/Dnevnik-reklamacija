"""PDF uputstava po radnom mestu iz docs/uputstva/*.md → uputstva-pdf/ (isti prikaz kao meni „Pomoć“).

Pokretanje:  uv run python docs/uputstva/alat/pdf.py
"""

from __future__ import annotations

from pathlib import Path

from reklamacije.infrastructure.documents.manual_pdf import render

ROOT = Path(__file__).resolve().parents[3]
SRC, OUT = ROOT / "docs" / "uputstva", ROOT / "uputstva-pdf"


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for src in sorted(SRC.glob("[0-9]-*.md")):
        (OUT / f"{src.stem}.pdf").write_bytes(render(src))
        print(f"{src.stem}.pdf")


if __name__ == "__main__":
    main()
