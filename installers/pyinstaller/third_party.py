"""THIRD-PARTY-NOTICES za Portable paket – pravi se pri svakom build-u iz instaliranih paketa.

Spisak se ne održava ručno: kreće od zavisnosti projekta (``dnevnik-reklamacija``) i prati
njihove zavisnosti za platformu na kojoj se gradi, pa uz svaki paket prilaže tekstove licenci
iz njegovog ``*.dist-info``. Dodaju se Python (sa bibliotekama koje nosi), Noto Sans i
PyInstaller bootloader.
"""

from __future__ import annotations

import sys
import sysconfig
from importlib.metadata import Distribution, PackageNotFoundError, distribution
from pathlib import Path

from packaging.requirements import Requirement

PROJECT = "dnevnik-reklamacija"
ROOT = Path(__file__).resolve().parents[2]
LICENSE_HINTS = ("LICEN", "COPYING", "NOTICE", "AUTHORS")
# alati za izradu paketa čiji kod ulazi u paket (bootloader) – licenca se prilaže
BUILD_TOOLS = ("pyinstaller",)
# tačniji opis gde metapodaci paketa nisu dovoljni
LICENSE_OVERRIDES = {
    "pyinstaller": "GPL-2.0-or-later sa izuzetkom za bootloader – dozvoljava distribuciju zamrznutih "
                   "programa pod bilo kojom licencom",
    "sqlcipher3-wheels": "zlib/libpng; ugrađen SQLCipher Community Edition (Zetetic LLC, BSD-stil licenca)",
}
# tekstovi licenci koje paket sadrži u sebi, a ne nosi u *.dist-info (čuvaju se u repou)
EXTRA_LICENSES = {
    "sqlcipher3-wheels": [("SQLCipher Community Edition (Zetetic LLC)",
                           ROOT / "installers" / "pyinstaller" / "licenses" / "SQLCipher-LICENSE.md")],
}
PYTHON_COMPONENTS = (
    "Python standardna biblioteka u paketu sadrži i: OpenSSL (Apache-2.0), libffi (MIT), SQLite "
    "(javno vlasništvo), zlib (zlib), bzip2 (BSD-stil), XZ/liblzma (0BSD/javno vlasništvo), "
    "mpdecimal (BSD-2-Clause), Expat (MIT). Tekst licence Python-a sa obaveštenjima je ispod."
)


def _runtime_distributions(roots: list[str], build_tools: bool = True) -> list[Distribution]:
    seen: dict[str, Distribution] = {}
    stack = list(roots)
    while stack:
        name = stack.pop()
        key = name.lower().replace("_", "-")
        if key in seen:
            continue
        try:
            dist = distribution(name)
        except PackageNotFoundError:
            continue  # zavisnost samo za drugu platformu
        seen[key] = dist
        for raw in dist.requires or []:
            req = Requirement(raw)
            if req.marker is None or req.marker.evaluate({"extra": ""}):
                stack.append(req.name)
    seen.pop(PROJECT, None)
    for tool in BUILD_TOOLS if build_tools else ():
        try:
            seen[tool] = distribution(tool)
        except PackageNotFoundError:
            pass
    return sorted(seen.values(), key=lambda d: d.metadata["Name"].lower())


def _license_name(dist: Distribution) -> str:
    md = dist.metadata
    override = LICENSE_OVERRIDES.get(md["Name"].lower())
    if override:
        return override
    expr = md.get("License-Expression") or ""
    if expr:
        return expr
    lic = (md.get("License") or "").strip().splitlines()
    if lic and len(lic[0]) < 120:
        return lic[0]
    classifiers = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    return ", ".join(classifiers) or "vidi tekst licence"


def _license_files(dist: Distribution) -> list[tuple[str, str]]:
    out = []
    for f in dist.files or []:
        parts = [p.lower() for p in f.parts]
        in_info = parts and parts[0].endswith(".dist-info")
        if in_info and ("licenses" in parts or any(h in f.name.upper() for h in LICENSE_HINTS)):
            path = Path(str(dist.locate_file(f)))
            if path.is_file():
                out.append(("/".join(f.parts[1:]), path.read_text(encoding="utf-8", errors="replace")))
    return out


def write_notices(dest: Path, roots: list[str] | None = None, title: str = "Dnevnik reklamacija",
                  build_tools: bool = True) -> Path:
    """``roots``: paketi od kojih se kreće (podrazumevano projekat; server – paketi grupe „server“).
    ``build_tools``: prilaže i licencu PyInstaller bootloader-a (samo zamrznuti paketi)."""
    from reklamacije import __version__

    dists = _runtime_distributions(roots or [PROJECT], build_tools)
    sep = "\n" + "=" * 78 + "\n"
    head = [
        f"{title} {__version__} – obaveštenja o softveru trećih strana",
        "",
        "Ovaj program koristi sledeće komponente otvorenog koda. Uz svaku su navedeni licenca i",
        "originalni tekst licence. Spisak je napravljen automatski pri izradi paketa.",
        "",
        f"Python {sys.version.split()[0]} – PSF License",
        "Noto Sans (font) – SIL Open Font License 1.1",
    ]
    head += [f"{d.metadata['Name']} {d.version} – {_license_name(d)}" for d in dists]
    body = [sep + f"Python {sys.version.split()[0]}\n\n{PYTHON_COMPONENTS}\n"]
    py_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    if not py_license.exists():
        py_license = Path(sys.base_prefix) / "LICENSE.txt"  # Windows
    if py_license.exists():
        body.append(py_license.read_text(encoding="utf-8", errors="replace"))
    ofl = ROOT / "src" / "reklamacije" / "assets" / "fonts" / "OFL.txt"
    body.append(sep + "Noto Sans (font)\n\n" + ofl.read_text(encoding="utf-8"))
    for d in dists:
        body.append(sep + f"{d.metadata['Name']} {d.version} – {_license_name(d)}\n")
        files = _license_files(d)
        files += [(title, path.read_text(encoding="utf-8"))
                  for title, path in EXTRA_LICENSES.get(d.metadata["Name"].lower(), [])]
        if not files:
            body.append("(paket ne sadrži zaseban tekst licence; licenca je navedena iznad)\n")
        for name, text in files:
            body.append(f"\n--- {name} ---\n\n{text}")
    target = dest / "THIRD-PARTY-NOTICES.txt"
    target.write_text("\n".join(head) + "\n" + "".join(body), encoding="utf-8")
    return target


if __name__ == "__main__":
    print(write_notices(Path.cwd()))
