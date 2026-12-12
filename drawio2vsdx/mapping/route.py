"""Edge routes: the polyline draw.io actually draws for an edge.

draw.io stores only control points (waypoints) and connection constraints; the drawn
route is computed by mxGraph at render time. This module is a port of that computation
from mxGraph (``mxGraphView.updateEdgeState`` and friends, ``mxEdgeStyle``,
``mxPerimeter``, ``mxGraph.getConnectionPoint``; jgraph/drawio v24.7.17 ``mxClient.js``,
Apache-2.0, see NOTICE) at view scale 1. Rounding mirrors the JS (``Math.round``).

Units: draw.io page pixels, Y down, absolute (the IR already resolved parents).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from itertools import pairwise

from ..ir import Cell, CellKind, Page, Point, Rect
from ..reader.style import get_float, is_true

# mxConstants.DIRECTION_MASK_*
WEST, NORTH, SOUTH, EAST, ALL = 1, 2, 4, 8, 15
ORTH_BUFFER = 10
DEFAULT_MARKERSIZE = 6
ENTITY_SEGMENT = 30


def _jsround(v: float) -> float:
    return math.floor(v + 0.5)


def _r1(v: float) -> float:
    return _jsround(v * 10) / 10


class P:
    """Mutable point (mxPoint)."""

    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float):
        self.x, self.y = float(x), float(y)

    def clone(self) -> P:
        return P(self.x, self.y)

    def __repr__(self) -> str:
        return f"P({self.x:g}, {self.y:g})"


@dataclass
class TState:
    """A terminal (vertex) state: bounds + effective style."""

    x: float
    y: float
    width: float
    height: float
    style: dict[str, str]
    cell_id: str = ""

    @property
    def cx(self) -> float:
        return self.x + self.width / 2

    @property
    def cy(self) -> float:
        return self.y + self.height / 2

    def clone(self) -> TState:
        return TState(self.x, self.y, self.width, self.height, self.style, self.cell_id)


@dataclass
class EState:
    """The edge state while routing."""

    style: dict[str, str]
    points: list[P | None] = field(default_factory=list)  # absolutePoints


@dataclass
class Constraint:
    point: P
    perimeter: bool
    dx: float
    dy: float


@dataclass
class Route:
    points: list[Point]
    source: str | None = None  # terminal cell ids actually used
    target: str | None = None
    source_fixed: bool = False  # end given by exit/entry constraint (fixed connection point)
    target_fixed: bool = False
    notes: list[str] = field(default_factory=list)
    length: float = 0.0
    segments: list[float] = field(default_factory=list)

    def point_at(self, rel_x: float = 0.0, rel_y: float = 0.0, offset: Point | None = None) -> Point:
        """mxGraphView.getPoint for a relative geometry along this route (labels)."""
        pts = self.points
        if len(pts) < 2 or not self.segments:
            c = pts[0] if pts else Point(0, 0)
            return Point(c.x + (offset.x if offset else 0), c.y + (offset.y if offset else 0))
        n = len(pts)
        dist = _jsround((rel_x / 2 + 0.5) * self.length)
        segment = self.segments[0]
        length = 0.0
        index = 1
        while dist >= _jsround(length + segment) and index < n - 1:
            length += segment
            segment = self.segments[index]
            index += 1
        factor = 0 if segment == 0 else (dist - length) / segment
        p0, pe = pts[index - 1], pts[index]
        ox, oy = (offset.x, offset.y) if offset else (0.0, 0.0)
        dx, dy = pe.x - p0.x, pe.y - p0.y
        nx = 0 if segment == 0 else dy / segment
        ny = 0 if segment == 0 else dx / segment
        return Point(p0.x + dx * factor + (nx * rel_y + ox), p0.y + dy * factor - (ny * rel_y - oy))


# --- mxUtils -------------------------------------------------------------------------------
def contains(b, x: float, y: float) -> bool:
    return b.x <= x <= b.x + b.width and b.y <= y <= b.y + b.height


def intersection(x0, y0, x1, y1, x2, y2, x3, y3) -> P | None:
    denom = (y3 - y2) * (x1 - x0) - (x3 - x2) * (y1 - y0)
    if denom == 0:
        return None
    ua = ((x3 - x2) * (y0 - y2) - (y3 - y2) * (x0 - x2)) / denom
    ub = ((x1 - x0) * (y0 - y2) - (y1 - y0) * (x0 - x2)) / denom
    if 0 <= ua <= 1 and 0 <= ub <= 1:
        return P(x0 + ua * (x1 - x0), y0 + ua * (y1 - y0))
    return None


def rotated_point(p: P, cos: float, sin: float, c: P) -> P:
    x, y = p.x - c.x, p.y - c.y
    return P(x * cos - y * sin + c.x, y * cos + x * sin + c.y)


def bounding_box(r: TState, rotation: float) -> tuple[float, float, float, float]:
    if not rotation:
        return r.x, r.y, r.width, r.height
    a = math.radians(rotation)
    cos, sin = math.cos(a), math.sin(a)
    c = P(r.cx, r.cy)
    pts = [rotated_point(P(px, py), cos, sin, c) for px, py in ((r.x, r.y), (r.x + r.width, r.y), (r.x + r.width, r.y + r.height), (r.x, r.y + r.height))]
    xs, ys = [p.x for p in pts], [p.y for p in pts]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def reverse_port(a: int) -> int:
    b = (a & WEST) << 3
    b |= (a & NORTH) << 1
    b |= (a & SOUTH) >> 1
    b |= (a & EAST) >> 3
    return b


def port_constraints(term: TState, edge: EState, source: bool, default: int) -> int:
    v = term.style.get("portConstraint", edge.style.get("sourcePortConstraint" if source else "targetPortConstraint"))
    if v is None:
        return default
    rot = get_float(term.style, "rotation", 0) if term.style.get("portConstraintRotation") == "1" else 0
    q = 0
    if rot > 45:
        q = 1
        if rot >= 135:
            q = 2
    elif rot < -45:
        q = 3
        if rot <= -135:
            q = 2
    out = 0
    table = {
        "north": (NORTH, EAST, SOUTH, WEST),
        "west": (WEST, NORTH, EAST, SOUTH),
        "south": (SOUTH, WEST, NORTH, EAST),
        "east": (EAST, SOUTH, WEST, NORTH),
    }
    for name, masks in table.items():
        if name in v:
            out |= masks[q]
    return out


# --- mxPerimeter ---------------------------------------------------------------------------
def rectangle_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    cx, cy = b.cx, b.cy
    alpha = math.atan2(nxt.y - cy, nxt.x - cx)
    p = P(0, 0)
    pi = math.pi
    pi2 = math.pi / 2
    beta = pi2 - alpha
    t = math.atan2(b.height, b.width)
    if alpha < -pi + t or alpha > pi - t:
        p.x, p.y = b.x, cy - b.width * math.tan(alpha) / 2
    elif alpha < -t:
        p.y, p.x = b.y, cx - b.height * math.tan(beta) / 2
    elif alpha < t:
        p.x, p.y = b.x + b.width, cy + b.width * math.tan(alpha) / 2
    else:
        p.y, p.x = b.y + b.height, cx + b.height * math.tan(beta) / 2
    if orth:
        if b.x <= nxt.x <= b.x + b.width:
            p.x = nxt.x
        elif b.y <= nxt.y <= b.y + b.height:
            p.y = nxt.y
        if nxt.x < b.x:
            p.x = b.x
        elif nxt.x > b.x + b.width:
            p.x = b.x + b.width
        if nxt.y < b.y:
            p.y = b.y
        elif nxt.y > b.y + b.height:
            p.y = b.y + b.height
    return p


def ellipse_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    x, y = b.x, b.y
    a, bb = b.width / 2, b.height / 2
    cx, cy = x + a, y + bb
    px, py = nxt.x, nxt.y
    dx = int(px - cx)
    dy = int(py - cy)
    if dx == 0 and dy != 0:
        return P(cx, cy + bb * dy / abs(dy))
    if dx == 0 and dy == 0:
        return P(px, py)
    if orth:
        if y <= py <= y + b.height:
            ty = py - cy
            tx = math.sqrt(max(0.0, a * a * (1 - ty * ty / (bb * bb)))) or 0
            if px <= x:
                tx = -tx
            return P(cx + tx, py)
        if x <= px <= x + b.width:
            tx = px - cx
            ty = math.sqrt(max(0.0, bb * bb * (1 - tx * tx / (a * a)))) or 0
            if py <= y:
                ty = -ty
            return P(px, cy + ty)
    d = dy / dx
    h = cy - d * cx
    e = a * a * d * d + bb * bb
    f = -2 * cx * e
    g = math.sqrt(max(0.0, f * f - 4 * e * (a * a * d * d * cx * cx + bb * bb * cx * cx - a * a * bb * bb)))
    xout1 = (-f + g) / (2 * e)
    xout2 = (-f - g) / (2 * e)
    yout1 = d * xout1 + h
    yout2 = d * xout2 + h
    if math.hypot(xout1 - px, yout1 - py) < math.hypot(xout2 - px, yout2 - py):
        return P(xout1, yout1)
    return P(xout2, yout2)


def rhombus_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    x, y, w, h = b.x, b.y, b.width, b.height
    cx, cy = x + w / 2, y + h / 2
    px, py = nxt.x, nxt.y
    if cx == px:
        return P(cx, y) if cy > py else P(cx, y + h)
    if cy == py:
        return P(x, cy) if cx > px else P(x + w, cy)
    tx, ty = cx, cy
    if orth:
        if x <= px <= x + w:
            tx = px
        elif y <= py <= y + h:
            ty = py
    if px < cx:
        if py < cy:
            r = intersection(px, py, tx, ty, cx, y, x, cy)
        else:
            r = intersection(px, py, tx, ty, cx, y + h, x, cy)
    elif py < cy:
        r = intersection(px, py, tx, ty, cx, y, x + w, cy)
    else:
        r = intersection(px, py, tx, ty, cx, y + h, x + w, cy)
    return r if r is not None else P(cx, cy)


def triangle_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    direction = vertex.style.get("direction") if vertex is not None else None
    vertical = direction in ("north", "south")
    x, y, w, h = b.x, b.y, b.width, b.height
    cx, cy = x + w / 2, y + h / 2
    start, corner, end = P(x, y), P(x + w, cy), P(x, y + h)
    if direction == "north":
        start, corner, end = end, P(cx, y), P(x + w, y + h)
    elif direction == "south":
        corner, end = P(cx, y + h), P(x + w, y)
    elif direction == "west":
        start, corner, end = P(x + w, y), P(x, cy), P(x + w, y + h)
    dx, dy = nxt.x - cx, nxt.y - cy
    alpha = math.atan2(dx, dy) if vertical else math.atan2(dy, dx)
    t = math.atan2(w, h) if vertical else math.atan2(h, w)
    if direction in ("north", "west"):
        base = -t < alpha < t
    else:
        base = alpha < -math.pi + t or alpha > math.pi - t
    result: P | None
    if base:
        if orth and ((vertical and start.x <= nxt.x <= end.x) or (not vertical and start.y <= nxt.y <= end.y)):
            result = P(nxt.x, start.y) if vertical else P(start.x, nxt.y)
        elif direction == "north":
            result = P(x + w / 2 + h * math.tan(alpha) / 2, y + h)
        elif direction == "south":
            result = P(x + w / 2 - h * math.tan(alpha) / 2, y)
        elif direction == "west":
            result = P(x + w, y + h / 2 + w * math.tan(alpha) / 2)
        else:
            result = P(x, y + h / 2 - w * math.tan(alpha) / 2)
    else:
        if orth:
            pt = P(cx, cy)
            if y <= nxt.y <= y + h:
                pt.x = cx if vertical else (x + w if direction == "west" else x)
                pt.y = nxt.y
            elif x <= nxt.x <= x + w:
                pt.x = nxt.x
                pt.y = (y + h if direction == "north" else y) if vertical else cy
            cx, cy = pt.x, pt.y
        if (vertical and nxt.x <= x + w / 2) or (not vertical and nxt.y <= y + h / 2):
            result = intersection(nxt.x, nxt.y, cx, cy, start.x, start.y, corner.x, corner.y)
        else:
            result = intersection(nxt.x, nxt.y, cx, cy, corner.x, corner.y, end.x, end.y)
    return result if result is not None else P(x + w / 2, y + h / 2)


def polygon_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P | None:
    """draw.io's Parallelogram/Trapezoid/Step/HexagonPerimeter2 (Shapes.js): the nearest
    crossing of centre->next with the shape's outline (``mxUtils.getPerimeterPoint``). The
    outline is the shape's own polygon, as drawn by :mod:`.primitives`."""
    from .primitives import build_geometry

    geo = build_geometry(vertex.style, b.width, b.height) if vertex is not None else None
    ops = geo.paths[0].ops if geo is not None and geo.paths else []
    if not ops or any(op[0] not in ("M", "L", "Z") for op in ops):
        return rectangle_perimeter(b, vertex, nxt, orth)
    pts = [P(b.x + op[1], b.y + op[2]) for op in ops if op[0] in ("M", "L")]
    pts.append(pts[0])
    c = P(b.cx, b.cy)
    if orth:
        if nxt.x < b.x or nxt.x > b.x + b.width:
            c.y = nxt.y
        else:
            c.x = nxt.x
    best: P | None = None
    best_d = 0.0
    for a, z in zip(pts, pts[1:], strict=False):
        q = intersection(a.x, a.y, z.x, z.y, c.x, c.y, nxt.x, nxt.y)
        if q is not None:
            d = (nxt.x - q.x) ** 2 + (nxt.y - q.y) ** 2
            if best is None or d < best_d:
                best, best_d = q, d
    return best


