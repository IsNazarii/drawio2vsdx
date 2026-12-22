"""Stage 2: edge routes (port of mxGraph routing) and Visio connectors, glue, arrows, labels."""

from __future__ import annotations

import io
import math
import re
import zipfile

import pytest
from conftest import FEATURES
from lxml import etree

from drawio2vsdx.cli import main
from drawio2vsdx.convert import ConvertOptions, convert
from drawio2vsdx.mapping.route import compute_routes
from drawio2vsdx.reader.parse import parse_file
from drawio2vsdx.report import Report
from drawio2vsdx.validate import check_vsdx
from drawio2vsdx.writer.edge import arrow_index, arrow_size, local_fraction
from drawio2vsdx.writer.package import WriteOptions
from drawio2vsdx.writer.page import DEFAULT_SCALE

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}
S = DEFAULT_SCALE

# Routes of edges-routes.drawio, checked against the paths in draw.io's SVG export
# (test_routes_match_drawio_svg); kept here so the check also runs without draw.io.
EXPECTED_ROUTES = {
    "e1": [(110.0, 80.0), (170.0, 120.0)],
    "e2": [(380.0, 60.0), (460.0, 60.0), (460.0, 120.0)],
    "e3": [(600.0, 80.0), (600.0, 140.0), (680.0, 140.0)],
    "e4": [(900.0, 70.0), (960.0, 70.0), (960.0, 120.0)],
    "e5": [(120.0, 240.0), (140.0, 240.0), (140.0, 320.0), (160.0, 320.0)],
    "e6": [(340.0, 260.0), (340.0, 280.0), (460.0, 280.0), (460.0, 300.0)],
    "e7": [(640.0, 240.0), (670.0, 240.0), (670.0, 280.0), (650.0, 280.0), (650.0, 320.0), (680.0, 320.0)],
    "e8": [(870.0, 260.0), (870.0, 290.0), (920.0, 290.0), (920.0, 330.0), (940.0, 330.0)],
    "e9": [(111.39, 448.59), (183.12, 491.88)],
    "e10": [(350.0, 435.0), (382.7, 435.0), (382.7, 500.0), (420.0, 500.0)],
    "e11": [(630.0, 435.0), (725.0, 435.0), (725.0, 480.0)],
    "e12": [(920.0, 430.0), (940.0, 430.0), (940.0, 450.0), (920.0, 450.0)],
    "e13": [(120.0, 640.0), (200.0, 680.0)],
    "e14": [(240.0, 600.0), (320.0, 660.0)],
    "e15": [(460.0, 620.0), (480.0, 620.0), (480.0, 680.0), (500.0, 680.0)],
    "e16": [(720.0, 615.0), (760.0, 610.0), (700.0, 700.0), (760.0, 700.0)],
    "e17": [(980.0, 620.0), (1040.0, 620.0), (1040.0, 690.0)],
    "e18": [(140.0, 820.0), (185.0, 820.0), (185.0, 860.0), (230.0, 860.0)],
    "e19": [(340.0, 795.0), (390.0, 795.0), (390.0, 820.0), (440.0, 820.0)],
}


def _convert(name: str, **write) -> tuple[etree._Element, Report, bytes]:
    buf = io.BytesIO()
    report = convert(FEATURES / name, buf, ConvertOptions(write=WriteOptions(**write)), report=Report())
    data = buf.getvalue()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        page = etree.fromstring(zf.read("visio/pages/page1.xml"))
    return page, report, data


def _shapes(page):
    return page.findall(".//v:Shape", NS)  # including members of groups


def _connectors(page):
    return [s for s in _shapes(page) if s.find("v:Cell[@N='BeginX']", NS) is not None]


def _cell(shape, name):
    el = shape.find(f"v:Cell[@N='{name}']", NS)
    return None if el is None else el


def _val(shape, name) -> float:
    return float(_cell(shape, name).get("V"))


def _text(shape) -> str:
    t = shape.find("v:Text", NS)
    return "" if t is None else "".join(t.itertext())


