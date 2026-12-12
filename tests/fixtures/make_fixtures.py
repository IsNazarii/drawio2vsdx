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
    ("Swimlane", "swimlane;whiteSpace=wrap;html=1;", 120, 80),
    ("Lane", "swimlane;horizontal=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;", 120, 80),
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


def ed(cid: str, style: str, src: str | None = None, trg: str | None = None, value: str = "", points=(), sp=None, tp=None, parent: str = "1", extra: str = "") -> str:
    """An edge cell. points/sp/tp are (x, y) tuples (waypoints, dangling ends)."""
    from xml.sax.saxutils import quoteattr

    attrs = "".join(f' {k}="{v}"' for k, v in (("source", src), ("target", trg)) if v)
    inner = "".join(f'<mxPoint x="{x}" y="{y}" as="{a}"/>' for a, pt in (("sourcePoint", sp), ("targetPoint", tp)) if pt for x, y in [pt])
    if points:
        inner += "<Array as=\"points\">" + "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points) + "</Array>"
    return (
        f'<mxCell id="{cid}" value={quoteattr(value)} style={quoteattr(style)} edge="1" parent="{parent}"{attrs}>'
        f'<mxGeometry relative="1" as="geometry">{inner}</mxGeometry></mxCell>{extra}'
    )


def edge_label(cid: str, edge: str, value: str, x: float, y: float = 0, dx: float = 0, dy: float = 0, style: str = "") -> str:
    """A child label of an edge (relative geometry along the edge, x in -1..1)."""
    from xml.sax.saxutils import quoteattr

    st = style or "edgeLabel;html=1;align=center;verticalAlign=middle;resizable=0;points=[];"
    return (
        f'<mxCell id="{cid}" value={quoteattr(value)} style={quoteattr(st)} vertex="1" connectable="0" parent="{edge}">'
        f'<mxGeometry x="{x}" y="{y}" relative="1" as="geometry"><mxPoint x="{dx}" y="{dy}" as="offset"/></mxGeometry></mxCell>'
    )


BOX = "rounded=0;whiteSpace=wrap;html=1;"
ORTH = "edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"