def orthogonal_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    """draw.io ``OrthogonalPerimeter``: the rectangle, always orthogonal."""
    return rectangle_perimeter(b, vertex, nxt, True)


def lifeline_perimeter(b: TState, vertex, nxt: P, orth: bool) -> P:
    """draw.io ``LifelinePerimeter`` (UML sequence diagrams): on the dashed line below the
    head, at the height of the other end."""
    size = get_float(vertex.style, "size", 40) if vertex is not None else 40.0
    sw = get_float(vertex.style, "strokeWidth", 1) / 2 - 1 if vertex is not None else -0.5
    if nxt.x < b.cx:
        sw += 1
    return P(b.cx - sw, min(b.y + b.height, max(b.y + size, nxt.y)))


PERIMETERS = {
    "rectanglePerimeter": rectangle_perimeter,
    "orthogonalPerimeter": orthogonal_perimeter,
    "lifelinePerimeter": lifeline_perimeter,
    "ellipsePerimeter": ellipse_perimeter,
    "rhombusPerimeter": rhombus_perimeter,
    "trianglePerimeter": triangle_perimeter,
    "hexagonPerimeter2": polygon_perimeter,
    "parallelogramPerimeter": polygon_perimeter,
    "trapezoidPerimeter": polygon_perimeter,
    "stepPerimeter": polygon_perimeter,
}
# mxGraph's old HexagonPerimeter (older diagrams): the outline is the same hexagon, the
# orthogonal handling differs slightly -> the polygon, reported.
OUTLINE_PERIMETERS = {"hexagonPerimeter"}
# draw.io perimeters not ported yet: approximated by the bounding rectangle (reported).
APPROX_PERIMETERS = {
    "calloutPerimeter",
    "backbonePerimeter",
}


