"""Label -> Visio ``Character``/``Paragraph`` sections and ``<Text>`` element; text block placement."""

from __future__ import annotations

import datetime as _dt
import math
import re
import unicodedata
from dataclasses import dataclass

from lxml import etree

from ..fields import FIELD_RE, FIELD_START, field_format, sample
from ..fields import expand as expand_fields
from ..ir import TextParagraph
from ..reader.style import DEFAULT_FONT_COLOR, DEFAULT_SPACING, LINE_HEIGHT, get_float, parse_color
from .fontmetrics import CHARSET, VMETRICS, WIDTHS
from .xmlutil import cell, v

# Fonts draw.io uses that Windows does not have (Windows itself substitutes Helvetica -> Arial).
FONT_MAP = {"helvetica": "Arial", "helvetica neue": "Arial"}
_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
_HALIGN = {"left": 0, "start": 0, "center": 1, "right": 2, "end": 2, "justify": 3}
_VALIGN = {"top": 0, "middle": 1, "bottom": 2}
# Fonts without measured metrics (not on Windows: Visio substitutes them) are taken as
# Arial this much wider.
_UNKNOWN_FONT_FACTOR = 1.1
_FONT_ALIAS = {"helvetica": "arial", "helvetica neue": "arial", "times": "times new roman", "courier": "courier new"}
_METRICS: dict[str, tuple[dict[str, float], dict[str, float]]] = {}


def _metrics(font: str, bold: bool) -> tuple[dict[str, float], float]:
    """(char -> width in em, factor) for a Visio font name."""
    key = font.lower()
    key = _FONT_ALIAS.get(key, key)
    factor = 1.0
    if key not in WIDTHS:
        key, factor = "arial", _UNKNOWN_FONT_FACTOR
    if key not in _METRICS:
        _METRICS[key] = tuple(dict(zip(CHARSET, (int(w) / 1000 for w in ws.split()), strict=True)) for ws in WIDTHS[key])
    return _METRICS[key][1 if bold else 0], factor


def char_em(ch: str, font: str = "Arial", bold: bool = False) -> float:
    """Advance width of ``ch`` in em, as Windows draws ``font``."""
    table, factor = _metrics(font, bold)
    w = table.get(ch)
    if w is None:
        if ch == "\t":
            w = 4 * table[" "]
        elif unicodedata.east_asian_width(ch) in ("W", "F"):
            w = 1.0
        elif unicodedata.category(ch).startswith("M"):
            w = 0.0
        else:
            base = unicodedata.normalize("NFD", ch)[0]  # accented Latin: its base letter
            w = table.get(base) or table["W" if ch.isupper() else "n"]
    return w * factor


def text_em(text: str, font: str = "Arial", bold: bool = False) -> float:
    return sum(char_em(c, font, bold) for c in text)


def map_font(name: str | None) -> str:
    name = (name or "Helvetica").split(",")[0].strip().strip("'\"") or "Helvetica"
    return FONT_MAP.get(name.lower(), name)


@dataclass(frozen=True)
class CharFormat:
    font: str
    size_px: float
    color: str
    bold: bool
    italic: bool
    underline: bool
    strike: bool
    position: int
    transparency: float


def base_format(style: dict[str, str]) -> CharFormat:
    fs = int(get_float(style, "fontStyle", 0))
    text_opacity = get_float(style, "textOpacity", 100)  # draw.io: opacity does not apply to labels
    return CharFormat(
        font=map_font(style.get("fontFamily")),
        size_px=get_float(style, "fontSize", 12),
        color=parse_color(style.get("fontColor"), DEFAULT_FONT_COLOR) or DEFAULT_FONT_COLOR,
        bold=bool(fs & 1),
        italic=bool(fs & 2),
        underline=bool(fs & 4),
        strike=bool(fs & 8),
        position=0,
        transparency=max(0.0, min(1.0, 1 - text_opacity / 100)),
    )


