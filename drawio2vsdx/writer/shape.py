"""IR vertex -> Visio ``<Shape>`` (XForm, Line, Fill, Shadow, text block, Character,
Paragraph, Geometry, Text).

Element order follows the VSDX schema: ``Cell*``, ``Section*``, ``Text``.
"""

from __future__ import annotations

import math

from lxml import etree

from ..ir import Cell
from ..mapping.geometry import ShapeGeometry, SubPath
from ..reader.style import DEFAULT_FILL, DEFAULT_LABEL_BG, DEFAULT_STROKE, get_float, is_true, parse_color
from .page import PageLayout
from .text import align_baseline, text_block, write_text_sections
from .xmlutil import cell, fmt, v

# Visio LinePattern -> dash, gap, ... in line widths, measured in Visio 2024 (D-062). Of equally
# near patterns the first one is taken.
LINE_PATTERNS: dict[int, tuple[float, ...]] = {
    2: (8, 4), 9: (4, 2), 16: (16, 8), 3: (1, 4), 10: (1, 2), 17: (1, 8), 23: (2, 1),
    4: (8, 4, 1, 4), 11: (4, 2, 1, 2), 18: (16, 8, 1, 8), 7: (20, 4, 8, 4), 14: (10, 2, 4, 2), 21: (40, 8, 16, 8),
    5: (8, 4, 1, 4, 1, 4), 12: (4, 2, 1, 2, 1, 2), 19: (16, 8, 1, 8, 1, 8),
}  # fmt: skip
DEFAULT_DASH = (3.0, 3.0)  # mxSvgCanvas2D: dashPattern of dashed=1
# gradientDirection -> legacy Visio gradient FillPattern (as draw.io's own exporter wrote it).
GRADIENT_PATTERNS = {"south": 28, "east": 25, "west": 27, "north": 30}


def _opacity(style: dict[str, str], key: str) -> float:
    """0..1 alpha combining ``opacity`` with ``fillOpacity``/``strokeOpacity``."""
    return max(0.0, min(1.0, get_float(style, "opacity", 100) / 100 * get_float(style, key, 100) / 100))


def line_pattern(style: dict[str, str]) -> int:
    """The Visio LinePattern nearest to the draw.io dashes (by the ratio of each dash and gap)."""
    try:
        dash = tuple(float(x) for x in (style.get("dashPattern") or "").replace(",", " ").split())
    except ValueError:
        dash = ()
    if not dash or not all(math.isfinite(x) and x >= 0 for x in dash) or not any(dash):
        dash = DEFAULT_DASH
    if len(dash) % 2:  # SVG repeats an odd list
        dash *= 2
    if is_true(style, "fixDash"):  # px instead of line widths
        width = max(get_float(style, "strokeWidth", 1), 0.1)
        dash = tuple(x / width for x in dash)
    if len(dash) not in (2, 4, 6) or (len(dash) == 4 and dash[:2] == dash[2:]):
        dash = (sum(dash[::2]) / len(dash[::2]), sum(dash[1::2]) / len(dash[1::2]))

    def distance(ref: tuple[float, ...]) -> float:
        n = len(dash)
        turns = [dash[i:] + dash[:i] for i in range(0, n, 2)]  # the pattern may start at any dash
        return min(sum(abs(math.log(max(a, 0.5) / b)) for a, b in zip(t, ref)) for t in turns)

    return min((k for k, ref in LINE_PATTERNS.items() if len(ref) == len(dash)), key=lambda k: round(distance(LINE_PATTERNS[k]), 6))


def line_cells(shape: etree._Element, style: dict[str, str], scale: float) -> None:
    color = parse_color(style.get("strokeColor"), DEFAULT_STROKE)
    if color is None:
        cell(shape, "LinePattern", 0)
        return
    cell(shape, "LineColor", color)
    cell(shape, "LineWeight", get_float(style, "strokeWidth", 1) / scale, "PT")
    if is_true(style, "dashed"):
        cell(shape, "LinePattern", line_pattern(style))
    else:
        cell(shape, "LinePattern", 1)
    alpha = _opacity(style, "strokeOpacity")
    cell(shape, "LineColorTrans", 1 - alpha)


