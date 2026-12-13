"""``<mxGraphModel>`` -> IR :class:`~drawio2vsdx.ir.Page`.

Handles ``<object>``/``<UserObject>`` wrappers, layers (children of the root cell) and
resolves relative coordinates (groups, containers) into absolute page coordinates.
"""

from __future__ import annotations

import re
from html import escape as html_escape
from pathlib import Path

from lxml import etree

from ..fields import expand as expand_fields
from ..fields import field_marker
from ..ir import Cell, CellKind, Document, Layer, Page, Point, Rect
from .decode import RawDiagram, load_diagrams
from .label import parse_label
from .style import is_true, parse_style, resolve_style

WRAPPER_TAGS = ("object", "UserObject")
# Wrapper attributes that are not user data.
_WRAPPER_RESERVED = {"id", "label", "placeholders", "placeholder", "link", "linkTarget", "tooltip"}


def _user_data(wrapper: etree._Element | None) -> dict[str, str]:
    if wrapper is None:
        return {}
    return {k: v for k, v in wrapper.attrib.items() if k not in _WRAPPER_RESERVED}


def _f(elem: etree._Element | None, name: str, default: float = 0.0) -> float:
    if elem is None:
        return default
    val = elem.get(name)
    if val is None or val == "":
        return default
    try:
        return float(val)
    except ValueError:
        return default


def _point(elem: etree._Element) -> Point:
    return Point(_f(elem, "x"), _f(elem, "y"))


def _iter_cells(root: etree._Element):
    """Yield (mxCell element, wrapper element or None)."""
    for child in root:
        if not isinstance(child.tag, str):
            continue
        if child.tag == "mxCell":
            yield child, None
        elif child.tag in WRAPPER_TAGS:
            inner = child.find("mxCell")
            if inner is None:
                inner = etree.Element("mxCell")
            yield inner, child


