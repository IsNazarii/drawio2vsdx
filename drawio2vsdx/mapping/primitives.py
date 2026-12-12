"""Native geometry for draw.io's basic shapes (brief §6.2, stage 1).

Every builder mirrors the ``redrawPath``/``paintVertexShape`` of the draw.io shape with
the same name: jgraph/drawio v24.7.17 ``js/grapheditor/Shapes.js`` and mxGraph's
``mxRectangleShape``/``mxEllipse``/``mxRhombus``/``mxTriangle``/``mxCylinder``/``mxCloud``
(Apache-2.0, see NOTICE). Builders draw in shape-local pixels for an *east*-facing shape;
:func:`build_geometry` applies ``direction``.

Unknown shapes return ``None``; the caller decides on a fallback (stage 4: image).
"""

from __future__ import annotations

from collections.abc import Callable

from ..reader.style import LINE_ARCSIZE, RECTANGLE_ROUNDING_FACTOR, get_float, is_true
from .geometry import PathBuilder, ShapeGeometry, transform

Builder = Callable[[dict[str, str], float, float], ShapeGeometry]
REGISTRY: dict[str, Builder] = {}


def register(*names: str):
    def deco(fn: Builder) -> Builder:
        for n in names:
            REGISTRY[n] = fn
        return fn

    return deco


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _size(style: dict[str, str], default: float, fixed_default: float | None, span: float, max_frac: float = 1.0) -> float:
    """draw.io's ``size`` handling: relative fraction, or px when ``fixedSize=1``."""
    if fixed_default is not None and is_true(style, "fixedSize"):
        return _clamp(get_float(style, "size", fixed_default), 0, span * max_frac)
    return span * _clamp(get_float(style, "size", default), 0, max_frac)


def _poly_rounding(style: dict[str, str]) -> float:
    """mxShape.addPoints rounding for 'roundable' polygons: arcSize/2, default LINE_ARCSIZE."""
    return get_float(style, "arcSize", LINE_ARCSIZE) / 2 if is_true(style, "rounded") else 0.0


def _geo(b: PathBuilder, rounding: float = 0.0) -> ShapeGeometry:
    return ShapeGeometry(b.paths, rounding)


@register("label", "rect", "rectangle", "text", "swimlane-body")
def rectangle(style, w, h):
    b = PathBuilder().rect(0, 0, w, h).fill_and_stroke()
    r = 0.0
    if is_true(style, "rounded"):
        if is_true(style, "absoluteArcSize"):
            r = min(w / 2, h / 2, get_float(style, "arcSize", LINE_ARCSIZE) / 2)
        else:
            f = get_float(style, "arcSize", RECTANGLE_ROUNDING_FACTOR * 100) / 100
            r = min(w * f, h * f)
    return _geo(b, r)


@register("partialRectangle", "tableRow")
def partial_rectangle(style, w, h):
    """PartialRectangleShape: filled rect, outline only on the sides that are not switched
    off (``top/right/bottom/left=0``). Table rows draw the same way."""
    b = PathBuilder().rect(0, 0, w, h).fill()
    sides = [
        ("top", (0, 0), (w, 0)),
        ("right", (w, 0), (w, h)),
        ("bottom", (w, h), (0, h)),
        ("left", (0, h), (0, 0)),
    ]
    on = [style.get(k, "1") not in ("0", "false") for k, _, _ in sides]
    if all(on):
        return rectangle(style, w, h)
    i = 0
    while i < 4:
        if not on[i]:
            i += 1
            continue
        # one open path through consecutive enabled sides
        b.begin().move_to(*sides[i][1])
        while i < 4 and on[i]:
            b.line_to(*sides[i][2])
            i += 1
        b.stroke()
    return _geo(b)


@register("table")
def table(style, w, h):
    """TableShape: the outer rectangle; the row and column lines between the cells are added
    by the writer, which knows the rows (:func:`table_lines`)."""
    return rectangle(style, w, h)


