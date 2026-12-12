"""Icons as editable Visio shapes (``--icons vector``, stage 6).

draw.io draws the icon (one SVG export for every icon of the document, like the pictures
of :mod:`.icons`); each painted SVG element becomes one Visio shape of a group, with its
own fill, line, weight, dashes and transparency. This works for every shape draw.io can
draw, stencils and JavaScript shapes alike (``mxgraph.cisco19.rect`` + ``prIcon``),
without reading draw.io's internal stencil format.

Supported SVG: ``path`` (all commands; arcs become Béziers), ``rect`` (with corners),
``ellipse``/``circle``, ``line``/``polyline``/``polygon``, nested ``g`` with transforms and
opacity, linear/radial gradients (first colour, reported). An icon with ``image``,
``text`` or ``foreignObject`` content cannot be drawn this way: it stays a picture.
"""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass, field

from lxml import etree

from .mapping.geometry import SubPath, arc_to_beziers

SVG = "{http://www.w3.org/2000/svg}"
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_CMD = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_K = 0.5522847498  # circle quadrant control point factor


@dataclass
class VectorPart:
    """One painted SVG element in icon-local px (origin top-left of the shape, Y down)."""

    paths: list[SubPath]
    fill: str | None  # "#rrggbb" or None
    stroke: str | None
    stroke_width: float = 1.0
    fill_opacity: float = 1.0
    stroke_opacity: float = 1.0
    dash: list[float] | None = None  # px
    notes: list[str] = field(default_factory=list)


@dataclass
class VectorIcon:
    parts: list[VectorPart]
    width: float
    height: float
    svg: str = ""  # the cell's SVG fragment (cache)
    notes: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return hashlib.sha256(self.svg.encode("utf-8")).hexdigest()[:20]


class NotVector(Exception):
    """The icon has content that cannot become Visio geometry (images, text)."""


# --- affine transforms --------------------------------------------------------------------------
Matrix = tuple[float, float, float, float, float, float]  # a b c d e f (SVG order)
IDENTITY: Matrix = (1, 0, 0, 1, 0, 0)


