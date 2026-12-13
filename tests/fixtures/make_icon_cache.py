"""Render the icon pictures and drawings (--icons vector) of the feature fixtures into
tests/fixtures/icon-cache/.

The committed cache lets tests and the Windows CI job convert every fixture with real
icon pictures but without draw.io Desktop (brief §2.3). Run again after changing the
fixtures or how icons are rendered (drawio2vsdx/icons.py); needs draw.io Desktop.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))  # tests/tools.py

import tools

from drawio2vsdx.reader.parse import parse_file
from drawio2vsdx.report import Report
from drawio2vsdx.writer.package import WriteOptions, collect_icons

CACHE = HERE / "icon-cache"


def main() -> int:
    exe = tools.drawio()
    if exe is None:
        print("draw.io Desktop not found", file=sys.stderr)
        return 1
    shutil.rmtree(CACHE, ignore_errors=True)
    CACHE.mkdir()
    for src in sorted((HERE / "features").glob("*.drawio")):
        report = Report()
        doc = parse_file(src)
        icons = collect_icons(doc, WriteOptions(drawio=exe, icon_cache=CACHE, icons="image"), report)
        vectors = collect_icons(doc, WriteOptions(drawio=exe, icon_cache=CACHE, icons="vector"), report)
        if icons:
            print(f"{src.name}: {len(icons)} pictures, {len(vectors)} for --icons vector")
        for e in report.entries:
            print(f"  {e.level.value} [{e.code}] {e.message}")
    print(f"{len(list(CACHE.glob('*.png')))} pictures, {len(list(CACHE.glob('*.svg')))} drawings in {CACHE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