def table_lines(style: dict[str, str], rows: list[tuple[float, float, float, list[float]]], w: float) -> list:
    """Inner lines of a table: ``rows`` = (y, height, unused, [cell x ...]) in table pixels.
    ``rowLines=0`` / ``columnLines=0`` switch them off, as in TableShape.paintForeground."""
    b = PathBuilder()
    if style.get("rowLines", "1") not in ("0", "false"):
        for y, _h, _, _ in rows[1:]:
            b.begin().move_to(0, y).line_to(w, y).stroke()
    if style.get("columnLines", "1") not in ("0", "false"):
        for y, rh, _, xs in rows:
            for x in xs[1:]:
                b.begin().move_to(x, y).line_to(x, y + rh).stroke()
    return b.paths


@register("swimlane")
def swimlane(style, w, h):
    """mxSwimlane.paintSwimlane: filled title bar (``startSize``, default 40) + outlined body.

    The body is not filled unless ``swimlaneFillColor`` is set; Visio has one fill colour
    per shape, so a body colour other than the title's is drawn with the title colour
    (approximated). The label sits in the title bar (getLabelBounds).
    """
    horizontal = style.get("horizontal", "1") not in ("0", "false")
    size = max(0.0, get_float(style, "startSize", 40))
    head_fill = style.get("swimlaneHeadFill") != "0"  # writer: unfilled title, coloured body
    b = PathBuilder()
    if horizontal:
        f = min(size, h)
        b.rect(0, 0, w, f)
        b.fill_and_stroke() if head_fill else b.stroke()
        if f < h:
            b.begin().move_to(0, f).line_to(0, h).line_to(w, h).line_to(w, f)
    else:
        f = min(size, w)
        b.rect(0, 0, f, h)
        b.fill_and_stroke() if head_fill else b.stroke()
        if f < w:
            b.begin().move_to(f, 0).line_to(w, 0).line_to(w, h).line_to(f, h)
    if (horizontal and f < h) or (not horizontal and f < w):
        lane = style.get("swimlaneFillColor", "none")
        if lane not in ("none", "", None):
            b.close().fill_and_stroke()
        else:
            b.stroke()
    geo = _geo(b)
    geo.label_margins = (0.0, 0.0, 0.0, h - f) if horizontal else (0.0, 0.0, w - f, 0.0)
    return geo


@register("ellipse")
def ellipse(style, w, h):
    return _geo(PathBuilder().ellipse(0, 0, w, h).fill_and_stroke())


@register("doubleEllipse")
def double_ellipse(style, w, h):
    # mxDoubleEllipse: inset = (strokewidth + 3) ... inner ellipse is stroke only
    inset = get_float(style, "margin", min(3 + get_float(style, "strokeWidth", 1), min(w / 5, h / 5)))
    b = PathBuilder().ellipse(0, 0, w, h).fill_and_stroke()
    b.ellipse(inset, inset, w - 2 * inset, h - 2 * inset).stroke()
    return _geo(b)


@register("rhombus")
def rhombus(style, w, h):
    return _geo(PathBuilder().polygon([(w / 2, 0), (w, h / 2), (w / 2, h), (0, h / 2)]).fill_and_stroke(), _poly_rounding(style))


@register("triangle")
def triangle(style, w, h):
    return _geo(PathBuilder().polygon([(0, 0), (w, h / 2), (0, h)]).fill_and_stroke(), _poly_rounding(style))


@register("hexagon")
def hexagon(style, w, h):
    s = _size(style, 0.25, 20, w, 0.5) if is_true(style, "fixedSize") else _size(style, 0.25, None, w)
    pts = [(s, 0), (w - s, 0), (w, h / 2), (w - s, h), (s, h), (0, h / 2)]
    return _geo(PathBuilder().polygon(pts).fill_and_stroke(), _poly_rounding(style))


@register("parallelogram")
def parallelogram(style, w, h):
    dx = _size(style, 0.2, 20, w)
    return _geo(PathBuilder().polygon([(0, h), (dx, 0), (w, 0), (w - dx, h)]).fill_and_stroke(), _poly_rounding(style))


@register("trapezoid")
def trapezoid(style, w, h):
    dx = _size(style, 0.2, 20, w, 0.5)
    return _geo(PathBuilder().polygon([(0, h), (dx, 0), (w - dx, 0), (w, h)]).fill_and_stroke(), _poly_rounding(style))