# --- mxEdgeStyle ---------------------------------------------------------------------------
def scale_points(pts: list[P | None]) -> list[P | None]:
    return [None if p is None else P(_r1(p.x), _r1(p.y)) for p in pts]


def scale_state(s: TState | None) -> TState | None:
    if s is None:
        return None
    return TState(_r1(s.x), _r1(s.y), _r1(s.width), _r1(s.height), s.style, s.cell_id)


def routing_center(s: TState) -> P:
    return P(s.cx + get_float(s.style, "routingCenterX", 0) * s.width, s.cy + get_float(s.style, "routingCenterY", 0) * s.height)


def jetty_size(edge: EState, source: bool) -> float:
    st = edge.style
    v = st.get("sourceJettySize" if source else "targetJettySize", st.get("jettySize", ORTH_BUFFER))
    if v == "auto":
        if st.get("startArrow" if source else "endArrow", "none") != "none":
            size = get_float(st, "startSize" if source else "endSize", DEFAULT_MARKERSIZE)
            return max(2, math.ceil((size + ORTH_BUFFER) / ORTH_BUFFER)) * ORTH_BUFFER
        return 2 * ORTH_BUFFER
    try:
        return float(v)
    except (TypeError, ValueError):
        return ORTH_BUFFER


def segment_connector(state: EState, source, target, hints, result) -> None:
    f = scale_points(state.points)
    b = scale_state(source)
    g = scale_state(target)
    c: list[P] = []
    k = result[0] if result else None
    horizontal = True
    m = f[0]
    if m is None and b is not None:
        m = routing_center(b)
    elif m is not None:
        m = m.clone()
    n = len(f) - 1
    r = None
    if hints:
        p = [P(h.x, h.y) for h in hints]
        if m is not None:
            if abs(p[0].x - m.x) < 1:
                p[0].x = m.x
            if abs(p[0].y - m.y) < 1:
                p[0].y = m.y
        r = f[n]
        if r is not None:
            if abs(p[-1].x - r.x) < 1:
                p[-1].x = r.x
            if abs(p[-1].y - r.y) < 1:
                p[-1].y = r.y
        d = p[0]
        t = b
        u = f[0]
        x = d
        if u is not None:
            t = None
        for q in range(2):
            fx = u is not None and u.x == x.x
            fy = u is not None and u.y == x.y
            in_y = t is not None and t.y <= x.y <= t.y + t.height
            in_x = t is not None and t.x <= x.x <= t.x + t.width
            hz = fy or (u is None and in_y)
            vt = fx or (u is None and in_x)
            if not (q == 0 and ((hz and vt) or (fx and fy))):
                if u is not None and not fy and not fx and (in_y or in_x):
                    horizontal = not in_y
                    break
                if vt or hz:
                    horizontal = hz
                    if q == 1:
                        horizontal = hz if len(p) % 2 == 0 else vt
                    break
            t = g
            u = f[n]
            if u is not None:
                t = None
            x = p[-1]
            if fx and fy:
                p = p[1:]
        if horizontal and ((f[0] is not None and f[0].y != d.y) or (f[0] is None and b is not None and (d.y < b.y or d.y > b.y + b.height))):
            c.append(P(m.x, d.y))
        elif not horizontal and ((f[0] is not None and f[0].x != d.x) or (f[0] is None and b is not None and (d.x < b.x or d.x > b.x + b.width))):
            c.append(P(d.x, m.y))
        if horizontal:
            m.y = d.y
        else:
            m.x = d.x
        for d in p:
            horizontal = not horizontal
            if horizontal:
                m.y = d.y
            else:
                m.x = d.x
            c.append(m.clone())
    else:
        d = m
        horizontal = True
    m = f[n]
    if m is None and g is not None:
        m = routing_center(g)
    if m is not None and d is not None:
        if horizontal and ((f[n] is not None and f[n].y != d.y) or (f[n] is None and g is not None and (d.y < g.y or d.y > g.y + g.height))):
            c.append(P(m.x, d.y))
        elif not horizontal and ((f[n] is not None and f[n].x != d.x) or (f[n] is None and g is not None and (d.x < g.x or d.x > g.x + g.width))):
            c.append(P(d.x, m.y))
    if f[0] is None and b is not None:
        while c and contains(b, c[0].x, c[0].y):
            c.pop(0)
    if f[n] is None and g is not None:
        while c and contains(g, c[-1].x, c[-1].y):
            c.pop()
    for pt in c:
        pt.x, pt.y = _r1(pt.x), _r1(pt.y)
        if k is None or abs(k.x - pt.x) >= 1 or abs(k.y - pt.y) >= 1:
            result.append(pt)
            k = pt
    if r is not None and result and result[-1] is not None and abs(r.x - result[-1].x) <= 1 and abs(r.y - result[-1].y) <= 1:
        result.pop()
        if result and result[-1] is not None:
            if abs(result[-1].x - r.x) < 1:
                result[-1].x = r.x
            if abs(result[-1].y - r.y) < 1:
                result[-1].y = r.y


