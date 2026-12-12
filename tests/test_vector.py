"""Stage 6: ``--icons vector`` - draw.io's SVG drawing of an icon as Visio shapes."""

from __future__ import annotations

import math
import shutil
import zipfile

import pytest
import tools
from conftest import FEATURES
from lxml import etree

from drawio2vsdx.convert import ConvertOptions, convert
from drawio2vsdx.report import Level, Report
from drawio2vsdx.validate import check_vsdx
from drawio2vsdx.vector import NotVector, icon_from_svg, parse_cell, parse_path, parse_transform, split_svg
from drawio2vsdx.writer.package import WriteOptions

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}
SVG_NS = "http://www.w3.org/2000/svg"


def _ops(d):
    return [p.ops for p in parse_path(d)]


def _close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


# --- SVG parsing -------------------------------------------------------------------------------
def test_path_absolute_and_relative():
    assert _ops("M 1 2 L 3 4 Z") == [[("M", 1, 2), ("L", 3, 4), ("Z",)]]
    assert _ops("m1,2 l2,2 h3 v-1 z") == [[("M", 1, 2), ("L", 3, 4), ("L", 6, 4), ("L", 6, 3), ("Z",)]]
    # implicit line-to after move-to, numbers without separators
    assert _ops("M0 0 10 0 10-5") == [[("M", 0, 0), ("L", 10, 0), ("L", 10, -5)]]
    # several figures
    assert len(parse_path("M0 0L1 1ZM5 5L6 6Z")) == 2


def test_path_curves():
    (ops,) = _ops("M 0 0 Q 10 10 20 0")
    assert ops[1][0] == "C" and _close(ops[1][1:], (20 / 3, 20 / 3, 40 / 3, 20 / 3, 20, 0))
    (ops,) = _ops("M0 0 C 0 10 10 10 10 0 S 20 -10 20 0")
    assert _close(ops[2][1:3], (10, -10))  # reflected control point
    (ops,) = _ops("M 0 0 Q 5 5 10 0 T 20 0")
    assert _close(ops[2][1:3], (10 + 2 / 3 * 5, 2 / 3 * -5))
    # a half circle arc of radius 10 ends where it should and bulges to the right side
    (ops,) = _ops("M 0 0 A 10 10 0 0 1 20 0")
    assert ops[-1][-2:] == (20, 0)
    ys = [v for op in ops[1:] for v in op[2::2]]
    assert min(ys) == pytest.approx(-10)  # the top of the arc


def test_transforms():
    m = parse_transform("translate(10,20) scale(2)")
    assert _close(m, (2, 0, 0, 2, 10, 20))
    m = parse_transform("rotate(90 5 5)")
    x, y = m[0] * 10 + m[2] * 5 + m[4], m[1] * 10 + m[3] * 5 + m[5]
    assert (round(x, 6), round(y, 6)) == (5, 10)
    assert parse_transform("translate(0.5,0.5)") == (1, 0, 0, 1, 0, 0)  # draw.io's crisp-line shift


def _cell(inner: str):
    root = etree.fromstring(f'<svg xmlns="{SVG_NS}"><defs><linearGradient id="g1"><stop stop-color="#123456"/></linearGradient></defs><g data-cell-id="x">{inner}</g></svg>')
    gradients = {"g1": "#123456"}
    return parse_cell(root.find(f"{{{SVG_NS}}}g"), (10, 10), gradients)


def test_cell_elements_and_paint():
    parts = _cell(
        '<rect x="10" y="10" width="20" height="10" fill="none" stroke="none" pointer-events="all"/>'  # hit area
        '<rect x="10" y="10" width="20" height="10" rx="2" fill="#ff0000" stroke="#00f" stroke-width="2"/>'
        '<g opacity="0.5" transform="translate(5,0)"><ellipse cx="20" cy="20" rx="5" ry="3" fill="url(#g1)"/></g>'
        '<path d="M 10 10 L 20 20" stroke="rgb(0,128,0)" fill="none" stroke-dasharray="3 3"/>'
    )
    assert len(parts) == 3
    rect, ell, line = parts
    assert (rect.fill, rect.stroke, rect.stroke_width) == ("#FF0000", "#0000FF", 2)
    assert rect.paths[0].ops[0] == ("M", 2, 0)  # moved to the cell origin, rounded corner
    assert ell.fill == "#123456" and ell.fill_opacity == 0.5 and "gradient" in ell.notes[0]
    xs = [v for op in ell.paths[0].ops if op[0] != "Z" for v in op[1::2]]
    assert min(xs) == pytest.approx(10) and max(xs) == pytest.approx(20)
    assert line.fill is None and line.stroke == "#008000" and line.dash == [3, 3]


def test_cell_with_image_is_not_vector():
    with pytest.raises(NotVector):
        _cell('<image x="0" y="0" width="5" height="5" href="data:image/png;base64,AA=="/>')