@register("step")
def step(style, w, h):
    s = _size(style, 0.2, 20, w)
    pts = [(0, 0), (w - s, 0), (w, h / 2), (w - s, h), (0, h), (s, h / 2)]
    return _geo(PathBuilder().polygon(pts).fill_and_stroke(), _poly_rounding(style))


@register("card")
def card(style, w, h):
    s = _clamp(get_float(style, "size", 30), 0, min(w, h))
    pts = [(s, 0), (w, 0), (w, h), (0, h), (0, s)]
    return _geo(PathBuilder().polygon(pts).fill_and_stroke(), _poly_rounding(style))


@register("note")
def note(style, w, h):
    s = _clamp(get_float(style, "size", 30), 0, min(w, h))
    b = PathBuilder().polygon([(0, 0), (w - s, 0), (w, s), (w, h), (0, h)]).fill_and_stroke()
    b.begin().move_to(w - s, 0).line_to(w - s, s).line_to(w, s).stroke()
    return _geo(b)


@register("process")
def process(style, w, h):
    inset = _size(style, 0.1, 0.1, w) if not is_true(style, "fixedSize") else _clamp(get_float(style, "size", 0.1), 0, w)
    if is_true(style, "rounded"):
        f = get_float(style, "arcSize", RECTANGLE_ROUNDING_FACTOR * 100) / 100
        inset = max(inset, min(w * f, h * f))
    inset = round(inset)
    geo = rectangle(style, w, h)
    geo.label_margins = (inset, 0, inset, 0)  # ProcessShape.getLabelBounds
    b = PathBuilder()
    b.begin().move_to(inset, 0).line_to(inset, h).stroke()
    b.begin().move_to(w - inset, 0).line_to(w - inset, h).stroke()
    geo.paths.extend(b.paths)
    return geo


@register("document")
def document(style, w, h):
    dy = h * _clamp(get_float(style, "size", 0.3), 0, 1)
    fy = 1.4
    b = PathBuilder().begin().move_to(0, 0).line_to(w, 0).line_to(w, h - dy / 2)
    b.quad_to(w * 3 / 4, h - dy * fy, w / 2, h - dy / 2)
    b.quad_to(w / 4, h - dy * (1 - fy), 0, h - dy / 2)
    b.line_to(0, dy / 2).close().fill_and_stroke()
    geo = _geo(b)
    if is_true(style, "boundedLbl"):
        geo.label_margins = (0, 0, 0, dy)
    return geo


@register("cylinder3")
def cylinder3(style, w, h):
    size = _clamp(get_float(style, "size", 15), 0, h * 0.5)
    b = PathBuilder()
    if size == 0:
        return _geo(b.rect(0, 0, w, h).fill_and_stroke())
    lid = style.get("lid", "1") not in ("0", "false")
    b.begin()
    if lid:
        b.move_to(0, size).arc_to(w / 2, size, 0, False, True, w / 2, 0).arc_to(w / 2, size, 0, False, True, w, size)
    else:
        b.move_to(0, 0).arc_to(w / 2, size, 0, False, False, w / 2, size).arc_to(w / 2, size, 0, False, False, w, 0)
    b.line_to(w, h - size).arc_to(w / 2, size, 0, False, True, w / 2, h).arc_to(w / 2, size, 0, False, True, 0, h - size)
    b.close().fill_and_stroke()
    if lid:
        b.begin().move_to(w, size).arc_to(w / 2, size, 0, False, True, w / 2, 2 * size)
        b.arc_to(w / 2, size, 0, False, True, 0, size).stroke()
    geo = _geo(b)
    if is_true(style, "boundedLbl"):
        ls = size if lid else size / 2
        geo.label_margins = (0, min(h, ls * 2), 0, max(0, ls * 0.3))
    return geo