def _mul(m: Matrix, n: Matrix) -> Matrix:
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2, a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def _apply(m: Matrix, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def parse_transform(text: str | None) -> Matrix:
    m = IDENTITY
    if not text:
        return m
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", text):
        v = [float(x) for x in _NUM.findall(args)]
        if name == "translate":
            t = (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0)
            if (t[4], t[5]) == (0.5, 0.5):
                continue  # draw.io's half-pixel shift for crisp lines, not geometry
        elif name == "scale":
            t = (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0)
        elif name == "rotate":
            r = math.radians(v[0])
            cx, cy = (v[1], v[2]) if len(v) > 2 else (0, 0)
            cos, sin = math.cos(r), math.sin(r)
            t = (cos, sin, -sin, cos, cx - cos * cx + sin * cy, cy - sin * cx - cos * cy)
        elif name == "matrix" and len(v) == 6:
            t = tuple(v)  # type: ignore[assignment]
        elif name == "skewX":
            t = (1, 0, math.tan(math.radians(v[0])), 1, 0, 0)
        elif name == "skewY":
            t = (1, math.tan(math.radians(v[0])), 0, 1, 0, 0)
        else:
            continue
        m = _mul(m, t)
    return m


# --- path data ----------------------------------------------------------------------------------
def parse_path(d: str) -> list[SubPath]:
    """SVG path data -> subpaths with absolute M/L/C/Z ops (quadratics and arcs as cubics)."""
    toks = _CMD.findall(d or "")
    paths: list[SubPath] = []
    cur: SubPath | None = None
    x = y = sx = sy = 0.0
    last_c2: tuple[float, float] | None = None  # for S
    last_q: tuple[float, float] | None = None  # for T
    i = 0
    cmd = ""

    def num() -> float:
        nonlocal i
        v = float(toks[i])
        i += 1
        return v

    def has_num() -> bool:
        return i < len(toks) and not toks[i].isalpha()

    def start(px: float, py: float) -> None:
        nonlocal cur
        cur = SubPath([("M", px, py)])
        paths.append(cur)

    def ensure() -> SubPath:
        if cur is None:
            start(x, y)
        return cur  # type: ignore[return-value]

    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
        elif not cmd:
            i += 1
            continue
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        if c == "Z":
            if cur is not None:
                cur.ops.append(("Z",))
            x, y = sx, sy
            cur = None
            last_c2 = last_q = None
            cmd = ""
            continue
        if not has_num():
            cmd = ""
            continue
        if c == "M":
            x, y = ox + num(), oy + num()
            sx, sy = x, y
            start(x, y)
            cmd = "l" if rel else "L"  # further pairs are lines
            last_c2 = last_q = None
        elif c == "L":
            x, y = ox + num(), oy + num()
            ensure().ops.append(("L", x, y))
            last_c2 = last_q = None
        elif c == "H":
            x = ox + num()
            ensure().ops.append(("L", x, y))
            last_c2 = last_q = None
        elif c == "V":
            y = oy + num()
            ensure().ops.append(("L", x, y))
            last_c2 = last_q = None
        elif c == "C":
            x1, y1, x2, y2 = ox + num(), oy + num(), ox + num(), oy + num()
            x, y = ox + num(), oy + num()
            ensure().ops.append(("C", x1, y1, x2, y2, x, y))
            last_c2, last_q = (x2, y2), None
        elif c == "S":
            x1, y1 = (2 * x - last_c2[0], 2 * y - last_c2[1]) if last_c2 else (x, y)
            x2, y2 = ox + num(), oy + num()
            x, y = ox + num(), oy + num()
            ensure().ops.append(("C", x1, y1, x2, y2, x, y))
            last_c2, last_q = (x2, y2), None
        elif c in ("Q", "T"):
            if c == "Q":
                qx, qy = ox + num(), oy + num()
            else:
                qx, qy = (2 * x - last_q[0], 2 * y - last_q[1]) if last_q else (x, y)
            ex, ey = ox + num(), oy + num()
            ensure().ops.append(("C", x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), ex + 2 / 3 * (qx - ex), ey + 2 / 3 * (qy - ey), ex, ey))
            x, y = ex, ey
            last_q, last_c2 = (qx, qy), None
        elif c == "A":
            rx, ry, phi = num(), num(), num()
            large, sweep = num() != 0, num() != 0
            ex, ey = ox + num(), oy + num()
            for seg in arc_to_beziers(x, y, rx, ry, phi, large, sweep, ex, ey):
                ensure().ops.append(("C", *seg))
            x, y = ex, ey
            last_c2 = last_q = None
        else:
            i += 1
    return [p for p in paths if len(p.ops) > 1]


def _ellipse(cx: float, cy: float, rx: float, ry: float) -> SubPath:
    kx, ky = rx * _K, ry * _K
    return SubPath([
        ("M", cx + rx, cy),
        ("C", cx + rx, cy + ky, cx + kx, cy + ry, cx, cy + ry),
        ("C", cx - kx, cy + ry, cx - rx, cy + ky, cx - rx, cy),
        ("C", cx - rx, cy - ky, cx - kx, cy - ry, cx, cy - ry),
        ("C", cx + kx, cy - ry, cx + rx, cy - ky, cx + rx, cy),
        ("Z",),
    ])


def _rect(x: float, y: float, w: float, h: float, rx: float, ry: float) -> SubPath:
    if rx <= 0 and ry <= 0:
        return SubPath([("M", x, y), ("L", x + w, y), ("L", x + w, y + h), ("L", x, y + h), ("Z",)])
    rx = min(rx if rx > 0 else ry, w / 2)
    ry = min(ry if ry > 0 else rx, h / 2)
    kx, ky = rx * (1 - _K), ry * (1 - _K)
    return SubPath([
        ("M", x + rx, y),
        ("L", x + w - rx, y),
        ("C", x + w - kx, y, x + w, y + ky, x + w, y + ry),
        ("L", x + w, y + h - ry),
        ("C", x + w, y + h - ky, x + w - kx, y + h, x + w - rx, y + h),
        ("L", x + rx, y + h),
        ("C", x + kx, y + h, x, y + h - ky, x, y + h - ry),
        ("L", x, y + ry),
        ("C", x, y + ky, x + kx, y, x + rx, y),
        ("Z",),
    ])


def _transform_paths(paths: list[SubPath], m: Matrix) -> list[SubPath]:
    out = []
    for p in paths:
        ops = []
        for op in p.ops:
            if op[0] == "Z":
                ops.append(op)
            else:
                pts = [_apply(m, x, y) for x, y in zip(op[1::2], op[2::2], strict=True)]
                ops.append((op[0], *[v for pt in pts for v in pt]))
        out.append(SubPath(ops))
    return out