# Edge routing: every draw.io edge style, perimeters, constraints, waypoints, containers.
EDGES_ROUTES = (
    # row 1: straight, orthogonal (auto), orthogonal with exit/entry, orthogonal with waypoint
    vx("a1", "A1", BOX, 40, 40, 80, 40) + vx("b1", "B1", BOX, 160, 120, 80, 40)
    + ed("e1", "endArrow=classic;html=1;", "a1", "b1")
    + vx("a2", "A2", BOX, 300, 40, 80, 40) + vx("b2", "B2", BOX, 420, 120, 80, 40)
    + ed("e2", ORTH, "a2", "b2")
    + vx("a3", "A3", BOX, 560, 40, 80, 40) + vx("b3", "B3", BOX, 680, 120, 80, 40)
    + ed("e3", ORTH + "exitX=0.5;exitY=1;exitDx=0;exitDy=0;entryX=0;entryY=0.5;entryDx=0;entryDy=0;", "a3", "b3")
    + vx("a4", "A4", BOX, 820, 40, 80, 40) + vx("b4", "B4", BOX, 940, 120, 80, 40)
    + ed("e4", ORTH, "a4", "b4", points=[(960, 70)])
    # row 2: elbow h/v, entity relation, segment with waypoints
    + vx("a5", "A5", BOX, 40, 220, 80, 40) + vx("b5", "B5", BOX, 160, 300, 80, 40)
    + ed("e5", "edgeStyle=elbowEdgeStyle;rounded=0;html=1;endArrow=block;endFill=1;", "a5", "b5")
    + vx("a6", "A6", BOX, 300, 220, 80, 40) + vx("b6", "B6", BOX, 420, 300, 80, 40)
    + ed("e6", "edgeStyle=elbowEdgeStyle;elbow=vertical;rounded=0;html=1;endArrow=block;endFill=1;", "a6", "b6")
    + vx("a7", "A7", BOX, 560, 220, 80, 40) + vx("b7", "B7", BOX, 680, 300, 80, 40)
    + ed("e7", "edgeStyle=entityRelationEdgeStyle;fontSize=12;html=1;endArrow=ERmany;startArrow=ERmandOne;rounded=0;", "a7", "b7")
    + vx("a8", "A8", BOX, 820, 220, 80, 40) + vx("b8", "B8", BOX, 940, 300, 80, 40)
    + ed("e8", "edgeStyle=segmentEdgeStyle;endArrow=classic;html=1;rounded=0;", "a8", "b8", points=[(870, 290), (920, 290), (920, 330)])
    # row 3: perimeters (ellipse, rhombus, triangle), rotated target
    + vx("a9", "E", "ellipse;whiteSpace=wrap;html=1;", 40, 400, 80, 60) + vx("b9", "R", "rhombus;whiteSpace=wrap;html=1;", 170, 470, 70, 70)
    + ed("e9", "endArrow=classic;html=1;", "a9", "b9")
    + vx("a10", "T", "triangle;whiteSpace=wrap;html=1;", 300, 400, 50, 70) + vx("b10", "rot", BOX + "rotation=30;", 420, 480, 80, 40)
    + ed("e10", ORTH, "a10", "b10")
    + vx("a11", "E2", "ellipse;whiteSpace=wrap;html=1;", 560, 400, 70, 70) + vx("b11", "R2", "rhombus;whiteSpace=wrap;html=1;", 690, 480, 70, 70)
    + ed("e11", ORTH, "a11", "b11")
    # loop, dangling, side-to-side, curved, rounded orth
    + vx("a12", "Loop", BOX, 840, 420, 80, 40)
    + ed("e12", "edgeStyle=orthogonalEdgeStyle;html=1;endArrow=classic;", "a12", "a12")
    + vx("a13", "Src", BOX, 40, 600, 80, 40)
    + ed("e13", "endArrow=classic;html=1;", "a13", None, tp=(200, 680))
    + ed("e14", "endArrow=classic;html=1;startArrow=oval;startFill=1;", None, None, sp=(240, 600), tp=(320, 660))
    + vx("a15", "S1", BOX, 380, 600, 80, 40) + vx("b15", "S2", BOX, 500, 660, 80, 40)
    + ed("e15", "edgeStyle=sideToSideEdgeStyle;html=1;endArrow=classic;", "a15", "b15")
    + vx("a16", "C1", BOX, 640, 600, 80, 40) + vx("b16", "C2", BOX, 760, 680, 80, 40)
    + ed("e16", "curved=1;endArrow=classic;html=1;", "a16", "b16", points=[(760, 610), (700, 700)])
    + vx("a17", "R1", BOX, 900, 600, 80, 40) + vx("b17", "R2", BOX, 1000, 690, 80, 40)
    + ed("e17", ORTH.replace("rounded=0", "rounded=1"), "a17", "b17")
    # container: edge parented to the container, between its children
    + vx("ct", "Container", "swimlane;whiteSpace=wrap;html=1;", 40, 760, 300, 140)
    + vx("c1", "In1", BOX, 20, 40, 80, 40, parent="ct") + vx("c2", "In2", BOX, 190, 80, 80, 40, parent="ct")
    + ed("e18", ORTH, "c1", "c2", parent="ct")
    # to and from the container itself, edge parented to the layer
    + vx("out", "Out", BOX, 440, 800, 80, 40)
    + ed("e19", ORTH + "exitX=1;exitY=0.25;exitDx=0;exitDy=0;", "ct", "out")
)

ARROWS = ["classic", "block", "open", "oval", "diamond", "blockThin", "openThin", "dash", "cross", "async", "openAsync", "box", "halfCircle", "ERone", "ERmandOne", "ERmany", "ERoneToMany", "ERzeroToOne", "ERzeroToMany", "doubleBlock"]