@register("cylinder", "datastore")
def cylinder(style, w, h):
    # mxCylinder + draw.io's getCylinderSize override (style 'size')
    dy = get_float(style, "size", min(40, round(h / 5))) if "size" in style else min(40, round(h / 5))
    dy = _clamp(dy, 0, h / 2)
    b = PathBuilder()
    b.begin().move_to(0, dy).curve_to(0, -dy / 3, w, -dy / 3, w, dy).line_to(w, h - dy)
    b.curve_to(w, h + dy / 3, 0, h + dy / 3, 0, h - dy).close().fill_and_stroke()
    b.begin().move_to(0, dy).curve_to(0, 2 * dy, w, 2 * dy, w, dy).stroke()
    geo = _geo(b)
    if is_true(style, "boundedLbl"):
        geo.label_margins = (0, min(40, h * get_float(style, "size", 0.15) * 2), 0, 0)
    return geo


@register("cloud")
def cloud(style, w, h):
    b = PathBuilder().begin().move_to(0.25 * w, 0.25 * h)
    b.curve_to(0.05 * w, 0.25 * h, 0, 0.5 * h, 0.16 * w, 0.55 * h)
    b.curve_to(0, 0.66 * h, 0.18 * w, 0.9 * h, 0.31 * w, 0.8 * h)
    b.curve_to(0.4 * w, h, 0.7 * w, h, 0.8 * w, 0.8 * h)
    b.curve_to(w, 0.8 * h, w, 0.6 * h, 0.875 * w, 0.5 * h)
    b.curve_to(w, 0.3 * h, 0.8 * w, 0.1 * h, 0.625 * w, 0.2 * h)
    b.curve_to(0.5 * w, 0.05 * h, 0.3 * w, 0.05 * h, 0.25 * w, 0.25 * h)
    return _geo(b.close().fill_and_stroke())


@register("line")
def line(style, w, h):
    # mxLine: a horizontal line through the middle (vertical for direction north/south)
    return _geo(PathBuilder().begin().move_to(0, h / 2).line_to(w, h / 2).stroke())


@register("internalStorage")
def internal_storage(style, w, h):
    dx = _clamp(get_float(style, "dx", 10), 0, w)
    dy = _clamp(get_float(style, "dy", 10), 0, h)
    geo = rectangle(style, w, h)
    b = PathBuilder()
    b.begin().move_to(dx, 0).line_to(dx, h).stroke()
    b.begin().move_to(0, dy).line_to(w, dy).stroke()
    geo.paths.extend(b.paths)
    return geo


def shape_name(style: dict[str, str]) -> str:
    return style.get("shape", "label") or "label"


def directed_margins(m: tuple[float, float, float, float], style: dict[str, str]) -> tuple[float, float, float, float]:
    """Label margins (left, top, right, bottom) of an east-facing shape -> as drawn.

    Port of ``mxUtils.getDirectedBounds`` (mxGraph): flips swap opposite sides, ``direction``
    rotates them with the shape.
    """
    left, top, right, bottom = m
    d = style.get("direction", "east")
    fh, fv = is_true(style, "flipH"), is_true(style, "flipV")
    vertical = d in ("north", "south")
    if (fv and vertical) or (fh and not vertical):
        left, right = right, left
    if (fh and vertical) or (fv and not vertical):
        top, bottom = bottom, top
    if d == "south":
        return (bottom, left, top, right)
    if d == "west":
        return (right, bottom, left, top)
    if d == "north":
        return (top, right, bottom, left)
    return (left, top, right, bottom)


def build_geometry(style: dict[str, str], w: float, h: float) -> ShapeGeometry | None:
    """Native geometry for the cell's shape, or ``None`` if the shape is not supported."""
    builder = REGISTRY.get(shape_name(style))
    if builder is None:
        return None
    direction = style.get("direction", "east")
    if direction in ("north", "south"):
        # draw.io paints rotated shapes in a swapped frame, then rotates the canvas by 90°.
        geo = builder(style, h, w)
        if direction == "south":
            geo = transform(geo, lambda x, y: (w - y, x))
        else:
            geo = transform(geo, lambda x, y: (y, h - x))
    else:
        geo = builder(style, w, h)
        if direction == "west":
            geo = transform(geo, lambda x, y: (w - x, h - y))
    geo.label_margins = directed_margins(geo.label_margins, style)
    return geo
