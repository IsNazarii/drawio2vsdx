"""Stage 1: styles + defaults, labels, primitive geometry and the Visio shapes written."""

from __future__ import annotations

import io
import math
import zipfile

import pytest
from conftest import FEATURES
from lxml import etree

from drawio2vsdx.convert import convert
from drawio2vsdx.mapping.primitives import REGISTRY, build_geometry, directed_margins
from drawio2vsdx.reader.label import parse_label, plain_text
from drawio2vsdx.reader.parse import parse_file
from drawio2vsdx.reader.style import parse_color, parse_style, resolve_style
from drawio2vsdx.report import Level, Report
from drawio2vsdx.validate import check_vsdx
from drawio2vsdx.writer.page import DEFAULT_SCALE

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}
S = DEFAULT_SCALE


# --- styles --------------------------------------------------------------------------------
def test_defaults_vertex_and_edge():
    v = resolve_style(parse_style("rounded=1;"), is_edge=False)
    assert v["fillColor"] == "default" and v["fontSize"] == "12" and v["shape"] == "label"
    e = resolve_style(parse_style("edgeStyle=orthogonalEdgeStyle;"), is_edge=True)
    assert e["endArrow"] == "classic" and e["fontSize"] == "11"


def test_named_styles_then_explicit():
    s = resolve_style(parse_style("text;html=1;align=center;"), is_edge=False)
    assert s["fillColor"] == "none" and s["strokeColor"] == "none"
    assert s["align"] == "center" and s["verticalAlign"] == "top"
    s = resolve_style(parse_style("ellipse;shape=cloud;"), is_edge=False)
    assert s["shape"] == "cloud"
    s = resolve_style(parse_style("edgeLabel;"), is_edge=False)  # extends 'text'
    assert s["fillColor"] == "none" and s["fontSize"] == "11"


@pytest.mark.parametrize(
    "value,expected",
    [
        ("#dae8fc", "#DAE8FC"),
        ("#fff", "#FFFFFF"),
        ("#11223380", "#112233"),
        ("none", None),
        ("default", "#ABCDEF"),
        (None, "#ABCDEF"),
        ("red", "#FF0000"),
        ("rgb(1, 2, 3)", "#010203"),
        ("rgba(0,0,0,0)", None),
        ("light-dark(#e1d5e7,#3a2b40)", "#E1D5E7"),
        ("light-dark(rgb(1,2,3), #000)", "#010203"),
        ("garbage", "#ABCDEF"),
    ],
)
def test_parse_color(value, expected):
    assert parse_color(value, "#ABCDEF") == expected


# --- labels --------------------------------------------------------------------------------
H = {"html": "1", "fontSize": "12"}


def test_plain_label_keeps_lines_and_spaces():
    assert plain_text(parse_label("a  b\nc", {})) == "a  b\nc"


def test_html_label_structure():
    ps = parse_label("<b>Bold</b> and <i>it</i>", H)
    assert plain_text(ps) == "Bold and it"
    assert ps[0].runs[0].bold is True and ps[0].runs[-1].italic is True
    assert plain_text(parse_label("<div>a</div><div><br></div><div>b</div>", H)) == "a\n\nb"
    assert plain_text(parse_label("line1<br>line2\nline3", H)) == "line1\nline2\nline3"
    assert plain_text(parse_label("  hello   <b> world </b> ", H)) == "hello world"
    assert plain_text(parse_label("a&nbsp;&nbsp;b &amp; c", H)) == "a  b & c"


def test_html_label_css_and_font_tags():
    (p,) = parse_label('<div style="text-align: right;"><font color="#ff0000" style="font-size: 16px;">Red</font></div>', H)
    assert p.align == "right" and p.runs[0].color == "#FF0000" and p.runs[0].size == 16
    (p,) = parse_label('<font size="5" face="Courier New, monospace">x</font><span style="font-size: 9pt">y</span>', H)
    assert p.runs[0].size == 24 and p.runs[0].font == "Courier New" and p.runs[1].size == 12
    ps = parse_label("<ul><li>one</li><li>two</li></ul><ol><li>a</li><li>b</li></ol>", H)
    assert [p.bullet for p in ps] == [True, True, False, False]
    assert plain_text(ps) == "one\ntwo\n1. a\n2. b"
    assert plain_text(parse_label("<style>p{}</style>x", H)) == "x"