# --- colours and paint --------------------------------------------------------------------------
def _f(v: str | None, default: float = 0.0) -> float:
    if v is None:
        return default
    m = _NUM.match(v.strip())
    return float(m.group(0)) if m else default


def _color(value: str | None, gradients: dict[str, str], notes: list[str]) -> str | None:
    """SVG paint -> '#rrggbb' or None (none/transparent)."""
    if value is None:
        return None
    v = value.strip()
    if v in ("none", "transparent", ""):
        return None
    if v.startswith("url("):
        gid = v[v.find("#") + 1 : v.rfind(")")].strip("'\"")
        notes.append("gradient drawn in its first colour")
        return gradients.get(gid)
    if v.startswith("#"):
        h = v[1:]
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return "#" + h[:6].upper() if len(h) >= 6 else None
    m = re.match(r"rgba?\(([^)]*)\)", v)
    if m:
        parts = [p.strip() for p in m.group(1).split(",")]
        rgb = [round(float(p[:-1]) * 2.55) if p.endswith("%") else int(float(p)) for p in parts[:3]]
        return "#" + "".join(f"{max(0, min(255, c)):02X}" for c in rgb)
    named = {"white": "#FFFFFF", "black": "#000000", "red": "#FF0000", "green": "#008000", "blue": "#0000FF", "gray": "#808080", "grey": "#808080"}
    return named.get(v.lower())


def _gradients(root: etree._Element) -> dict[str, str]:
    out = {}
    for g in root.iter(f"{SVG}linearGradient", f"{SVG}radialGradient"):
        stop = g.find(f"{SVG}stop")
        if stop is not None:
            color = stop.get("stop-color") or _style(stop).get("stop-color")
            c = _color(color, {}, [])
            if c:
                out[g.get("id")] = c
    return out


def _style(el: etree._Element) -> dict[str, str]:
    """``style="a: b; …"`` as a dict (draw.io also writes light-dark() colours there: ignored)."""
    out = {}
    for part in (el.get("style") or "").split(";"):
        k, _, val = part.partition(":")
        if k.strip() and "light-dark" not in val:
            out[k.strip()] = val.strip()
    return out


# clip-path is not inherited in SVG, but a clipped group clips everything in it: noted
_PAINT_KEYS = ("fill", "stroke", "stroke-width", "fill-opacity", "stroke-opacity", "opacity", "stroke-dasharray", "visibility", "display", "clip-path")


def _paint(el: etree._Element, inherited: dict[str, str]) -> dict[str, str]:
    """Presentation attributes (inherited from groups, as in SVG); opacity multiplies."""
    out = dict(inherited)
    st = _style(el)
    for k in _PAINT_KEYS:
        v = el.get(k, st.get(k))
        if v is None:
            continue
        if k == "opacity":
            out["opacity"] = str(_f(out.get("opacity"), 1.0) * _f(v, 1.0))
        else:
            out[k] = v
    return out