def _by_text(page, text):
    return next(s for s in _shapes(page) if _text(s) == text)


def _ids(page) -> dict[str, str]:
    """Visio shape ID by text (vertices)."""
    return {_text(s): s.get("ID") for s in _shapes(page) if _text(s)}


# --- routing ----------------------------------------------------------------------------------
def test_routes_match_snapshot():
    page = parse_file(FEATURES / "edges-routes.drawio").pages[0]
    routes, _ = compute_routes(page)
    assert set(routes) == set(EXPECTED_ROUTES)
    for eid, expected in EXPECTED_ROUTES.items():
        got = [c for p in routes[eid].points for c in (p.x, p.y)]
        assert got == pytest.approx([c for p in expected for c in p], abs=0.02), eid


def test_route_terminals_and_constraints():
    page = parse_file(FEATURES / "edges-routes.drawio").pages[0]
    routes, _ = compute_routes(page)
    assert (routes["e3"].source, routes["e3"].target) == ("a3", "b3")
    assert routes["e3"].source_fixed and routes["e3"].target_fixed
    assert not routes["e2"].source_fixed and not routes["e2"].target_fixed
    assert routes["e14"].source is None and routes["e14"].target is None
    # edges inside a container use absolute coordinates
    assert routes["e18"].points[0].x == pytest.approx(40 + 20 + 80)


def test_label_point_along_route():
    page = parse_file(FEATURES / "edges-routes.drawio").pages[0]
    r = compute_routes(page)[0]["e2"]  # (380,60)-(460,60)-(460,120): length 140
    mid = r.point_at(0, 0)
    assert (mid.x, mid.y) == pytest.approx((450, 60))
    start = r.point_at(-1, 0)
    assert (start.x, start.y) == pytest.approx((380, 60))
    # y = perpendicular offset (left of the direction of travel in screen coordinates)
    off = r.point_at(-1, 10)
    assert (off.x, off.y) == pytest.approx((380, 50))


# --- connectors ---------------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["edge-basic.drawio", "edges-routes.drawio", "edges-style.drawio"])
def test_edge_fixtures_valid(name):
    _, _, data = _convert(name)
    assert check_vsdx(data) == []


def test_connector_cells_and_geometry():
    page, report, _ = _convert("edges-routes.drawio")
    assert len(_connectors(page)) == 19
    c = next(s for s in _connectors(page) if len(s.findall("v:Section[@N='Geometry']/v:Row", NS)) == 3 and _val(s, "BeginY") > _val(s, "EndY"))
    assert _cell(c, "Width").get("F") == "GUARD(EndX-BeginX)"
    assert _cell(c, "PinX").get("F") == "GUARD((BeginX+EndX)/2)"
    assert _val(c, "Width") == pytest.approx(_val(c, "EndX") - _val(c, "BeginX"))
    assert _val(c, "Height") == pytest.approx(_val(c, "EndY") - _val(c, "BeginY"))  # negative: Y up
    assert _val(c, "ObjType") == 2
    assert _val(c, "ConFixedCode") == 2  # --reroute never (default)
    rows = c.findall("v:Section[@N='Geometry']/v:Row", NS)
    assert [r.get("T") for r in rows] == ["MoveTo", "LineTo", "LineTo"]
    first, last = rows[0], rows[-1]
    assert float(first.find("v:Cell[@N='X']", NS).get("V")) == 0 and float(first.find("v:Cell[@N='Y']", NS).get("V")) == 0
    assert float(last.find("v:Cell[@N='X']", NS).get("V")) == pytest.approx(_val(c, "Width"))
    assert float(last.find("v:Cell[@N='Y']", NS).get("V")) == pytest.approx(_val(c, "Height"))
    assert not [e for e in report.entries if e.code == "not-implemented"]