ROUTE_PATTERNS = [
    [[513, 2308, 2081, 2562], [513, 1090, 514, 2184, 2114, 2561], [513, 1090, 514, 2564, 2184, 2562], [513, 2308, 2561, 1090, 514, 2568, 2308]],
    [[514, 1057, 513, 2308, 2081, 2562], [514, 2184, 2114, 2561], [514, 2184, 2562, 1057, 513, 2564, 2184], [514, 1057, 513, 2568, 2308, 2561]],
    [[1090, 514, 1057, 513, 2308, 2081, 2562], [2114, 2561], [1090, 2562, 1057, 513, 2564, 2184], [1090, 514, 1057, 513, 2308, 2561, 2568]],
    [[2081, 2562], [1057, 513, 1090, 514, 2184, 2114, 2561], [1057, 513, 1090, 514, 2184, 2562, 2564], [1057, 2561, 1090, 514, 2568, 2308]],
]
DIR_VECTORS = [[-1, 0], [0, -1], [1, 0], [0, 1], [-1, 0], [0, -1], [1, 0]]
SIDE_MASK, CENTER_MASK, SOURCE_MASK, TARGET_MASK = 480, 512, 1024, 2048


def orth_connector(state: EState, source, target, hints, result) -> None:
    f = scale_points(state.points)
    src = scale_state(source)
    trg = scale_state(target)
    n0, pn = f[0], f[-1]
    sx = src.x if src else n0.x
    sy = src.y if src else n0.y
    sw = src.width if src else 1
    sh = src.height if src else 1
    tx = trg.x if trg else pn.x
    ty = trg.y if trg else pn.y
    tw = trg.width if trg else 1
    th = trg.height if trg else 1
    s_buf = jetty_size(state, True)
    t_buf = jetty_size(state, False)
    if source is not None and source is target:
        s_buf = t_buf = max(s_buf, t_buf)
    total = t_buf + s_buf
    too_short = False
    if n0 is not None and pn is not None:
        dx, dy = pn.x - n0.x, pn.y - n0.y
        too_short = dx * dx + dy * dy < total * total
    if too_short or hints:
        segment_connector(state, source, target, hints, result)
        return
    port = [ALL, ALL]
    if src is not None:
        port[0] = port_constraints(src, state, True, ALL)
        rot = get_float(src.style, "rotation", 0)
        if rot:
            sx, sy, sw, sh = bounding_box(TState(sx, sy, sw, sh, src.style), rot)
    if trg is not None:
        port[1] = port_constraints(trg, state, False, ALL)
        rot = get_float(trg.style, "rotation", 0)
        if rot:
            tx, ty, tw, th = bounding_box(TState(tx, ty, tw, th, trg.style), rot)
    if sw == 0 or sh == 0 or tw == 0 or th == 0:
        return
    pref = [0, 0]
    q = [[sx, sy, sw, sh], [tx, ty, tw, th]]
    buf = [s_buf, t_buf]
    limits = [[0.0] * 9, [0.0] * 9]
    for v in range(2):
        limits[v][1] = q[v][0] - buf[v]
        limits[v][2] = q[v][1] - buf[v]
        limits[v][4] = q[v][0] + q[v][2] + buf[v]
        limits[v][8] = q[v][1] + q[v][3] + buf[v]
    scy = q[0][1] + q[0][3] / 2
    tcy = q[1][1] + q[1][3] / 2
    dxc = q[0][0] + q[0][2] / 2 - (q[1][0] + q[1][2] / 2)
    dyc = scy - tcy
    quad = 0
    if dxc < 0:
        quad = 2 if dyc < 0 else 1
    elif dyc <= 0:
        quad = 3
        if dxc == 0:
            quad = 2
    rp = n0 if source is not None else None
    rel = [[0.5, 0.5], [0.5, 0.5]]
    for v in range(2):
        if rp is not None:
            rel[v][0] = (rp.x - q[v][0]) / q[v][2]
            if abs(rp.x - q[v][0]) <= 1:
                pref[v] = WEST
            elif abs(rp.x - q[v][0] - q[v][2]) <= 1:
                pref[v] = EAST
            rel[v][1] = (rp.y - q[v][1]) / q[v][3]
            if abs(rp.y - q[v][1]) <= 1:
                pref[v] = NORTH
            elif abs(rp.y - q[v][1] - q[v][3]) <= 1:
                pref[v] = SOUTH
        rp = pn if target is not None else None
    sep_top = q[0][1] - (q[1][1] + q[1][3])
    sep_left = q[0][0] - (q[1][0] + q[1][2])
    sep_bottom = q[1][1] - (q[0][1] + q[0][3])
    sep_right = q[1][0] - (q[0][0] + q[0][2])
    seps = [0.0] * 5
    seps[1] = max(sep_left - total, 0)
    seps[2] = max(sep_top - total, 0)
    seps[4] = max(sep_bottom - total, 0)
    seps[3] = max(sep_right - total, 0)
    horiz = [WEST if sep_left >= sep_right else EAST, 0]
    vert = [NORTH if sep_top >= sep_bottom else SOUTH, 0]
    horiz[1] = reverse_port(horiz[0])
    vert[1] = reverse_port(vert[0])
    hsep = max(sep_left, sep_right)
    vsep = max(sep_top, sep_bottom)
    prefs = [[0, 0], [0, 0]]
    done = False
    for v in range(2):
        if pref[v] == 0:
            if (horiz[v] & port[v]) == 0:
                horiz[v] = reverse_port(horiz[v])
            if (vert[v] & port[v]) == 0:
                vert[v] = reverse_port(vert[v])
            prefs[v][0] = vert[v]
            prefs[v][1] = horiz[v]
    if vsep > 0 and hsep > 0:
        if (horiz[0] & port[0]) > 0 and (vert[1] & port[1]) > 0:
            prefs[0] = [horiz[0], vert[0]]
            prefs[1] = [vert[1], horiz[1]]
            done = True
        elif (vert[0] & port[0]) > 0 and (horiz[1] & port[1]) > 0:
            prefs[0] = [vert[0], horiz[0]]
            prefs[1] = [horiz[1], vert[1]]
            done = True
    if vsep > 0 and not done:
        prefs[0] = [vert[0], horiz[0]]
        prefs[1] = [vert[1], horiz[1]]
        done = True
    if hsep > 0 and not done:
        prefs[0] = [horiz[0], vert[0]]
        prefs[1] = [horiz[1], vert[1]]
    for v in range(2):
        if pref[v] == 0:
            if (prefs[v][0] & port[v]) == 0:
                prefs[v][0] = prefs[v][1]
            a = prefs[v][0] & port[v]
            a |= (prefs[v][1] & port[v]) << 8
            a |= (prefs[1 - v][v] & port[v]) << 16
            a |= (prefs[1 - v][1 - v] & port[v]) << 24
            if (a & 0xF) == 0:
                a <<= 8
            if (a & 0xF00) == 0:
                a = (a & 0xF) | (a >> 8)
            if (a & 0xF0000) == 0:
                a = (a & 0xFFFF) | ((a & 0xF000000) >> 8)
            pref[v] = a & 0xF
            if port[v] in (WEST, NORTH, EAST, SOUTH):
                pref[v] = port[v]
    si = 3 if pref[0] == EAST else pref[0]
    ti = 3 if pref[1] == EAST else pref[1]
    si -= quad
    ti -= quad
    if si < 1:
        si += 4
    if ti < 1:
        ti += 4
    route = ROUTE_PATTERNS[si - 1][ti - 1]
    wp = [[0.0, 0.0] for _ in range(12)]
    wp[0] = [q[0][0], q[0][1]]
    if pref[0] == WEST:
        wp[0][0] -= s_buf
        wp[0][1] += rel[0][1] * q[0][3]
    elif pref[0] == SOUTH:
        wp[0][0] += rel[0][0] * q[0][2]
        wp[0][1] += q[0][3] + s_buf
    elif pref[0] == EAST:
        wp[0][0] += q[0][2] + s_buf
        wp[0][1] += rel[0][1] * q[0][3]
    elif pref[0] == NORTH:
        wp[0][0] += rel[0][0] * q[0][2]
        wp[0][1] -= s_buf
    cur = 0
    first_orient = last_orient = 0 if (pref[0] & (EAST | WEST)) > 0 else 1
    for seg in route:
        d = seg & 0xF
        u = 3 if d == EAST else d
        u += quad
        if u > 4:
            u -= 4
        vec = DIR_VECTORS[u - 1]
        orient = 0 if u % 2 > 0 else 1
        if orient != last_orient:
            cur += 1
            wp[cur][0] = wp[cur - 1][0]
            wp[cur][1] = wp[cur - 1][1]
        is_target = (seg & TARGET_MASK) > 0
        is_source = (seg & SOURCE_MASK) > 0
        side = (seg & SIDE_MASK) >> 5
        side <<= quad
        if side > 15:
            side >>= 4
        center = (seg & CENTER_MASK) > 0
        if (is_source or is_target) and side < 9:
            idx = 0 if is_source else 1
            if center and orient == 0:
                lim = q[idx][0] + rel[idx][0] * q[idx][2]
            elif center:
                lim = q[idx][1] + rel[idx][1] * q[idx][3]
            else:
                lim = limits[idx][side]
            if orient == 0:
                delta = (lim - wp[cur][0]) * vec[0]
                if delta > 0:
                    wp[cur][0] += vec[0] * delta
            else:
                delta = (lim - wp[cur][1]) * vec[1]
                if delta > 0:
                    wp[cur][1] += vec[1] * delta
        elif center:
            wp[cur][0] += vec[0] * abs(seps[u] / 2)
            wp[cur][1] += vec[1] * abs(seps[u] / 2)
        if cur > 0 and wp[cur][orient] == wp[cur - 1][orient]:
            cur -= 1
        else:
            last_orient = orient
    end_orient = 0 if (pref[1] & (EAST | WEST)) > 0 else 1
    for v in range(cur + 1):
        if v == cur and (0 if end_orient == first_orient else 1) != (cur + 1) % 2:
            break
        result.append(P(_r1(wp[v][0]), _r1(wp[v][1])))
    i = 1
    while i < len(result):
        a, b = result[i - 1], result[i]
        if a is None or b is None or a.x != b.x or a.y != b.y:
            i += 1
        else:
            result.pop(i)


