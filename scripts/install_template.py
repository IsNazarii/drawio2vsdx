"""Install a blank drawing saved by Visio as ``drawio2vsdx/template/blank.vsdx``.

Personal metadata is removed first, because the template ships with the package and
lands in every converted file: author / last-modified-by / dates / title fields of
``docProps/core.xml`` are emptied and the stale thumbnail is dropped. Everything Visio
needs (document.xml stylesheets, theme, windows.xml, page sheet) is kept unchanged.

Usage::

    python scripts/install_template.py "Drawing saved by Visio.vsdx"
"""

from __future__ import annotations

import io
import sys
import zipfile
from pathlib import Path

from lxml import etree

ROOT = Path(__file__).resolve().parent.parent
DEST = ROOT / "drawio2vsdx" / "template" / "blank.vsdx"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
NS_RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
REL_THUMB = "http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True)
# core.xml elements that can carry personal data; emptied (kept as elements).
_CORE_SCRUB = {"creator", "lastModifiedBy", "title", "subject", "description", "keywords", "category", "lastPrinted", "created", "modified"}


def _xml(data: bytes) -> etree._Element:
    return etree.fromstring(data, _PARSER)


def _bytes(root: etree._Element) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def scrub(data: bytes) -> bytes:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        parts = {i.filename: zf.read(i) for i in zf.infolist() if not i.is_dir()}
    if "visio/document.xml" not in parts:
        raise SystemExit("not a Visio .vsdx (no visio/document.xml) - was it saved by Visio?")

    core = parts.get("docProps/core.xml")
    if core is not None:
        root = _xml(core)
        for el in list(root):
            if etree.QName(el).localname in _CORE_SCRUB:
                if etree.QName(el).localname in ("created", "modified", "lastPrinted"):
                    root.remove(el)  # optional elements; an empty W3CDTF date is invalid
                else:
                    el.text = None
        parts["docProps/core.xml"] = _bytes(root)

    # Thumbnail of the (blank) drawing: useless and stale once pages are added.
    rels = _xml(parts["_rels/.rels"])
    for rel in list(rels):
        if rel.get("Type") == REL_THUMB:
            parts.pop(rel.get("Target", "").lstrip("/"), None)
            rels.remove(rel)
    parts["_rels/.rels"] = _bytes(rels)

    custom = parts.get("docProps/custom.xml")
    if custom is not None:
        root = _xml(custom)
        for prop in list(root):
            if prop.get("name") in ("TimeEdited",):
                root.remove(prop)
        parts["docProps/custom.xml"] = _bytes(root)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        order = ["[Content_Types].xml"] + sorted(n for n in parts if n != "[Content_Types].xml")
        for n in order:
            zf.writestr(n, parts[n])
    return buf.getvalue()


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    out = scrub(Path(argv[0]).read_bytes())
    DEST.write_bytes(out)
    print(f"wrote {DEST.relative_to(ROOT)} ({len(out)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