def _style_rows() -> str:
    out = []
    for i, name in enumerate(ARROWS):
        col, row = i % 4, i // 4
        x, y = 40 + col * 260, 40 + row * 60
        out.append(ed(f"ar{i}", f"endArrow={name};endFill=1;startArrow={name};startFill=0;html=1;", None, None, value="", sp=(x, y), tp=(x + 200, y)))
        out.append(vx(f"al{i}", name, "text;html=1;align=center;verticalAlign=middle;", x + 60, y + 4, 80, 20))
    y = 360
    # sizes, widths, dash patterns, colours, opacity
    variants = [
        "endArrow=classic;endSize=12;html=1;",
        "endArrow=classic;strokeWidth=3;html=1;",
        "endArrow=classic;dashed=1;html=1;",
        "endArrow=classic;dashed=1;dashPattern=1 4;strokeWidth=2;html=1;",
        "endArrow=block;endFill=1;strokeColor=#B85450;strokeWidth=2;html=1;",
        "endArrow=classic;opacity=40;strokeWidth=4;html=1;",
        "endArrow=none;html=1;startArrow=none;strokeColor=#6C8EBF;strokeWidth=6;",
        "endArrow=classic;html=1;flowAnimation=1;",
    ]
    for i, st in enumerate(variants):
        x, yy = 40 + (i % 4) * 260, y + (i // 4) * 60
        out.append(ed(f"v{i}", st, None, None, sp=(x, yy), tp=(x + 200, yy)))
    # labels: on the edge value, child labels at both ends with offset, label with background and HTML
    out.append(vx("la", "L1", BOX, 40, 520, 80, 40) + vx("lb", "L2", BOX, 360, 520, 80, 40))
    out.append(ed("lab1", "endArrow=classic;html=1;", "la", "lb", value="middle",
                  extra=edge_label("lab1s", "lab1", "src", -0.8, 0, 0, -10) + edge_label("lab1t", "lab1", "<b>dst</b>", 0.8, 0, 0, 10)))
    out.append(vx("lc", "L3", BOX, 520, 520, 80, 40) + vx("ld", "L4", BOX, 840, 600, 80, 40))
    out.append(ed("lab2", ORTH + "fontColor=#B85450;fontSize=14;labelBackgroundColor=#FFF2CC;", "lc", "ld", value="orth label"))
    out.append(vx("le", "L5", BOX, 40, 640, 80, 40) + vx("lf", "L6", BOX, 360, 700, 80, 40))
    out.append(ed("lab3", "endArrow=classic;html=1;", "le", "lf", value="", extra=edge_label("lab3m", "lab3", "offset", 0, 0, 0, 20)))
    return "".join(out)


EDGES_STYLE = _style_rows()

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


def solid_png(w: int, h: int, rgb: tuple[int, int, int]) -> bytes:
    """A w x h PNG in one colour (embedded data: image fixture)."""

    def chunk(ctype: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", zlib.crc32(ctype + data) & 0xFFFFFFFF)

    row = b"\x00" + bytes(rgb) * w
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(row * h))
        + chunk(b"IEND", b"")
    )


def svg_with_content(xml: str) -> str:
    from xml.sax.saxutils import quoteattr

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="300px" height="200px" viewBox="0 0 300 200" content={quoteattr(xml)}>'
        '<rect x="100" y="80" width="120" height="60" fill="#fff" stroke="#000"/></svg>\n'
    )


# --- stage 5: data, links, tooltips, placeholders ----------------------------------------------
def _obj(cid: str, attrs: str, style: str, x: int, y: int, w: int = 120, h: int = 50, parent: str = "1") -> str:
    return (
        f'<object id="{cid}" {attrs}><mxCell style="{style}" vertex="1" parent="{parent}">'
        f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell></object>'
    )


_BOX = "rounded=0;whiteSpace=wrap;html=1;"
DATA_MAIN = (
    '<mxGraphModel dx="800" dy="600" grid="1" gridSize="10" page="1" pageWidth="850" pageHeight="1100"><root>'
    '<object id="0" site="Kyiv-DC1" owner="NOC"><mxCell/></object>'
    '<object id="1" label="" rack="R12"><mxCell parent="0"/></object>'
    # Shape Data: ordinary, Cyrillic, odd names, empty value
    + _obj("d1", 'label="Router-1" ip="10.0.0.1" model="ISR4331" серійний="Ф-123" ip-address="10.0.0.2" _2nd.x="x" IP="dup" empty=""', _BOX, 40, 40)
    # hyperlink (new window) + tooltip
    + _obj("d2", 'label="Docs" link="https://example.com/device?id=1&amp;x=2" linkTarget="_blank" tooltip="Open the device page"', _BOX, 220, 40)
    # link to the other page
    + _obj("d3", 'label="To page 2" link="data:page/id,data-p2"', _BOX, 400, 40)
    # draw.io action link: not supported
    + _obj("d4", 'label="Toggle" link="data:action/json,{&quot;actions&quot;:[{&quot;toggle&quot;:{&quot;cells&quot;:[&quot;d1&quot;]}}]}"', _BOX, 580, 40)
    # placeholders: own data, container data, layer data, page data, globals; tooltip too
    + _obj("pc", 'label="%zone%" zone="DMZ" placeholders="1"', "swimlane;html=1;startSize=24;", 40, 140, 380, 160)
    + _obj("p1", 'label="%name% %ip%&lt;br&gt;zone %zone%, rack %rack%&lt;br&gt;%site% (%owner%)" name="FW-1" ip="10.9.9.9" placeholders="1" tooltip="%name% on %page%"', _BOX, 20, 40, 200, 70, parent="pc")
    + _obj("p2", 'label="page %page% %pagenumber%/%pagecount% %unknown% %date{yyyy}%" placeholders="1"', _BOX, 480, 140, 220, 50)
    + _obj("p3", 'label="ignored" placeholder="name" name="from attribute" placeholders="1"', _BOX, 480, 220, 220, 50)
    # placeholders off: shown literally
    + _obj("p4", 'label="%name%" name="not used"', _BOX, 480, 300, 120, 50)
    # link inside the label
    + _obj("p5", 'label="see &lt;a href=&quot;https://example.org/wiki&quot;&gt;wiki&lt;/a&gt;"', _BOX, 40, 340, 160, 50)
    # data on an edge
    + '<object id="de" label="" vlan="10" speed="10G"><mxCell style="edgeStyle=orthogonalEdgeStyle;html=1;" edge="1" parent="1" source="d1" target="d2"><mxGeometry relative="1" as="geometry"/></mxCell></object>'
    + "</root></mxGraphModel>"
)
DATA_P2 = model(_obj("q1", 'label="Back" link="data:page/id,data-p1" tooltip="Back to Main"', _BOX, 40, 40))

