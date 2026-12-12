"""IR page -> ``<PageContents>``: which cells become which Visio shapes, in z-order.

Stage 1 scope: vertices with native geometry. Everything else is reported, never
silently dropped:

* edges -> ``not-implemented`` (stage 2);
* groups and containers are flattened: children become top-level shapes at their
  absolute positions -> ``approx`` (stage 3 writes real Visio groups);
* shapes without native geometry -> dashed placeholder box keeping position and label
  -> ``unsupported`` (stage 4: rendered image);
* hidden cells / hidden layers -> skipped -> ``info``.
"""

from __future__ import annotations

from lxml import etree

from ..ir import Cell, CellKind, Page
from ..mapping.geometry import PathBuilder, ShapeGeometry
from ..mapping.primitives import build_geometry, shape_name
from ..reader.style import parse_color, style_names
from ..report import Level, Report
from .page import PageLayout
from .shape import build_shape
from .xmlutil import NSMAP, v

# Not drawable shapes that only hold a label (draw.io draws nothing but the text).
_PLACEHOLDER_STYLE = {"fillColor": "#F2F2F2", "strokeColor": "#999999", "dashed": "1", "rounded": "0", "shadow": "0"}


def _is_invisible_group(c: Cell) -> bool:
    if c.kind == CellKind.GROUP:
        return True
    if "group" in style_names(c.raw_style) and c.children:
        no_fill = parse_color(c.style.get("fillColor"), "#FFFFFF") is None
        no_line = parse_color(c.style.get("strokeColor"), "#000000") is None
        return no_fill and no_line and not c.label
    return False


class _Writer:
    def __init__(self, page: Page, layout: PageLayout, report: Report | None):
        self.page = page
        self.layout = layout
        self.report = report
        self.next_id = 1
        self.shapes = etree.Element(v("Shapes"))

    def note(self, level: Level, code: str, message: str, cell: str | None = None) -> None:
        if self.report is not None:
            self.report.add(level, code, message, page=self.page.name, cell=cell)

    def visit(self, cid: str) -> None:
        c = self.page.cells.get(cid)
        if c is None:
            return
        if not c.visible:
            self.note(Level.INFO, "hidden", "hidden cell skipped", c.id)
            return
        if c.kind == CellKind.EDGE:
            self.note(Level.UNSUPPORTED, "not-implemented", "edge not converted yet (stage 2)", c.id)
            return
        if c.collapsed:
            self.note(Level.APPROX, "collapsed", "collapsed cell written expanded", c.id)
        if _is_invisible_group(c):
            if c.children:
                self.note(Level.APPROX, "group-flattened", "group written as separate shapes (stage 3: Visio groups)", c.id)
        else:
            self.vertex(c)
            if c.children and any(self.page.cells[ch].kind != CellKind.EDGE for ch in c.children if ch in self.page.cells):
                self.note(Level.APPROX, "container-flattened", "children written as separate shapes (stage 3: containers)", c.id)
        for ch in c.children:
            self.visit(ch)

    def vertex(self, c: Cell) -> None:
        g = c.geometry
        if g is None:
            self.note(Level.WARNING, "no-geometry", "vertex without geometry skipped", c.id)
            return
        if c.relative and g.width == 0 and g.height == 0 and not c.label:
            return
        geo = build_geometry(c.style, g.width, g.height)
        if geo is None:
            name = shape_name(c.style)
            self.note(Level.UNSUPPORTED, "shape-placeholder", f"shape '{name}' has no native geometry yet: dashed placeholder (stage 4: image)", c.id)
            c = _placeholder(c)
            geo = ShapeGeometry(PathBuilder().rect(0, 0, g.width, g.height).fill_and_stroke().paths)
        shape, notes = build_shape(self.next_id, c, geo, self.layout)
        self.next_id += 1
        self.shapes.append(shape)
        for n in notes:
            self.note(Level.APPROX, "style", n, c.id)


def _placeholder(c: Cell) -> Cell:
    from dataclasses import replace

    style = {**c.style, **_PLACEHOLDER_STYLE, "shape": "rect"}
    for k in ("gradientColor", "direction"):
        style.pop(k, None)
    return replace(c, style=style)


def build_page_contents(page: Page, layout: PageLayout, report: Report | None = None) -> etree._Element:
    root = etree.Element(v("PageContents"), nsmap=NSMAP)
    root.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    w = _Writer(page, layout, report)
    for cid in page.top_level:
        w.visit(cid)
    if len(w.shapes):
        root.append(w.shapes)
    return root
