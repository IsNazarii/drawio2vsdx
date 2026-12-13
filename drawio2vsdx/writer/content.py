"""IR page -> ``<PageContents>``: which cells become which Visio shapes, in z-order.

Vertices with native geometry and edges (dynamic connectors glued with ``<Connects>``,
see :mod:`.edge`). Everything else is reported, never silently dropped:

* a vertex with children (draw.io group, container, swimlane, table) -> Visio group
  (``Type="Group"``): the parent's own drawing first (none for a plain draw.io group),
  then the children in group coordinates, scaling with the group like Visio's own groups.
  Edges stay on the page (glued to the shapes inside groups), right after the outermost
  group that holds them;
* draw.io layers -> Visio layers (``LayerMember``; hidden/locked layers stay hidden/locked)
  when the page has more than the one default layer;
* shapes without native geometry -> dashed placeholder box keeping position and label
  -> ``unsupported`` (stage 4: rendered image);
* hidden cells -> skipped -> ``info``.
"""

from __future__ import annotations

from lxml import etree

from ..ir import Cell, CellKind, Page, Rect
from ..mapping.geometry import PathBuilder, ShapeGeometry, SubPath
from ..mapping.primitives import build_geometry, shape_name, table_lines
from ..reader.label import label_links
from ..reader.style import parse_color, style_names
from ..report import Level, Report
from ..vector import VectorIcon, VectorPart
from .data import Link, add_data, resolve_link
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
from .xmlutil import NSMAP, cell, fmt, v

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
        self.page_names: dict[str, str] = {}  # draw.io page id -> Visio page name (links)
        self.group_ids: dict[str, int] = {}  # cell id -> its Visio group's ID
        self.shapes = etree.Element(v("Shapes"))
        self.vertex_shapes: dict[str, etree._Element] = {}  # cell id -> shape
        self.vertex_ids: dict[str, int] = {}  # cell id -> Visio shape ID
        self.pending_edges: list[tuple[Cell, int, etree._Element]] = []  # edge, ID, placeholder
        self.connection_points = ConnectionPoints()
        self.connects: list[etree._Element] = []
        self.shape_ids: dict[str, int] = {}  # every written draw.io cell id -> Visio shape ID
        # draw.io layer id -> Visio layer index (empty: no Visio layers on this page)
        self.layers: dict[str, int] = {ly.id: i for i, ly in enumerate(page.layers)} if uses_layers(page) else {}
        self.hidden_layers = {ly.id for ly in page.layers if not ly.visible}
        self.icons: dict = {}
        self.images: list = []  # (rId, Icon) used on this page

    def note(self, level: Level, code: str, message: str, cell: str | None = None) -> None:
        if self.report is not None:
            self.report.add(level, code, message, page=self.page.name, cell=cell)

    # --- layers ------------------------------------------------------------------------------
    def layer_member(self, shape: etree._Element, c: Cell, extra: Cell | None = None) -> None:
        if not self.layers:
            return
        idx = {self.layers[c.layer_id]} if c.layer_id in self.layers else set()
        if extra is not None and extra.layer_id in self.layers:
            # Visio shows a shape while any of its layers is visible: to hide a line with its
            # hidden terminal (as draw.io does) it goes on that layer only (checked in Visio)
            idx = {self.layers[extra.layer_id]}
        if idx:
            insert_cell(shape, "LayerMember", ";".join(str(i) for i in sorted(idx)))

    # --- vertices and groups ------------------------------------------------------------------
    def visit(self, cid: str, into: etree._Element, layout: PageLayout) -> None:
        c = self.page.cells.get(cid)
        if c is None:
            return
        if not c.visible:
            self.note(Level.INFO, "hidden", "hidden cell skipped", c.id)
            return
        for msg in c.notes:
            self.note(Level.APPROX, "placeholder", msg, c.id)
        if c.kind == CellKind.EDGE:
            # written after all vertices (glue needs their IDs), on the page itself; the slot
            # keeps the z-order (after the outermost group that holds the edge)
            slot = etree.Comment("edge")  # placeholder only (cell ids may contain "--")
            self.shapes.append(slot)
            self.pending_edges.append((c, self.next_id, slot))
            self.next_id += 1
            return
        if c.collapsed:
            self.note(Level.APPROX, "collapsed", "collapsed container written expanded (its children are shown)", c.id)
        members = [ch for ch in c.children if ch in self.page.cells and self.page.cells[ch].kind != CellKind.EDGE and self.page.cells[ch].visible]
        if not members:
            if _is_invisible_group(c):
                for ch in c.children:  # only edges or hidden cells
                    self.visit(ch, into, layout)
                return
            self.vertex(c, into, layout)
            for ch in c.children:
                self.visit(ch, into, layout)
            return
        self.group(c, into, layout)

    def group(self, c: Cell, into: etree._Element, layout: PageLayout) -> None:
        frame = self.subtree_bounds(c)
        s = layout.scale
        gid = self.next_id
        self.next_id += 1
        g = etree.SubElement(into, v("Shape"), ID=str(gid), Type="Group", LineStyle="0", FillStyle="0", TextStyle="0")
        gw, gh = frame.width / s, frame.height / s
        cell(g, "PinX", layout.x(frame.x + frame.width / 2))
        cell(g, "PinY", layout.y(frame.y + frame.height / 2))
        cell(g, "Width", gw)
        cell(g, "Height", gh)
        cell(g, "LocPinX", gw / 2, formula="Width*0.5")
        cell(g, "LocPinY", gh / 2, formula="Height*0.5")
        cell(g, "Angle", 0)
        cell(g, "FlipX", 0)
        cell(g, "FlipY", 0)
        cell(g, "ResizeMode", 0)
        cell(g, "ObjType", 8)  # as Visio's groups; 1 when glued (finish)
        self.layer_member(g, c)
        self.shape_ids[c.id] = gid
        self.group_ids[c.id] = gid  # Shape Data, links, tooltip go on the group (selected first)
        inner = etree.SubElement(g, v("Shapes"))
        sub = PageLayout(scale=s, origin_x=frame.x, origin_y=frame.y, width_in=gw, height_in=gh)
        if _is_invisible_group(c):
            # a draw.io group draws nothing itself: edges glue to the Visio group
            self.vertex_ids[c.id] = gid
            self.vertex_shapes[c.id] = g
            self.shape_ids[c.id] = gid
        else:
            self.vertex(c, inner, sub)
            if shape_name(c.style) == "table":
                self.table_lines(c, inner)
        for ch in c.children:
            self.visit(ch, inner, sub)
        if not len(inner):
            g.remove(inner)
        _member_formulas(inner, gid, gw, gh)

    def subtree_bounds(self, c: Cell) -> Rect:
        """Area of a cell and all its visible descendants (vertices) - the Visio group frame."""
        box: Rect | None = None
        stack = [c.id]
        while stack:
            x = self.page.cells.get(stack.pop())
            if x is None or not x.visible or x.kind == CellKind.EDGE:
                continue
            if x.geometry is not None and not (x.relative and x.geometry.width == 0 and x.geometry.height == 0):
                for r in _vertex_extent(x):
                    box = r if box is None else box.union(r)
            stack.extend(x.children)
        if box is None:
            g = c.geometry or Rect()
            box = Rect(g.x, g.y, max(g.width, 1), max(g.height, 1))
        return Rect(box.x, box.y, max(box.width, 0.01), max(box.height, 0.01))

    def table_lines(self, t: Cell, inner: etree._Element) -> None:
        """Row and column lines of a draw.io table, drawn by the table shape itself."""
        tg = t.geometry
        rows = []
        for rid in t.children:
            r = self.page.cells.get(rid)
            if r is None or r.kind == CellKind.EDGE or r.geometry is None:
                continue
            xs = sorted(self.page.cells[ch].geometry.x - tg.x for ch in r.children if ch in self.page.cells and self.page.cells[ch].geometry is not None)
            rows.append((r.geometry.y - tg.y, r.geometry.height, 0.0, xs))
        rows.sort()
        paths = table_lines(t.style, rows, tg.width)
        shape = self.vertex_shapes.get(t.id)
        if shape is None or not paths:
            return
        from .shape import geometry_sections

        first = sum(1 for _ in shape.iterchildren(v("Section")) if _.get("N") == "Geometry")
        text = shape.find(v("Text"))
        tmp = etree.Element(v("Shape"))
        geometry_sections(tmp, ShapeGeometry(paths), tg.width, tg.height, self.layout.scale, first_ix=first)
        for sec in list(tmp):
            if text is not None:
                text.addprevious(sec)
            else:
                shape.append(sec)

    def vertex(self, c: Cell, into: etree._Element, layout: PageLayout) -> None:
        g = c.geometry
        if g is None:
            self.note(Level.WARNING, "no-geometry", "vertex without geometry skipped", c.id)
            return
        if c.relative and g.width == 0 and g.height == 0 and not c.label:
            return
        icon = self.icons.get(c.id)
        if isinstance(icon, VectorIcon):
            self.vector_icon(c, icon, into, layout)
            return
        if icon is not None:
            self.picture(c, icon, into, layout)
            return
        if shape_name(c.style) == "swimlane":
            c = self.swimlane_colours(c)
        geo = build_geometry(c.style, g.width, g.height)
        if geo is None:
            name = shape_name(c.style)
            self.note(Level.UNSUPPORTED, "shape-placeholder", f"shape '{name}' has no native Visio geometry and no picture: dashed placeholder", c.id)
            c = _placeholder(c)
            geo = ShapeGeometry(PathBuilder().rect(0, 0, g.width, g.height).fill_and_stroke().paths)
        shape, notes = build_shape(self.next_id, c, geo, layout)
        self.layer_member(shape, c)
        self.vertex_ids[c.id] = self.next_id
        self.shape_ids[c.id] = self.next_id
        self.vertex_shapes[c.id] = shape
        self.next_id += 1
        into.append(shape)
        for n in notes:
            self.note(Level.APPROX, "style", n, c.id)

    def swimlane_colours(self, c: Cell) -> Cell:
        """A Visio shape has one fill colour: a lane whose title is not filled takes the
        body colour (``swimlaneFillColor``) as its fill and leaves the title unfilled."""
        from dataclasses import replace

        lane = parse_color(c.style.get("swimlaneFillColor"), "#FFFFFF") if c.style.get("swimlaneFillColor") not in (None, "", "none") else None
        head = parse_color(c.style.get("fillColor"), "#FFFFFF")
        if lane is None:
            return c
        if head is None:
            return replace(c, style={**c.style, "fillColor": c.style["swimlaneFillColor"], "gradientColor": "none", "swimlaneHeadFill": "0"})
        if head != lane:
            self.note(Level.APPROX, "style", "swimlane body drawn in the title colour (Visio: one fill colour per shape)", c.id)
        return c

    def picture(self, c: Cell, icon, into: etree._Element, layout: PageLayout) -> None:
        """A shape drawn as an embedded picture (``Type="Foreign"``, as Visio writes an
        inserted PNG); the label stays editable text of the same shape."""
        from dataclasses import replace

        g = c.geometry
        b = PathBuilder().rect(0, 0, g.width, g.height)
        b._mark(False, False)  # frame for selection and glue only
        # the picture is the drawing: no fill/line of the frame (LibreOffice ignores NoFill/NoLine)
        style = {**c.style, "shadow": "0", "fillColor": "none", "strokeColor": "none", "gradientColor": "none"}
        shape, notes = build_shape(self.next_id, replace(c, style=style), ShapeGeometry(b.paths, label_margins=_picture_label_margins(c)), layout)
        shape.set("Type", "Foreign")
        s = layout.scale
        w, h, pad = g.width, g.height, icon.pad
        fw, fh = (w + 2 * pad) / w, (h + 2 * pad) / h
        insert_cell(shape, "ImgOffsetX", -pad / s).set("F", f"ImgWidth*{fmt(-pad / (w + 2 * pad))}")
        insert_cell(shape, "ImgOffsetY", -pad / s).set("F", f"ImgHeight*{fmt(-pad / (h + 2 * pad))}")
        insert_cell(shape, "ImgWidth", (w + 2 * pad) / s).set("F", f"Width*{fmt(fw)}")
        insert_cell(shape, "ImgHeight", (h + 2 * pad) / s).set("F", f"Height*{fmt(fh)}")
        rid = f"rId{len(self.images) + 1}"
        self.images.append((rid, icon))
        fd = etree.Element(v("ForeignData"), ForeignType="Bitmap", CompressionType="JPEG" if icon.ext == "jpeg" else "PNG")
        etree.SubElement(fd, v("Rel")).set("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id", rid)
        shape.append(fd)  # schema order: Cell*, Section*, Text, ForeignData
        self.layer_member(shape, c)
        self.vertex_ids[c.id] = self.next_id
        self.shape_ids[c.id] = self.next_id
        self.vertex_shapes[c.id] = shape
        self.next_id += 1
        into.append(shape)
        if icon.rendered:
            what = "image" if shape_name(c.style) == "image" else f"shape '{shape_name(c.style)}'"
            self.note(Level.APPROX, "shape-image", f"{what} embedded as a picture (rendered by draw.io); the label stays text", c.id)
        for n in notes:
            self.note(Level.APPROX, "style", n, c.id)

    def vector_icon(self, c: Cell, icon: VectorIcon, into: etree._Element, layout: PageLayout) -> None:
        """``--icons vector``: a Visio group with one shape per painted element of draw.io's
        drawing. The group carries the label, glue, connection points and data; its members
        scale with it."""
        from dataclasses import replace

        g = c.geometry
        s = layout.scale
        gid = self.next_id
        self.next_id += 1
        b = PathBuilder().rect(0, 0, g.width, g.height)
        b._mark(False, False)  # frame for selection and glue only
        style = {**c.style, "shadow": "0", "fillColor": "none", "strokeColor": "none", "gradientColor": "none"}
        shape, notes = build_shape(gid, replace(c, style=style), ShapeGeometry(b.paths), layout)
        shape.set("Type", "Group")
        insert_cell(shape, "ObjType", 8)  # 1 when glued (finish)
        inner = etree.SubElement(shape, v("Shapes"))
        sub = PageLayout(scale=s, origin_x=g.x, origin_y=g.y, width_in=g.width / s, height_in=g.height / s)
        for part in icon.parts:
            pc = Cell(id=c.id, kind=CellKind.VERTEX, parent_id=None, layer_id=None, style=_part_style(part), geometry=g)
            paths = []
            for sp in part.paths:
                ops = list(sp.ops)
                if part.fill is not None and ops[-1][0] != "Z":
                    ops.append(("Z",))  # SVG fills open figures as if closed; Visio does not
                paths.append(SubPath(ops, fill=part.fill is not None, stroke=part.stroke is not None))
            member, _ = build_shape(self.next_id, pc, ShapeGeometry(paths), sub, draw_text=False)
            self.next_id += 1
            inner.append(member)
        if not len(inner):
            shape.remove(inner)
        _member_formulas(inner, gid, g.width / s, g.height / s)
        self.layer_member(shape, c)
        self.vertex_ids[c.id] = gid
        self.shape_ids[c.id] = gid
        self.vertex_shapes[c.id] = shape
        into.append(shape)
        self.note(Level.INFO, "shape-vector", f"shape '{shape_name(c.style)}' drawn as {len(icon.parts)} Visio shapes (draw.io's drawing)", c.id)
        for n in icon.notes:
            self.note(Level.APPROX, "shape-vector", n, c.id)
        for n in notes:
            self.note(Level.APPROX, "style", n, c.id)

    # --- edges ---------------------------------------------------------------------------
    def _descendants(self, cid: str) -> set[str]:
        out: set[str] = set()
        stack = list(self.page.cells[cid].children)
        while stack:
            x = stack.pop()
            if x in out or x not in self.page.cells:
                continue
            out.add(x)
            stack.extend(self.page.cells[x].children)
        return out

    def glue(self, e: Cell, terminal: str | None, fixed: bool, point, end: str) -> Glue | None:
        if not terminal:
            return None
        if terminal in getattr(self, "unglue_groups", ()):
            self.note(Level.APPROX, "edge-unglued", f"{end} end not glued: its terminal is a group whose members have glued lines (Visio cannot keep both)", e.id)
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
        hidden_layer_terminal = None
        for t in (e.source_id, e.target_id):
            tc = self.page.cells.get(t or "")
            if tc is not None and not tc.visible:
                self.note(Level.INFO, "hidden", "edge to a hidden cell skipped (draw.io does not draw it)", e.id)
                slot.getparent().remove(slot)
                return
            if tc is not None and tc.layer_id in self.hidden_layers:
                hidden_layer_terminal = tc  # draw.io hides the edge with its terminal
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
        self.layer_member(shape, e, hidden_layer_terminal)
        self.shape_ids[e.id] = vid
        for n in notes:
            self.note(Level.APPROX, "edge-style", n, e.id)
        if e.style.get("jumpStyle") not in (None, "none"):
            self.note(Level.INFO, "line-jumps", "line jumps are drawn by Visio", e.id)
        slot.addprevious(shape)
        # extra labels: separate text shapes right after the connector
        for lb in plan.labels[1:]:
            text = self.label_shape(lb)
            self.layer_member(text, e, hidden_layer_terminal)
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
        # Visio cannot do both: a glued group must be placeable (ObjType=1), but then lines
        # glued to its members stop following them (checked in Visio, D-038). Members win.
        terms = set()
        for e, _, _ in self.pending_edges:
            plan = self.plans.get(e.id)
            if plan is not None:
                terms |= {plan.route.source, plan.route.target}
        terms.discard(None)
        self.unglue_groups = {
            cid for cid in terms
            if cid in self.vertex_shapes and self.vertex_shapes[cid].get("Type") == "Group" and self._descendants(cid) & terms
        }
        for e, vid, slot in self.pending_edges:
            self.edge(e, vid, slot)
        # Visio marks glue targets as placeable (ObjType=1). Without it a connector glued to a
        # member of a group does not follow when the member or the group moves.
        targets = {int(c.get("ToSheet")) for c in self.connects}
        # (A glued group too: Visio writes 1 instead of its usual 8 and only then moves the line.)
        for shape in self.vertex_shapes.values():
            if int(shape.get("ID")) not in targets:
                continue
            obj = shape.find(v("Cell") + "[@N='ObjType']")
            if obj is None:
                insert_cell(shape, "ObjType", 1)
            else:
                obj.set("V", "1")
        self.connection_points.apply(self.vertex_shapes, self.page, self.layout.scale)
        self.user_data()

    def user_data(self) -> None:
        """Shape Data, hyperlinks and screen tips on the shape that stands for each cell
        (the Visio group for groups and containers, the connector for edges)."""
        by_id = {int(s.get("ID")): s for s in self.shapes.iter(v("Shape"))}
        for cid, sid in self.shape_ids.items():
            c = self.page.cells.get(cid)
            shape = by_id.get(self.group_ids.get(cid, sid))
            if c is None or shape is None:
                continue
            links: list[Link] = []
            hrefs = ([c.link] if c.link else []) + label_links(c.value, c.style)
            for i, href in enumerate(hrefs):
                link, why = resolve_link(href, self.page_names)
                if link is None:
                    if why:
                        self.note(Level.UNSUPPORTED, "link", f"{why}: not written", cid)
                    continue
                link.new_window = i == 0 and c.link is not None and c.link_target == "_blank"
                links.append(link)
                if i > 0 or c.link is None:
                    self.note(Level.APPROX, "label-link", "link inside the label written as a hyperlink of the whole shape", cid)
            if c.attributes or links or c.tooltip:
                add_data(shape, c.attributes, links, c.tooltip)


