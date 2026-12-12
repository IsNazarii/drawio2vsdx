"""draw.io style strings and draw.io's default values.

A style string is ``name1;name2;key=value;key2=value2``. Tokens without ``=`` are
named styles from the stylesheet (``ellipse``, ``text``, ``edgeLabel``, ``swimlane`` ...).

:func:`resolve_style` turns a raw style into the *effective* style draw.io renders with:
``defaultVertex``/``defaultEdge`` -> named styles (in order) -> explicit keys.
Source of the defaults: ``src/main/webapp/styles/default.xml`` and ``mxConstants`` in
jgraph/drawio v24.7.17 (Apache-2.0). A missing key is *not* "nothing": e.g. a vertex
without ``fillColor`` is white with a black outline, an edge without ``endArrow`` has a
classic arrow.
"""

from __future__ import annotations

import re

STYLE_NAMES = "_styles"  # ';'-joined named styles, in order

# --- default.xml (subset that affects rendering) ---------------------------------------
DEFAULT_VERTEX: dict[str, str] = {
    "shape": "label",
    "fontSize": "12",
    "fontFamily": "Helvetica",
    "align": "center",
    "verticalAlign": "middle",
    "fillColor": "default",
    "strokeColor": "default",
    "fontColor": "default",
}
DEFAULT_EDGE: dict[str, str] = {
    "shape": "connector",
    "labelBackgroundColor": "default",
    "endArrow": "classic",
    "fontSize": "11",
    "fontFamily": "Helvetica",
    "align": "center",
    "verticalAlign": "middle",
    "rounded": "1",
    "strokeColor": "default",
    "fontColor": "default",
}
# name -> (extends, values)
NAMED_STYLES: dict[str, tuple[str | None, dict[str, str]]] = {
    "text": (None, {"fillColor": "none", "gradientColor": "none", "strokeColor": "none", "align": "left", "verticalAlign": "top"}),
    "edgeLabel": ("text", {"labelBackgroundColor": "default", "fontSize": "11"}),
    "label": (
        None,
        {
            "fontStyle": "1",
            "align": "left",
            "verticalAlign": "middle",
            "spacing": "2",
            "spacingLeft": "52",
            "imageWidth": "42",
            "imageHeight": "42",
            "rounded": "1",
        },
    ),
    "icon": (
        "label",
        {
            "align": "center",
            "imageAlign": "center",
            "verticalLabelPosition": "bottom",
            "verticalAlign": "top",
            "labelBackgroundColor": "default",
            "spacing": "0",
            "spacingLeft": "0",
            "spacingTop": "6",
            "fontStyle": "0",
            "imageWidth": "48",
            "imageHeight": "48",
        },
    ),
    "swimlane": (None, {"shape": "swimlane", "fontSize": "12", "fontStyle": "1", "startSize": "23"}),
    "group": (None, {"verticalAlign": "top", "fillColor": "none", "strokeColor": "none", "gradientColor": "none", "pointerEvents": "0"}),
    "ellipse": (None, {"shape": "ellipse", "perimeter": "ellipsePerimeter"}),
    "rhombus": (None, {"shape": "rhombus", "perimeter": "rhombusPerimeter"}),
    "triangle": (None, {"shape": "triangle", "perimeter": "trianglePerimeter"}),
    "line": (None, {"shape": "line", "strokeWidth": "4", "labelBackgroundColor": "default", "verticalAlign": "top", "spacingTop": "8"}),
    "image": (None, {"shape": "image", "labelBackgroundColor": "default", "verticalAlign": "top", "verticalLabelPosition": "bottom"}),
    "roundImage": ("image", {"perimeter": "ellipsePerimeter"}),
    "rhombusImage": ("image", {"perimeter": "rhombusPerimeter"}),
    "arrow": (None, {"shape": "arrow", "edgeStyle": "none", "fillColor": "default"}),
}

# --- mxConstants --------------------------------------------------------------------------
RECTANGLE_ROUNDING_FACTOR = 0.15
LINE_ARCSIZE = 20.0
DEFAULT_SPACING = 2.0  # mxCellRenderer: STYLE_SPACING default
LINE_HEIGHT = 1.2