# --- geometry ------------------------------------------------------------------------------
def test_every_primitive_builds_closed_geometry():
    for name in REGISTRY:
        geo = build_geometry({"shape": name}, 120, 80)
        assert geo is not None and geo.paths, name
        for sub in geo.paths:
            for x, y in sub.points():
                # curves may bulge slightly outside (cylinder lids), never far
                assert -20 <= x <= 140 and -20 <= y <= 100, (name, x, y)


def test_unknown_shape_has_no_geometry():
    assert build_geometry({"shape": "mxgraph.cisco.routers.router"}, 50, 50) is None


def test_direction_rotates_triangle():
    def apex(direction):
        geo = build_geometry({"shape": "triangle", "direction": direction}, 80, 60)
        pts = [op[1:] for op in geo.paths[0].ops if op[0] in "ML"]
        return pts[1]  # east triangle: (0,0) (w,h/2) (0,h)

    assert apex("east") == (80, 30)
    assert apex("south") == (40, 60)
    assert apex("north") == (40, 0)
    assert apex("west") == (0, 30)


def test_directed_margins():
    m = (1, 2, 3, 4)  # left, top, right, bottom
    assert directed_margins(m, {}) == m
    assert directed_margins(m, {"flipV": "1"}) == (1, 4, 3, 2)
    assert directed_margins(m, {"flipH": "1"}) == (3, 2, 1, 4)
    assert directed_margins(m, {"direction": "south"}) == (4, 1, 2, 3)
    assert directed_margins(m, {"direction": "west"}) == (3, 4, 1, 2)
    assert directed_margins(m, {"direction": "north"}) == (2, 3, 4, 1)


# --- written shapes ------------------------------------------------------------------------
def _convert(name: str) -> tuple[etree._Element, Report, bytes]:
    buf = io.BytesIO()
    report = convert(FEATURES / name, buf, report=Report())
    data = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        page = etree.fromstring(zf.read("visio/pages/page1.xml"))
    return page, report, data


def _shapes(page) -> list[etree._Element]:
    return page.findall(".//v:Shape", NS)  # including members of groups


def _cell(shape, name):
    el = shape.find(f"v:Cell[@N='{name}']", NS)
    return None if el is None else el.get("V")


def _text(shape) -> str:
    t = shape.find("v:Text", NS)
    return "" if t is None else "".join(t.itertext())


def _by_text(page, text):
    return next(s for s in _shapes(page) if _text(s) == text)


@pytest.mark.parametrize("name", ["primitives.drawio", "styles.drawio", "text.drawio", "transform.drawio", "unsupported.drawio"])
def test_stage1_fixtures_valid(name):
    _, _, data = _convert(name)
    assert check_vsdx(data) == []


def test_primitives_all_native():
    page, report, _ = _convert("primitives.drawio")
    src = parse_file(FEATURES / "primitives.drawio").pages[0]
    assert len(_shapes(page)) == len(src.cells)
    assert not [e for e in report.entries if e.level in (Level.UNSUPPORTED, Level.WARNING)]


def test_swimlane_title_and_body():
    page, _, _ = _convert("primitives.drawio")
    sw = _by_text(page, "Swimlane")
    secs = sw.findall("v:Section[@N='Geometry']", NS)
    assert [(g.find("v:Cell[@N='NoFill']", NS).get("V"), g.find("v:Cell[@N='NoLine']", NS).get("V")) for g in secs] == [("0", "0"), ("1", "0")]
    # title bar: top 23px of 80 (Visio Y up)
    ys = [float(c.get("V")) for c in secs[0].findall("v:Row/v:Cell[@N='Y']", NS)]
    assert min(ys) == pytest.approx(1 - 23 / 80) and max(ys) == pytest.approx(1)
    # label confined to the title bar
    assert float(_cell(sw, "BottomMargin")) == pytest.approx((80 - 23 + 2) / S)
    lane = _by_text(page, "Lane")  # horizontal=0: title column on the left, text rotated
    assert float(_cell(lane, "TxtAngle")) == pytest.approx(math.pi / 2)
    assert float(_cell(lane, "TxtPinX")) == pytest.approx(23 / 2 / S)
    assert float(_cell(lane, "TxtWidth")) == pytest.approx(80 / S)