def run_formats(paragraphs: list[TextParagraph], base: CharFormat) -> list[list[tuple[str, CharFormat]]]:
    out = []
    for p in paragraphs:
        runs = []
        for r in p.runs:
            f = CharFormat(
                font=map_font(r.font) if r.font else base.font,
                size_px=r.size if r.size else base.size_px,
                color=r.color or base.color,
                bold=base.bold if r.bold is None else r.bold,
                italic=base.italic if r.italic is None else r.italic,
                underline=base.underline if r.underline is None else r.underline,
                strike=base.strike if r.strike is None else r.strike,
                position=r.position,
                transparency=base.transparency,
            )
            runs.append((_XML_BAD.sub("", r.text), f))
        out.append(runs)
    return out


def estimate_size(paragraphs: list[TextParagraph], base: CharFormat) -> tuple[float, float]:
    """(width, height) in px that Visio needs for the text without wrapping it.

    Visio's TEXTWIDTH is the advance width of the line plus one space of the last run's
    font (measured in Visio 2024 on 3000+ labels), so the space is included here.
    """
    width, height = 0.0, 0.0
    for runs in run_formats(paragraphs, base):
        last = runs[-1][1] if runs else base
        lw = sum(text_em(expand_fields(t), f.font, f.bold) * f.size_px for t, f in runs) + char_em(" ", last.font, last.bold) * last.size_px
        lh = max((f.size_px for _, f in runs), default=base.size_px) * LINE_HEIGHT
        width, height = max(width, lw), height + lh
    return width, height


def spacing(style: dict[str, str]) -> tuple[float, float, float, float]:
    """(left, top, right, bottom) label insets in px, as mxText computes them."""
    s = get_float(style, "spacing", DEFAULT_SPACING)
    return (
        s + get_float(style, "spacingLeft", 0),
        s + get_float(style, "spacingTop", 0),
        s + get_float(style, "spacingRight", 0),
        s + get_float(style, "spacingBottom", 0),
    )


def _baseline_shift(f: CharFormat) -> float:
    """px by which draw.io draws a line of ``f`` lower than Visio does (D-061).

    A browser centres ascent + descent in the line height, so the baseline depends on the
    font; Visio puts it at 3/4 of the line height for every font (measured in Visio, 8 fonts,
    10-36 px)."""
    key = f.font.lower()
    asc, desc = VMETRICS.get(_FONT_ALIAS.get(key, key), VMETRICS["arial"])
    return f.size_px * ((asc - desc) / 2000 - LINE_HEIGHT / 4)


def align_baseline(
    margins: tuple[float, float, float, float], valign: int, paragraphs: list[TextParagraph], style: dict[str, str]
) -> tuple[float, float, float, float]:
    """``margins`` (left, top, right, bottom px) changed so that Visio's baselines land where
    draw.io's are. A middle-aligned text moves by half of a margin change; margins stay >= 0
    (or as negative as the diagram has them)."""
    base = base_format(style)
    lines = [_baseline_shift(max((f for _, f in runs), key=lambda f: f.size_px, default=base)) for runs in run_formats(paragraphs, base)]
    if not lines:
        return margins
    left, top, right, bottom = margins
    if valign == 0:
        top = max(top + lines[0], min(top, 0.0))
    elif valign == 2:
        bottom = max(bottom - lines[-1], min(bottom, 0.0))
    else:
        d = 2 * sum(lines) / len(lines)
        top, bottom = (top + d, bottom) if d > 0 else (top, bottom - d)
    return left, top, right, bottom


def base_spacing_top(style: dict[str, str]) -> float:
    """px draw.io adds above a top-aligned vertex label: ``mxText.baseSpacingTop = 5``
    (Graph.js, "label positions of mxGraph 1.x"), used by ``getSpacing`` unless overflow
    fill/width/block (without ``blockSpacing=1``) lays the label out itself, or
    ``blockSpacing=1``. (``baseSpacingBottom = 1`` is left out: measured in Visio,
    bottom-aligned text already sits that much higher than in the browser.)"""
    overflow = style.get("overflow")
    if overflow in ("fill", "width", "block") or style.get("blockSpacing") == "1":
        return 0.0
    return 5.0 if style.get("verticalAlign", "middle") == "top" else 0.0


