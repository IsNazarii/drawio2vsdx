"""Stage 5: Shape Data, hyperlinks, screen tips, placeholders (data.drawio)."""

from __future__ import annotations

import zipfile

import pytest
from conftest import FEATURES
from lxml import etree

from drawio2vsdx.convert import ConvertOptions, convert
from drawio2vsdx.fields import FIELD_END, FIELD_START
from drawio2vsdx.reader.parse import parse_file
from drawio2vsdx.report import Level, Report
from drawio2vsdx.validate import check_vsdx
from drawio2vsdx.writer.data import resolve_link, row_names

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}


def _convert(tmp_path, pages=None):
    out = tmp_path / "data.vsdx"
    report = convert(FEATURES / "data.drawio", out, ConvertOptions(), Report())
    zf = zipfile.ZipFile(out)
    roots = [etree.fromstring(zf.read(f"visio/pages/page{i}.xml")) for i in (1, 2)]
    return out, zf, roots, report


def _shape(root, text):
    for s in root.iter(f"{{{NS['v']}}}Shape"):
        t = s.find("v:Text", NS)
        if t is not None and "".join(t.itertext()).strip().startswith(text):
            return s
    raise AssertionError(text)


def _data(shape):
    return {
        r.get("N"): (r.find("v:Cell[@N='Label']", NS).get("V"), r.find("v:Cell[@N='Value']", NS).get("V"))
        for r in shape.findall("v:Section[@N='Property']/v:Row", NS)
    }


def _links(shape):
    return [
        {c.get("N"): c.get("V") for c in r.findall("v:Cell", NS)}
        for r in shape.findall("v:Section[@N='Hyperlink']/v:Row", NS)
    ]


def test_row_names():
    assert row_names(["ip", "ip-address", "серійний", "_2nd.x", "IP", "ip", "1x"]) == [
        "ip", "ip_address", "Row_3", "P2nd_x", "IP_2", "ip_3", "P1x",
    ]


def test_resolve_link():
    names = {"p2": "Second page"}
    assert resolve_link("https://a.b/c", names)[0].address == "https://a.b/c"
    assert resolve_link("data:page/id,p2", names)[0].sub_address == "Second page"
    assert resolve_link("data:page/id,zz", names)[0] is None
    link, why = resolve_link("data:action/json,{}", names)
    assert link is None and "action" in why


def test_shape_data(tmp_path):
    out, _, (p1, _), _ = _convert(tmp_path)
    d = _data(_shape(p1, "Router-1"))
    assert d["ip"] == ("ip", "10.0.0.1")
    assert d["Row_3"] == ("серійний", "Ф-123")  # Cyrillic name kept as the row's label
    assert d["ip_address"] == ("ip-address", "10.0.0.2")
    assert d["IP_2"] == ("IP", "dup")  # Visio row names ignore case
    assert d["empty"] == ("empty", "")
    assert "label" not in d
    # strings, as Visio writes typed-in values
    row = _shape(p1, "Router-1").find("v:Section[@N='Property']/v:Row[@N='ip']", NS)
    assert row.find("v:Cell[@N='Value']", NS).get("U") == "STR"
    assert row.find("v:Cell[@N='Type']", NS).get("V") == "0"
    assert check_vsdx(out) == []


def test_data_on_edge_group_and_page(tmp_path):
    _, zf, (p1, _), _ = _convert(tmp_path)
    edge = next(s for s in p1.iter(f"{{{NS['v']}}}Shape") if (s.get("NameU") or "").startswith("Dynamic connector"))
    assert _data(edge) == {"vlan": ("vlan", "10"), "speed": ("speed", "10G")}
    # the swimlane's data is on its Visio group (what a click selects), not on the lane shape
    group = next(s for s in p1.iter(f"{{{NS['v']}}}Shape") if s.get("Type") == "Group")
    assert _data(group) == {"zone": ("zone", "DMZ")}
    lane = group.find("v:Shapes/v:Shape", NS)
    assert lane.find("v:Section[@N='Property']", NS) is None
    pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
    sheet = pages.find("v:Page/v:PageSheet", NS)
    assert _data(sheet) == {"site": ("site", "Kyiv-DC1"), "owner": ("owner", "NOC")}


