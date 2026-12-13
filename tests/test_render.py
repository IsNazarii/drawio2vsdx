"""Render checks (brief §7.1 items 3-4). Skipped when the renderers are not installed.

* LibreOffice must convert every produced .vsdx to PNG without failing.
* For fixtures in SSIM_THRESHOLDS the LibreOffice render and the draw.io round-trip
  render (draw.io imports .vsdx) are compared with draw.io's own render of the source.
"""

from __future__ import annotations

import pytest
import tools
from conftest import FEATURES
from imgcompare import is_blank, ssim

from drawio2vsdx.convert import convert

pytestmark = pytest.mark.render

# fixture name -> minimal SSIM against draw.io's own render: (LibreOffice render, draw.io round trip).
# Measured values minus a margin; grows with every stage. The round trip is lower where
# draw.io's VSDX importer ignores text block offsets (outside labels, flips); LibreOffice
# ignores Rounding and renders small pages at low resolution.
SSIM_THRESHOLDS: dict[str, tuple[float, float]] = {
    "primitives.drawio": (0.87, 0.93),
    "styles.drawio": (0.70, 0.92),
    "text.drawio": (0.87, 0.75),
    # LibreOffice sets top-aligned text lower than Visio: with draw.io's top spacing (D-053)
    # the labels below shapes match in Visio but sit low in LibreOffice. Measured 0.866 / 0.675.
    "transform.drawio": (0.83, 0.60),
    "one-page.drawio": (0.70, 0.95),
    "group.drawio": (0.85, 0.95),
    # LibreOffice draws Visio arrowheads larger than draw.io's markers
    "edge-basic.drawio": (0.80, 0.95),
    "edges-routes.drawio": (0.94, 0.97),
    "edges-style.drawio": (0.70, 0.92),  # CI draw.io: 0.943
    "structure.drawio": (0.85, 0.95),  # page 1 (groups); measured 0.891 / 0.991
    # LibreOffice frames every picture in its default blue (Visio's own PNG files too);
    # draw.io's importer places labels of pictures differently. Measured 0.682 / 0.782.
    "icons.drawio": (0.62, 0.72),
    "house-style.drawio": (0.90, 0.90),  # measured 0.943 / 0.937
    "data.drawio": (0.85, 0.93),  # measured 0.891 / 0.973
}
BLANK_EXPECTED = ["empty.drawio", "empty-diagram-element.drawio"]


@pytest.fixture(scope="module")
def soffice():
    exe = tools.soffice()
    if exe is None:
        pytest.skip("LibreOffice not found (set SOFFICE_PATH or run scripts/setup-dev-tools.sh)")
    return exe


@pytest.fixture(scope="module")
def drawio():
    exe = tools.drawio()
    if exe is None:
        pytest.skip("draw.io Desktop not found (set DRAWIO_PATH or run scripts/setup-dev-tools.sh)")
    return exe


def test_libreoffice_renders(fixture_file, soffice, tmp_path):
    out = tmp_path / "out.vsdx"
    convert(fixture_file, out)
    png = tools.soffice_png(soffice, out, tmp_path / "lo")
    assert png.stat().st_size > 0


@pytest.mark.parametrize("name", BLANK_EXPECTED)
def test_empty_renders_blank(name, soffice, tmp_path):
    out = tmp_path / "out.vsdx"
    convert(FEATURES / name, out)
    assert is_blank(tools.soffice_png(soffice, out, tmp_path / "lo"))


def test_drawio_roundtrip_imports(fixture_file, drawio, tmp_path):
    """draw.io must import what we write (second independent reader): same pages, same names.

    Exported as XML, not PNG: draw.io refuses to export an empty diagram to PNG.
    """
    from drawio2vsdx.reader.parse import parse_file

    out = tmp_path / "out.vsdx"
    convert(fixture_file, out)
    back = tools.drawio_export(drawio, out, tmp_path / "rt.drawio", fmt="xml", extra=["--uncompressed"])
    # draw.io lists Visio background pages (draw.io page colour) as extra "... (Background)" pages
    names = [p.name for p in parse_file(back).pages if not p.name.endswith("(Background)")]
    assert names == [p.name for p in parse_file(fixture_file).pages]


@pytest.mark.parametrize("name,threshold", sorted(SSIM_THRESHOLDS.items()))
def test_ssim_against_drawio(name, threshold, soffice, drawio, tmp_path):
    lo_min, rt_min = threshold
    src = FEATURES / name
    out = tmp_path / "out.vsdx"
    convert(src, out)
    ref = tools.drawio_export(drawio, src, tmp_path / "ref.png", page_index=1)
    lo = tools.soffice_png(soffice, out, tmp_path / "lo")
    rt = tools.drawio_export(drawio, out, tmp_path / "rt.png", page_index=1)
    assert ssim(ref, lo) >= lo_min, "LibreOffice render differs from draw.io"
    assert ssim(ref, rt) >= rt_min, "draw.io round-trip differs from draw.io"