def test_connector_matches_route_on_page():
    """Begin/End in Visio inches = route ends through the page layout (Y flipped)."""
    page, _, _ = _convert("edge-basic.drawio")
    (c,) = _connectors(page)
    a, b = _by_text(page, "A"), _by_text(page, "B")
    # A right edge -> B left edge, at the shapes' vertical centre
    assert _val(c, "BeginX") == pytest.approx(_val(a, "PinX") + _val(a, "Width") / 2)
    assert _val(c, "EndX") == pytest.approx(_val(b, "PinX") - _val(b, "Width") / 2)
    assert _val(c, "BeginY") == pytest.approx(_val(a, "PinY"))
    assert _val(c, "EndArrow") == 5 and _val(c, "BeginArrow") == 0


@pytest.mark.parametrize("mode,code", [("never", 2), ("asneeded", 1), ("freely", 0)])
def test_reroute_option(mode, code):
    page, _, _ = _convert("edge-basic.drawio", reroute=mode)
    (c,) = _connectors(page)
    assert _val(c, "ConFixedCode") == code


def test_reroute_cli(tmp_path):
    out = tmp_path / "o.vsdx"
    assert main([str(FEATURES / "edge-basic.drawio"), "-o", str(out), "--reroute", "freely", "-q"]) == 0
    with zipfile.ZipFile(out) as zf:
        page = etree.fromstring(zf.read("visio/pages/page1.xml"))
    assert _val(_connectors(page)[0], "ConFixedCode") == 0


def test_dynamic_glue_connects():
    page, _, _ = _convert("edge-basic.drawio")
    (c,) = _connectors(page)
    ids = _ids(page)
    cs = page.findall("v:Connects/v:Connect", NS)
    got = {(x.get("FromCell"), x.get("FromPart"), x.get("ToSheet"), x.get("ToCell"), x.get("ToPart")) for x in cs}
    assert got == {("BeginX", "9", ids["A"], "PinX", "3"), ("EndX", "12", ids["B"], "PinX", "3")}
    assert all(x.get("FromSheet") == c.get("ID") for x in cs)
    assert _cell(c, "BeginX").get("F") == "_WALKGLUE(BegTrigger,EndTrigger,WalkPreference)"
    assert _cell(c, "BegTrigger").get("F") == f"_XFTRIGGER(Sheet.{ids['A']}!EventXFMod)"


def test_point_glue_adds_connection_rows():
    """exitX/exitY, entryX/entryY -> Connection rows on the shapes + glue to them."""
    page, _, _ = _convert("edges-routes.drawio")
    ids = _ids(page)
    a3, b3 = _by_text(page, "A3"), _by_text(page, "B3")
    rows_a = a3.findall("v:Section[@N='Connection']/v:Row", NS)
    assert len(rows_a) == 1
    assert rows_a[0].find("v:Cell[@N='X']", NS).get("F") == "Width*0.5"
    assert rows_a[0].find("v:Cell[@N='Y']", NS).get("F") == "Height*0"  # bottom (Visio Y up)
    rows_b = b3.findall("v:Section[@N='Connection']/v:Row", NS)
    assert rows_b[0].find("v:Cell[@N='X']", NS).get("F") == "Width*0"
    assert rows_b[0].find("v:Cell[@N='Y']", NS).get("F") == "Height*0.5"
    # section comes before the geometry
    kinds = [s.get("N") for s in a3.findall("v:Section", NS)]
    assert kinds.index("Connection") < kinds.index("Geometry")
    cs = [x for x in page.findall("v:Connects/v:Connect", NS) if x.get("ToSheet") in (ids["A3"], ids["B3"])]
    assert {(x.get("ToCell"), x.get("ToPart")) for x in cs} == {("Connections.X1", "100")}
    conn = next(s for s in _connectors(page) if s.get("ID") == cs[0].get("FromSheet"))
    assert _cell(conn, "BeginX").get("F") == f"PAR(PNT(Sheet.{ids['A3']}!Connections.X1,Sheet.{ids['A3']}!Connections.Y1))"
    # the glued point is where the route starts
    assert _val(conn, "BeginX") == pytest.approx(_val(a3, "PinX"))
    assert _val(conn, "BeginY") == pytest.approx(_val(a3, "PinY") - _val(a3, "Height") / 2)


