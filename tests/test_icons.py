"""Stage 4: shapes without native geometry as pictures rendered by draw.io (icons.drawio).

Tests marked ``icons`` need draw.io Desktop and are skipped without it; the rest check the
parts that work without it (embedded data: images, fallback, cache, calibration).
"""

from __future__ import annotations

import io
import zipfile

import pytest
import tools
from conftest import FEATURES
from lxml import etree
from PIL import Image

from drawio2vsdx import icons as icons_mod
from drawio2vsdx.convert import ConvertOptions, convert
from drawio2vsdx.icons import IconRenderer, IconRequest, data_image, render_style
from drawio2vsdx.reader.style import parse_style
from drawio2vsdx.report import Level, Report
from drawio2vsdx.validate import check_vsdx
from drawio2vsdx.writer.package import WriteOptions

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


def _convert(tmp_path, name="icons.drawio", **opts):
    """Stage 4: icons as pictures (--icons image); vector icons are tests/test_vector.py."""
    opts.setdefault("icons", "image")
    out = tmp_path / "out.vsdx"
    report = convert(FEATURES / name, out, ConvertOptions(write=WriteOptions(**opts)), Report())
    zf = zipfile.ZipFile(out)
    page = etree.fromstring(zf.read("visio/pages/page1.xml"))
    return out, zf, page, report


def _text(s) -> str:
    t = s.find("v:Text", NS)
    return "" if t is None else "".join(t.itertext()).strip()


def _by_text(page, text):
    return next(s for s in page.iter(f"{{{NS['v']}}}Shape") if _text(s) == text)


@pytest.fixture
def drawio():
    exe = tools.drawio()
    if exe is None:
        pytest.skip("draw.io Desktop not found")
    return exe


# --- without draw.io ---------------------------------------------------------------------------
def test_render_style_drops_label_and_placement_keys():
    raw = parse_style("ellipse;shape=mxgraph.cisco.routers.router;fontSize=20;rotation=30;flipH=1;fillColor=#036897;verticalLabelPosition=bottom;")
    st = render_style(raw)
    assert st.startswith("ellipse;") and "shape=mxgraph.cisco.routers.router" in st and "fillColor=#036897" in st
    assert "fontSize" not in st and "rotation" not in st and "flipH" not in st and "verticalLabelPosition" not in st
    assert st.endswith("noLabel=1;")


def test_cache_key_depends_on_style_size_scale():
    a = IconRequest("shape=x;", 50, 34, 2)
    assert a.key(3) == IconRequest("shape=x;", 50, 34, 2).key(3)
    assert a.key(3) != IconRequest("shape=x;", 50, 35, 2).key(3)
    assert a.key(3) != a.key(2)
    assert a.key(3) != IconRequest("shape=y;", 50, 34, 2).key(3)


def test_data_png_embedded_without_drawio(tmp_path):
    out, zf, page, report = _convert(tmp_path, drawio=None)
    assert any(e.code == "icons-not-rendered" and e.level == Level.WARNING for e in report.entries)
    png = _by_text(page, "png")
    assert png.get("Type") == "Foreign"
    rid = png.find("v:ForeignData/v:Rel", NS).get(f"{{{NS['r']}}}id")
    rels = etree.fromstring(zf.read("visio/pages/_rels/page1.xml.rels"))
    target = next(r.get("Target") for r in rels if r.get("Id") == rid)
    with Image.open(io.BytesIO(zf.read("visio/media/" + target.split("/")[-1]))) as im:
        assert im.size == (16, 12) and im.convert("RGB").getpixel((3, 3)) == (230, 120, 20)
    # the stencils fall back to placeholders
    codes = {(e.cell, e.code) for e in report.entries}
    assert ("ic1", "shape-placeholder") in codes and ("ic7", "shape-placeholder") not in codes
    assert check_vsdx(out) == []


def test_placeholder_mode(tmp_path):
    _, zf, _, report = _convert(tmp_path, icons="placeholder")
    assert not any(n.startswith("visio/media/") for n in zf.namelist())
    assert sum(1 for e in report.entries if e.code == "shape-placeholder") == 8


def test_data_image_parsing():
    import base64

    from make_fixtures import solid_png

    uri = "data:image/png," + base64.b64encode(solid_png(3, 2, (1, 2, 3))).decode()
    icon = data_image({"image": uri})
    assert icon is not None and (icon.width_px, icon.height_px, icon.ext, icon.rendered) == (3, 2, "png", False)
    assert data_image({"image": "data:image/svg+xml,PHN2Zz48L3N2Zz4="}) is None  # rendered by draw.io
    assert data_image({"image": "https://example.invalid/x.png"}) is None


def test_calibration_from_markers():
    """The corner markers give the pixel mapping even with draw.io's sub-pixel offsets."""
    img = Image.new("RGBA", (452, 212), (0, 0, 0, 0))
    for x in range(3):
        for y in range(4):
            img.putpixel((x + 1, y + 1), (255, 0, 255, 255))
    for x in range(448, 451):
        for y in range(207, 211):
            img.putpixel((x, y), (255, 0, 255, 255))
    ox, oy, sx, sy = icons_mod._calibrate(img, 150, 70)
    assert (ox, oy) == (1, 1)
    assert sx == pytest.approx(447 / 149) and sy == pytest.approx(206 / 69)


def test_cache_hit_needs_no_drawio(tmp_path):
    req = IconRequest("shape=whatever;", 10, 10, 0)
    cache = tmp_path / "cache"
    cache.mkdir()
    Image.new("RGBA", (30, 30), (1, 2, 3, 255)).save(cache / f"{req.key(3)}.png")
    r = IconRenderer(drawio=None, cache_dir=cache, scale=3)
    got = r.render([req])
    assert r.runs == 0 and got[req.key(3)].width_px == 30


