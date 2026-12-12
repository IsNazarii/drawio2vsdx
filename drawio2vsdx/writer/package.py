"""OPC package writer. The package is built from a template ``.vsdx``.

Everything that is not a page (document.xml with stylesheets, masters, docProps,
theme ...) is copied from the template unchanged. Only pages, their rels, media and
the matching ``[Content_Types].xml`` overrides are regenerated. The first page of the
template provides the base ``PageSheet`` (so a template saved by Visio itself defines
the page defaults).
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from lxml import etree

from ..ir import Document
from ..report import Report
from ..reader.style import parse_color
from .content import build_page_contents, edge_extents, layer_names, uses_layers
from .edge import plan_edges
from .page import DEFAULT_SCALE, build_page_sheet, compute_layout
from .xmlutil import CT_PAGE, NS_CT, NS_R, NS_RELS, NSMAP, REL_PAGE, REL_PAGES, cell, to_bytes, v

PAGES_DIR = "visio/pages/"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)


@dataclass
class WriteOptions:
    scale: float = DEFAULT_SCALE
    use_page_size: bool = False
    template: Path | None = None
    reroute: str = "never"  # never | asneeded | freely (Visio ConFixedCode)


@dataclass
class _Template:
    parts: dict[str, bytes] = field(default_factory=dict)  # zip name -> bytes, in template order

    @classmethod
    def load(cls, path: Path | None) -> _Template:
        if path is None:
            data = resources.files("drawio2vsdx.template").joinpath("blank.vsdx").read_bytes()
        else:
            data = Path(path).read_bytes()
        t = cls()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                if not info.is_dir():
                    t.parts[info.filename] = zf.read(info)
        return t

    def xml(self, name: str) -> etree._Element:
        return etree.fromstring(self.parts[name], _PARSER)


def _rels_name(part: str) -> str:
    d, f = posixpath.split(part)
    return posixpath.join(d, "_rels", f + ".rels")


def _find_pages_part(t: _Template) -> str:
    doc_rels = t.xml(_rels_name("visio/document.xml"))
    for rel in doc_rels:
        if rel.get("Type") == REL_PAGES:
            return posixpath.normpath(posixpath.join("visio", rel.get("Target")))
    raise ValueError("template has no pages relationship in visio/_rels/document.xml.rels")


def _template_page_sheet(t: _Template, pages_part: str) -> etree._Element | None:
    if pages_part not in t.parts:
        return None
    pages = t.xml(pages_part)
    page = pages.find(v("Page"))
    if page is None:
        return None
    return page.find(v("PageSheet"))


def write_vsdx(
    doc: Document,
    out: Path | io.BytesIO,
    options: WriteOptions | None = None,
    report: Report | None = None,
    shape_ids: list[dict[str, int]] | None = None,
) -> None:
    """``shape_ids``, when given, receives one {draw.io cell id: Visio shape ID} per page."""
    options = options or WriteOptions()
    t = _Template.load(options.template)
    pages_part = _find_pages_part(t)
    pages_dir = posixpath.dirname(pages_part) + "/"
    base_sheet = _template_page_sheet(t, pages_part)

    # Drop everything page-related from the template; it is regenerated below.
    parts = {n: b for n, b in t.parts.items() if not n.startswith(pages_dir) and not n.startswith("visio/media/")}

    ct = etree.fromstring(t.parts["[Content_Types].xml"], _PARSER)
    for ov in list(ct.iterchildren(f"{{{NS_CT}}}Override")):
        name = ov.get("PartName", "").lstrip("/")
        if name.startswith(pages_dir) and ov.get("ContentType") == CT_PAGE:
            ct.remove(ov)

    pages_root = etree.Element(v("Pages"), nsmap=NSMAP)
    pages_root.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    pages_rels = etree.Element(f"{{{NS_RELS}}}Relationships", nsmap={None: NS_RELS})

    # background pages (draw.io page colour) are named after their page and come last
    backgrounds = [i for i, page in enumerate(doc.pages) if _background_color(page)]
    names = unique_page_names([p.name for p in doc.pages] + [f"Background-{doc.pages[i].name or i + 1}" for i in backgrounds])
    bg_ids = {i: len(doc.pages) + k for k, i in enumerate(backgrounds)}
    layouts = []
    for i, page in enumerate(doc.pages, start=1):
        plans, edge_notes = plan_edges(page)
        layout = compute_layout(page, options.scale, options.use_page_size, edge_extents(plans, page))
        layouts.append(layout)
        layers = None
        if uses_layers(page):
            layers = [(n, ly.visible, ly.locked) for n, ly in zip(layer_names(page), page.layers)]
        pe = _page_entry(pages_root, pages_rels, ct, pages_dir, i, names[i - 1], build_page_sheet(base_sheet, layout, layers))
        if i - 1 in bg_ids:
            pe.set("BackPage", str(bg_ids[i - 1]))
        ids: dict[str, int] = {}
        parts[pages_dir + f"page{i}.xml"] = to_bytes(build_page_contents(page, layout, report, plans, edge_notes, options.reroute, ids))
        if shape_ids is not None:
            shape_ids.append(ids)
    for k, i in enumerate(backgrounds):
        n = len(doc.pages) + k + 1
        pe = _page_entry(pages_root, pages_rels, ct, pages_dir, n, names[n - 1], build_page_sheet(base_sheet, layouts[i]))
        pe.set("Background", "1")
        parts[pages_dir + f"page{n}.xml"] = to_bytes(_background_contents(layouts[i], _background_color(doc.pages[i])))

    parts[pages_part] = to_bytes(pages_root)
    parts[_rels_name(pages_part)] = to_bytes(pages_rels)
    parts["[Content_Types].xml"] = to_bytes(ct)
    _fix_app_props(parts, names)

    order = ["[Content_Types].xml"] + [n for n in parts if n != "[Content_Types].xml"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in order:
            zf.writestr(name, parts[name])
    data = buf.getvalue()
    if isinstance(out, io.BytesIO):
        out.write(data)
    else:
        Path(out).write_bytes(data)


def _page_entry(pages_root, pages_rels, ct, pages_dir: str, n: int, name: str, sheet: etree._Element) -> etree._Element:
    fname = f"page{n}.xml"
    rid = f"rId{n}"
    pe = etree.SubElement(pages_root, v("Page"), ID=str(n - 1), NameU=name, Name=name)
    pe.append(sheet)
    etree.SubElement(pe, v("Rel")).set(f"{{{NS_R}}}id", rid)
    etree.SubElement(pages_rels, f"{{{NS_RELS}}}Relationship", Id=rid, Type=REL_PAGE, Target=fname)
    etree.SubElement(ct, f"{{{NS_CT}}}Override", PartName="/" + pages_dir + fname, ContentType=CT_PAGE)
    return pe


def _background_color(page) -> str | None:
    """draw.io page colour (``background`` of the model); white/none needs no Visio background."""
    color = parse_color(page.background, None) if page.background else None
    return None if color in (None, "#FFFFFF") else color


def _background_contents(layout, color: str) -> etree._Element:
    """A background page holding one page-sized rectangle in the draw.io page colour."""
    root = etree.Element(v("PageContents"), nsmap=NSMAP)
    root.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    shapes = etree.SubElement(root, v("Shapes"))
    sh = etree.SubElement(shapes, v("Shape"), ID="1", Type="Shape", LineStyle="0", FillStyle="0", TextStyle="0")
    w, h = layout.width_in, layout.height_in
    for n, val, f in (
        ("PinX", w / 2, "ThePage!PageWidth*0.5"), ("PinY", h / 2, "ThePage!PageHeight*0.5"),
        ("Width", w, "ThePage!PageWidth"), ("Height", h, "ThePage!PageHeight"),
        ("LocPinX", w / 2, "Width*0.5"), ("LocPinY", h / 2, "Height*0.5"),
    ):
        cell(sh, n, val, formula=f)
    cell(sh, "LinePattern", 0)
    cell(sh, "FillForegnd", color)
    cell(sh, "FillBkgnd", color)
    cell(sh, "FillPattern", 1)
    cell(sh, "ShdwPattern", 0)
    geo = etree.SubElement(sh, v("Section"), N="Geometry", IX="0")
    for n, val in (("NoFill", 0), ("NoLine", 1), ("NoShow", 0), ("NoSnap", 0), ("NoQuickDrag", 0)):
        cell(geo, n, val)
    for ix, (t, x, y) in enumerate((("RelMoveTo", 0, 0), ("RelLineTo", 1, 0), ("RelLineTo", 1, 1), ("RelLineTo", 0, 1), ("RelLineTo", 0, 0)), start=1):
        row = etree.SubElement(geo, v("Row"), T=t, IX=str(ix))
        cell(row, "X", x)
        cell(row, "Y", y)
    return root


def unique_page_names(names: list[str]) -> list[str]:
    """Visio requires unique (case-insensitive), non-empty page names; draw.io does not."""
    out: list[str] = []
    seen: set[str] = set()
    for i, name in enumerate(names, start=1):
        base = (name or "").strip() or f"Page-{i}"
        cand, n = base, 2
        while cand.lower() in seen:
            cand, n = f"{base} ({n})", n + 1
        seen.add(cand.lower())
        out.append(cand)
    return out


NS_EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
NS_VT = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"


def _fix_app_props(parts: dict[str, bytes], page_names: list[str]) -> None:
    """``docProps/app.xml`` lists the pages (``HeadingPairs``/``TitlesOfParts``) the way
    Visio writes it. The template's heading label (localised, e.g. "Сторінки") is kept;
    without one the list is dropped (the elements are optional)."""
    name = "docProps/app.xml"
    if name not in parts:
        return
    root = etree.fromstring(parts[name], _PARSER)
    heading = None
    for child in list(root):
        if etree.QName(child).localname == "HeadingPairs":
            first = child.find(f".//{{{NS_VT}}}lpstr")
            heading = first.text if first is not None else None
        if etree.QName(child).localname in ("HeadingPairs", "TitlesOfParts"):
            root.remove(child)
    if heading:
        anchor = next((c for c in root if etree.QName(c).localname == "ScaleCrop"), None)
        idx = list(root).index(anchor) + 1 if anchor is not None else len(root)
        hp = etree.Element(f"{{{NS_EP}}}HeadingPairs")
        vec = etree.SubElement(hp, f"{{{NS_VT}}}vector", size="2", baseType="variant")
        etree.SubElement(etree.SubElement(vec, f"{{{NS_VT}}}variant"), f"{{{NS_VT}}}lpstr").text = heading
        etree.SubElement(etree.SubElement(vec, f"{{{NS_VT}}}variant"), f"{{{NS_VT}}}i4").text = str(len(page_names))
        tp = etree.Element(f"{{{NS_EP}}}TitlesOfParts")
        vec = etree.SubElement(tp, f"{{{NS_VT}}}vector", size=str(len(page_names)), baseType="lpstr")
        for n in page_names:
            etree.SubElement(vec, f"{{{NS_VT}}}lpstr").text = n
        root.insert(idx, hp)
        root.insert(idx + 1, tp)
    parts[name] = to_bytes(root)
