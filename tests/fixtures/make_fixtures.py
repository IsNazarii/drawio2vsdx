"""Generate synthetic feature fixtures (one feature per file) into tests/fixtures/features.

Run: python tests/fixtures/make_fixtures.py
The generated files are committed; rerun after changing this script.
"""

from __future__ import annotations

import base64
import struct
import urllib.parse
import zlib
from pathlib import Path

OUT = Path(__file__).resolve().parent / "features"


def compress(xml: str) -> str:
    """Inverse of draw.io Graph.decompress: encodeURIComponent -> deflateRaw -> base64."""
    quoted = urllib.parse.quote(xml, safe="-_.!~*'()")
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    raw = comp.compress(quoted.encode("ascii")) + comp.flush()
    return base64.b64encode(raw).decode("ascii")


def model(cells: str, **attrs: str) -> str:
    base = {"dx": "800", "dy": "600", "grid": "1", "gridSize": "10", "page": "1", "pageWidth": "850", "pageHeight": "1100"}
    base.update(attrs)
    a = " ".join(f'{k}="{v}"' for k, v in base.items())
    return f'<mxGraphModel {a}><root><mxCell id="0"/><mxCell id="1" parent="0"/>{cells}</root></mxGraphModel>'


def mxfile(*diagrams: tuple[str, str, str], compressed: bool = False) -> str:
    parts = []
    for i, (did, name, m) in enumerate(diagrams):
        body = compress(m) if compressed else m
        parts.append(f'<diagram id="{did}" name="{name}">{body}</diagram>')
    return '<mxfile host="drawio2vsdx-fixtures" version="24.7.17">' + "".join(parts) + "</mxfile>"


RECT = '<mxCell id="r1" value="Box" style="rounded=0;whiteSpace=wrap;html=1;" vertex="1" parent="1"><mxGeometry x="100" y="80" width="120" height="60" as="geometry"/></mxCell>'

GROUP = (
    '<mxCell id="g1" value="" style="group" vertex="1" connectable="0" parent="1"><mxGeometry x="200" y="150" width="200" height="100" as="geometry"/></mxCell>'
    '<mxCell id="a" value="A" style="rounded=0;whiteSpace=wrap;html=1;" vertex="1" parent="g1"><mxGeometry width="80" height="40" as="geometry"/></mxCell>'
    '<mxCell id="b" value="B" style="ellipse;whiteSpace=wrap;html=1;" vertex="1" parent="g1"><mxGeometry x="120" y="60" width="80" height="40" as="geometry"/></mxCell>'
)

USEROBJ = (
    '<object label="Router-1" id="dev1" ip="10.0.0.1" model="ISR4331">'
    '<mxCell style="rounded=1;whiteSpace=wrap;html=1;" vertex="1" parent="1"><mxGeometry x="40" y="40" width="100" height="50" as="geometry"/></mxCell>'
    "</object>"
)

LAYERS_MODEL = (
    '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    '<mxCell id="L2" value="Overlay" parent="0"/>'
    '<mxCell id="L3" value="Hidden" parent="0" visible="0"/>'
    '<mxCell id="x" value="base" style="rounded=0;" vertex="1" parent="1"><mxGeometry x="10" y="10" width="50" height="50" as="geometry"/></mxCell>'
    '<mxCell id="y" value="over" style="ellipse;" vertex="1" parent="L2"><mxGeometry x="100" y="10" width="50" height="50" as="geometry"/></mxCell>'
    '<mxCell id="z" value="hidden" style="ellipse;" vertex="1" parent="L3"><mxGeometry x="200" y="10" width="50" height="50" as="geometry"/></mxCell>'
    "</root></mxGraphModel>"
)


def vx(cid: str, value: str, style: str, x: float, y: float, w: float, h: float, parent: str = "1") -> str:
    from xml.sax.saxutils import quoteattr

    return (
        f'<mxCell id="{cid}" value={quoteattr(value)} style={quoteattr(style)} vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
    )