def test_rectangle_cells():
    page, _, _ = _convert("primitives.drawio")
    rect = _by_text(page, "Rectangle")
    assert float(_cell(rect, "Width")) == pytest.approx(120 / S)
    assert float(_cell(rect, "Height")) == pytest.approx(60 / S)
    assert _cell(rect, "FillForegnd") == "#FFFFFF" and _cell(rect, "LineColor") == "#000000"
    assert float(_cell(rect, "LineWeight")) == pytest.approx(1 / S)
    assert _cell(rect, "Rounding") is None
    assert float(_cell(_by_text(page, "Rounded"), "Rounding")) == pytest.approx(min(120, 60) * 0.15 / S)
    rows = [r.get("T") for r in rect.findall("v:Section[@N='Geometry']/v:Row", NS)]
    assert rows == ["RelMoveTo"] + ["RelLineTo"] * 4
    ch = rect.find("v:Section[@N='Character']/v:Row", NS)
    assert _cell(ch, "Font") == "Arial" and float(_cell(ch, "Size")) == pytest.approx(12 / S)
    assert _by_text(page, "Ellipse").find("v:Section/v:Row[@T='Ellipse']", NS) is not None


def test_text_shape_has_no_fill_or_line():
    page, _, _ = _convert("primitives.drawio")
    t = _by_text(page, "Text")
    assert _cell(t, "FillPattern") == "0" and _cell(t, "LinePattern") == "0"


def test_styles_written():
    page, report, _ = _convert("styles.drawio")
    assert _cell(_by_text(page, "blue"), "FillForegnd") == "#DAE8FC"
    assert _cell(_by_text(page, "no fill"), "FillPattern") == "0"
    assert _cell(_by_text(page, "no line"), "LinePattern") == "0"
    assert float(_cell(_by_text(page, "thick"), "LineWeight")) == pytest.approx(4 / S)
    assert _cell(_by_text(page, "dashed"), "LinePattern") == "9"
    assert _cell(_by_text(page, "dotted"), "LinePattern") == "10"
    assert float(_cell(_by_text(page, "opacity 50"), "FillForegndTrans")) == pytest.approx(0.5)
    assert _cell(_by_text(page, "shadow"), "ShdwPattern") == "1"
    assert _cell(_by_text(page, "light-dark"), "FillForegnd") == "#E1D5E7"
    assert any(e.code == "style" and "gradient" in e.message for e in report.entries)


def test_text_formatting_written():
    page, _, _ = _convert("text.drawio")
    s = _by_text(page, "Bold italic under")
    styles = {_cell(r, "Style") for r in s.findall("v:Section[@N='Character']/v:Row", NS)}
    assert {"1", "2", "4"} <= styles
    assert _text(_by_text(page, "plain\nmultiline")) == "plain\nmultiline"
    assert _cell(_by_text(page, "left top"), "VerticalAlign") == "0"
    para = _by_text(page, "left top").find("v:Section[@N='Paragraph']/v:Row", NS)
    assert _cell(para, "HorzAlign") == "0"
    below = _by_text(page, "label below")
    assert float(_cell(below, "TxtPinY")) < 0  # under the shape
    right = _by_text(page, "label right")
    assert float(_cell(right, "TxtPinX")) > float(_cell(right, "Width"))
    nowrap = _by_text(page, "a long label that does not wrap")
    assert float(_cell(nowrap, "TxtWidth")) > float(_cell(nowrap, "Width"))
    assert float(_cell(_by_text(page, "vertical"), "TxtAngle")) == pytest.approx(math.pi / 2)
    assert _by_text(page, "Комутатор ядра") is not None
    blue = _by_text(page, "first line\nblue 16")
    colors = {_cell(r, "Color") for r in blue.findall("v:Section[@N='Character']/v:Row", NS)}
    assert "#0000FF" in colors