def side_to_side(state: EState, source, target, hints, result) -> None:
    pt = P(hints[0].x, hints[0].y) if hints else None
    p0, pe = state.points[0], state.points[-1]
    if p0 is not None:
        source = TState(p0.x, p0.y, 0, 0, {})
    if pe is not None:
        target = TState(pe.x, pe.y, 0, 0, {})
    if source is None or target is None:
        return
    left = max(source.x, target.x)
    right = min(source.x + source.width, target.x + target.width)
    x = pt.x if pt is not None else _jsround(right + (left - right) / 2)
    y1 = routing_center(source).y
    y2 = routing_center(target).y
    if pt is not None:
        if source.y <= pt.y <= source.y + source.height:
            y1 = pt.y
        if target.y <= pt.y <= target.y + target.height:
            y2 = pt.y
    if not contains(target, x, y1) and not contains(source, x, y1):
        result.append(P(x, y1))
    if not contains(target, x, y2) and not contains(source, x, y2):
        result.append(P(x, y2))
    if len(result) == 1:
        if pt is not None:
            if not contains(target, x, pt.y) and not contains(source, x, pt.y):
                result.append(P(x, pt.y))
        else:
            t = max(source.y, target.y)
            b = min(source.y + source.height, target.y + target.height)
            result.append(P(x, t + (b - t) / 2))