def test_links_and_tooltips(tmp_path):
    _, _, (p1, p2), report = _convert(tmp_path)
    docs = _shape(p1, "Docs")
    assert _links(docs)[0]["Address"] == "https://example.com/device?id=1&x=2"
    assert _links(docs)[0]["NewWindow"] == "1"
    assert docs.find("v:Cell[@N='Comment']", NS).get("V") == "Open the device page"
    assert _links(_shape(p1, "To page 2"))[0]["SubAddress"] == "Second page"
    assert _links(_shape(p2, "Back"))[0]["SubAddress"] == "Main"
    assert _links(_shape(p1, "Toggle")) == []
    assert _links(_shape(p1, "see wiki"))[0]["Address"] == "https://example.org/wiki"
    codes = {(e.cell, e.code, e.level) for e in report.entries}
    assert ("d4", "link", Level.UNSUPPORTED) in codes
    assert ("p5", "label-link", Level.APPROX) in codes


def test_placeholders():
    doc = parse_file(FEATURES / "data.drawio")
    cells = doc.pages[0].cells

    def text(cid):
        return "\n".join(p.text for p in cells[cid].label)

    # own data, container, layer and page data
    assert text("p1") == "FW-1 10.9.9.9\nzone DMZ, rack R12\nKyiv-DC1 (NOC)"
    assert cells["p1"].tooltip == "FW-1 on Main"
    assert text("pc") == "DMZ"
    # globals; unknown names stay as they are; dates become Visio date fields
    assert text("p2") == f"page Main 1/2 %unknown% {FIELD_START}yyyy{FIELD_END}"
    # placeholder="name": the label is that attribute
    assert text("p3") == "from attribute"
    # without placeholders="1" nothing is replaced
    assert text("p4") == "%name%"


@pytest.mark.render
def test_round_trip_keeps_data(tmp_path):
    """draw.io's own VSDX import reads the data back (row labels become attribute names)."""
    import tools

    exe = tools.drawio()
    if exe is None:
        pytest.skip("draw.io Desktop not found")
    out, _, _, _ = _convert(tmp_path)
    back = tmp_path / "back.drawio"
    tools.drawio_export(exe, out, back, fmt="xml", extra=["--uncompressed"])
    doc = parse_file(back)
    cells = list(doc.pages[0].cells.values())

    def with_label(text):
        return next(c for c in cells if "\n".join(p.text for p in c.label).strip() == text)

    r1 = with_label("Router-1")
    assert {k: r1.attributes[k] for k in ("ip", "model", "серійний", "ip-address", "IP")} == {
        "ip": "10.0.0.1", "model": "ISR4331", "серійний": "Ф-123", "ip-address": "10.0.0.2", "IP": "dup",
    }
    assert with_label("Docs").link == "https://example.com/device?id=1&x=2"
    assert with_label("see wiki").link == "https://example.org/wiki"


def test_date_masks_to_visio_pictures():
    from drawio2vsdx.fields import field_marker, visio_picture

    assert visio_picture("dd.mm.yyyy HH:MM") == ("dd.MM.yyyy HH:mm", [])  # draw.io m = month, M = minute
    assert visio_picture("isoDateTime") == ("yyyy-MM-dd\\THH:mm:ss", [])  # named mask, quoted literal
    assert visio_picture('yyyy "week" x')[0] == "yyyy \\w\\e\\e\\k \\x"  # letters are literals
    assert visio_picture("longTime")[1] == ["date format token 'Z' has no Visio equivalent: left out"]
    assert field_marker("date") == (f"{FIELD_START}#20{FIELD_END}", [])
    assert field_marker("time") == (f"{FIELD_START}#30{FIELD_END}", [])
    assert field_marker("name") is None


def test_date_field_written_like_visio(tmp_path):
    import datetime as dt

    _, _, roots, _ = _convert(tmp_path)
    sh = _shape(roots[0], "page Main")
    row = sh.find("v:Section[@N='Field']/v:Row", NS)
    cells = {c.get("N"): c for c in row.findall("v:Cell", NS)}
    assert (cells["Value"].get("F"), cells["Value"].get("U")) == ("NOW()", "DATE")
    assert (cells["Format"].get("V"), cells["Format"].get("U")) == ("yyyy", "STR")
    fld = sh.find("v:Text/v:fld", NS)
    assert fld.get("IX") == "0" and fld.text == str(dt.date.today().year)