def fill_cells(shape: etree._Element, style: dict[str, str]) -> list[str]:
    """Returns notes on approximations."""
    notes: list[str] = []
    color = parse_color(style.get("fillColor"), DEFAULT_FILL)
    if color is None:
        cell(shape, "FillPattern", 0)
        return notes
    alpha = _opacity(style, "fillOpacity")
    cell(shape, "FillForegnd", color)
    cell(shape, "FillForegndTrans", 1 - alpha)
    grad = parse_color(style.get("gradientColor"), None) if style.get("gradientColor") not in (None, "none") else None
    if grad is not None:
        cell(shape, "FillBkgnd", grad)
        cell(shape, "FillBkgndTrans", 1 - alpha)
        cell(shape, "FillPattern", GRADIENT_PATTERNS.get(style.get("gradientDirection", "south"), 28))
        notes.append("gradient approximated with a legacy Visio gradient pattern")
    else:
        cell(shape, "FillBkgnd", color)
        cell(shape, "FillPattern", 1)
    return notes


def shadow_cells(shape: etree._Element, style: dict[str, str]) -> None:
    if is_true(style, "shadow"):
        # same values as draw.io's VsdxExport
        cell(shape, "ShdwPattern", 1)
        cell(shape, "ShdwForegnd", "#000000")
        cell(shape, "ShdwForegndTrans", 0.6)
        cell(shape, "ShapeShdwType", 1)
        cell(shape, "ShapeShdwOffsetX", 0.02946278254943948)
        cell(shape, "ShapeShdwOffsetY", -0.02946278254943948)
        cell(shape, "ShapeShdwScaleFactor", 1)
        cell(shape, "ShapeShdwBlur", 0.05555555555555555)
        cell(shape, "ShapeShdwShow", 2)
    else:
        cell(shape, "ShdwPattern", 0)


def _rel(val: float, span: float) -> float:
    return val / span if span else 0.0


def geometry_sections(shape: etree._Element, geo: ShapeGeometry, w: float, h: float, scale: float, first_ix: int = 0) -> None:
    """One ``Geometry`` section per sub-path, relative rows so the shape resizes in Visio."""

    def rx(x: float) -> float:
        return _rel(x, w)

    def ry(y: float) -> float:
        return 1 - _rel(y, h) if h else 0.0

    for ix, sub in enumerate(geo.paths, start=first_ix):
        sec = etree.SubElement(shape, v("Section"), N="Geometry", IX=str(ix))
        cell(sec, "NoFill", 0 if sub.fill else 1)
        cell(sec, "NoLine", 0 if sub.stroke else 1)
        cell(sec, "NoShow", 0)
        cell(sec, "NoSnap", 0)
        cell(sec, "NoQuickDrag", 0)
        _rows(sec, sub, w, h, scale, rx, ry)


def _rows(sec: etree._Element, sub: SubPath, w, h, scale, rx, ry) -> None:
    n = 0

    def row(t: str, **cells) -> etree._Element:
        nonlocal n
        n += 1
        r = etree.SubElement(sec, v("Row"), T=t, IX=str(n))
        for name, val in cells.items():
            if isinstance(val, tuple):
                cell(r, name, val[0], formula=val[1])
            else:
                cell(r, name, val)
        return r

    for op in sub.ops:
        kind = op[0]
        if kind == "E":
            _, cx, cy, erx, ery = op
            # absolute inches + formulas so the ellipse follows the shape size
            row(
                "Ellipse",
                X=(cx / scale, f"Width*{fmt(rx(cx))}"),
                Y=((h - cy) / scale, f"Height*{fmt(ry(cy))}"),
                A=((cx + erx) / scale, f"Width*{fmt(rx(cx + erx))}"),
                B=((h - cy) / scale, f"Height*{fmt(ry(cy))}"),
                C=(cx / scale, f"Width*{fmt(rx(cx))}"),
                D=((h - cy + ery) / scale, f"Height*{fmt(ry(cy - ery))}"),
            )
        elif kind == "M":
            row("RelMoveTo", X=rx(op[1]), Y=ry(op[2]))
        elif kind == "L":
            row("RelLineTo", X=rx(op[1]), Y=ry(op[2]))
        elif kind == "C":
            _, x1, y1, x2, y2, x, y = op
            row("RelCubBezTo", X=rx(x), Y=ry(y), A=rx(x1), B=ry(y1), C=rx(x2), D=ry(y2))
        # "Z": closing segment already emitted as a line by PathBuilder.close()