def test_dangling_edges_have_no_connects():
    page, _, _ = _convert("edges-style.drawio")
    connected = {x.get("FromSheet") for x in page.findall("v:Connects/v:Connect", NS)}
    free = [s for s in _connectors(page) if s.get("ID") not in connected]
    assert len(free) == 28  # 20 arrow rows + 8 style variants
    assert all(_cell(s, "BegTrigger").get("F") is None for s in free)


def test_local_fraction_undoes_rotation_and_flip():
    from drawio2vsdx.ir import Cell, CellKind, Point, Rect

    c = Cell("x", CellKind.VERTEX, None, None, style={"rotation": "90"}, geometry=Rect(0, 0, 100, 50))
    # rotated 90° clockwise around (50,25): the local top-centre (50,0) is drawn at (75,25)
    assert local_fraction(c, Point(75, 25)) == pytest.approx((0.5, 1.0))
    c.style = {"flipH": "1"}
    assert local_fraction(c, Point(0, 25)) == pytest.approx((1.0, 0.5))


# --- arrows / style ---------------------------------------------------------------------------
def test_arrow_table():
    assert arrow_index("classic", True) == (5, None)
    assert arrow_index("classic", False) == (17, None)
    assert arrow_index("block", False) == (14, None)
    assert arrow_index("none", True) == (0, None)
    assert arrow_index("ERmany", True) == (27, None)
    # checked against Visio's own arrows 0..45 (D-037)
    assert arrow_index("openThin", True) == (7, None)
    assert arrow_index("box", True) == (11, None) and arrow_index("box", False) == (21, None)
    assert arrow_index("doubleBlock", True) == (39, None) and arrow_index("doubleBlock", False) == (40, None)
    assert arrow_index("diamond", False) == (22, None)
    idx, note = arrow_index("diamond", True)  # Visio has no filled diamond (11 is a square)
    assert idx == 22 and "outline" in note
    idx, note = arrow_index("async", False)
    assert idx == 9 and "async" in note
    idx, note = arrow_index("nonsense", True)
    assert idx == 5 and "unknown" in note
    assert arrow_size(6) == 2 and arrow_size(2) == 0 and arrow_size(12) == 4 and arrow_size(100) == 6


def test_arrows_and_line_styles_written():
    page, report, _ = _convert("edges-style.drawio")
    conns = {_text(s) or s.get("ID"): s for s in _connectors(page)}
    # ar1: endArrow=block filled, startArrow=block unfilled
    ar = [s for s in _connectors(page) if _val(s, "EndArrow") == 4 and _val(s, "BeginArrow") == 14]
    assert ar
    approx = {(e.cell, e.code) for e in report.entries}
    assert ("ar4", "edge-style") in approx  # filled diamond -> outline
    assert ("ar9", "edge-style") in approx  # async
    assert ("ar6", "edge-style") not in approx  # openThin = Visio 7
    assert ("v7", "edge-style") in approx  # flow animation
    dashed = [s for s in conns.values() if _cell(s, "LinePattern") is not None and _val(s, "LinePattern") != 1]
    assert sorted(_val(s, "LinePattern") for s in dashed) == [2, 3, 9]  # flowAnimation (8 px dashes), dotted 1 4, dashed 3 3
    trans = [s for s in conns.values() if _cell(s, "LineColorTrans") is not None and _val(s, "LineColorTrans") == pytest.approx(0.6)]
    assert len(trans) == 1


def test_rounded_and_curved():
    page, report, _ = _convert("edges-routes.drawio")
    # e17 rounded=1 orthogonal; e5 rounded=0
    rounded = [s for s in _connectors(page) if _cell(s, "Rounding") is not None]
    assert rounded and all(_val(s, "Rounding") == pytest.approx(10 / S) for s in rounded)
    assert any(e.code == "edge-style" and e.cell == "e16" and "curved" in e.message for e in report.entries)
    curved = [s for s in _connectors(page) if _val(s, "ConLineRouteExt") == 2]
    assert len(curved) == 1 and len(curved[0].findall("v:Section[@N='Geometry']/v:Row", NS)) > 4