def parse_model(raw: RawDiagram) -> Page:
    model = raw.model
    page = Page(
        id=raw.id,
        name=raw.name,
        page_width=_f(model, "pageWidth", 850.0),
        page_height=_f(model, "pageHeight", 1100.0),
        background=model.get("background") or None,
    )
    root = model.find("root")
    if root is None:
        return page

    root_id: str | None = None
    raw_geo: dict[str, etree._Element | None] = {}

    for elem, wrapper in _iter_cells(root):
        cid = (wrapper.get("id") if wrapper is not None else elem.get("id")) or ""
        parent = elem.get("parent")
        if root_id is None and parent is None:
            root_id = cid
            page.attributes = _user_data(wrapper)
            continue
        style = parse_style(elem.get("style"))
        if parent == root_id:
            page.layers.append(
                Layer(
                    id=cid,
                    name=(wrapper.get("label") if wrapper is not None else elem.get("value")) or "",
                    visible=elem.get("visible", "1") != "0",
                    locked=is_true(style, "locked"),
                    attributes=_user_data(wrapper),
                )
            )
            continue

        if elem.get("edge") == "1":
            kind = CellKind.EDGE
        elif elem.get("vertex") == "1":
            kind = CellKind.VERTEX
        else:
            kind = CellKind.GROUP

        attrs = _user_data(wrapper)
        value = wrapper.get("label", "") if wrapper is not None else elem.get("value", "")

        geo = elem.find("mxGeometry")
        raw_geo[cid] = geo
        cell = Cell(
            id=cid,
            kind=kind,
            parent_id=parent,
            layer_id=None,
            value=value,
            style=resolve_style(style, kind == CellKind.EDGE),
            raw_style=style,
            attributes=attrs,
            link=wrapper.get("link") if wrapper is not None else None,
            link_target=wrapper.get("linkTarget") if wrapper is not None else None,
            tooltip=wrapper.get("tooltip") if wrapper is not None else None,
            placeholders=wrapper is not None and wrapper.get("placeholders") == "1",
            placeholder=wrapper.get("placeholder") if wrapper is not None else None,
            visible=elem.get("visible", "1") != "0",
            collapsed=elem.get("collapsed") == "1",
            source_id=elem.get("source"),
            target_id=elem.get("target"),
        )
        if geo is not None:
            cell.rel_geometry = Rect(_f(geo, "x"), _f(geo, "y"), _f(geo, "width"), _f(geo, "height"))
            cell.relative = geo.get("relative") == "1"
            alt = geo.find("mxRectangle[@as='alternateBounds']")
            if cell.collapsed and alt is not None and _f(alt, "width") > 0 and _f(alt, "height") > 0:
                # collapsed container: written expanded (its children are drawn), so use the
                # expanded size draw.io keeps in alternateBounds
                cell.rel_geometry.width, cell.rel_geometry.height = _f(alt, "width"), _f(alt, "height")
        cell.label = parse_label(value, cell.style)
        page.cells[cid] = cell

    layer_ids = {layer.id for layer in page.layers}
    # Children lists (document order == z-order) and top-level list.
    for cell in page.cells.values():
        if cell.parent_id in layer_ids:
            page.top_level.append(cell.id)
        elif cell.parent_id in page.cells:
            page.cells[cell.parent_id].children.append(cell.id)

    origin_cache: dict[str, Point] = {}

    def origin_of(cid: str | None, depth: int = 0) -> Point:
        """Absolute top-left of a container cell (layers have origin 0,0)."""
        if cid is None or cid not in page.cells or depth > 100:
            return Point(0.0, 0.0)
        if cid in origin_cache:
            return origin_cache[cid]
        c = page.cells[cid]
        po = origin_of(c.parent_id, depth + 1)
        g = c.rel_geometry or Rect()
        if c.kind == CellKind.EDGE:
            res = po  # children of edges (labels) are handled by the edge writer
        else:
            res = Point(po.x + g.x, po.y + g.y)
        origin_cache[cid] = res
        return res

    def layer_of(cid: str, depth: int = 0) -> str | None:
        c = page.cells.get(cid)
        if c is None or depth > 100:
            return None
        if c.parent_id in layer_ids:
            return c.parent_id
        return layer_of(c.parent_id, depth + 1) if c.parent_id else None

    for cell in page.cells.values():
        cell.layer_id = layer_of(cell.id)
        geo = raw_geo.get(cell.id)
        po = origin_of(cell.parent_id)
        parent = page.cells.get(cell.parent_id or "")
        if cell.kind == CellKind.EDGE:
            if geo is not None:
                for pt in geo.iterchildren("mxPoint"):
                    p = _point(pt)
                    absp = Point(po.x + p.x, po.y + p.y)
                    if pt.get("as") == "sourcePoint":
                        cell.source_point = absp
                    elif pt.get("as") == "targetPoint":
                        cell.target_point = absp
                    elif pt.get("as") == "offset":
                        cell.offset = p
                arr = geo.find("Array")
                if arr is not None and arr.get("as") == "points":
                    cell.points = [Point(po.x + p.x, po.y + p.y) for p in map(_point, arr.iterchildren("mxPoint"))]
            continue

        rg = cell.rel_geometry
        if rg is None:
            continue
        if geo is not None:
            off = geo.find("mxPoint[@as='offset']")
            if off is not None:
                cell.offset = _point(off)
        if cell.relative:
            if parent is not None and parent.kind == CellKind.EDGE:
                continue  # edge label: placed along the edge later
            pg = parent.geometry if parent is not None and parent.geometry else Rect()
            ox = cell.offset.x if cell.offset else 0.0
            oy = cell.offset.y if cell.offset else 0.0
            cell.geometry = Rect(pg.x + rg.x * pg.width + ox, pg.y + rg.y * pg.height + oy, rg.width, rg.height)
        else:
            cell.geometry = Rect(po.x + rg.x, po.y + rg.y, rg.width, rg.height)

    _resolve_inherit(page)
    # Cells of hidden layers keep visible=True: the writer puts them on a hidden Visio layer.
    return page


