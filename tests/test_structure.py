"""Stage 3: groups, containers, swimlanes, tables, layers, background (structure.drawio).

Visio's own behaviour behind these choices was checked in desktop Visio (D-038); the
Visio test suite (tests/test_visio.py) runs the same fixture through Visio.
"""

from __future__ import annotations

import io
import zipfile

import pytest
from conftest import FEATURES
from lxml import etree

from drawio2vsdx.convert import convert
from drawio2vsdx.reader.parse import parse_file
from drawio2vsdx.report import Level, Report
from drawio2vsdx.writer.page import DEFAULT_SCALE

S = DEFAULT_SCALE
NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}


@pytest.fixture(scope="module")
def structure():
    buf = io.BytesIO()
    report = convert(FEATURES / "structure.drawio", buf, report=Report())
    zf = zipfile.ZipFile(io.BytesIO(buf.getvalue()))
    pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
    contents = {}
    rels = etree.fromstring(zf.read("visio/pages/_rels/pages.xml.rels"))
    target = {r.get("Id"): r.get("Target") for r in rels}
    for pe in pages.findall("v:Page", NS):
        rid = pe.find("v:Rel", NS).get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        contents[pe.get("Name")] = (pe, etree.fromstring(zf.read("visio/pages/" + target[rid])))
    return contents, report


def _text(s) -> str:
    t = s.find("v:Text", NS)
    return "" if t is None else "".join(t.itertext()).strip()


def _cell(s, name):
    el = s.find(f"v:Cell[@N='{name}']", NS)
    return None if el is None else el.get("V")


def _by_text(root, text):
    return next(s for s in root.iter(f"{{{NS['v']}}}Shape") if _text(s) == text)


def _parent_shape(s):
    p = s.getparent().getparent()
    return p if p.tag == f"{{{NS['v']}}}Shape" else None


def _connects(root):
    return [(c.get("FromSheet"), c.get("FromCell"), c.get("ToSheet")) for c in root.iter(f"{{{NS['v']}}}Connect")]


# --- groups -----------------------------------------------------------------------------------
def test_groups_nested(structure):
    pages, _ = structure
    _, root = pages["Groups"]
    top = root.findall("v:Shapes/v:Shape", NS)
    groups = [s for s in top if s.get("Type") == "Group"]
    assert len(groups) == 3  # g1, g2 (holds g3), g4
    gd = _by_text(root, "GD")
    g3 = _parent_shape(gd)
    g2 = _parent_shape(g3)
    assert g3.get("Type") == "Group" and g2.get("Type") == "Group" and _parent_shape(g2) is None
    assert {_text(s) for s in g3.iter(f"{{{NS['v']}}}Shape")} == {"", "GD", "GF"}
    # members scale with their group
    assert gd.find("v:Cell[@N='Width']", NS).get("F") == f"Sheet.{g3.get('ID')}!Width*0.5"
    # every group is placeable-group (8) unless glued (1)
    assert all(_cell(g, "ObjType") in ("8", "1") for g in root.iter(f"{{{NS['v']}}}Shape") if g.get("Type") == "Group")


def test_edges_stay_on_page_and_glue_members(structure):
    pages, _ = structure
    _, root = pages["Groups"]
    conns = [s for s in root.iter(f"{{{NS['v']}}}Shape") if _cell(s, "BeginX") is not None]
    assert conns and all(_parent_shape(c) is None for c in conns)
    ids = {_text(s): s.get("ID") for s in root.iter(f"{{{NS['v']}}}Shape") if _text(s)}
    to = {t for _, _, t in _connects(root)}
    assert {ids["GA"], ids["GB"], ids["GF"], ids["Outside"]} <= to
    # glue targets are placeable, as Visio writes them
    assert _cell(_by_text(root, "GF"), "ObjType") == "1"
    # the edge inside g1 comes right after g1 (z-order), before g2
    top = [s.get("Type") for s in root.findall("v:Shapes/v:Shape", NS)]
    assert top[:2] == ["Group", "Shape"]


def test_glue_to_group(structure):
    pages, report = structure
    _, root = pages["Groups"]
    g4 = _parent_shape(_by_text(root, "GH"))
    assert _cell(g4, "ObjType") == "1"  # glued group without glued members
    assert g4.get("ID") in {t for _, _, t in _connects(root)}
    g2 = _parent_shape(_parent_shape(_by_text(root, "GD")))
    assert g2.get("ID") not in {t for _, _, t in _connects(root)}
    assert any(e.cell == "ge4" and e.code == "edge-unglued" for e in report.entries)


# --- containers --------------------------------------------------------------------------------
def test_container_is_group_with_own_shape_first(structure):
    pages, report = structure
    _, root = pages["Containers"]
    inside = _by_text(root, "Inside 1")
    g = _parent_shape(inside)
    members = g.findall("v:Shapes/v:Shape", NS)
    assert _text(members[0]) == "Container" and _cell(members[0], "FillForegnd") == "#DAE8FC"
    assert [_text(m) for m in members[1:]] == ["Inside 1", "Inside 2"]
    pool = _parent_shape(_by_text(root, "In lane"))
    assert _text(pool.findall("v:Shapes/v:Shape", NS)[0]) == "Pool"
    assert not any(e.code in ("group-flattened", "container-flattened") for e in report.entries)