# --- labels -------------------------------------------------------------------------------------
def test_edge_value_is_connector_text():
    page, _, _ = _convert("edges-style.drawio")
    c = next(s for s in _connectors(page) if _text(s) == "middle")
    assert _cell(c, "TxtPinX").get("F") == "SETATREF(Controls.TextPosition)"
    ctl = c.find("v:Section[@N='Control']/v:Row[@N='TextPosition']", NS)
    assert float(ctl.find("v:Cell[@N='X']", NS).get("V")) == pytest.approx(_val(c, "TxtPinX"))
    # straight edge L1 -> L2: label at the middle of the route
    assert _val(c, "TxtPinX") == pytest.approx(_val(c, "Width") / 2, abs=1e-6)
    assert _val(c, "TxtPinY") == pytest.approx(0, abs=1e-6)
    assert _cell(c, "TextBkgnd").get("V") == "#FFFFFF"  # edge labels: white background


def test_child_labels():
    page, report, _ = _convert("edges-style.drawio")
    # lab1 has its own value: child labels become separate text shapes
    src, dst = _by_text(page, "src"), _by_text(page, "dst")
    assert _cell(src, "BeginX") is None
    c = next(s for s in _connectors(page) if _text(s) == "middle")
    # src at x=-0.8 (10% along the edge), 10px above it
    bx = _val(c, "BeginX")
    assert _val(src, "PinX") == pytest.approx(bx + 0.1 * _val(c, "Width"), abs=0.02)
    assert _val(src, "PinY") == pytest.approx(_val(c, "BeginY") + 10 / S, abs=0.02)
    assert _val(dst, "PinY") < _val(c, "BeginY")
    assert {e.cell for e in report.entries if e.code == "edge-label"} == {"lab1s", "lab1t"}
    # they move with the line: offsets from the nearest connector end
    cid = c.get("ID")
    fx = src.find("v:Cell[@N='PinX']", NS).get("F")
    m = re.fullmatch(rf"Sheet\.{cid}!BeginX([+-][\d.]+) in", fx)
    assert m and _val(c, "BeginX") + float(m.group(1)) == pytest.approx(_val(src, "PinX"))
    fy = src.find("v:Cell[@N='PinY']", NS).get("F")
    m = re.fullmatch(rf"Sheet\.{cid}!BeginY([+-][\d.]+) in", fy)
    assert m and _val(c, "BeginY") + float(m.group(1)) == pytest.approx(_val(src, "PinY"))
    assert dst.find("v:Cell[@N='PinX']", NS).get("F").startswith(f"Sheet.{cid}!EndX")
    # lab3 has no value: its only child label becomes the connector text
    off = next(s for s in _connectors(page) if _text(s) == "offset")
    assert _val(off, "TxtPinY") < 0  # 20px offset down (Visio Y up)


def test_page_bounds_include_routes():
    """The loop (e12) sticks out to the right of its shape; the page must contain it."""
    page, _, data = _convert("edges-routes.drawio")
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
    width = float(pages.find(".//v:PageSheet/v:Cell[@N='PageWidth']", NS).get("V"))
    for s in _connectors(page):
        for name in ("BeginX", "EndX"):
            assert 0 <= _val(s, name) <= width
        for r in s.findall("v:Section[@N='Geometry']/v:Row", NS):
            x = _val(s, "BeginX") + float(r.find("v:Cell[@N='X']", NS).get("V"))
            assert 0 <= x <= width


def test_edges_in_container_glued():
    page, _, _ = _convert("edges-routes.drawio")
    ids = _ids(page)
    cs = page.findall("v:Connects/v:Connect", NS)
    assert {x.get("ToSheet") for x in cs} >= {ids["In1"], ids["In2"], ids["Out"]}