# --- house style network (the user's skill network-diagram-drawio, synthetic data) -----------------
def house_style() -> str:
    """Zone > groups > device boxes (containers) > icon, texts, port pills; orthogonal
    pill-to-pill links with line jumps, a Port-channel ellipse and a legend."""
    zone = "rounded=1;arcSize=2;fillColor=#E0E0E0;strokeColor=#808080;dashed=1;dashPattern=8 4;strokeWidth=1.5;verticalAlign=top;align=left;spacingLeft=14;spacingTop=6;fontSize=16;fontStyle=1;fontColor=#333333;container=1;collapsible=0;recursiveResize=0;"
    grp = "rounded=1;arcSize=6;fillColor=#FAFAFA;strokeColor=#595959;dashed=1;verticalAlign=top;align=left;spacingLeft=10;spacingTop=2;fontSize=14;fontStyle=1;fontColor=#1565C0;container=1;collapsible=0;recursiveResize=0;"
    box = "rounded=1;arcSize=8;fillColor=#FFFFFF;strokeColor=#4D4D4D;dashed=1;container=1;collapsible=0;recursiveResize=0;"
    model_st = "text;html=1;align=center;verticalAlign=middle;fontSize=11;fontStyle=1;fontColor=#000000;"
    host_st = "text;html=1;align=center;verticalAlign=middle;fontSize=10;fontStyle=1;fontColor=#E36C09;"
    pill_v = "rounded=1;arcSize=50;fillColor=#FCE4D6;strokeColor=#ED7D31;fontColor=#595959;fontStyle=1;fontSize=10;spacing=0;horizontal=0;html=1;"
    pill_h = pill_v.replace("horizontal=0;", "")
    link = "edgeStyle=orthogonalEdgeStyle;rounded=0;endArrow=none;startArrow=none;jumpStyle=arc;jumpSize=8;html=1;"
    fast, slow = "strokeColor=#C00000;strokeWidth=2.5;", "strokeColor=#00A650;strokeWidth=1.5;"
    out: list[str] = []

    def cell(cid, value, style, parent, x, y, w, h):
        out.append(vx(cid, value, style, x, y, w, h).replace('parent="1"', f'parent="{parent}"'))

    def device(cid, parent, x, y, model, host, icon, grey=False, ports=()):
        cell(cid, "", box, parent, x, y, 150, 120)
        cell(cid + "-m", model, model_st, cid, 5, 4, 140, 18)
        fill = "#7F7F7F" if grey else "#005073"
        cell(cid + "-i", "", f"sketch=0;html=1;aspect=fixed;pointerEvents=1;shape=mxgraph.cisco19.rect;prIcon={icon};fillColor={fill};strokeColor=#FFFFFF;", cid, 50, 26, 50, 50)
        cell(cid + "-h", host, host_st, cid, 5, 80, 140, 16)
        for side, i, name in ports:  # pills on the box border
            pid = f"{cid}-{side}{i}"
            if side == "t":
                cell(pid, name, pill_v, cid, 20 + i * 24, -30, 18, 60)
            elif side == "b":
                cell(pid, name, pill_v, cid, 20 + i * 24, 90, 18, 60)
            elif side == "l":
                cell(pid, name, pill_h, cid, -30, 20 + i * 24, 60, 18)
            else:
                cell(pid, name, pill_h, cid, 120, 20 + i * 24, 60, 18)

    def edge(eid, src, dst, fast_link=True, extra=""):
        out.append(ed(eid, link + (fast if fast_link else slow) + extra, src, dst))

    cell("zone", "Мережа кампусу · 2026-12-13", zone, "1", 0, 0, 1500, 1080)
    cell("gcore", "Core", grp, "zone", 520, 60, 460, 220)
    device("c1", "gcore", 40, 60, "C9500-48Y4C", "CORE-1", "l3_switch", ports=(("b", 0, "Te1/0/1"), ("b", 1, "Te1/0/2"), ("b", 2, "Te1/0/3"), ("r", 0, "Hu1/0/49"), ("t", 0, "Te1/0/48")))
    device("c2", "gcore", 270, 60, "C9500-48Y4C", "CORE-2", "l3_switch", ports=(("b", 0, "Te1/0/1"), ("b", 1, "Te1/0/2"), ("b", 2, "Te1/0/3"), ("l", 0, "Hu1/0/49"), ("t", 0, "Te1/0/48")))
    edge("svl", "c1-r0", "c2-l0", extra="dashed=1;strokeColor=#2E75B6;")
    cell("gedge", "Edge", grp, "zone", 980, 60, 460, 220)
    device("fw1", "gedge", 40, 60, "FortiGate 200F", "FW-1", "firewall", grey=True, ports=(("b", 0, "port1"), ("l", 0, "ha")))
    device("fw2", "gedge", 270, 60, "FortiGate 200F", "FW-2", "firewall", grey=True, ports=(("b", 0, "port1"), ("l", 0, "ha")))
    edge("ha", "fw1-l0", "fw2-l0", fast_link=False, extra="dashed=1;strokeColor=#A6A6A6;")
    edge("up1", "c1-t0", "fw1-b0")
    edge("up2", "c2-t0", "fw2-b0")
    cell("gring", "Ring", grp, "zone", 40, 360, 1420, 260)
    ring = []
    for k in range(6):
        cid = f"r{k + 1}"
        ring.append(cid)
        device(cid, "gring", 40 + k * 230, 80, "C9200L-48P-4X", f"RING{k + 1}", "l2_switch",
               ports=(("t", 0, "Te1/1/1"), ("t", 1, "Te1/1/2"), ("l", 0, "Te1/1/3"), ("r", 0, "Te1/1/4"), ("b", 0, "Gi1/0/48"), ("b", 1, "Gi1/0/47")))
    for k in range(5):
        edge(f"ring{k}", f"{ring[k]}-r0", f"{ring[k + 1]}-l0")
    edge("ringc", f"{ring[-1]}-t1", "c2-b2")
    edge("ringa", f"{ring[0]}-t1", "c1-b2")
    # Port-channel: two members from CORE to RING3/RING4 crossing other links
    edge("po1a", "c1-b0", "r3-t0")
    edge("po1b", "c1-b1", "r3-t1")
    edge("po2a", "c2-b0", "r4-t0")
    edge("po2b", "c2-b1", "r4-t1", extra="dashed=1;dashPattern=6 3;strokeColor=#7030A0;")
    cell("po1", "Po1 (SU, LACP)", "ellipse;fillColor=none;strokeWidth=1.5;strokeColor=#C00000;html=1;labelPosition=right;align=left;fontSize=9;", "c1", 14, 84, 52, 36)
    cell("gacc", "Access", grp, "zone", 40, 680, 1420, 230)
    for k in range(8):
        cid = f"a{k + 1}"
        device(cid, "gacc", 20 + k * 175, 70, "C9200-24P", f"ACC{k + 1}", "l2_switch", grey=k % 4 == 3, ports=(("t", 0, "Gi1/0/1"),))
        edge(f"acc{k}", f"{ring[k % 6]}-b{k // 6}", f"{cid}-t0", fast_link=False)
    # legend
    legend = "rounded=1;arcSize=4;fillColor=#FFFFFF;strokeColor=#808080;verticalAlign=top;align=left;spacingLeft=8;fontSize=12;fontStyle=1;container=1;collapsible=0;recursiveResize=0;html=1;"
    cell("legend", "Легенда", legend, "zone", 40, 930, 700, 130)
    items = [("10G+", fast), ("1G", slow), ("suspended", "dashed=1;dashPattern=6 3;strokeColor=#7030A0;"), ("down", "dashed=1;strokeColor=#A6A6A6;"), ("StackWise Virtual", "dashed=1;strokeColor=#2E75B6;")]
    for k, (name, st) in enumerate(items):
        y = 30 + k * 18
        out.append(
            f'<mxCell id="lg{k}" value="" style="endArrow=none;html=1;{st}" edge="1" parent="legend">'
            f'<mxGeometry relative="1" as="geometry"><mxPoint x="20" y="{y + 8}" as="sourcePoint"/><mxPoint x="90" y="{y + 8}" as="targetPoint"/></mxGeometry></mxCell>'
        )
        cell(f"lt{k}", name, "text;html=1;align=left;verticalAlign=middle;fontSize=10;", "legend", 100, y, 200, 16)
    cell("lp", "Te1/1/1", pill_h, "legend", 320, 30, 60, 18)
    cell("lpt", "порт", "text;html=1;align=left;fontSize=10;", "legend", 390, 30, 100, 18)
    return model("".join(out), pageWidth="1600", pageHeight="1150")


