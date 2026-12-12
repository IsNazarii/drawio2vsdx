"""IR page -> ``<PageContents>``: which cells become which Visio shapes, in z-order.

Vertices with native geometry and edges (dynamic connectors glued with ``<Connects>``,
see :mod:`.edge`). Everything else is reported, never silently dropped:

* groups and containers are flattened: children become top-level shapes at their
  absolute positions -> ``approx`` (stage 3 writes real Visio groups);
* shapes without native geometry -> dashed placeholder box keeping position and label
  -> ``unsupported`` (stage 4: rendered image);
* hidden cells / hidden layers -> skipped -> ``info``.
"""

from __future__ import annotations

from lxml import etree

from ..ir import Cell, CellKind, Page, Rect
from ..mapping.geometry import PathBuilder, ShapeGeometry
from ..mapping.primitives import build_geometry, shape_name
from ..reader.style import parse_color, style_names
from ..report import Level, Report
from .edge import (
    ConnectionPoints,
    EdgeLabel,
    EdgePlan,
    Glue,
    build_connector,
    connects,
    follow_connector,
    local_fraction,
)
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
    def __init__(
        self,
        page: Page,
        layout: PageLayout,
        report: Report | None,
        plans: dict[str, EdgePlan],
        edge_notes: dict[str, list[str]],
        reroute: str,
    ):
        self.page = page
        self.layout = layout
        self.report = report
        self.plans = plans
        self.edge_notes = edge_notes
        self.reroute = reroute
        self.next_id = 1
        self.shapes = etree.Element(v("Shapes"))
        self.vertex_shapes: dict[str, etree._Element] = {}  # cell id -> shape
        self.vertex_ids: dict[str, int] = {}  # cell id -> Visio shape ID
        self.pending_edges: list[tuple[Cell, int, etree._Element]] = []  # edge, ID, placeholder
        self.connection_points = ConnectionPoints()
        self.connects: list[etree._Element] = []
        self.shape_ids: dict[str, int] = {}  # every written draw.io cell id -> Visio shape ID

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
            # written after all vertices (glue needs their IDs); the slot keeps the z-order
            slot = etree.Comment(f"edge {c.id}")
            self.shapes.append(slot)
            self.pending_edges.append((c, self.next_id, slot))
            self.next_id += 1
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
        self.vertex_ids[c.id] = self.next_id
        self.shape_ids[c.id] = self.next_id
        self.vertex_shapes[c.id] = shape
        self.next_id += 1
        self.shapes.append(shape)
        for n in notes:
            self.note(Level.APPROX, "style", n, c.id)

    # --- edges ---------------------------------------------------------------------------
    def glue(self, e: Cell, terminal: str | None, fixed: bool, point, end: str) -> Glue | None:
        if not terminal:
            return None
        sheet = self.vertex_ids.get(terminal)
        if sheet is None:
            self.note(Level.APPROX, "edge-unglued", f"{end} end not glued: its terminal is not a Visio shape", e.id)
            return None
        if not fixed:
            return Glue(sheet)
        t = self.page.cells[terminal]
        fx, fy = local_fraction(t, point)
        return Glue(sheet, self.connection_points.add(terminal, fx, fy))

    def edge(self, e: Cell, vid: int, slot: etree._Element) -> None:
        for t in (e.source_id, e.target_id):
            tc = self.page.cells.get(t or "")
            if tc is not None and not tc.visible:
                self.note(Level.INFO, "hidden", "edge to a hidden cell skipped (draw.io does not draw it)", e.id)
                slot.getparent().remove(slot)
                return
        plan = self.plans.get(e.id)
        for n in self.edge_notes.get(e.id, []):
            self.note(Level.APPROX, "edge-route", n, e.id)
        if plan is None:
            self.note(Level.WARNING, "edge-skipped", "edge has no drawable route (missing terminal or end point)", e.id)
            slot.getparent().remove(slot)
            return
        r = plan.route
        begin = self.glue(e, r.source, r.source_fixed, r.points[0], "source")
        end = self.glue(e, r.target, r.target_fixed, r.points[-1], "target")
        shape, notes = build_connector(vid, plan, self.layout, begin, end, self.reroute)
        self.shape_ids[e.id] = vid
        for n in notes:
            self.note(Level.APPROX, "edge-style", n, e.id)
        if e.style.get("jumpStyle") not in (None, "none"):
            self.note(Level.INFO, "line-jumps", "line jumps are drawn by Visio", e.id)
        slot.addprevious(shape)
        # extra labels: separate text shapes right after the connector
        for lb in plan.labels[1:]:
            text = self.label_shape(lb)
            follow_connector(text, vid, lb, plan, self.layout)
            slot.addprevious(text)
            self.note(Level.APPROX, "edge-label", "additional edge label written as a separate text shape that follows the line", lb.cell.id)
        slot.getparent().remove(slot)
        self.connects += connects(vid, begin, end)

    def label_shape(self, lb: EdgeLabel) -> etree._Element:
        from dataclasses import replace

        style = {**lb.style, "fillColor": "none", "strokeColor": "none", "shadow": "0", "rotation": "0"}
        c = replace(lb.cell, style=style, geometry=lb.box, kind=CellKind.VERTEX, label=lb.paragraphs)
        g = lb.box
        geo = ShapeGeometry(PathBuilder().rect(0, 0, g.width, g.height).fill_and_stroke().paths)
        shape, _ = build_shape(self.next_id, c, geo, self.layout)
        self.shape_ids[lb.cell.id] = self.next_id
        self.next_id += 1
        return shape

    def finish(self) -> None:
        for e, vid, slot in self.pending_edges:
            self.edge(e, vid, slot)
        self.connection_points.apply(self.vertex_shapes, self.page, self.layout.scale)


def _placeholder(c: Cell) -> Cell:
    from dataclasses import replace

    style = {**c.style, **_PLACEHOLDER_STYLE, "shape": "rect"}
    for k in ("gradientColor", "direction"):
        style.pop(k, None)
    return replace(c, style=style)


def build_page_contents(
    page: Page,
    layout: PageLayout,
    report: Report | None = None,
    plans: dict[str, EdgePlan] | None = None,
    edge_notes: dict[str, list[str]] | None = None,
    reroute: str = "never",
    shape_ids: dict[str, int] | None = None,
) -> etree._Element:
    """``shape_ids``, when given, receives draw.io cell id -> Visio shape ID (tests, tools)."""
    if plans is None:
        from .edge import plan_edges

        plans, edge_notes = plan_edges(page)
    root = etree.Element(v("PageContents"), nsmap=NSMAP)
    root.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    w = _Writer(page, layout, report, plans, edge_notes or {}, reroute)
    for cid in page.top_level:
        w.visit(cid)
    w.finish()
    if shape_ids is not None:
        shape_ids.update(w.shape_ids)
    if len(w.shapes):
        root.append(w.shapes)
    if w.connects:
        cs = etree.SubElement(root, v("Connects"))
        cs.extend(w.connects)
    return root


def edge_extents(plans: dict[str, EdgePlan], page: Page) -> list[Rect]:
    """Page area covered by visible edges and their labels (for the page size)."""
    out: list[Rect] = []
    for eid, plan in plans.items():
        if page.cells[eid].visible:
            out += plan.extent()
    return out