# --- render: routes against draw.io's own SVG ---------------------------------------------------
def _svg_paths(svg: str) -> dict[str, list[tuple[float, float]]]:
    """Corner points of each edge path in a draw.io SVG export (Q control points = corners)."""
    paths = {}
    for m in re.finditer(r'<g data-cell-id="([^"]+)">(?:<g[^>]*>)?<path d="([^"]+)"', svg):
        d = m.group(2)
        if "C" in d:
            continue
        cmds = [(c, [float(v) for v in re.findall(r"-?[\d.]+", a)]) for c, a in re.findall(r"([MLQ])([^MLQ]*)", d)]
        if not cmds or cmds[0][0] != "M":
            continue
        pts = [tuple(cmds[0][1][:2])]
        for i, (c, a) in enumerate(cmds[1:], 1):
            nxt = cmds[i + 1][0] if i + 1 < len(cmds) else None
            if c == "Q":
                pts.append(tuple(a[:2]))
                if nxt is None:
                    pts.append(tuple(a[2:4]))
            elif c == "L" and nxt != "Q":
                pts.append(tuple(a[:2]))
        paths[m.group(1)] = pts
    return paths


@pytest.mark.render
@pytest.mark.parametrize("name", ["edges-routes.drawio", "edges-style.drawio", "edge-basic.drawio", "perimeters.drawio"])
def test_routes_match_drawio_svg(name, tmp_path):
    import tools

    exe = tools.drawio()
    if exe is None:
        pytest.skip("draw.io Desktop not found")
    svg = tools.drawio_export(exe, FEATURES / name, tmp_path / "out.svg", fmt="svg").read_text(encoding="utf-8")
    paths = _svg_paths(svg)
    page = parse_file(FEATURES / name).pages[0]
    routes, _ = compute_routes(page)
    # the SVG is translated by the diagram origin: take the shift from the edges themselves
    shifts = [(round(paths[k][0][0] - r.points[0].x), round(paths[k][0][1] - r.points[0].y)) for k, r in routes.items() if k in paths]
    dx, dy = max(set(shifts), key=shifts.count)

    def near(a, b):
        return abs(a[0] - b[0]) <= 1.01 and abs(a[1] - b[1]) <= 1.01

    def cut_by_marker(end, prev, svg_end):
        # draw.io shortens the path under an arrow marker: same line, at most 25px
        cross = (end[0] - prev[0]) * (svg_end[1] - prev[1]) - (end[1] - prev[1]) * (svg_end[0] - prev[0])
        return math.dist(end, svg_end) <= 25 and abs(cross) / max(1e-9, math.dist(end, prev)) <= 1.01

    assert set(paths) >= set(routes)
    for eid, r in routes.items():
        ours = [(p.x + dx, p.y + dy) for p in r.points]
        theirs = paths[eid]
        assert len(ours) == len(theirs), eid
        assert all(near(a, b) for a, b in zip(ours[1:-1], theirs[1:-1])), eid
        assert near(ours[0], theirs[0]) or cut_by_marker(ours[0], ours[1], theirs[0]), eid
        assert near(ours[-1], theirs[-1]) or cut_by_marker(ours[-1], ours[-2], theirs[-1]), eid


def test_ids_that_are_not_valid_in_xml_comments(tmp_path):
    """draw.io templates use ids such as 'a--1' (regression: XML comment slot)."""
    from make_fixtures import ed, model, mxfile, vx

    from drawio2vsdx.convert import ConvertOptions, convert
    from drawio2vsdx.validate import check_vsdx

    src = tmp_path / "ids.drawio"
    cells = vx("v--1", "A", "rounded=0;", 0, 0, 40, 40) + vx("v-", "B", "rounded=0;", 100, 0, 40, 40) + ed("e--2-", "", "v--1", "v-")
    src.write_text(mxfile(("p", "p", model(cells))), encoding="utf-8")
    out = tmp_path / "ids.vsdx"
    convert(src, out, ConvertOptions())
    assert check_vsdx(out) == []