def build_shape(
    vid: int,
    c: Cell,
    geo: ShapeGeometry,
    layout: PageLayout,
    draw_text: bool = True,
) -> tuple[etree._Element, list[str]]:
    """Visio shape for vertex ``c`` with the given geometry. Returns (shape, approximation notes)."""
    style = c.style
    g = c.geometry
    assert g is not None
    s = layout.scale
    w, h = g.width, g.height
    notes: list[str] = []

    shape = etree.Element(v("Shape"), ID=str(vid), Type="Shape", LineStyle="0", FillStyle="0", TextStyle="0")
    # XForm
    cell(shape, "PinX", layout.x(g.x + w / 2))
    cell(shape, "PinY", layout.y(g.y + h / 2))
    cell(shape, "Width", w / s)
    cell(shape, "Height", h / s)
    cell(shape, "LocPinX", w / 2 / s, formula="Width*0.5")
    cell(shape, "LocPinY", h / 2 / s, formula="Height*0.5")
    rotation = -((-get_float(style, "rotation", 0) + 180) % 360 - 180)  # (-180, 180]
    # draw.io: degrees clockwise (Y down); Visio: radians counter-clockwise (Y up)
    cell(shape, "Angle", -math.radians(rotation) if rotation else 0)
    cell(shape, "FlipX", 1 if is_true(style, "flipH") else 0)
    cell(shape, "FlipY", 1 if is_true(style, "flipV") else 0)
    # Line / fill / shadow
    line_cells(shape, style, s)
    if geo.rounding:
        cell(shape, "Rounding", geo.rounding / s)
    notes += fill_cells(shape, style)
    shadow_cells(shape, style)
    if is_true(style, "glass") or is_true(style, "sketch"):
        notes.append("glass/sketch effect dropped")

    text_el = None
    if draw_text and c.label:
        tb = text_block(style, c.label, w, h, geo.label_margins)
        ml, mt, mr, mb = align_baseline(tb.margins, tb.valign, c.label, style)
        cell(shape, "LeftMargin", ml / s, "PT")
        cell(shape, "RightMargin", mr / s, "PT")
        cell(shape, "TopMargin", mt / s, "PT")
        cell(shape, "BottomMargin", mb / s, "PT")
        cell(shape, "VerticalAlign", tb.valign)
        cell(shape, "TextDirection", 0)
        bg = style.get("labelBackgroundColor")
        bgc = parse_color(bg, DEFAULT_LABEL_BG) if bg is not None else None
        if bgc:  # no cell = transparent (inherited); LibreOffice paints an explicit 0 black
            cell(shape, "TextBkgnd", bgc)
        inside = (tb.x, tb.y, tb.width, tb.height) == (0, 0, w, h) and not tb.angle
        cx, cy = tb.x + tb.width / 2, tb.y + tb.height / 2
        # Visio mirrors the text block with FlipX/FlipY; draw.io keeps the label where it is.
        if is_true(style, "flipH"):
            cx = w - cx
        if is_true(style, "flipV"):
            cy = h - cy
        cell(shape, "TxtPinX", cx / s, formula="Width*0.5" if inside else None)
        cell(shape, "TxtPinY", (h - cy) / s, formula="Height*0.5" if inside else None)
        cell(shape, "TxtWidth", tb.width / s, formula="Width*1" if inside else None)
        cell(shape, "TxtHeight", tb.height / s, formula="Height*1" if inside else None)
        cell(shape, "TxtLocPinX", tb.width / 2 / s, formula="TxtWidth*0.5")
        cell(shape, "TxtLocPinY", tb.height / 2 / s, formula="TxtHeight*0.5")
        cell(shape, "TxtAngle", tb.angle)
        text_el = write_text_sections(shape, c.label, style, s)

    geometry_sections(shape, geo, w, h, s)
    if text_el is not None:
        shape.append(text_el)
    return shape, notes