# --- with draw.io ------------------------------------------------------------------------------
@pytest.mark.icons
def test_icons_rendered_once_and_deduplicated(tmp_path, drawio):
    out, zf, page, report = _convert(tmp_path, drawio=drawio, icon_cache=tmp_path / "cache")
    media = sorted(n for n in zf.namelist() if n.startswith("visio/media/"))
    # router 50x34 (R1, R2, rot, flip share it), router 100x68, switch, embedded png, svg
    assert len(media) == 5
    for t in ("R1", "R2", "big", "rot", "flip", "SW1", "png", "svg"):
        s = _by_text(page, t)
        assert s.get("Type") == "Foreign" and s.find("v:ForeignData", NS) is not None, t
    r1 = _by_text(page, "R1")
    cells = {c.get("N"): c for c in r1.findall("v:Cell", NS)}
    assert cells["ImgWidth"].get("F").startswith("Width*")
    assert float(cells["ImgOffsetX"].get("V")) < 0  # room for the stroke around the shape
    # rotation and flip are Visio's, not baked into the picture
    assert float(_by_text(page, "rot").find("v:Cell[@N='Angle']", NS).get("V")) != 0
    assert _by_text(page, "flip").find("v:Cell[@N='FlipX']", NS).get("V") == "1"
    # the label is the shape's own text
    assert _text(r1) == "R1"
    # glue to pictures works like to any shape
    ids = {c.get("ToSheet") for c in page.iter(f"{{{NS['v']}}}Connect")}
    assert {r1.get("ID"), _by_text(page, "SW1").get("ID")} <= ids
    assert check_vsdx(out) == []
    approx = [e for e in report.entries if e.code == "shape-image"]
    assert len(approx) == 7 and all(e.level == Level.APPROX for e in approx)  # not the embedded png
    assert len(list((tmp_path / "cache").glob("*.png"))) == 4


@pytest.mark.icons
def test_picture_matches_drawio_render(tmp_path, drawio):
    """The picture of an icon is draw.io's own drawing of the shape (no label)."""
    from imgcompare import ssim

    _, zf, page, _ = _convert(tmp_path, drawio=drawio, use_icon_cache=False)
    r1 = _by_text(page, "big")
    rid = r1.find("v:ForeignData/v:Rel", NS).get(f"{{{NS['r']}}}id")
    rels = etree.fromstring(zf.read("visio/pages/_rels/page1.xml.rels"))
    target = next(r.get("Target") for r in rels if r.get("Id") == rid).split("/")[-1]
    pic = tmp_path / "pic.png"
    pic.write_bytes(zf.read("visio/media/" + target))
    with Image.open(pic) as im:
        assert im.width == pytest.approx((100 + 2 * 2) * 3, abs=2)  # 100 px + stroke room, x3
    src = tmp_path / "one.drawio"
    style = "shape=mxgraph.cisco.routers.router;html=1;fillColor=#036897;strokeColor=#ffffff;strokeWidth=2;noLabel=1;"
    src.write_text(
        '<mxfile><diagram id="a" name="a"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
        f'<mxCell id="x" value="" style="{style}" vertex="1" parent="1"><mxGeometry x="0" y="0" width="100" height="68" as="geometry"/></mxCell>'
        "</root></mxGraphModel></diagram></mxfile>",
        encoding="utf-8",
    )
    ref = tools.drawio_export(drawio, src, tmp_path / "ref.png", extra=["-s", "3", "-t"])
    assert ssim(ref, pic) > 0.9


def test_committed_cache_gives_pictures_without_drawio(tmp_path):
    """tests/fixtures/icon-cache (make_icon_cache.py) covers every fixture icon: with it,
    no draw.io is needed (brief §2.3: the Windows CI job converts the fixtures this way).
    A failure here means the cache is stale: run tests/fixtures/make_icon_cache.py."""
    import shutil

    cache = tmp_path / "cache"
    shutil.copytree(FEATURES.parent / "icon-cache", cache)
    out, zf, _, report = _convert(tmp_path, drawio=None, icon_cache=cache)
    codes = {e.code for e in report.entries}
    assert "icons-not-rendered" not in codes and "shape-placeholder" not in codes
    assert sum(1 for n in zf.namelist() if n.startswith("visio/media/")) == 5
    assert check_vsdx(out) == []


@pytest.mark.icons
def test_memory_bounds(tmp_path, drawio, monkeypatch):
    """Big icons are drawn at a lower resolution and sheets are split (regression: a draw.io
    template with a page-sized image made a 93-megapixel sheet and the host ran out of memory)."""
    router = render_style(parse_style("shape=mxgraph.cisco.routers.router;fillColor=#036897;strokeColor=#ffffff;"))
    big = IconRequest(router, 3000, 2000, 2)
    r = IconRenderer(drawio, None, scale=3)
    icon = r.render([big])[big.key(3)]
    assert icon.width_px * icon.height_px <= icons_mod.MAX_ICON_PX * 1.05
    assert icon.width_px == pytest.approx(3004 * 3 * (icons_mod.MAX_ICON_PX / ((3004 + 12) * (2004 + 12) * 9)) ** 0.5, rel=0.03)
    monkeypatch.setattr(icons_mod, "MAX_SHEET_PX", 70_000)
    small = [IconRequest(router, 50 + i, 34, 2) for i in range(6)]  # ~30 000 px each at x3: 2 per sheet
    r2 = IconRenderer(drawio, None, scale=3)
    got = r2.render(small)
    assert len(got) == 6 and r2.runs == 3