def test_collapsed_container_written_expanded(structure):
    pages, report = structure
    _, root = pages["Containers"]
    cc = _by_text(root, "Collapsed")
    assert float(_cell(cc, "Height")) == pytest.approx(120 / S)  # alternateBounds
    assert _text(_parent_shape(cc).findall("v:Shapes/v:Shape", NS)[1]) == "Hidden child"
    assert any(e.cell == "cc" and e.code == "collapsed" and e.level == Level.APPROX for e in report.entries)


# --- tables ------------------------------------------------------------------------------------
def test_table_lines_and_inherit(structure):
    pages, _ = structure
    _, root = pages["Table"]
    port = _by_text(root, "Port")
    row = _parent_shape(port)
    table = _parent_shape(row)
    own = table.findall("v:Shapes/v:Shape", NS)[0]
    geos = own.findall("v:Section[@N='Geometry']", NS)
    # outline + 2 row lines + 3 rows x 2 column lines
    assert len(geos) == 1 + 2 + 6
    assert all(g.find("v:Cell[@N='NoFill']", NS).get("V") == "1" for g in geos[1:])
    # cells: no outline (top/left/bottom/right=0), no fill
    cell_geo = port.findall("v:Section[@N='Geometry']", NS)
    assert len(cell_geo) == 1 and cell_geo[0].find("v:Cell[@N='NoLine']", NS).get("V") == "1"
    # strokeColor=inherit resolved from the table
    red = _parent_shape(_parent_shape(_by_text(root, "A")))
    assert _cell(red.findall("v:Shapes/v:Shape", NS)[0], "LineColor") == "#B85450"
    page = parse_file(FEATURES / "structure.drawio").pages[2]
    assert page.cells["t2c00"].style["strokeColor"] == "#b85450"


def test_partial_rectangle_sides(structure):
    pages, _ = structure
    _, root = pages["Table"]
    pr = _by_text(root, "partial")
    geos = pr.findall("v:Section[@N='Geometry']", NS)
    # fill only + left side + right side (top=0, bottom=0)
    assert [(g.find("v:Cell[@N='NoFill']", NS).get("V"), g.find("v:Cell[@N='NoLine']", NS).get("V")) for g in geos] == [("0", "1"), ("1", "0"), ("1", "0")]


# --- layers ------------------------------------------------------------------------------------
def test_layers(structure):
    pages, _ = structure
    pe, root = pages["Layers"]
    rows = pe.findall("v:PageSheet/v:Section[@N='Layer']/v:Row", NS)
    layers = [{c.get("N"): c.get("V") for c in r.findall("v:Cell", NS)} for r in rows]
    assert [(ly["Name"], ly["Visible"], ly["Lock"]) for ly in layers] == [("Background", "1", "0"), ("Network", "1", "1"), ("Notes", "0", "0")]
    member = {_text(s): _cell(s, "LayerMember") for s in root.iter(f"{{{NS['v']}}}Shape") if _text(s)}
    assert member == {"base": "0", "router": "1", "note": "2"}
    conns = [s for s in root.iter(f"{{{NS['v']}}}Shape") if _cell(s, "BeginX") is not None]
    # le2 ends at the hidden note: hidden with it (only on the hidden layer)
    assert sorted(_cell(c, "LayerMember") for c in conns) == ["0", "2"]


def test_single_default_layer_writes_no_visio_layers(structure):
    pages, _ = structure
    pe, _ = pages["Groups"]
    assert pe.find("v:PageSheet/v:Section[@N='Layer']", NS) is None


# --- background --------------------------------------------------------------------------------
def test_background_page(structure):
    pages, _ = structure
    pe, _ = pages["Background"]
    bg_pe, bg = pages["Background-Background"]
    assert bg_pe.get("Background") == "1"
    assert pe.get("BackPage") == bg_pe.get("ID")
    rect = bg.find("v:Shapes/v:Shape", NS)
    assert _cell(rect, "FillForegnd") == "#FFF2CC" and _cell(rect, "LinePattern") == "0"
    assert rect.find("v:Cell[@N='Width']", NS).get("F") == "ThePage!PageWidth"
    # pages without a colour get no background page
    assert sum(1 for p, _ in pages.values() if p.get("Background") == "1") == 1


def test_swimlane_body_colour(tmp_path):
    """fillColor=none + swimlaneFillColor: the lane body is filled, the title is not
    (draw.io business/swimlane template)."""
    import zipfile

    from lxml import etree
    from make_fixtures import model, mxfile, vx

    from drawio2vsdx.convert import ConvertOptions, convert

    src = tmp_path / "lane.drawio"
    src.write_text(mxfile(("p", "p", model(vx("ln", "Lane", "swimlane;html=1;fillColor=none;swimlaneFillColor=#BAC8D3;startSize=30;", 0, 0, 160, 400)))), encoding="utf-8")
    out = tmp_path / "lane.vsdx"
    convert(src, out, ConvertOptions())
    ns = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}
    shape = etree.fromstring(zipfile.ZipFile(out).read("visio/pages/page1.xml")).find(".//v:Shape", ns)
    assert shape.find("v:Cell[@N='FillForegnd']", ns).get("V").upper() == "#BAC8D3"
    head, body = shape.findall("v:Section[@N='Geometry']", ns)[:2]
    assert head.find("v:Cell[@N='NoFill']", ns).get("V") == "1"
    nofill = body.find("v:Cell[@N='NoFill']", ns)
    assert nofill is None or nofill.get("V") == "0"