def uses_layers(page: Page) -> bool:
    """Visio layers are written unless the page has only draw.io's single default layer."""
    if len(page.layers) > 1:
        return True
    return any(ly.name or not ly.visible or ly.locked for ly in page.layers)


def layer_names(page: Page) -> list[str]:
    """Visio layer names (unique, non-empty): draw.io shows an unnamed first layer as 'Background'."""
    out: list[str] = []
    for i, ly in enumerate(page.layers):
        base = ly.name.strip() or ("Background" if i == 0 else f"Layer {i + 1}")
        name, n = base, 2
        while name.lower() in (o.lower() for o in out):
            name, n = f"{base} ({n})", n + 1
        out.append(name)
    return out


def insert_cell(shape: etree._Element, name: str, value) -> etree._Element:
    """Add a shape-level ``<Cell>`` before the first ``Section``/``Text``/``Shapes`` child."""
    el = etree.Element(v("Cell"), N=name, V=fmt(value))
    anchor = next((ch for ch in shape if ch.tag in (v("Section"), v("Text"), v("Shapes"), v("Trigger"))), None)
    if anchor is not None:
        anchor.addprevious(el)
    else:
        shape.append(el)
    return el


def _vertex_extent(c: Cell) -> list[Rect]:
    from ..ir import _cell_extent

    return _cell_extent(c)