def top_to_bottom(state: EState, source, target, hints, result) -> None:
    pt = P(hints[0].x, hints[0].y) if hints else None
    p0, pe = state.points[0], state.points[-1]
    if p0 is not None:
        source = TState(p0.x, p0.y, 0, 0, {})
    if pe is not None:
        target = TState(pe.x, pe.y, 0, 0, {})
    if source is None or target is None:
        return
    top = max(source.y, target.y)
    bottom = min(source.y + source.height, target.y + target.height)
    x = routing_center(source).x
    if pt is not None and source.x <= pt.x <= source.x + source.width:
        x = pt.x
    y = pt.y if pt is not None else _jsround(bottom + (top - bottom) / 2)
    if not contains(target, x, y) and not contains(source, x, y):
        result.append(P(x, y))
    x = pt.x if pt is not None and target.x <= pt.x <= target.x + target.width else routing_center(target).x
    if not contains(target, x, y) and not contains(source, x, y):
        result.append(P(x, y))
    if len(result) == 1:
        if pt is not None and len(result) == 1:
            if not contains(target, pt.x, y) and not contains(source, pt.x, y):
                result.append(P(pt.x, y))
        else:
            left = max(source.x, target.x)
            right = min(source.x + source.width, target.x + target.width)
            result.append(P(left + (right - left) / 2, y))


def elbow_connector(state: EState, source, target, hints, result) -> None:
    pt = hints[0] if hints else None
    vertical = False
    horizontal = False
    if source is not None and target is not None:
        if pt is not None:
            left = min(source.x, target.x)
            right = max(source.x + source.width, target.x + target.width)
            top = min(source.y, target.y)
            bottom = max(source.y + source.height, target.y + target.height)
            vertical = pt.y < top or pt.y > bottom
            horizontal = pt.x < left or pt.x > right
        else:
            left = max(source.x, target.x)
            right = min(source.x + source.width, target.x + target.width)
            vertical = left == right
            if not vertical:
                top = max(source.y, target.y)
                bottom = min(source.y + source.height, target.y + target.height)
                horizontal = top == bottom
    if not horizontal and (vertical or state.style.get("elbow") == "vertical"):
        top_to_bottom(state, source, target, hints, result)
    else:
        side_to_side(state, source, target, hints, result)