# --- perimeters of polygon shapes -----------------------------------------------------------------
def perimeters() -> str:
    shapes = [
        ("hx", "shape=hexagon;perimeter=hexagonPerimeter2;fixedSize=1;size=20;"),
        ("hy", "shape=hexagon;perimeter=hexagonPerimeter2;size=0.3;direction=south;"),
        ("pa", "shape=parallelogram;perimeter=parallelogramPerimeter;fixedSize=1;"),
        ("pb", "shape=parallelogram;perimeter=parallelogramPerimeter;size=0.3;direction=north;"),
        ("tz", "shape=trapezoid;perimeter=trapezoidPerimeter;fixedSize=1;"),
        ("tw", "shape=trapezoid;perimeter=trapezoidPerimeter;direction=west;"),
        ("st", "shape=step;perimeter=stepPerimeter;fixedSize=1;"),
        ("sf", "shape=step;perimeter=stepPerimeter;flipH=1;"),
    ]
    out = []
    for i, (cid, st) in enumerate(shapes):
        x, y = 200 + (i % 4) * 200, 160 + (i // 4) * 260
        out.append(vx(cid, cid, "whiteSpace=wrap;html=1;" + st, x, y, 120, 70))
        # straight edges from four directions, one orthogonal with a waypoint
        out.append(ed(f"{cid}-a", "endArrow=none;html=1;", None, cid, sp=(x - 60, y - 50)))
        out.append(ed(f"{cid}-b", "endArrow=none;html=1;", None, cid, sp=(x + 170, y + 20)))
        out.append(ed(f"{cid}-c", "endArrow=none;html=1;", None, cid, sp=(x + 30, y + 150)))
        out.append(ed(f"{cid}-d", "edgeStyle=orthogonalEdgeStyle;endArrow=none;html=1;", None, cid, sp=(x - 70, y + 110)))
    # UML lifelines and orthogonalPerimeter
    out.append(vx("ll", "obj", "shape=umlLifeline;perimeter=lifelinePerimeter;whiteSpace=wrap;html=1;container=0;size=40;", 200, 720, 100, 300))
    out.append(vx("l2", "obj2", "shape=umlLifeline;perimeter=lifelinePerimeter;html=1;size=30;strokeWidth=3;", 500, 720, 100, 300))
    out.append(ed("ll-a", "endArrow=block;html=1;", "ll", "l2", points=((400, 800),)))
    out.append(ed("ll-b", "endArrow=block;html=1;", "l2", "ll", points=((400, 900),)))
    out.append(ed("ll-c", "endArrow=none;html=1;", None, "ll", sp=(80, 700)))
    out.append(ed("ll-d", "endArrow=none;html=1;", None, "l2", sp=(700, 1100)))
    out.append(vx("op", "orth", "perimeter=orthogonalPerimeter;html=1;", 760, 760, 120, 70))
    out.append(ed("op-a", "endArrow=none;html=1;", None, "op", sp=(700, 700)))
    out.append(ed("op-b", "endArrow=none;html=1;", None, "op", sp=(820, 900)))
    return model("".join(out))


# --- stage 4: icons ------------------------------------------------------------------------------
_ROUTER = "sketch=0;points=[];verticalLabelPosition=bottom;html=1;verticalAlign=top;aspect=fixed;align=center;pointerEvents=1;shape=mxgraph.cisco.routers.router;fillColor=#036897;strokeColor=#ffffff;strokeWidth=2;"
_SWITCH = "sketch=0;html=1;aspect=fixed;pointerEvents=1;shape=mxgraph.cisco19.rect;prIcon=l2_switch;fillColor=#005073;strokeColor=#FFFFFF;"
_PNG_URI = "data:image/png," + base64.b64encode(solid_png(16, 12, (230, 120, 20))).decode("ascii")
_SVG_URI = "data:image/svg+xml," + base64.b64encode(
    b'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><circle cx="20" cy="20" r="18" fill="#2e7d32"/></svg>'
).decode("ascii")
ICONS_PAGE = (
    vx("ic1", "R1", _ROUTER, 40, 40, 50, 34)
    + vx("ic2", "R2", _ROUTER, 160, 40, 50, 34)  # same picture as R1 (one media part)
    + vx("ic3", "big", _ROUTER, 280, 30, 100, 68)  # same stencil, other size: own picture
    + vx("ic4", "rot", _ROUTER + "rotation=30;", 40, 140, 50, 34)  # Visio rotates the picture
    + vx("ic5", "flip", _ROUTER + "flipH=1;", 160, 140, 50, 34)
    + vx("ic6", "SW1", _SWITCH, 280, 140, 50, 50)
    + vx("ic7", "png", "shape=image;html=1;verticalLabelPosition=bottom;verticalAlign=top;imageAspect=0;image=" + _PNG_URI + ";", 40, 240, 48, 36)
    + vx("ic8", "svg", "shape=image;html=1;verticalLabelPosition=bottom;verticalAlign=top;imageAspect=0;image=" + _SVG_URI + ";", 160, 240, 40, 40)
    + ed("ie1", ORTH, "ic1", "ic2")
    + ed("ie2", ORTH, "ic2", "ic6")
)

# --- stage 3: structure ------------------------------------------------------------------------
GROUPS_PAGE = (
    # plain group with an edge between its members (edge is a child of the group)
    '<mxCell id="g1" value="" style="group" vertex="1" connectable="0" parent="1"><mxGeometry x="40" y="40" width="200" height="100" as="geometry"/></mxCell>'
    + vx("ga", "GA", BOX, 0, 0, 80, 40, parent="g1")
    + vx("gb", "GB", "ellipse;whiteSpace=wrap;html=1;", 120, 60, 80, 40, parent="g1")
    + ed("ge1", ORTH, "ga", "gb", parent="g1")
    # nested group: outer group holds a shape and an inner group
    + '<mxCell id="g2" value="" style="group" vertex="1" connectable="0" parent="1"><mxGeometry x="320" y="40" width="220" height="160" as="geometry"/></mxCell>'
    + vx("gc", "GC", BOX, 0, 0, 100, 40, parent="g2")
    + '<mxCell id="g3" value="" style="group" vertex="1" connectable="0" parent="g2"><mxGeometry x="100" y="80" width="120" height="80" as="geometry"/></mxCell>'
    + vx("gd", "GD", BOX, 0, 0, 60, 30, parent="g3")
    + vx("gf", "GF", "rhombus;whiteSpace=wrap;html=1;", 60, 40, 60, 40, parent="g3")
    # an outside shape glued to members of both groups, and one edge to a whole group
    + vx("go", "Outside", BOX, 40, 260, 100, 40)
    + ed("ge2", ORTH, "gb", "go")
    + ed("ge3", "endArrow=classic;html=1;", "go", "gf")
    + ed("ge4", "endArrow=classic;html=1;dashed=1;", "go", "g2")
    # a group nobody glues into: an edge to the whole group stays glued (Visio ObjType=1)
    + '<mxCell id="g4" value="" style="group" vertex="1" connectable="0" parent="1"><mxGeometry x="320" y="260" width="200" height="40" as="geometry"/></mxCell>'
    + vx("gh", "GH", BOX, 0, 0, 80, 40, parent="g4")
    + vx("gi", "GI", BOX, 120, 0, 80, 40, parent="g4")
    + ed("ge5", "endArrow=classic;html=1;", "go", "g4")
)
CONTAINERS_PAGE = (
    '<mxCell id="ct1" value="Container" style="rounded=0;whiteSpace=wrap;html=1;container=1;verticalAlign=top;fillColor=#dae8fc;strokeColor=#6c8ebf;" vertex="1" parent="1"><mxGeometry x="40" y="40" width="220" height="160" as="geometry"/></mxCell>'
    + vx("c1", "Inside 1", BOX, 20, 40, 80, 40, parent="ct1")
    + vx("c2", "Inside 2", BOX, 120, 100, 80, 40, parent="ct1")
    + ed("ce1", ORTH, "c1", "c2", parent="ct1")
    + '<mxCell id="sl1" value="Pool" style="swimlane;whiteSpace=wrap;html=1;" vertex="1" parent="1"><mxGeometry x="320" y="40" width="200" height="160" as="geometry"/></mxCell>'
    + vx("s1", "In lane", "ellipse;whiteSpace=wrap;html=1;", 60, 60, 80, 60, parent="sl1")
    + '<mxCell id="sl2" value="Lane" style="swimlane;horizontal=0;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;" vertex="1" parent="1"><mxGeometry x="40" y="240" width="260" height="120" as="geometry"/></mxCell>'
    + vx("s2", "Task", "rounded=1;whiteSpace=wrap;html=1;", 80, 30, 100, 50, parent="sl2")
    # collapsed container: geometry holds the collapsed size, alternateBounds the expanded one
    + '<mxCell id="cc" value="Collapsed" style="swimlane;whiteSpace=wrap;html=1;" vertex="1" collapsed="1" parent="1"><mxGeometry x="340" y="240" width="160" height="23" as="geometry"><mxRectangle x="340" y="240" width="160" height="120" as="alternateBounds"/></mxGeometry></mxCell>'
    + vx("cin", "Hidden child", BOX, 30, 50, 100, 40, parent="cc")
    + vx("out", "Out", BOX, 560, 120, 80, 40)
    + ed("ce2", ORTH, "c2", "out")
    + ed("ce3", ORTH, "s1", "out")
)
_ROW = "shape=tableRow;horizontal=0;startSize=0;swimlaneHead=0;swimlaneBody=0;strokeColor=inherit;top=0;left=0;bottom=0;right=0;collapsible=0;dropTarget=0;fillColor=none;points=[[0,0.5],[1,0.5]];portConstraint=eastwest;"
_CELL = "shape=partialRectangle;html=1;whiteSpace=wrap;connectable=0;strokeColor=inherit;overflow=hidden;fillColor=none;top=0;left=0;bottom=0;right=0;pointerEvents=1;"


def _table(tid: str, x: float, y: float, rows: list[list[str]], cw: float = 80, rh: float = 30, style: str = "") -> str:
    out = vx(tid, "", "shape=table;startSize=0;container=1;collapsible=0;childLayout=tableLayout;" + style, x, y, cw * len(rows[0]), rh * len(rows))
    for i, row in enumerate(rows):
        out += vx(f"{tid}r{i}", "", _ROW, 0, i * rh, cw * len(row), rh, parent=tid)
        for j, text in enumerate(row):
            out += vx(f"{tid}c{i}{j}", text, _CELL, j * cw, 0, cw, rh, parent=f"{tid}r{i}")
    return out


TABLE_PAGE = (
    _table("t1", 40, 40, [["Port", "VLAN", "Speed"], ["Gi0/1", "10", "1G"], ["Gi0/2", "20", "10G"]])
    + _table("t2", 340, 40, [["A", "B"], ["C", "D"]], style="strokeColor=#b85450;fillColor=#f8cecc;fontStyle=1;")
    + vx("pr", "partial", "shape=partialRectangle;whiteSpace=wrap;html=1;top=0;bottom=0;fillColor=#fff2cc;", 340, 140, 120, 40)
)
LAYERS_PAGE = (
    '<mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
    '<mxCell id="LN" value="Network" style="locked=1;" parent="0"/>'
    '<mxCell id="LH" value="Notes" parent="0" visible="0"/>'
    + vx("lb", "base", BOX, 40, 40, 100, 40)
    + vx("ln", "router", "ellipse;whiteSpace=wrap;html=1;", 220, 40, 80, 60, parent="LN")
    + vx("lh", "note", "shape=note;whiteSpace=wrap;html=1;", 220, 160, 100, 60, parent="LH")
    + ed("le1", ORTH, "lb", "ln")
    + ed("le2", ORTH, "ln", "lh")  # draw.io hides it with its hidden terminal
    + "</root></mxGraphModel>"
)
BACKGROUND_PAGE = model(vx("bg1", "on colour", BOX, 40, 40, 120, 60) + vx("bg2", "second", "ellipse;whiteSpace=wrap;html=1;", 220, 60, 80, 60), background="#FFF2CC")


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
    "edges-routes.drawio": mxfile(("p1", "Routes", model(EDGES_ROUTES))),
    "edges-style.drawio": mxfile(("p1", "Edge styles", model(EDGES_STYLE))),
    "unsupported.drawio": mxfile(("p1", "Unsupported", model(UNSUPPORTED))),
    "structure.drawio": mxfile(
        ("s1", "Groups", model(GROUPS_PAGE)),
        ("s2", "Containers", model(CONTAINERS_PAGE)),
        ("s3", "Table", model(TABLE_PAGE)),
        ("s4", "Layers", LAYERS_PAGE),
        ("s5", "Background", BACKGROUND_PAGE),
    ),
    "perimeters.drawio": mxfile(("pm", "Perimeters", perimeters())),
    "house-style.drawio": mxfile(("hs", "Топологія", house_style())),
    "data.drawio": mxfile(("data-p1", "Main", DATA_MAIN), ("data-p2", "Second page", DATA_P2)),
    "icons.drawio": mxfile(("p1", "Icons", model(ICONS_PAGE))),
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
