"""Format-neutral vector paths in shape-local pixels (origin top-left, Y down).

Shape builders (``mapping.primitives``) draw with the same vocabulary as draw.io's
``mxAbstractCanvas2D`` (moveTo/lineTo/quadTo/curveTo/arcTo/close/ellipse); the Visio
writer turns each :class:`SubPath` into one ``Geometry`` section.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class SubPath:
    """One closed or open figure. ``ops`` items:

    ``("M", x, y)``, ``("L", x, y)``, ``("C", x1, y1, x2, y2, x, y)``, ``("Z",)``,
    ``("E", cx, cy, rx, ry)`` (a whole ellipse; must be the only op).
    """

    ops: list[tuple] = field(default_factory=list)
    fill: bool = True
    stroke: bool = True

    def points(self):
        for op in self.ops:
            if op[0] == "E":
                _, cx, cy, rx, ry = op
                yield from ((cx - rx, cy - ry), (cx + rx, cy + ry))
            elif op[0] != "Z":
                yield from zip(op[1::2], op[2::2])


@dataclass
class ShapeGeometry:
    paths: list[SubPath] = field(default_factory=list)
    rounding: float = 0.0  # corner radius in px (Visio ``Rounding``)
    # Extra label insets (left, top, right, bottom) in px: draw.io getLabelMargins/getLabelBounds.
    label_margins: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


class PathBuilder:
    """Minimal mxAbstractCanvas2D-like recorder."""

    def __init__(self) -> None:
        self.paths: list[SubPath] = []
        self._cur: SubPath | None = None
        self._last = (0.0, 0.0)
        self._start = (0.0, 0.0)
        self._unpainted = 0  # paths[_unpainted:] get the next fill/stroke mode

    def _ensure(self) -> SubPath:
        if self._cur is None:
            self._cur = SubPath()
            self.paths.append(self._cur)
        return self._cur

    def begin(self) -> "PathBuilder":
        self._cur = None
        return self

    def move_to(self, x: float, y: float) -> "PathBuilder":
        cur = self._ensure()
        if cur.ops and cur.ops[-1][0] != "M":
            # a second figure in the same path -> its own section
            self._cur = None
            cur = self._ensure()
        elif cur.ops:
            cur.ops.pop()
        cur.ops.append(("M", x, y))
        self._last = self._start = (x, y)
        return self

    def line_to(self, x: float, y: float) -> "PathBuilder":
        self._ensure().ops.append(("L", x, y))
        self._last = (x, y)
        return self

    def curve_to(self, x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> "PathBuilder":
        self._ensure().ops.append(("C", x1, y1, x2, y2, x, y))
        self._last = (x, y)
        return self

    def quad_to(self, qx: float, qy: float, x: float, y: float) -> "PathBuilder":
        x0, y0 = self._last
        return self.curve_to(x0 + 2 / 3 * (qx - x0), y0 + 2 / 3 * (qy - y0), x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), x, y)

    def arc_to(self, rx: float, ry: float, angle: float, large_arc: bool, sweep: bool, x: float, y: float) -> "PathBuilder":
        x0, y0 = self._last
        for seg in arc_to_beziers(x0, y0, rx, ry, angle, large_arc, sweep, x, y):
            self.curve_to(*seg)
        self._last = (x, y)
        return self

    def close(self) -> "PathBuilder":
        cur = self._ensure()
        if self._last != self._start:
            cur.ops.append(("L", *self._start))
        cur.ops.append(("Z",))
        self._last = self._start
        return self

    def ellipse(self, x: float, y: float, w: float, h: float) -> "PathBuilder":
        self._cur = None
        self.paths.append(SubPath([("E", x + w / 2, y + h / 2, w / 2, h / 2)]))
        return self

    def rect(self, x: float, y: float, w: float, h: float) -> "PathBuilder":
        return self.begin().move_to(x, y).line_to(x + w, y).line_to(x + w, y + h).line_to(x, y + h).close()

    def polygon(self, pts: list[tuple[float, float]]) -> "PathBuilder":
        self.begin().move_to(*pts[0])
        for p in pts[1:]:
            self.line_to(*p)
        return self.close()

    def fill_and_stroke(self) -> "PathBuilder":
        return self._mark(True, True)

    def stroke(self) -> "PathBuilder":
        return self._mark(False, True)

    def fill(self) -> "PathBuilder":
        return self._mark(True, False)

    def _mark(self, fill: bool, stroke: bool) -> "PathBuilder":
        for p in self.paths[self._unpainted :]:
            p.fill, p.stroke = fill, stroke
        self._unpainted = len(self.paths)
        self._cur = None
        return self


def arc_to_beziers(x0, y0, rx, ry, phi_deg, large_arc, sweep, x, y):
    """SVG elliptical arc -> cubic Bézier segments (x1, y1, x2, y2, x, y). W3C SVG F.6."""
    if (x0, y0) == (x, y):
        return []
    rx, ry = abs(rx), abs(ry)
    if rx == 0 or ry == 0:
        return [(x0, y0, x, y, x, y)]
    phi = math.radians(phi_deg)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx, dy = (x0 - x) / 2, (y0 - y) / 2
    x1p = cos_p * dx + sin_p * dy
    y1p = -sin_p * dx + cos_p * dy
    lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
    if lam > 1:
        s = math.sqrt(lam)
        rx, ry = rx * s, ry * s
    num = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    den = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    coef = math.sqrt(max(0.0, num / den)) if den else 0.0
    if large_arc == sweep:
        coef = -coef
    cxp, cyp = coef * rx * y1p / ry, -coef * ry * x1p / rx
    cx = cos_p * cxp - sin_p * cyp + (x0 + x) / 2
    cy = sin_p * cxp + cos_p * cyp + (y0 + y) / 2

    def ang(ux, uy, vx, vy):
        a = math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
        return a

    t1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    dt = ang((x1p - cxp) / rx, (y1p - cyp) / ry, (-x1p - cxp) / rx, (-y1p - cyp) / ry)
    if not sweep and dt > 0:
        dt -= 2 * math.pi
    elif sweep and dt < 0:
        dt += 2 * math.pi
    n = max(1, math.ceil(abs(dt) / (math.pi / 2) - 1e-9))
    step = dt / n
    k = 4 / 3 * math.tan(step / 4)
    out = []

    def pt(t):
        ex, ey = rx * math.cos(t), ry * math.sin(t)
        return cos_p * ex - sin_p * ey + cx, sin_p * ex + cos_p * ey + cy

    def deriv(t):
        ex, ey = -rx * math.sin(t), ry * math.cos(t)
        return cos_p * ex - sin_p * ey, sin_p * ex + cos_p * ey

    t = t1
    for i in range(n):
        ta, tb = t, t + step
        pa, pb = pt(ta), pt(tb)
        da, db = deriv(ta), deriv(tb)
        end = (x, y) if i == n - 1 else pb
        out.append((pa[0] + k * da[0], pa[1] + k * da[1], pb[0] - k * db[0], pb[1] - k * db[1], end[0], end[1]))
        t = tb
    return out


def transform(geo: ShapeGeometry, fn) -> ShapeGeometry:
    """Apply a point transform ``fn(x, y) -> (x, y)`` (affine, axis-aligned for ellipses)."""
    out = ShapeGeometry(rounding=geo.rounding, label_margins=geo.label_margins)
    for p in geo.paths:
        ops = []
        for op in p.ops:
            if op[0] == "Z":
                ops.append(op)
            elif op[0] == "E":
                _, cx, cy, rx, ry = op
                ax, ay = fn(cx - rx, cy - ry)
                bx, by = fn(cx + rx, cy + ry)
                ops.append(("E", (ax + bx) / 2, (ay + by) / 2, abs(bx - ax) / 2, abs(by - ay) / 2))
            else:
                coords = []
                for x, y in zip(op[1::2], op[2::2]):
                    coords.extend(fn(x, y))
                ops.append((op[0], *coords))
        out.paths.append(SubPath(ops, p.fill, p.stroke))
    return out