def entity_relation(state: EState, source, target, hints, result) -> None:
    seg = get_float(state.style, "segment", ENTITY_SEGMENT)
    p0, pe = state.points[0], state.points[-1]
    is_source_left = False
    if source is not None and target is not None:
        is_source_left = (pe.x if pe is not None else target.x + target.width) < (p0.x if p0 is not None else source.x)
    if p0 is not None:
        source = TState(p0.x, p0.y, 0, 0, {})
    elif source is not None:
        c = port_constraints(source, state, True, 0)
        if c != 0 and c != WEST + EAST:
            is_source_left = c == WEST
    else:
        return
    is_target_left = True
    if target is not None and source is not None:
        is_target_left = (p0.x if p0 is not None else source.x + source.width) < (pe.x if pe is not None else target.x)
    if pe is not None:
        target = TState(pe.x, pe.y, 0, 0, {})
    elif target is not None:
        c = port_constraints(target, state, False, 0)
        if c != 0 and c != WEST + EAST:
            is_target_left = c == WEST
    if source is None or target is None:
        return
    x0 = source.x if is_source_left else source.x + source.width
    y0 = routing_center(source).y
    xe = target.x if is_target_left else target.x + target.width
    ye = routing_center(target).y
    dep = P(x0 + (-seg if is_source_left else seg), y0)
    arr = P(xe + (-seg if is_target_left else seg), ye)
    if is_source_left == is_target_left:
        x = min(x0, xe) - seg if is_source_left else max(x0, xe) + seg
        result.append(P(x, y0))
        result.append(P(x, ye))
    elif (dep.x < arr.x) == is_source_left:
        mid = y0 + (ye - y0) / 2
        result.append(dep)
        result.append(P(dep.x, mid))
        result.append(P(arr.x, mid))
        result.append(arr)
    else:
        result.append(dep)
        result.append(arr)


def loop(state: EState, source, target, hints, result) -> None:
    pts = state.points
    if pts[0] is not None and pts[-1] is not None:
        for h in hints or []:
            result.append(P(h.x, h.y))
        return
    if source is None:
        return
    pt = P(hints[0].x, hints[0].y) if hints else None
    if pt is not None and contains(source, pt.x, pt.y):
        pt = None
    x = y = dx = dy = 0.0
    seg = get_float(state.style, "segment", 10)
    direction = state.style.get("direction", "west")
    if direction in ("north", "south"):
        x = routing_center(source).x
        dx = seg
    else:
        y = routing_center(source).y
        dy = seg
    if pt is None or pt.x < source.x or pt.x > source.x + source.width:
        if pt is not None:
            x = pt.x
            dy = max(abs(y - pt.y), dy)
        elif direction == "north":
            y = source.y - 2 * dx
        elif direction == "south":
            y = source.y + source.height + 2 * dx
        elif direction == "east":
            x = source.x - 2 * dy
        else:
            x = source.x + source.width + 2 * dy
    else:
        x = routing_center(source).x
        dx = max(abs(x - pt.x), dy)
        y = pt.y
        dy = 0
    result.append(P(x - dx, y - dy))
    result.append(P(x + dx, y + dy))


EDGE_STYLES = {
    "orthogonalEdgeStyle": orth_connector,
    "segmentEdgeStyle": segment_connector,
    "elbowEdgeStyle": elbow_connector,
    "sideToSideEdgeStyle": side_to_side,
    "topToBottomEdgeStyle": top_to_bottom,
    "entityRelationEdgeStyle": entity_relation,
    "loopEdgeStyle": loop,
}
ORTHOGONAL_STYLES = {"orthogonalEdgeStyle", "segmentEdgeStyle", "elbowEdgeStyle", "sideToSideEdgeStyle", "topToBottomEdgeStyle", "entityRelationEdgeStyle"}


# --- mxGraphView ---------------------------------------------------------------------------
def _constraint(style: dict[str, str], source: bool) -> Constraint | None:
    kx, ky = ("exitX", "exitY") if source else ("entryX", "entryY")
    if kx not in style or ky not in style:
        return None
    try:
        pt = P(float(style[kx]), float(style[ky]))
    except ValueError:
        return None
    per = style.get("exitPerimeter" if source else "entryPerimeter", "1") not in ("0", "false")
    dx = get_float(style, "exitDx" if source else "entryDx", 0)
    dy = get_float(style, "exitDy" if source else "entryDy", 0)
    return Constraint(pt, per, dx if math.isfinite(dx) else 0, dy if math.isfinite(dy) else 0)