def write_text_sections(shape: etree._Element, paragraphs: list[TextParagraph], style: dict[str, str], scale: float) -> etree._Element:
    """Append Character and Paragraph sections to ``shape``; return the ``<Text>`` element
    (the caller appends it after all sections, as the schema requires)."""
    base = base_format(style)
    formats = run_formats(paragraphs, base)

    char_rows: dict[CharFormat, int] = {}
    para_rows: dict[tuple[int, bool], int] = {}
    default_align = _HALIGN.get(style.get("align", "center"), 1)

    def char_ix(f: CharFormat) -> int:
        if f not in char_rows:
            char_rows[f] = len(char_rows)
        return char_rows[f]

    def para_ix(p: TextParagraph) -> int:
        key = (_HALIGN.get((p.align or "").lower(), default_align), p.bullet)
        if key not in para_rows:
            para_rows[key] = len(para_rows)
        return para_rows[key]

    # Row 0 = format of the first character: readers (LibreOffice) apply row 0 to the
    # start of the text whatever the first <cp> says.
    first = next((runs[0][1] for runs in formats if runs), base)
    char_ix(first)
    para_ix(TextParagraph())

    text = etree.Element(v("Text"))
    last_c, last_p = None, None
    fields: list[str] = []  # field specs (drawio2vsdx.fields), in <fld IX> order
    tail: etree._Element | None = None

    def add(s: str) -> None:
        nonlocal tail
        if not s:
            return
        if tail is None:
            text.text = (text.text or "") + s
        else:
            tail.tail = (tail.tail or "") + s

    def marker(tag: str, ix: int) -> None:
        nonlocal tail
        tail = etree.SubElement(text, v(tag), IX=str(ix))

    for i, (p, runs) in enumerate(zip(paragraphs, formats)):
        # Visio writes <cp> before <pp> at a paragraph start; LibreOffice ignores a <cp>
        # that follows a leading <pp>.
        if runs:
            cix = char_ix(runs[0][1])
            if cix != last_c:
                marker("cp", cix)
                last_c = cix
        pix = para_ix(p)
        if pix != last_p:
            marker("pp", pix)
            last_p = pix
        for s, f in runs:
            cix = char_ix(f)
            if cix != last_c:
                marker("cp", cix)
                last_c = cix
            if FIELD_START in s:
                pos = 0
                for m in FIELD_RE.finditer(s):
                    add(s[pos : m.start()])
                    marker("fld", len(fields))
                    tail.text = sample(m.group(1))
                    fields.append(m.group(1))
                    pos = m.end()
                add(s[pos:])
            else:
                add(s)
        if i < len(paragraphs) - 1:
            add("\n")

    sec = etree.SubElement(shape, v("Section"), N="Character")
    for f, ix in char_rows.items():
        row = etree.SubElement(sec, v("Row"), IX=str(ix))
        cell(row, "Font", f.font)
        cell(row, "Color", f.color)
        if f.transparency:
            cell(row, "ColorTrans", f.transparency)
        style_bits = (1 if f.bold else 0) | (2 if f.italic else 0) | (4 if f.underline else 0)
        cell(row, "Style", style_bits)
        cell(row, "Case", 0)
        cell(row, "Pos", f.position)
        cell(row, "FontScale", 1)
        cell(row, "Size", f.size_px / scale, "PT")
        cell(row, "Strikethru", 1 if f.strike else 0)
    sec = etree.SubElement(shape, v("Section"), N="Paragraph")
    for (align, bullet), ix in para_rows.items():
        row = etree.SubElement(sec, v("Row"), IX=str(ix))
        cell(row, "IndFirst", 0)
        cell(row, "IndLeft", 0.25 if bullet else 0)
        cell(row, "IndRight", 0)
        cell(row, "SpLine", -LINE_HEIGHT)
        cell(row, "SpBefore", 0)
        cell(row, "SpAfter", 0)
        cell(row, "HorzAlign", align)
        cell(row, "Bullet", 1 if bullet else 0)
    if fields:
        # as Visio writes Insert > Field > Date/Time (reference: tests/visio/refs/fields.ps1)
        now = _dt.datetime.now().replace(microsecond=0).isoformat()
        sec = etree.SubElement(shape, v("Section"), N="Field")
        for ix, spec in enumerate(fields):
            fmt_value, fmt_formula = field_format(spec)
            row = etree.SubElement(sec, v("Row"), IX=str(ix))
            etree.SubElement(row, v("Cell"), N="Value", V=now, U="DATE", F="NOW()")
            fmt = etree.SubElement(row, v("Cell"), N="Format", V=fmt_value, U="STR")
            if fmt_formula:
                fmt.set("F", fmt_formula)
            ui_fmt = fmt_formula[13:-1] if fmt_formula else "0"
            for name, val in (("Type", "0"), ("UICat", "0"), ("UICod", "255"), ("UIFmt", ui_fmt), ("Calendar", "0"), ("ObjectKind", "0")):
                etree.SubElement(row, v("Cell"), N=name, V=val)
    return text