def grid(items: list[tuple[str, str, float, float]], cols: int = 4, cell_w: float = 160, cell_h: float = 120) -> str:
    """items: (label, style, w, h) laid out on a grid, ids s1..sN."""
    out = []
    for i, (label, style, w, h) in enumerate(items):
        cx, cy = 40 + (i % cols) * cell_w, 40 + (i // cols) * cell_h
        out.append(vx(f"s{i + 1}", label, style, cx + (cell_w - 40 - w) / 2, cy + (cell_h - 40 - h) / 2, w, h))
    return "".join(out)


# Styles exactly as the draw.io "General"/"Flowchart" palettes create them.
PRIMITIVES = [
    ("Rectangle", "rounded=0;whiteSpace=wrap;html=1;", 120, 60),
    ("Rounded", "rounded=1;whiteSpace=wrap;html=1;", 120, 60),
    ("Ellipse", "ellipse;whiteSpace=wrap;html=1;", 120, 80),
    ("Rhombus", "rhombus;whiteSpace=wrap;html=1;", 80, 80),
    ("Triangle", "triangle;whiteSpace=wrap;html=1;", 60, 80),
    ("Hexagon", "shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;fixedSize=1;", 120, 80),
    ("Parallelogram", "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;fixedSize=1;", 120, 60),
    ("Trapezoid", "shape=trapezoid;perimeter=trapezoidPerimeter;whiteSpace=wrap;html=1;fixedSize=1;", 120, 60),
    ("Cylinder", "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=15;", 60, 80),
    ("Cloud", "ellipse;shape=cloud;whiteSpace=wrap;html=1;", 120, 80),
    ("Process", "shape=process;whiteSpace=wrap;html=1;backgroundOutline=1;", 120, 60),
    ("Document", "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;", 120, 80),
    ("Text", "text;html=1;align=center;verticalAlign=middle;whiteSpace=wrap;rounded=0;", 60, 30),
    ("Step", "shape=step;perimeter=stepPerimeter;whiteSpace=wrap;html=1;fixedSize=1;", 120, 60),
    ("Card", "shape=card;whiteSpace=wrap;html=1;", 80, 80),
    ("Note", "shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;darkOpacity=0.05;", 80, 80),
    ("Storage", "shape=internalStorage;whiteSpace=wrap;html=1;backgroundOutline=1;", 80, 80),
    ("Double", "ellipse;shape=doubleEllipse;whiteSpace=wrap;html=1;", 80, 80),
    ("", "line;strokeWidth=2;html=1;", 120, 10),
    ("Data", "shape=cylinder;whiteSpace=wrap;html=1;", 60, 80),
]

STYLES = [
    ("blue", "rounded=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;", 120, 60),
    ("green", "rounded=1;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;", 120, 60),
    ("no fill", "rounded=0;whiteSpace=wrap;html=1;fillColor=none;", 120, 60),
    ("no line", "rounded=0;whiteSpace=wrap;html=1;fillColor=#f8cecc;strokeColor=none;", 120, 60),
    ("thick", "rounded=0;whiteSpace=wrap;html=1;strokeWidth=4;strokeColor=#b85450;", 120, 60),
    ("dashed", "rounded=0;whiteSpace=wrap;html=1;dashed=1;", 120, 60),
    ("dotted", "ellipse;whiteSpace=wrap;html=1;dashed=1;dashPattern=1 2;strokeWidth=2;", 120, 60),
    ("opacity 50", "rounded=0;whiteSpace=wrap;html=1;fillColor=#000000;opacity=50;fontColor=#FFFFFF;", 120, 60),
    ("arc 50", "rounded=1;whiteSpace=wrap;html=1;arcSize=50;fillColor=#fff2cc;strokeColor=#d6b656;", 120, 60),
    ("shadow", "rounded=0;whiteSpace=wrap;html=1;shadow=1;", 120, 60),
    ("gradient", "rounded=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;gradientColor=#7ea6e0;strokeColor=#6c8ebf;", 120, 60),
    ("light-dark", "rounded=0;whiteSpace=wrap;html=1;fillColor=light-dark(#e1d5e7,#3a2b40);strokeColor=#9673a6;", 120, 60),
]

TEXTS = [
    ("plain\nmultiline", "rounded=0;whiteSpace=wrap;", 140, 60),
    ("<b>Bold</b> <i>italic</i> <u>under</u>", "rounded=0;whiteSpace=wrap;html=1;", 140, 60),
    ("Big 18", "rounded=0;whiteSpace=wrap;html=1;fontSize=18;fontStyle=1;", 140, 60),
    ("Red Courier", "rounded=0;whiteSpace=wrap;html=1;fontColor=#FF0000;fontFamily=Courier New;", 140, 60),
    ("left top", "rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;", 140, 60),
    ("right bottom", "rounded=0;whiteSpace=wrap;html=1;align=right;verticalAlign=bottom;", 140, 60),
    ("label below", "ellipse;whiteSpace=wrap;html=1;verticalLabelPosition=bottom;verticalAlign=top;", 60, 60),
    ("label right", "rounded=0;whiteSpace=wrap;html=1;labelPosition=right;verticalLabelPosition=middle;align=left;verticalAlign=middle;", 40, 40),
    ("<div>first line</div><div><font color=\"#0000ff\" style=\"font-size: 16px;\">blue 16</font></div>", "rounded=0;whiteSpace=wrap;html=1;", 140, 60),
    ("a long label that does not wrap", "rounded=0;html=1;", 80, 40),
    ("vertical", "rounded=0;whiteSpace=wrap;html=1;horizontal=0;", 40, 100),
    ("Комутатор ядра", "rounded=1;whiteSpace=wrap;html=1;", 140, 60),
    ('<font style="font-size: 28px;">28</font>', "rounded=0;whiteSpace=wrap;html=1;align=left;verticalAlign=top;fontColor=#1565C0;", 140, 60),
]

TRANSFORMS = [
    ("rot 30", "rounded=0;whiteSpace=wrap;html=1;rotation=30;", 120, 60),
    ("rot -45", "triangle;whiteSpace=wrap;html=1;rotation=-45;", 60, 80),
    ("flipH", "shape=step;perimeter=stepPerimeter;whiteSpace=wrap;html=1;fixedSize=1;flipH=1;", 120, 60),
    ("flipV", "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;flipV=1;", 120, 80),
    ("south", "triangle;whiteSpace=wrap;html=1;direction=south;", 80, 60),
    ("north", "triangle;whiteSpace=wrap;html=1;direction=north;", 80, 60),
    ("west", "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;fixedSize=1;direction=west;", 120, 60),
    ("rot 90", "ellipse;shape=cloud;whiteSpace=wrap;html=1;rotation=90;", 120, 80),
    ("flipV below", "triangle;whiteSpace=wrap;html=1;flipV=1;verticalLabelPosition=bottom;verticalAlign=top;direction=north;", 60, 40),
    ("flipH right", "shape=step;whiteSpace=wrap;html=1;fixedSize=1;flipH=1;labelPosition=right;verticalLabelPosition=middle;align=left;", 40, 40),
]

EDGE = (
    vx("a", "A", "rounded=0;whiteSpace=wrap;html=1;", 40, 40, 120, 60)
    + vx("b", "B", "rounded=0;whiteSpace=wrap;html=1;", 280, 40, 120, 60)
    + '<mxCell id="e1" value="" style="edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;" edge="1" parent="1" source="a" target="b"><mxGeometry relative="1" as="geometry"/></mxCell>'
)

UNSUPPORTED = (
    vx("r1", "Router", "sketch=0;points=[];verticalLabelPosition=bottom;html=1;verticalAlign=top;aspect=fixed;align=center;pointerEvents=1;shape=mxgraph.cisco.routers.router;fillColor=#036897;strokeColor=#ffffff;strokeWidth=2;", 40, 40, 50, 34)
    + vx("i1", "", "shape=image;html=1;verticalAlign=top;verticalLabelPosition=bottom;labelBackgroundColor=#ffffff;imageAspect=0;aspect=fixed;image=https://example.invalid/x.png", 160, 40, 40, 40)
)


def png_with_text(keyword: str, text: str) -> bytes:
    """Minimal 1x1 white PNG with a tEXt chunk (what draw.io writes for .drawio.png)."""

    def chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"\x00\xff\xff\xff")
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"tEXt", keyword.encode("latin-1") + b"\x00" + text.encode("latin-1"))
        + chunk(b"IDAT", idat)
        + chunk(b"IEND", b"")
    )