def test_split_svg_keeps_only_the_cell():
    svg = (
        f'<svg xmlns="{SVG_NS}"><defs><linearGradient id="g"><stop stop-color="#ABCDEF"/></linearGradient></defs><g>'
        '<g data-cell-id="a"><path d="M 30 40 L 40 50" stroke="#000" fill="none"/>'
        '<g data-cell-id="child"><path d="M 0 0 L 1 1" stroke="#000"/></g></g>'
        '<g data-cell-id="b"><rect x="100" y="100" width="10" height="10" fill="url(#g)"/></g></g></svg>'
    )
    frags = split_svg(svg.encode(), {"a": (30, 40), "b": (100, 100)})
    a = icon_from_svg(frags["a"], 10, 10)
    assert len(a.parts) == 1 and a.parts[0].paths[0].ops == [("M", 0, 0), ("L", 10, 10)]
    b = icon_from_svg(frags["b"], 10, 10)
    assert b.parts[0].fill == "#ABCDEF"


# --- conversion ----------------------------------------------------------------------------------
@pytest.fixture
def drawio():
    exe = tools.drawio()
    if exe is None:
        pytest.skip("draw.io Desktop not found")
    return exe


def _shape_by_text(page, text):
    for s in page.iter(f"{{{NS['v']}}}Shape"):
        t = s.find("v:Text", NS)
        if t is not None and "".join(t.itertext()).strip() == text:
            return s
    raise AssertionError(text)


def _convert(tmp_path, **opts):
    out = tmp_path / "v.vsdx"
    report = convert(FEATURES / "icons.drawio", out, ConvertOptions(write=WriteOptions(icons="vector", **opts)), Report())
    zf = zipfile.ZipFile(out)
    return out, zf, etree.fromstring(zf.read("visio/pages/page1.xml")), report


def _check_vector_page(out, zf, page, report):
    r1 = _shape_by_text(page, "R1")
    assert r1.get("Type") == "Group"
    members = r1.findall("v:Shapes/v:Shape", NS)
    assert len(members) >= 2  # body + white arrows
    fills = {m.find("v:Section[@N='Geometry']", NS) is not None and _fill(m) for m in members}
    assert "#036897" in fills and "#FFFFFF" in fills
    # members scale with the group, as Visio's own groups
    assert members[0].find("v:Cell[@N='Width']", NS).get("F").startswith(f"Sheet.{r1.get('ID')}!Width")
    # rotation and flips stay Visio's
    assert float(_shape_by_text(page, "rot").find("v:Cell[@N='Angle']", NS).get("V")) == pytest.approx(-math.radians(30))
    # glued like any shape (and so placeable)
    targets = {c.get("ToSheet") for c in page.iter(f"{{{NS['v']}}}Connect")}
    assert r1.get("ID") in targets and r1.find("v:Cell[@N='ObjType']", NS).get("V") == "1"
    # the SVG image and the embedded PNG stay pictures
    assert _shape_by_text(page, "svg").get("Type") == "Foreign"
    assert _shape_by_text(page, "png").get("Type") == "Foreign"
    assert check_vsdx(out) == []
    codes = {(e.cell, e.code, e.level) for e in report.entries}
    assert ("ic1", "shape-vector", Level.INFO) in codes


def _fill(member):
    c = member.find("v:Cell[@N='FillForegnd']", NS)
    return c.get("V").upper() if c is not None else None


def test_committed_cache_gives_vectors_without_drawio(tmp_path):
    """tests/fixtures/icon-cache holds the SVG drawings too (make_icon_cache.py)."""
    cache = tmp_path / "cache"
    shutil.copytree(FEATURES.parent / "icon-cache", cache)
    _check_vector_page(*_convert(tmp_path, drawio=None, icon_cache=cache))


@pytest.mark.icons
def test_vector_icons_with_drawio(tmp_path, drawio):
    out, zf, page, report = _convert(tmp_path, drawio=drawio, icon_cache=tmp_path / "c")
    _check_vector_page(out, zf, page, report)
    assert len(list((tmp_path / "c").glob("*.svg"))) == 4  # 3 stencil drawings + the SVG image


@pytest.mark.render
def test_vector_render_matches_drawio(tmp_path, drawio):
    """LibreOffice's rendering of the vector icons against draw.io's own (no picture frames
    here, unlike pictures: LibreOffice draws a blue frame around every picture)."""
    from imgcompare import ssim

    src = tmp_path / "routers.drawio"
    style = "shape=mxgraph.cisco.routers.router;html=1;fillColor=#036897;strokeColor=#ffffff;strokeWidth=2;"
    sw = "shape=mxgraph.cisco19.rect;prIcon=l2_switch;fillColor=#005073;strokeColor=#FFFFFF;"
    cells = "".join(
        f'<mxCell id="c{i}" value="" style="{st}" vertex="1" parent="1"><mxGeometry x="{20 + i * 130}" y="20" width="{w}" height="{h}" as="geometry"/></mxCell>'
        for i, (st, w, h) in enumerate([(style, 100, 68), (sw, 80, 80), (style + "rotation=30;", 100, 68)])
    )
    src.write_text(
        f'<mxfile><diagram id="a" name="a"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>{cells}</root></mxGraphModel></diagram></mxfile>',
        encoding="utf-8",
    )
    out = tmp_path / "v.vsdx"
    convert(src, out, ConvertOptions(write=WriteOptions(icons="vector", drawio=drawio, use_icon_cache=False)))
    ref = tools.drawio_export(drawio, src, tmp_path / "ref.png", page_index=1)
    lo = tools.soffice_png(tools.soffice() or pytest.skip("LibreOffice not found"), out, tmp_path / "lo")
    assert ssim(ref, lo) > 0.75  # measured 0.79: small image, LibreOffice page bounds differ by a few px