def _resolve_inherit(page: Page) -> None:
    """``key=inherit`` (tables: ``strokeColor=inherit``) takes the parent's effective value."""

    def value(cid: str | None, key: str, depth: int = 0) -> str | None:
        c = page.cells.get(cid or "")
        if c is None or depth > 100:
            return None
        val = c.style.get(key)
        if val == "inherit":
            return value(c.parent_id, key, depth + 1)
        return val

    for cell in page.cells.values():
        for key, val in list(cell.style.items()):
            if val == "inherit":
                parent_val = value(cell.parent_id, key)
                if parent_val is None:
                    defaults = resolve_style({}, cell.kind == CellKind.EDGE)
                    parent_val = defaults.get(key)
                if parent_val is None:
                    del cell.style[key]
                else:
                    cell.style[key] = parent_val


def parse_file(path: Path) -> Document:
    doc = Document(source_path=str(path))
    for raw in load_diagrams(Path(path)):
        doc.pages.append(parse_model(raw))
    apply_placeholders(doc)
    return doc


_PLACEHOLDER = re.compile(r"%(date\{.*?\}|[^%^{^}^ ^\"^ '^=^;]+)%")


def apply_placeholders(doc: Document) -> None:
    """Resolve ``%name%`` in labels and tooltips of cells with ``placeholders="1"``, as
    draw.io's ``Graph.replacePlaceholders`` does: the cell's own data, then its ancestors'
    (containers, layer, page data), then the global variables (page, pagenumber, pagecount,
    filename). ``%date%``, ``%time%``, ``%timestamp%`` and ``%date{mask}%`` become Visio
    date fields in labels (draw.io shows the viewing time; so does the field) and the
    conversion time in tooltips.
    A ``placeholder`` attribute makes the label the value of that attribute."""
    filename = Path(doc.source_path).name if doc.source_path else ""
    for index, page in enumerate(doc.pages, 1):
        globals_ = {"page": page.name, "pagenumber": str(index), "pagecount": str(len(doc.pages)), "filename": filename}
        _page_placeholders(page, globals_)


def _lookup(page: Page, layers: dict[str, Layer], cell: Cell, name: str) -> str | None:
    """Value of attribute ``name`` on the cell or its nearest ancestor (layer, page data)."""
    cur: Cell | None = cell
    seen = 0
    while cur is not None and seen < 200:
        if name in cur.attributes:
            return cur.attributes[name]
        parent = cur.parent_id or ""
        if parent in layers:
            if name in layers[parent].attributes:
                return layers[parent].attributes[name]
            break
        cur = page.cells.get(parent)
        seen += 1
    return page.attributes.get(name)


def _page_placeholders(page: Page, globals_: dict[str, str]) -> None:
    layers = {ly.id: ly for ly in page.layers}

    def replace(cell: Cell, text: str, html: bool, fields: bool = True) -> str:
        def one(m: re.Match) -> str:
            name = m.group(1)
            if name in ("label", "tooltip"):
                return m.group(0)
            val = None
            if "{" not in name:
                val = cell.id if name == "id" else _lookup(page, layers, cell, name)
                if val is None:
                    val = globals_.get(name)
            if val is None:
                marker = field_marker(name)
                if marker is None:
                    return m.group(0)
                val, notes = marker
                cell.notes.extend(f"%{name}%: {n}" for n in notes if n not in cell.notes)
                if not fields:
                    val = expand_fields(val)
            return html_escape(val) if html else val

        return _PLACEHOLDER.sub(one, text)

    for cell in page.cells.values():
        html = cell.style.get("html") == "1"
        if cell.placeholders and cell.placeholder:
            val = _lookup(page, layers, cell, cell.placeholder) or ""
            cell.value = html_escape(val) if html else val
            cell.label = parse_label(cell.value, cell.style)
        elif cell.placeholders and "%" in cell.value:
            cell.value = replace(cell, cell.value, html)
            cell.label = parse_label(cell.value, cell.style)
        if cell.placeholders and cell.tooltip and "%" in cell.tooltip:
            cell.tooltip = replace(cell, cell.tooltip, False, fields=False)