def _member_formulas(inner: etree._Element, gid: int, gw: float, gh: float) -> None:
    """Members scale with their group, as in a group made by Visio (``Sheet.G!Width*f``)."""
    for sh in inner.iterchildren(v("Shape")):
        for name, span, ref in (("PinX", gw, "Width"), ("PinY", gh, "Height"), ("Width", gw, "Width"), ("Height", gh, "Height")):
            el = next((c for c in sh.iterchildren(v("Cell")) if c.get("N") == name), None)
            if el is None or not span:
                continue
            el.set("F", f"Sheet.{gid}!{ref}*{fmt(float(el.get('V')) / span)}")


def _picture_label_margins(c: Cell) -> tuple[float, float, float, float]:
    """Label area of drawn shapes whose label is not centred in the whole box."""
    if shape_name(c.style) == "umlLifeline":  # in the head (``size``, default 40)
        from ..reader.style import get_float

        return (0.0, 0.0, 0.0, max(0.0, c.geometry.height - get_float(c.style, "size", 40)))
    return (0.0, 0.0, 0.0, 0.0)


def _part_style(part: VectorPart) -> dict[str, str]:
    st = {
        "fillColor": part.fill or "none",
        "strokeColor": part.stroke or "none",
        "strokeWidth": fmt(part.stroke_width),
        "fillOpacity": fmt(part.fill_opacity * 100),
        "strokeOpacity": fmt(part.stroke_opacity * 100),
        "shadow": "0",
        "rounded": "0",
    }
    if part.dash and part.stroke_width > 0:
        st["dashed"] = "1"
        st["dashPattern"] = " ".join(fmt(d / part.stroke_width) for d in part.dash)
    return st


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
    icons: dict | None = None,
    images: list | None = None,
    page_names: dict[str, str] | None = None,
) -> etree._Element:
    """``shape_ids``, when given, receives draw.io cell id -> Visio shape ID (tests, tools).
    ``icons``: cell id -> :class:`~drawio2vsdx.icons.Icon` for shapes drawn as pictures;
    ``images`` receives (relationship id, Icon) for the page's ``.rels``;
    ``page_names``: draw.io page id -> Visio page name, for links to pages."""
    if plans is None:
        from .edge import plan_edges

        plans, edge_notes = plan_edges(page)
    root = etree.Element(v("PageContents"), nsmap=NSMAP)
    root.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    w = _Writer(page, layout, report, plans, edge_notes or {}, reroute)
    w.icons = icons or {}
    w.page_names = page_names if page_names is not None else {page.id: page.name}
    for cid in page.top_level:
        w.visit(cid, w.shapes, layout)
    w.finish()
    if shape_ids is not None:
        shape_ids.update(w.shape_ids)
    if images is not None:
        images.extend(w.images)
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