def test_first_run_format_is_row_0():
    """LibreOffice applies Character row 0 to the start of the text, whatever <cp> says."""
    page, _, _ = _convert("text.drawio")
    s = _by_text(page, "28")
    row0 = s.find("v:Section[@N='Character']/v:Row[@IX='0']", NS)
    assert float(_cell(row0, "Size")) == pytest.approx(28 / S)
    first = s.find("v:Text", NS)[0]
    assert etree.QName(first).localname == "cp"


def test_transforms_written():
    page, _, _ = _convert("transform.drawio")
    assert float(_cell(_by_text(page, "rot 30"), "Angle")) == pytest.approx(-math.radians(30))
    assert float(_cell(_by_text(page, "rot -45"), "Angle")) == pytest.approx(math.radians(45))
    assert _cell(_by_text(page, "flipH"), "FlipX") == "1"
    assert _cell(_by_text(page, "flipV"), "FlipY") == "1"
    # label below a flipped shape: pre-mirrored, because Visio mirrors the text block too
    fb = _by_text(page, "flipV below")
    assert float(_cell(fb, "TxtPinY")) > float(_cell(fb, "Height"))


def test_unsupported_reported_and_placeholder():
    page, report, _ = _convert("unsupported.drawio")
    assert len(_shapes(page)) == 2
    codes = [(e.code, e.cell) for e in report.entries if e.level == Level.UNSUPPORTED]
    assert ("shape-placeholder", "r1") in codes and ("shape-placeholder", "i1") in codes
    router = _by_text(page, "Router")
    assert _cell(router, "LinePattern") == "9"


def test_group_is_visio_group():
    page, report, _ = _convert("group.drawio")
    top = page.findall("v:Shapes/v:Shape", NS)
    assert len(top) == 1 and top[0].get("Type") == "Group"
    g = top[0]
    assert _cell(g, "ObjType") == "8"
    members = g.findall("v:Shapes/v:Shape", NS)
    assert [_text(s) for s in members] == ["A", "B"]
    # group frame = the draw.io group (200,150 200x100); members in group coordinates
    assert float(_cell(g, "Width")) == pytest.approx(200 / S)
    a = members[0]
    assert float(_cell(a, "PinX")) == pytest.approx(40 / S)
    assert float(_cell(a, "PinY")) == pytest.approx((100 - 20) / S)
    gid = g.get("ID")
    assert a.find("v:Cell[@N='PinX']", NS).get("F") == f"Sheet.{gid}!Width*0.2"
    assert a.find("v:Cell[@N='Height']", NS).get("F") == f"Sheet.{gid}!Height*0.4"
    assert not any(e.code in ("group-flattened", "container-flattened") for e in report.entries)


def test_hidden_layer_is_hidden_visio_layer():
    page, report, data = _convert("layers.drawio")
    assert sorted(_text(s) for s in _shapes(page)) == ["base", "hidden", "over"]
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
    rows = pages.findall(".//v:Section[@N='Layer']/v:Row", NS)
    layers = [{c.get("N"): c.get("V") for c in r.findall("v:Cell", NS)} for r in rows]
    assert [(ly["Name"], ly["Visible"]) for ly in layers] == [("Background", "1"), ("Overlay", "1"), ("Hidden", "0")]
    member = {_text(s): _cell(s, "LayerMember") for s in _shapes(page)}
    assert member == {"base": "0", "over": "1", "hidden": "2"}


# --- text width (labels draw.io does not wrap must not wrap in Visio) ------------------------
@pytest.mark.parametrize(
    ("text", "font", "bold", "size_px", "visio_in"),
    [
        # Visio 2024 TEXTWIDTH(TheText) minus the 2 px + 2 px margins, from the template corpus
        ("No", "Verdana", False, 12, 0.241),
        ("2", "Verdana", True, 100, 1.076),
        ("GOVERNANCE", "Helvetica", False, 12, 0.912),
    ],
)
def test_text_width_matches_visio(text, font, bold, size_px, visio_in):
    from drawio2vsdx.ir import TextParagraph, TextRun
    from drawio2vsdx.writer.text import base_format, estimate_size

    style = {"fontFamily": font, "fontSize": str(size_px), "fontStyle": "1" if bold else "0"}
    w, _ = estimate_size([TextParagraph(runs=[TextRun(text=text)])], base_format(style))
    assert w == pytest.approx(visio_in * S - 4, abs=0.6)