@dataclass
class TextBlock:
    """Text block in shape-local px (origin top-left, Y down) + Visio text cells."""

    x: float
    y: float
    width: float
    height: float
    angle: float = 0.0  # radians, Visio orientation
    valign: int = 1
    margins: tuple[float, float, float, float] = (0, 0, 0, 0)  # left, top, right, bottom px


def text_block(
    style: dict[str, str],
    paragraphs: list[TextParagraph],
    w: float,
    h: float,
    shape_margins: tuple[float, float, float, float] = (0, 0, 0, 0),
) -> TextBlock:
    """Where draw.io draws the label, as a Visio text block.

    The label box is the shape (``labelPosition``/``verticalLabelPosition`` move it to a
    neighbouring box of the same size). draw.io does not wrap labels without
    ``whiteSpace=wrap`` while Visio always wraps at the block width, so such blocks are
    widened to the estimated text width, anchored according to ``align``.
    """
    lp = style.get("labelPosition", "center")
    vlp = style.get("verticalLabelPosition", "middle")
    bx = {"left": -w, "right": w}.get(lp, 0.0)
    by = {"top": -h, "bottom": h}.get(vlp, 0.0)
    bw, bh = w, h
    if "labelWidth" in style:
        lw = get_float(style, "labelWidth", w)
        bx += (w - lw) / 2
        bw = lw
    horizontal = style.get("horizontal", "1") not in ("0", "false")
    if horizontal:
        base = (0.0, base_spacing_top(style), 0.0, 0.0)
        margins = tuple(a + b + c for a, b, c in zip(spacing(style), shape_margins, base))
    else:
        # Visio applies margins in the rotated block's own frame: shrink the box to the
        # label area instead (e.g. the title column of a vertical swimlane).
        sl, st, sr, sb = shape_margins
        bx, by, bw, bh = bx + sl, by + st, max(0.0, bw - sl - sr), max(0.0, bh - st - sb)
        margins = spacing(style)
        # text runs bottom-to-top: the block's own width runs along the shape height
        cx, cy = bx + bw / 2, by + bh / 2
        bw, bh = bh, bw
        bx, by = cx - bw / 2, cy - bh / 2

    if horizontal and style.get("whiteSpace") != "wrap" and paragraphs:
        tw, _ = estimate_size(paragraphs, base_format(style))
        need = tw + margins[0] + margins[2] + 2  # 2 px slack
        if need > bw:
            align = style.get("align", "center")
            if align in ("left", "start"):
                pass
            elif align in ("right", "end"):
                bx -= need - bw
            else:
                bx -= (need - bw) / 2
            bw = need
    return TextBlock(
        x=bx,
        y=by,
        width=bw,
        height=bh,
        angle=0.0 if horizontal else math.pi / 2,
        valign=_VALIGN.get(style.get("verticalAlign", "middle"), 1),
        margins=margins,
    )