def svg_with_content(xml: str) -> str:
    from xml.sax.saxutils import quoteattr

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="300px" height="200px" viewBox="0 0 300 200" content={quoteattr(xml)}>'
        '<rect x="100" y="80" width="120" height="60" fill="#fff" stroke="#000"/></svg>\n'
    )


FIXTURES: dict[str, str | bytes] = {
    "empty.drawio": mxfile(("p1", "Page-1", model(""))),
    "empty-diagram-element.drawio": '<mxfile host="x"><diagram id="p1" name="Page-1"></diagram></mxfile>',
    "one-page.drawio": mxfile(("p1", "Page-1", model(RECT))),
    "multipage-compressed.drawio": mxfile(
        ("p1", "Overview", model(RECT)),
        ("p2", "Схема мережі", model(GROUP)),
        ("p3", "Empty", model("")),
        compressed=True,
    ),
    "bare-model.xml": model(RECT),
    "embedded-svg.drawio.svg": svg_with_content(mxfile(("p1", "SVG page", model(RECT)), compressed=True)),
    "embedded-png.drawio.png": png_with_text("mxfile", urllib.parse.quote(mxfile(("p1", "PNG page", model(RECT))), safe="-_.!~*'()")),
    "group.drawio": mxfile(("p1", "Group", model(GROUP))),
    "userobject.drawio": mxfile(("p1", "Data", model(USEROBJ))),
    "layers.drawio": mxfile(("p1", "Layers", LAYERS_MODEL)),
    "primitives.drawio": mxfile(("p1", "Primitives", model(grid(PRIMITIVES)))),
    "styles.drawio": mxfile(("p1", "Styles", model(grid(STYLES)))),
    "text.drawio": mxfile(("p1", "Text", model(grid(TEXTS, cols=3, cell_w=200)))),
    "transform.drawio": mxfile(("p1", "Transform", model(grid(TRANSFORMS)))),
    "edge-basic.drawio": mxfile(("p1", "Edge", model(EDGE))),
    "unsupported.drawio": mxfile(("p1", "Unsupported", model(UNSUPPORTED))),
    "cyrillic.drawio": mxfile(("p1", "Сторінка 1", model(RECT.replace('value="Box"', 'value="Комутатор ядра"')))),
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, content in FIXTURES.items():
        path = OUT / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8", newline="\n")
        print("wrote", path.relative_to(OUT.parent.parent.parent))


if __name__ == "__main__":
    main()