def test_text_width_fonts_and_scripts():
    from drawio2vsdx.writer.text import text_em

    assert text_em("relation", "Verdana") > text_em("relation", "Helvetica") * 1.1
    assert text_em("Ж", "Arial") > text_em("ж", "Arial") > 0.6
    assert text_em("é") == text_em("e")  # accented letter: its base letter
    assert text_em("abc", "No Such Font") > text_em("abc", "Arial")  # unknown font: wider


def test_link_in_label_blue_underlined_space_outside():
    (p,) = parse_label('see <a href="https://example.org">wiki</a>', {"html": "1"})
    assert [(r.text, r.color, r.underline) for r in p.runs] == [("see ", None, None), ("wiki", "#0000EE", True)]
    (p,) = parse_label('<a href="x" style="color:#ff0000;text-decoration:none">r</a>', {"html": "1"})
    assert (p.runs[0].color, p.runs[0].underline) == ("#FF0000", False)


@pytest.mark.parametrize(
    ("style", "pattern"),
    [
        ({}, 9),  # draw.io's 3 3
        ({"dashPattern": "1 1"}, 10), ({"dashPattern": "1 2"}, 10), ({"dashPattern": "1 4"}, 3), ({"dashPattern": "1 8"}, 17),
        ({"dashPattern": "8 4"}, 2), ({"dashPattern": "6 3"}, 2), ({"dashPattern": "8 8"}, 2), ({"dashPattern": "12 12"}, 16),
        ({"dashPattern": "8"}, 2), ({"dashPattern": "8 4 1 4"}, 4), ({"dashPattern": "1 4 8 4"}, 4), ({"dashPattern": "8 4 1 4 1 4"}, 5),
        ({"dashPattern": "8 8", "fixDash": "1", "strokeWidth": "4"}, 9),
        ({"dashPattern": "0 3"}, 3), ({"dashPattern": "0 0"}, 9), ({"dashPattern": "nan 1"}, 9), ({"dashPattern": "x"}, 9),
    ],
)  # fmt: skip
def test_line_pattern(style, pattern):
    from drawio2vsdx.writer.shape import line_pattern

    assert line_pattern({"dashed": "1", **style}) == pattern


@pytest.mark.parametrize(
    ("font", "valign", "margins"),
    [
        # draw.io's baseline is size * ((ascent - descent) / 2 - 0.3) lower: Arial 0.0465 em
        ("Helvetica", 0, (2, 2.93, 2, 2)),
        ("Helvetica", 1, (2, 3.86, 2, 2)),
        ("Helvetica", 2, (2, 2, 2, 1.07)),
        ("Segoe UI", 2, (2, 2, 2, 0)),  # 2.28 px: not below 0
        ("Courier New", 1, (2, 2, 2, 3.34)),  # higher
    ],
)
def test_align_baseline(font, valign, margins):
    from drawio2vsdx.writer.text import align_baseline

    style = {"fontFamily": font, "fontSize": "20"}
    assert align_baseline((2, 2, 2, 2), valign, parse_label("a", {}), style) == pytest.approx(margins)


@pytest.mark.parametrize(
    ("style", "top"),
    [
        ({"verticalAlign": "top"}, 2 + 5),  # spacing 2 + draw.io's baseSpacingTop 5
        ({"verticalAlign": "top", "spacingTop": "6"}, 2 + 6 + 5),
        ({"verticalAlign": "middle"}, 2),
        ({"verticalAlign": "bottom"}, 2),
        ({"verticalAlign": "top", "overflow": "fill"}, 2),
        ({"verticalAlign": "top", "blockSpacing": "1"}, 2),
    ],
)
def test_top_aligned_label_base_spacing(style, top):
    from drawio2vsdx.writer.text import text_block

    tb = text_block(style, [], 100, 40)
    assert tb.margins[1] == top
