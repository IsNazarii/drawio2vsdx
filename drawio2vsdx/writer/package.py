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
from typing import BinaryIO

from lxml import etree

from ..ir import CellKind, Document
from ..reader.style import parse_color
from ..report import Level, Report
from .content import build_page_contents, edge_extents, layer_names, uses_layers
from .data import add_data
from .edge import plan_edges
from .page import DEFAULT_SCALE, MIN_READABLE_SCALE, PAPER_A3, build_page_sheet, compute_layout, print_setup
from .xmlutil import CT_PAGE, NS_CT, NS_R, NS_RELS, NSMAP, REL_IMAGE, REL_PAGE, REL_PAGES, cell, to_bytes, v

PAGES_DIR = "visio/pages/"
_PARSER = etree.XMLParser(resolve_entities=False, no_network=True, remove_blank_text=False)


@dataclass
class WriteOptions:
    scale: float = DEFAULT_SCALE
    use_page_size: bool = False
    template: Path | None = None
    reroute: str = "never"  # never | asneeded | freely (Visio ConFixedCode)
    icons: str = "vector"  # vector | image | placeholder: shapes without native geometry (stages 4, 6; D-057)
    drawio: Path | None = None  # draw.io Desktop for icon pictures (None: look it up)
    icon_cache: Path | None = None  # None: user cache folder
    use_icon_cache: bool = True
    icon_scale: float = 3.0  # picture pixels per draw.io pixel
    fetch_images: bool = False  # let draw.io load http(s) images
    paper: str = "auto"  # auto | a4 | a3: sheet the drawing is printed on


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
    out: str | Path | BinaryIO,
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
    icons = collect_icons(doc, options, report)
    media = _Media()
    backgrounds = [i for i, page in enumerate(doc.pages) if _background_color(page)]
    names = unique_page_names([p.name for p in doc.pages] + [f"Background-{doc.pages[i].name or i + 1}" for i in backgrounds])
    bg_ids = {i: len(doc.pages) + k for k, i in enumerate(backgrounds)}
    page_names = {p.id: n for p, n in zip(doc.pages, names)}
    layouts = []
    for i, page in enumerate(doc.pages, start=1):
        plans, edge_notes = plan_edges(page)
        layout = compute_layout(page, options.scale, options.use_page_size, edge_extents(plans, page))
        layouts.append(layout)
        kind, _, print_scale = print_setup(layout.width_in, layout.height_in, options.paper)
        if report is not None and print_scale < MIN_READABLE_SCALE:
            sheet_name = "A3" if kind == PAPER_A3 else "A4"
            report.add(Level.WARNING, "print-scale", f"prints on one {sheet_name} sheet at {print_scale:.0%}: labels may be too small to read", page=page.name)
        layers = None
        if uses_layers(page):
            layers = [(n, ly.visible, ly.locked) for n, ly in zip(layer_names(page), page.layers)]
        sheet = build_page_sheet(base_sheet, layout, layers, options.paper)
        if page.attributes:
            add_data(sheet, page.attributes, [], None)  # page data -> the page's Shape Data
        pe = _page_entry(pages_root, pages_rels, ct, pages_dir, i, names[i - 1], sheet)
        if i - 1 in bg_ids:
            pe.set("BackPage", str(bg_ids[i - 1]))
        ids: dict[str, int] = {}
        page_icons = {cid: icon for (pi, cid), icon in icons.items() if pi == i - 1}
        images: list[tuple[str, object]] = []
        parts[pages_dir + f"page{i}.xml"] = to_bytes(
            build_page_contents(page, layout, report, plans, edge_notes, options.reroute, ids, page_icons, images, page_names)
        )
        if images:
            prels = etree.Element(f"{{{NS_RELS}}}Relationships", nsmap={None: NS_RELS})
            for rid, icon in images:
                target = media.add(icon, parts, ct)
                etree.SubElement(prels, f"{{{NS_RELS}}}Relationship", Id=rid, Type=REL_IMAGE, Target="../media/" + target)
            parts[_rels_name(pages_dir + f"page{i}.xml")] = to_bytes(prels)
        if shape_ids is not None:
            shape_ids.append(ids)
    for k, i in enumerate(backgrounds):
        n = len(doc.pages) + k + 1
        pe = _page_entry(pages_root, pages_rels, ct, pages_dir, n, names[n - 1], build_page_sheet(base_sheet, layouts[i], paper=options.paper))
        pe.set("Background", "1")
        parts[pages_dir + f"page{n}.xml"] = to_bytes(_background_contents(layouts[i], _background_color(doc.pages[i])))

    parts[pages_part] = to_bytes(pages_root)
    parts[_rels_name(pages_part)] = to_bytes(pages_rels)
    parts["[Content_Types].xml"] = to_bytes(ct)
    _fix_app_props(parts, names)
    _hide_page_breaks(parts)

    order = ["[Content_Types].xml"] + [n for n in parts if n != "[Content_Types].xml"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in order:
            zf.writestr(name, parts[name])
    data = buf.getvalue()
    if hasattr(out, "write"):
        out.write(data)
    else:
        Path(out).write_bytes(data)


class _Media:
    """``visio/media/imageN.ext``, one per distinct picture in the document."""

    def __init__(self) -> None:
        self.names: dict[str, str] = {}

    def add(self, icon, parts: dict[str, bytes], ct: etree._Element) -> str:
        name = self.names.get(icon.key)
        if name is None:
            name = f"image{len(self.names) + 1}.{icon.ext}"
            self.names[icon.key] = name
            parts["visio/media/" + name] = icon.data
            exts = {d.get("Extension", "").lower() for d in ct.iterchildren(f"{{{NS_CT}}}Default")}
            if icon.ext not in exts:
                mime = {"png": "image/png", "jpeg": "image/jpeg"}[icon.ext]
                first_override = next(ct.iterchildren(f"{{{NS_CT}}}Override"), None)
                el = etree.Element(f"{{{NS_CT}}}Default", Extension=icon.ext, ContentType=mime)
                if first_override is not None:
                    first_override.addprevious(el)
                else:
                    ct.append(el)
        return name


def collect_icons(doc: Document, options: WriteOptions, report: Report | None) -> dict[tuple[int, str], object]:
    """Pictures for every vertex without native geometry, rendered in one draw.io run.

    Returns {(page index, cell id): Icon}; cells missing from it get the dashed placeholder.
    """
    from ..icons import (
        IconRenderer,
        IconRequest,
        RenderError,
        data_image,
        default_cache_dir,
        find_drawio,
        picture_pad,
        render_style,
    )
    from ..mapping.primitives import build_geometry

    if options.icons not in ("image", "vector"):
        return {}
    out: dict[tuple[int, str], object] = {}
    wanted: dict[tuple[int, str], IconRequest] = {}
    for pi, page in enumerate(doc.pages):
        for c in page.cells.values():
            if c.kind != CellKind.VERTEX or not c.visible or c.geometry is None:
                continue
            g = c.geometry
            if g.width <= 0 or g.height <= 0:
                continue
            if build_geometry(c.style, g.width, g.height) is not None:
                continue
            direct = data_image(c.style) if c.style.get("shape") == "image" else None
            if direct is not None:
                out[(pi, c.id)] = direct
                continue
            img = c.style.get("image", "")
            if img.startswith(("http://", "https://")) and not options.fetch_images:
                if report is not None:
                    report.add(Level.WARNING, "image-not-fetched", "image from the web not downloaded (use --fetch-images): placeholder", page=page.name, cell=c.id)
                continue
            wanted[(pi, c.id)] = IconRequest(render_style(c.raw_style), g.width, g.height, picture_pad(c.style))
    if not wanted:
        return out
    cache = None
    if options.use_icon_cache:
        cache = options.icon_cache or default_cache_dir()
    renderer = IconRenderer(find_drawio(options.drawio), cache, options.icon_scale)
    try:
        if options.icons == "vector":
            vectors = renderer.render_vectors(list(wanted.values()))
            for key, req in list(wanted.items()):
                vec = vectors.get(req.key(1, "svg"))
                if vec is not None and vec.parts:
                    out[key] = vec
                    del wanted[key]  # the rest (images, text in the drawing) become pictures
        icons = renderer.render(list(wanted.values())) if wanted else {}
    except RenderError as exc:
        if report is not None:
            report.add(Level.WARNING, "icons-not-rendered", f"{exc}: shapes without native geometry written as placeholders")
        return out
    for key, req in wanted.items():
        icon = icons.get(req.key(renderer.scale))
        if icon is not None:
            out[key] = icon
    return out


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


def _hide_page_breaks(parts: dict[str, bytes]) -> None:
    """Open without the page-break view: its dashed sheet edges and margin frame look like
    part of the drawing. Done here, not in the template, so that any template works."""
    name = "visio/windows.xml"
    if name not in parts:
        return
    root = etree.fromstring(parts[name], _PARSER)
    for el in root.iter(v("ShowPageBreaks")):
        el.text = "0"
    parts[name] = to_bytes(root)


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
