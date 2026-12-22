"""IR edge -> Visio dynamic connector (1-D shape) + ``<Connect>`` glue + label shapes.

The route is the polyline draw.io draws (:mod:`..mapping.route`). The connector is
written like Visio's own "Dynamic connector" master, but standalone (the template has no
masters), so every master cell that matters is written explicitly:

* local origin at the Begin point: ``Width=GUARD(EndX-BeginX)``, ``Height=GUARD(EndY-BeginY)``,
  ``LocPin = Width*0.5, Height*0.5``, ``PinX = GUARD((BeginX+EndX)/2)``;
* ``BeginX/Y``, ``EndX/Y`` with ``_WALKGLUE`` formulas (dynamic glue to the shape) or
  ``PAR(PNT(Sheet.N!Connections.Xk, ...))`` (glue to a connection point: draw.io
  ``exitX/exitY``/``entryX/entryY``);
* ``ObjType=2`` (routable), ``ConFixedCode`` from ``--reroute``;
* the label is the connector's text, its position a ``Control`` handle (``TextPosition``)
  as in the master, so it can be dragged in Visio.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from lxml import etree

from ..ir import Cell, CellKind, Page, Point, Rect, TextParagraph
from ..mapping.route import Route, compute_routes
from ..reader.style import DEFAULT_LABEL_BG, LINE_ARCSIZE, get_float, is_true, parse_color
from .page import PageLayout
from .shape import line_cells, shadow_cells
from .text import align_baseline, base_format, estimate_size, spacing, write_text_sections
from .xmlutil import cell, fmt, v

# --reroute -> ConFixedCode (0 reroute freely, 1 as needed, 2 never; Microsoft docs)
REROUTE = {"never": 2, "asneeded": 1, "freely": 0}

# (draw.io arrow, filled) -> Visio BeginArrow/EndArrow index. Exact pairs are draw.io's own
# VsdxExport ARROWS_MAP and agree with its VSDX importer table. [VERIFY on ref-connectors]
ARROWS: dict[tuple[str, bool], int] = {
    ("none", True): 0, ("none", False): 0,
    ("open", True): 1, ("open", False): 1,
    ("openThin", True): 7, ("openThin", False): 7,
    ("block", True): 4, ("block", False): 14,
    ("classic", True): 5, ("classic", False): 17,
    ("oval", True): 10, ("oval", False): 20,
    ("box", True): 11, ("box", False): 21,
    ("diamond", False): 22,
    ("blockThin", True): 2, ("blockThin", False): 15,
    ("doubleBlock", True): 39, ("doubleBlock", False): 40,
    ("dash", True): 23, ("dash", False): 23,
    ("ERone", True): 24, ("ERone", False): 24,
    ("ERmandOne", True): 25, ("ERmandOne", False): 25,
    ("ERmany", True): 27, ("ERmany", False): 27,
    ("ERoneToMany", True): 28, ("ERoneToMany", False): 28,
    ("ERzeroToMany", True): 29, ("ERzeroToMany", False): 29,
    ("ERzeroToOne", True): 30, ("ERzeroToOne", False): 30,
    ("openAsync", True): 9, ("openAsync", False): 9,
}
# Indices checked against Visio's own rendering of arrows 0..45 (tests/visio/refs/arrows.ps1,
# D-037). Visio has no filled diamond: a filled draw.io diamond becomes the outline one.
# draw.io markers without a Visio counterpart -> closest arrow (reported as approx).
ARROW_FALLBACK = {
    "diamond": "diamond",  # filled -> outline (see above)
    "classicThin": "classic",
    "diamondThin": "diamond",
    "async": "openAsync",
    "halfCircle": "oval",
    "circle": "oval",
    "circlePlus": "oval",
    "cross": "dash",
    "baseDash": "dash",
    "manyOptional": "ERzeroToMany",
}
DEFAULT_MARKERSIZE = 6.0
# draw.io jumpStyle -> Visio ConLineJumpStyle (1 arc, 2 gap, 3 square). [VERIFY]
JUMP_STYLES = {"arc": 1, "gap": 2, "sharp": 3, "line": 2}


def arrow_index(name: str | None, filled: bool) -> tuple[int, str | None]:
    """(Visio arrow index, approximation note or None)."""
    name = (name or "none").strip() or "none"
    if (name, filled) in ARROWS:
        return ARROWS[(name, filled)], None
    alt = ARROW_FALLBACK.get(name)
    if alt == name:
        return ARROWS[(alt, False)], f"filled '{name}' arrow drawn as an outline (Visio has no filled one)"
    if alt is not None:
        key = (alt, filled) if (alt, filled) in ARROWS else (alt, not filled)
        return ARROWS[key], f"arrow '{name}' drawn as Visio '{alt}' arrow"
    return ARROWS[("classic", filled)], f"arrow '{name}' unknown: classic arrow written"


def arrow_size(px: float) -> int:
    """draw.io marker size (px) -> Visio arrow size 0..6 (draw.io's default 6 = Visio medium).

    [VERIFY on ref-connectors] draw.io's exporter buckets sizes as <=2,3,5,7,9,22 but
    writes its own default (unset) as medium; this keeps one consistent table.
    """
    for limit, idx in ((2, 0), (4, 1), (6, 2), (8, 3), (12, 4), (22, 5)):
        if px <= limit:
            return idx
    return 6


@dataclass
class EdgeLabel:
    cell: Cell  # the edge itself or a child label cell
    paragraphs: list[TextParagraph]
    style: dict[str, str]
    x: float  # centre, page px
    y: float
    width: float  # text box incl. spacing, px
    height: float

    @property
    def box(self) -> Rect:
        return Rect(self.x - self.width / 2, self.y - self.height / 2, self.width, self.height)


@dataclass
class EdgePlan:
    edge: Cell
    route: Route
    labels: list[EdgeLabel] = field(default_factory=list)

    def extent(self) -> list[Rect]:
        pts = self.route.points
        xs, ys = [p.x for p in pts], [p.y for p in pts]
        out = [Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))]
        out += [lb.box for lb in self.labels]
        return out


def _label(cell: Cell, paragraphs: list[TextParagraph], style: dict[str, str], cx: float, cy: float) -> EdgeLabel:
    tw, th = estimate_size(paragraphs, base_format(style))
    ml, mt, mr, mb = spacing(style)
    return EdgeLabel(cell, paragraphs, style, cx, cy, tw + ml + mr + 2, th + mt + mb)


def plan_edges(page: Page) -> tuple[dict[str, EdgePlan], dict[str, list[str]]]:
    """Routes and label positions of every edge on ``page`` (+ notes per edge id)."""
    routes, notes = compute_routes(page)
    plans: dict[str, EdgePlan] = {}
    for eid, route in routes.items():
        e = page.cells[eid]
        plan = EdgePlan(e, route)
        if e.label and any(p.text.strip() for p in e.label):
            g = e.rel_geometry or Rect()
            pt = route.point_at(g.x, g.y, e.offset)
            plan.labels.append(_label(e, e.label, e.style, pt.x, pt.y))
        for cid in e.children:
            ch = page.cells.get(cid)
            if ch is None or ch.kind == CellKind.EDGE or not ch.visible or not ch.label or not any(p.text.strip() for p in ch.label):
                continue
            g = ch.rel_geometry or Rect()
            if ch.relative:
                pt = route.point_at(g.x, g.y, ch.offset)
            else:  # absolute child of an edge: offset from the edge's origin (rare)
                pt = Point(g.x, g.y)
            plan.labels.append(_label(ch, ch.label, ch.style, pt.x + g.width / 2, pt.y + g.height / 2))
        plans[eid] = plan
    return plans, notes


# --- connection points -----------------------------------------------------------------------
def local_fraction(c: Cell, p: Point) -> tuple[float, float]:
    """Page point ``p`` (px) as fractions (x of Width, y of Height, Visio local: y up) of
    vertex ``c``, undoing its rotation and flips (Visio applies them to local coordinates)."""
    g = c.geometry
    assert g is not None
    cx, cy = g.x + g.width / 2, g.y + g.height / 2
    x, y = p.x, p.y
    rot = get_float(c.style, "rotation", 0)
    if rot:
        a = math.radians(-rot)
        dx, dy = x - cx, y - cy
        x, y = cx + dx * math.cos(a) - dy * math.sin(a), cy + dy * math.cos(a) + dx * math.sin(a)
    lx = (x - g.x) / g.width if g.width else 0.5
    ly = (y - g.y) / g.height if g.height else 0.5
    if is_true(c.style, "flipH"):
        lx = 1 - lx
    if is_true(c.style, "flipV"):
        ly = 1 - ly
    return lx, 1 - ly


class ConnectionPoints:
    """Connection rows to add to vertex shapes (glue targets for exit/entry constraints)."""

    def __init__(self) -> None:
        self.rows: dict[str, list[tuple[float, float]]] = {}

    def add(self, cid: str, fx: float, fy: float) -> int:
        """Returns the 0-based row index (Visio names it ``Connections.X{ix+1}``)."""
        rows = self.rows.setdefault(cid, [])
        for i, (x, y) in enumerate(rows):
            if abs(x - fx) < 1e-6 and abs(y - fy) < 1e-6:
                return i
        rows.append((round(fx, 6), round(fy, 6)))
        return len(rows) - 1

    def apply(self, shapes: dict[str, etree._Element], page: Page, scale: float) -> None:
        for cid, rows in self.rows.items():
            shape = shapes.get(cid)
            c = page.cells.get(cid)
            if shape is None or c is None or c.geometry is None:
                continue
            w, h = c.geometry.width / scale, c.geometry.height / scale
            sec = etree.Element(v("Section"), N="Connection")
            for ix, (fx, fy) in enumerate(rows):
                r = etree.SubElement(sec, v("Row"), IX=str(ix))
                cell(r, "X", w * fx, formula=f"Width*{fmt(fx)}")
                cell(r, "Y", h * fy, formula=f"Height*{fmt(fy)}")
                cell(r, "DirX", 0)
                cell(r, "DirY", 0)
                cell(r, "Type", 0)
                cell(r, "AutoGen", 0)
            # before the first Geometry section (Visio's section order), else before Text
            anchor = next((s for s in shape.iterchildren(v("Section")) if s.get("N") == "Geometry"), None)
            if anchor is None:
                anchor = shape.find(v("Text"))
            if anchor is None:
                anchor = shape.find(v("Shapes"))  # a Visio group (draw.io group as glue target)
            if anchor is not None:
                anchor.addprevious(sec)
            else:
                shape.append(sec)


# --- the connector -----------------------------------------------------------------------------
@dataclass
class Glue:
    """One end of a connector glued to a Visio shape."""

    sheet: int
    point_row: int | None = None  # connection row index, None = dynamic glue (whole shape)


def _flatten_curved(pts: list[Point], steps: int = 8) -> list[Point]:
    """draw.io ``curved=1``: quadratic segments through the midpoints (mxShape.addPoints)."""
    if len(pts) < 3:
        return pts
    out = [pts[0]]
    start = pts[0]

    def quad(p0: Point, c: Point, p1: Point) -> None:
        for i in range(1, steps + 1):
            t = i / steps
            a, b, d = (1 - t) ** 2, 2 * (1 - t) * t, t * t
            out.append(Point(a * p0.x + b * c.x + d * p1.x, a * p0.y + b * c.y + d * p1.y))

    for i in range(1, len(pts) - 2):
        mid = Point((pts[i].x + pts[i + 1].x) / 2, (pts[i].y + pts[i + 1].y) / 2)
        quad(start, pts[i], mid)
        start = mid
    quad(start, pts[-2], pts[-1])
    return out


def _dedupe(pts: list[Point]) -> list[Point]:
    out = [pts[0]]
    for p in pts[1:]:
        if abs(p.x - out[-1].x) > 1e-9 or abs(p.y - out[-1].y) > 1e-9:
            out.append(p)
    if len(out) == 1:
        out.append(out[0])
    return out


def build_connector(
    vid: int,
    plan: EdgePlan,
    layout: PageLayout,
    begin: Glue | None,
    end: Glue | None,
    reroute: str = "never",
) -> tuple[etree._Element, list[str]]:
    """The connector shape (with the main label, if any). Returns (shape, approx notes)."""
    e = plan.edge
    style = e.style
    s = layout.scale
    notes: list[str] = []
    pts = _dedupe(plan.route.points)
    curved = is_true(style, "curved")
    if curved and len(pts) > 2:
        pts = _flatten_curved(pts)
        notes.append("curved edge written as a polyline (Visio curves it when it reroutes)")
    bx, by = layout.x(pts[0].x), layout.y(pts[0].y)
    ex, ey = layout.x(pts[-1].x), layout.y(pts[-1].y)

    shape = etree.Element(v("Shape"), ID=str(vid), NameU=f"Dynamic connector.{vid}", Name=f"Dynamic connector.{vid}", Type="Shape", LineStyle="0", FillStyle="0", TextStyle="0")
    cell(shape, "PinX", (bx + ex) / 2, formula="GUARD((BeginX+EndX)/2)")
    cell(shape, "PinY", (by + ey) / 2, formula="GUARD((BeginY+EndY)/2)")
    cell(shape, "Width", ex - bx, formula="GUARD(EndX-BeginX)")
    cell(shape, "Height", ey - by, formula="GUARD(EndY-BeginY)")
    cell(shape, "LocPinX", (ex - bx) / 2, formula="GUARD(Width*0.5)")
    cell(shape, "LocPinY", (ey - by) / 2, formula="GUARD(Height*0.5)")
    cell(shape, "Angle", 0, formula="GUARD(0DA)")
    cell(shape, "FlipX", 0, formula="GUARD(FALSE)")
    cell(shape, "FlipY", 0, formula="GUARD(FALSE)")
    cell(shape, "ResizeMode", 0)

    def end_formulas(glue: Glue | None, first: str, second: str) -> tuple[str, str]:
        if glue is not None and glue.point_row is not None:
            n = glue.point_row + 1
            f = f"PAR(PNT(Sheet.{glue.sheet}!Connections.X{n},Sheet.{glue.sheet}!Connections.Y{n}))"
            return f, f
        f = f"_WALKGLUE({first},{second},WalkPreference)"
        return f, f

    fbx, fby = end_formulas(begin, "BegTrigger", "EndTrigger")
    fex, fey = end_formulas(end, "EndTrigger", "BegTrigger")
    cell(shape, "BeginX", bx, formula=fbx)
    cell(shape, "BeginY", by, formula=fby)
    cell(shape, "EndX", ex, formula=fex)
    cell(shape, "EndY", ey, formula=fey)
    cell(shape, "BegTrigger", 2, formula=f"_XFTRIGGER(Sheet.{begin.sheet}!EventXFMod)" if begin else None)
    cell(shape, "EndTrigger", 2, formula=f"_XFTRIGGER(Sheet.{end.sheet}!EventXFMod)" if end else None)
    # master "Dynamic connector" behaviour cells
    cell(shape, "LockHeight", 1)
    cell(shape, "LockCalcWH", 1)
    cell(shape, "NoAlignBox", 1)
    cell(shape, "DynFeedback", 2)
    cell(shape, "GlueType", 2)
    cell(shape, "ObjType", 2)
    cell(shape, "NoLiveDynamics", 1)
    cell(shape, "ShapeSplittable", 1)
    # routing
    cell(shape, "ConFixedCode", REROUTE.get(reroute, 2))
    straight = not style.get("edgeStyle") or style.get("edgeStyle") == "none" or is_true(style, "noEdgeStyle")
    cell(shape, "ShapeRouteStyle", 2 if straight else 1)  # 1 right angle, 2 straight
    cell(shape, "ConLineRouteExt", 2 if curved else 1)  # 1 straight segments, 2 curved
    jump = style.get("jumpStyle")
    if jump in JUMP_STYLES:
        cell(shape, "ConLineJumpCode", 2)  # always
        cell(shape, "ConLineJumpStyle", JUMP_STYLES[jump])
    else:
        cell(shape, "ConLineJumpCode", 1)  # never: draw.io draws no jumps

    # line, arrows
    if is_true(style, "flowAnimation"):
        # draw.io animates a dashed stroke; Visio has no animation: keep the dashes
        style = {**style, "dashed": "1"}
        if not style.get("dashPattern"):
            style.update(dashPattern="8 8", fixDash="1")  # the CSS animation's stroke-dasharray: 8
        notes.append("flow animation written as a dashed line (Visio does not animate lines)")
    line_cells(shape, style, s)
    if is_true(style, "rounded") and not curved and len(pts) > 2:
        cell(shape, "Rounding", get_float(style, "arcSize", LINE_ARCSIZE) / 2 / s)
    for key, cname in (("start", "Begin"), ("end", "End")):
        name = style.get(f"{key}Arrow", "none")
        idx, note = arrow_index(name, is_true(style, f"{key}Fill", True))
        if note:
            notes.append(note)
        cell(shape, f"{cname}Arrow", idx)
        cell(shape, f"{cname}ArrowSize", arrow_size(get_float(style, f"{key}Size", DEFAULT_MARKERSIZE)))
    cell(shape, "FillPattern", 0)
    shadow_cells(shape, style)

    # main label: the connector's own text
    text_el = None
    main = plan.labels[0] if plan.labels else None
    if main is not None:
        lx, ly = layout.x(main.x) - bx, layout.y(main.y) - by
        tw, th = main.width / s, main.height / s
        ml, mt, mr, mb = align_baseline(spacing(main.style), 1, main.paragraphs, main.style)
        cell(shape, "TxtPinX", lx, formula="SETATREF(Controls.TextPosition)")
        cell(shape, "TxtPinY", ly, formula="SETATREF(Controls.TextPosition.Y)")
        cell(shape, "TxtWidth", tw)
        cell(shape, "TxtHeight", th)
        cell(shape, "TxtLocPinX", tw / 2, formula="TxtWidth*0.5")
        cell(shape, "TxtLocPinY", th / 2, formula="TxtHeight*0.5")
        cell(shape, "TxtAngle", 0)
        cell(shape, "LeftMargin", ml / s, "PT")
        cell(shape, "RightMargin", mr / s, "PT")
        cell(shape, "TopMargin", mt / s, "PT")
        cell(shape, "BottomMargin", mb / s, "PT")
        cell(shape, "VerticalAlign", 1)
        bg = main.style.get("labelBackgroundColor")
        bgc = parse_color(bg, DEFAULT_LABEL_BG) if bg is not None else None
        if bgc:  # no cell = transparent (inherited); LibreOffice paints an explicit 0 black
            cell(shape, "TextBkgnd", bgc)
        ctl = etree.SubElement(shape, v("Section"), N="Control")
        r = etree.SubElement(ctl, v("Row"), N="TextPosition")
        cell(r, "X", lx)
        cell(r, "Y", ly)
        cell(r, "XDyn", lx, formula="Controls.TextPosition")
        cell(r, "YDyn", ly, formula="Controls.TextPosition.Y")
        cell(r, "XCon", 0, formula='IF(OR(STRSAME(SHAPETEXT(TheText),""),HideText),5,0)')
        cell(r, "YCon", 0)
        cell(r, "CanGlue", 0)
        cell(r, "Prompt", "Reposition Text")
        text_el = write_text_sections(shape, main.paragraphs, main.style, s)

    # geometry: absolute local inches from the Begin point
    geo = etree.SubElement(shape, v("Section"), N="Geometry", IX="0")
    cell(geo, "NoFill", 1)
    cell(geo, "NoLine", 0)
    cell(geo, "NoShow", 0)
    cell(geo, "NoSnap", 0)
    cell(geo, "NoQuickDrag", 0)
    for i, p in enumerate(pts, start=1):
        r = etree.SubElement(geo, v("Row"), T="MoveTo" if i == 1 else "LineTo", IX=str(i))
        cell(r, "X", layout.x(p.x) - bx)
        cell(r, "Y", layout.y(p.y) - by)
    if text_el is not None:
        shape.append(text_el)
    return shape, list(dict.fromkeys(notes))


def _offset(base: str, d: float) -> str:
    return f"{base}{'+' if d >= 0 else '-'}{fmt(abs(d))} in"


def follow_connector(shape: etree._Element, vid: int, label: EdgeLabel, plan: EdgePlan, layout: PageLayout) -> None:
    """Tie an extra label shape to connector ``vid`` so it moves with the line in Visio.

    Visio has no "point at x along this connector" for another shape, so the label keeps
    its offset from the nearest anchor: the Begin point (labels in the first third,
    draw.io x < -1/3), the End point (x > 1/3) or the middle between them. Dragging the
    label itself in Visio replaces the formula (the label then stays where it is put).
    """
    pts = plan.route.points
    bx, by = layout.x(pts[0].x), layout.y(pts[0].y)
    ex, ey = layout.x(pts[-1].x), layout.y(pts[-1].y)
    lx, ly = layout.x(label.x), layout.y(label.y)
    g = label.cell.rel_geometry
    rel = g.x if g is not None and label.cell.relative else 0.0
    sheet = f"Sheet.{vid}!"
    if rel < -1 / 3:
        fx, fy = _offset(f"{sheet}BeginX", lx - bx), _offset(f"{sheet}BeginY", ly - by)
    elif rel > 1 / 3:
        fx, fy = _offset(f"{sheet}EndX", lx - ex), _offset(f"{sheet}EndY", ly - ey)
    else:
        mx, my = (bx + ex) / 2, (by + ey) / 2
        fx = _offset(f"({sheet}BeginX+{sheet}EndX)/2", lx - mx)
        fy = _offset(f"({sheet}BeginY+{sheet}EndY)/2", ly - my)
    for name, formula in (("PinX", fx), ("PinY", fy)):
        el = shape.find(f"{v('Cell')}[@N='{name}']")
        el.set("F", formula)


def connects(vid: int, begin: Glue | None, end: Glue | None) -> list[etree._Element]:
    out = []
    for glue, from_cell, from_part in ((end, "EndX", 12), (begin, "BeginX", 9)):
        if glue is None:
            continue
        if glue.point_row is None:
            to_cell, to_part = "PinX", 3
        else:  # [VERIFY on ref-connectors] connection point glue
            to_cell, to_part = f"Connections.X{glue.point_row + 1}", 100 + glue.point_row
        out.append(
            etree.Element(v("Connect"), FromSheet=str(vid), FromCell=from_cell, FromPart=str(from_part), ToSheet=str(glue.sheet), ToCell=to_cell, ToPart=str(to_part))
        )
    return out