class Router:
    def __init__(self, page: Page):
        self.page = page
        self.notes: list[str] = []

    def term(self, cid: str | None) -> TState | None:
        c = self.page.cells.get(cid or "")
        if c is None or c.geometry is None or c.kind == CellKind.EDGE:
            return None
        g = c.geometry
        return TState(g.x, g.y, g.width, g.height, c.style, c.id)

    # perimeter
    def perimeter_bounds(self, t: TState, border: float = 0.0) -> TState:
        border += get_float(t.style, "perimeterSpacing", 0)
        return TState(t.x - border, t.y - border, t.width + 2 * border, t.height + 2 * border, t.style, t.cell_id)

    def perimeter_fn(self, t: TState):
        name = t.style.get("perimeter", "rectanglePerimeter")
        if name in PERIMETERS:
            return PERIMETERS[name]
        if name in OUTLINE_PERIMETERS:
            self.notes.append(f"perimeter '{name}' approximated by the shape's outline")
            return polygon_perimeter
        if name in APPROX_PERIMETERS:
            self.notes.append(f"perimeter '{name}' approximated by the bounding rectangle")
            return rectangle_perimeter
        return None

    def perimeter_point(self, t: TState, nxt: P, orth: bool, border: float = 0.0) -> P:
        fn = self.perimeter_fn(t)
        if fn is not None and nxt is not None:
            b = self.perimeter_bounds(t, border)
            if b.width > 0 or b.height > 0:
                p = P(nxt.x, nxt.y)
                fh = is_true(t.style, "flipH") or is_true(t.style, "stencilFlipH")
                fv = is_true(t.style, "flipV") or is_true(t.style, "stencilFlipV")
                if fh:
                    p.x = 2 * b.cx - p.x
                if fv:
                    p.y = 2 * b.cy - p.y
                p = fn(b, t, p, orth)
                if p is not None:
                    if fh:
                        p.x = 2 * b.cx - p.x
                    if fv:
                        p.y = 2 * b.cy - p.y
                    return p
        return P(t.cx, t.cy)

    def connection_point(self, t: TState, c: Constraint) -> P:
        """mxGraph.getConnectionPoint (not rounded, as getFixedTerminalPoint calls it)."""
        b = self.perimeter_bounds(t)
        center = P(b.cx, b.cy)
        direction = t.style.get("direction")
        k = 0
        if direction is not None and t.style.get("anchorPointDirection", "1") not in ("0", "false"):
            k = {"north": 270, "west": 180, "south": 90}.get(direction, 0)
            if direction in ("north", "south"):
                d = (b.width - b.height) / 2
                b = TState(b.x + d, b.y - d, b.height, b.width, b.style)
        p = P(b.x + c.point.x * b.width + c.dx, b.y + c.point.y * b.height + c.dy)
        rot = get_float(t.style, "rotation", 0)
        if c.perimeter:
            if k:
                cos, sin = {90: (0, 1), 180: (-1, 0), 270: (0, -1)}[k]
                p = rotated_point(p, cos, sin, center)
            p = self.perimeter_point(t, p, False)
        else:
            rot += k
            fh, fv = is_true(t.style, "flipH"), is_true(t.style, "flipV")
            if direction in ("north", "south"):
                fh, fv = fv, fh
            if fh:
                p.x = 2 * b.cx - p.x
            if fv:
                p.y = 2 * b.cy - p.y
        if rot:
            a = math.radians(rot)
            p = rotated_point(p, math.cos(a), math.sin(a), center)
        return p

    def floating_point(self, edge: EState, start: TState, end: TState | None, source: bool) -> P:
        pts = edge.points
        nxt = None
        if len(pts) >= 2:
            nxt = pts[min(1, len(pts) - 1)] if source else pts[max(0, len(pts) - 2)]
        if nxt is None and end is not None:
            nxt = P(end.cx, end.cy)
        if nxt is None:
            return P(start.cx, start.cy)
        orth = is_orthogonal(edge.style)
        alpha = math.radians(get_float(start.style, "rotation", 0))
        center = P(start.cx, start.cy)
        if alpha:
            nxt = rotated_point(nxt, math.cos(-alpha), math.sin(-alpha), center)
        border = get_float(edge.style, "perimeterSpacing", 0) + get_float(edge.style, "sourcePerimeterSpacing" if source else "targetPerimeterSpacing", 0)
        p = self.perimeter_point(start, nxt, alpha == 0 and orth, border)
        if alpha:
            p = rotated_point(p, math.cos(alpha), math.sin(alpha), center)
        return p

    def route(self, edge: Cell) -> Route | None:
        self.notes = []
        style = edge.style
        src = self.term(edge.source_id)
        trg = self.term(edge.target_id)
        if edge.source_id and src is None:
            self.notes.append("source terminal is not a vertex: using the stored end point")
        if edge.target_id and trg is None:
            self.notes.append("target terminal is not a vertex: using the stored end point")
        sc = _constraint(style, True) if src is not None else None
        tc = _constraint(style, False) if trg is not None else None
        p0 = self.connection_point(src, sc) if sc else None
        pe = self.connection_point(trg, tc) if tc else None
        if src is None and edge.source_point is not None:
            p0 = P(edge.source_point.x, edge.source_point.y)
        if trg is None and edge.target_point is not None:
            pe = P(edge.target_point.x, edge.target_point.y)
        if (src is None and p0 is None) or (trg is None and pe is None):
            return None
        state = EState(style, [p0, pe])
        hints = [P(p.x, p.y) for p in edge.points]
        fn = self.edge_style(edge, state, src, trg, hints)
        result: list[P | None] = [p0]
        if fn is not None:
            fn(state, src, trg, hints, result)
        else:
            result.extend(h.clone() for h in hints)
        result.append(pe)
        state.points = result
        if state.points[-1] is None and trg is not None:
            state.points[-1] = self.floating_point(state, trg, src, False)
        if state.points[0] is None and src is not None:
            state.points[0] = self.floating_point(state, src, trg, True)
        pts = [p for p in state.points if p is not None]
        if len(pts) < 2 or len(pts) != len(state.points):
            return None
        r = Route(
            [Point(p.x, p.y) for p in pts],
            source=src.cell_id if src else None,
            target=trg.cell_id if trg else None,
            source_fixed=sc is not None,
            target_fixed=tc is not None,
            notes=list(dict.fromkeys(self.notes)),
        )
        r.segments = [math.hypot(b.x - a.x, b.y - a.y) for a, b in pairwise(pts)]
        r.length = sum(r.segments)
        return r

    def edge_style(self, edge: Cell, state: EState, src, trg, hints):
        style = state.style
        loop_enabled = (not hints or len(hints) < 2) and src is not None and src is not None and trg is not None and src.cell_id == trg.cell_id
        if loop_enabled and is_true(style, "orthogonalLoop") and (_constraint(style, True) or _constraint(style, False)):
            loop_enabled = False
        if loop_enabled:
            name = style.get("loopStyle", "loopEdgeStyle")
        elif is_true(style, "noEdgeStyle"):
            return None
        else:
            name = style.get("edgeStyle")
        if not name or name == "none":
            return None
        fn = EDGE_STYLES.get(name)
        if fn is None:
            self.notes.append(f"edge style '{name}' not supported: straight segments through the waypoints")
        return fn


def is_orthogonal(style: dict[str, str]) -> bool:
    if "orthogonal" in style:
        return is_true(style, "orthogonal")
    return style.get("edgeStyle") in ORTHOGONAL_STYLES


def compute_routes(page: Page) -> tuple[dict[str, Route], dict[str, list[str]]]:
    """Routes of all edges on the page; plus notes per edge id (approximations)."""
    router = Router(page)
    routes: dict[str, Route] = {}
    notes: dict[str, list[str]] = {}
    for c in page.cells.values():
        if c.kind != CellKind.EDGE:
            continue
        r = router.route(c)
        if r is not None:
            routes[c.id] = r
        notes[c.id] = list(dict.fromkeys(router.notes))
    return routes, notes


def bounds_of(points: list[Point]) -> Rect:
    xs = [p.x for p in points]
    ys = [p.y for p in points]
    return Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