# "default" colours (light theme)
DEFAULT_FILL = "#FFFFFF"
DEFAULT_STROKE = "#000000"
DEFAULT_FONT_COLOR = "#000000"
DEFAULT_LABEL_BG = "#FFFFFF"


def parse_style(style: str | None) -> dict[str, str]:
    out: dict[str, str] = {}
    if not style:
        return out
    names: list[str] = []
    for token in style.split(";"):
        token = token.strip()
        if not token:
            continue
        if "=" in token:
            key, _, val = token.partition("=")
            out[key.strip()] = val.strip()
        else:
            names.append(token)
    if names:
        out[STYLE_NAMES] = ";".join(names)
    return out


def style_names(style: dict[str, str]) -> list[str]:
    raw = style.get(STYLE_NAMES, "")
    return [n for n in raw.split(";") if n]


def _named(name: str, depth: int = 0) -> dict[str, str]:
    entry = NAMED_STYLES.get(name)
    if entry is None or depth > 10:
        return {}
    base, values = entry
    out = _named(base, depth + 1) if base else {}
    out.update(values)
    return out


def resolve_style(raw: dict[str, str], is_edge: bool) -> dict[str, str]:
    """Effective style: defaults, then named styles in order, then explicit keys."""
    out = dict(DEFAULT_EDGE if is_edge else DEFAULT_VERTEX)
    for name in style_names(raw):
        out.update(_named(name))
    out.update(raw)
    return out


def is_true(style: dict[str, str], key: str, default: bool = False) -> bool:
    val = style.get(key)
    if val is None:
        return default
    return val.strip() not in ("0", "false", "")


def get_float(style: dict[str, str], key: str, default: float) -> float:
    val = style.get(key)
    if val is None:
        return default
    try:
        return float(val)
    except ValueError:
        return default


# --- colours ------------------------------------------------------------------------------
_NAMED_COLORS = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "lime": "#00FF00",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "orange": "#FFA500",
    "purple": "#800080",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#C0C0C0",
    "maroon": "#800000",
    "navy": "#000080",
    "teal": "#008080",
    "olive": "#808000",
    "aqua": "#00FFFF",
    "cyan": "#00FFFF",
    "fuchsia": "#FF00FF",
    "magenta": "#FF00FF",
}
_RGB_RE = re.compile(r"rgba?\(\s*([\d.]+)%?\s*[, ]\s*([\d.]+)%?\s*[, ]\s*([\d.]+)%?\s*(?:[,/]\s*([\d.]+%?)\s*)?\)", re.IGNORECASE)


def parse_color(value: str | None, default: str | None) -> str | None:
    """CSS-ish colour -> ``#RRGGBB``; ``None`` means "no colour" (``none``/``transparent``).

    ``default`` is what draw.io's ``default`` keyword (and an unparsable value) means here.
    ``light-dark(a, b)`` takes the light variant.
    """
    if value is None:
        return default
    v = value.strip()
    low = v.lower()
    if low in ("", "default", "inherit"):
        return default
    if low in ("none", "transparent"):
        return None
    if low.startswith("light-dark(") and v.endswith(")"):
        inner = v[len("light-dark(") : -1]
        depth = 0
        for i, ch in enumerate(inner):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif ch == "," and depth == 0:
                return parse_color(inner[:i], default)
        return parse_color(inner, default)
    if low in _NAMED_COLORS:
        return _NAMED_COLORS[low]
    if v.startswith("#"):
        h = v[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        elif len(h) in (6, 8):
            h = h[:6]
        else:
            return default
        if re.fullmatch(r"[0-9a-fA-F]{6}", h):
            return "#" + h.upper()
        return default
    m = _RGB_RE.fullmatch(v)
    if m:
        if m.group(4) is not None:
            a = m.group(4)
            alpha = float(a[:-1]) / 100 if a.endswith("%") else float(a)
            if alpha == 0:
                return None
        rgb = [max(0, min(255, round(float(m.group(i))))) for i in (1, 2, 3)]
        return "#" + "".join(f"{c:02X}" for c in rgb)
    return default