# --- SVG fragment -> parts ----------------------------------------------------------------------
def parse_cell(g: etree._Element, origin: tuple[float, float], gradients: dict[str, str]) -> list[VectorPart]:
    """Painted elements of one draw.io cell (``<g data-cell-id>``), in drawing order,
    moved so that ``origin`` (the cell's top-left in SVG coordinates) becomes (0, 0)."""
    parts: list[VectorPart] = []
    base = (1, 0, 0, 1, -origin[0], -origin[1])

    def walk(el: etree._Element, m: Matrix, paint: dict[str, str]) -> None:
        tag = etree.QName(el).localname if isinstance(el.tag, str) else ""
        if tag in ("image", "text", "foreignObject", "use", "pattern"):
            raise NotVector(f"SVG <{tag}>")
        if tag in ("defs", "title", "desc", "clipPath", "mask", "linearGradient", "radialGradient", "filter"):
            return
        paint = _paint(el, paint)
        if paint.get("display") == "none" or paint.get("visibility") == "hidden":
            return
        m = _mul(m, parse_transform(el.get("transform")))
        if tag in ("g", "svg", "a", "switch"):
            for ch in el:
                if isinstance(ch.tag, str):
                    walk(ch, m, paint)
            return
        paths: list[SubPath]
        if tag == "path":
            paths = parse_path(el.get("d", ""))
        elif tag == "rect":
            w, h = _f(el.get("width")), _f(el.get("height"))
            if w <= 0 or h <= 0:
                return
            rx, ry = el.get("rx"), el.get("ry")
            paths = [_rect(_f(el.get("x")), _f(el.get("y")), w, h, _f(rx if rx is not None else ry), _f(ry if ry is not None else rx))]
        elif tag in ("ellipse", "circle"):
            rx = _f(el.get("rx", el.get("r")))
            ry = _f(el.get("ry", el.get("r")))
            if rx <= 0 or ry <= 0:
                return
            paths = [_ellipse(_f(el.get("cx")), _f(el.get("cy")), rx, ry)]
        elif tag == "line":
            paths = [SubPath([("M", _f(el.get("x1")), _f(el.get("y1"))), ("L", _f(el.get("x2")), _f(el.get("y2")))])]
        elif tag in ("polyline", "polygon"):
            nums = [float(v) for v in _NUM.findall(el.get("points", ""))]
            pts = list(zip(nums[::2], nums[1::2], strict=False))
            if len(pts) < 2:
                return
            ops: list[tuple] = [("M", *pts[0])] + [("L", *p) for p in pts[1:]]
            if tag == "polygon":
                ops.append(("Z",))
            paths = [SubPath(ops)]
        else:
            return
        if not paths:
            return
        notes: list[str] = []
        fill = _color(paint.get("fill", "#000000"), gradients, notes)  # SVG default fill: black
        stroke = _color(paint.get("stroke"), gradients, notes)
        if fill is None and stroke is None:
            return  # draw.io's invisible hit areas (pointer-events)
        if paint.get("clip-path"):
            notes.append("clipping ignored")
        scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
        sw = _f(paint.get("stroke-width"), 1.0) * scale
        opacity = _f(paint.get("opacity"), 1.0)
        dash = None
        da = paint.get("stroke-dasharray")
        if da and da != "none":
            dash = [float(v) * scale for v in _NUM.findall(da)] or None
        parts.append(
            VectorPart(
                paths=_transform_paths(paths, m),
                fill=fill,
                stroke=stroke,
                stroke_width=sw,
                fill_opacity=_f(paint.get("fill-opacity"), 1.0) * opacity,
                stroke_opacity=_f(paint.get("stroke-opacity"), 1.0) * opacity,
                dash=dash,
                notes=notes,
            )
        )

    for ch in g:
        if isinstance(ch.tag, str) and not (etree.QName(ch).localname == "g" and ch.get("data-cell-id")):
            walk(ch, base, {})
    return parts


def icon_from_svg(fragment: str, width: float, height: float) -> VectorIcon:
    """A cached/extracted cell fragment (``<svg>`` with defs + the cell's ``<g>``)."""
    root = etree.fromstring(fragment.encode("utf-8"))
    gradients = _gradients(root)
    g = next(root.iter(f"{SVG}g"))
    ox, oy = float(root.get("data-x", "0")), float(root.get("data-y", "0"))
    parts = parse_cell(g, (ox, oy), gradients)
    notes = sorted({n for p in parts for n in p.notes})
    return VectorIcon(parts, width, height, fragment, notes)


def split_svg(svg: bytes, cells: dict[str, tuple[float, float]]) -> dict[str, str]:
    """draw.io's SVG export -> one self-contained fragment per cell id (its ``<g>`` plus the
    gradients it uses), with the cell's origin in ``data-x``/``data-y``."""
    root = etree.fromstring(svg)
    defs = root.find(f"{SVG}defs")
    by_id = {g.get("data-cell-id"): g for g in root.iter(f"{SVG}g") if g.get("data-cell-id")}
    out = {}
    for cid, (x, y) in cells.items():
        g = by_id.get(cid)
        if g is None:
            continue
        frag = etree.Element(f"{SVG}svg", nsmap={None: SVG[1:-1]})
        frag.set("data-x", f"{x:g}")
        frag.set("data-y", f"{y:g}")
        text = etree.tostring(g, encoding="unicode")
        if defs is not None and "url(" in text:
            frag.append(etree.fromstring(etree.tostring(defs)))
        g2 = etree.fromstring(etree.tostring(g))
        for sub in list(g2.iter(f"{SVG}g")):
            if sub is not g2 and sub.get("data-cell-id"):
                sub.getparent().remove(sub)  # children cells are not part of this icon
        frag.append(g2)
        out[cid] = etree.tostring(frag, encoding="unicode")
    return out
