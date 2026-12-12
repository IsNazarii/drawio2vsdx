"""Compare what Visio reports for a .vsdx (tests/visio/check.ps1 output) with what we wrote.

Every check returns a list of problems (strings); empty = pass. Used by tests/test_visio.py
and by scripts/visio_check.py (report).
"""

from __future__ import annotations

import math
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

NS = "{http://schemas.microsoft.com/office/visio/2012/main}"
XFORM = ("PinX", "PinY", "Width", "Height", "BeginX", "BeginY", "EndX", "EndY")
TOL = 1e-4  # inches


@dataclass
class Written:
    """Cell values of one shape as written in our page XML (inches)."""

    id: int
    cells: dict[str, float] = field(default_factory=dict)
    geometry: list[tuple[float, float]] = field(default_factory=list)  # first Geometry section X/Y
    oned: bool = False
    text: str = ""
    data: dict[str, dict[str, str]] = field(default_factory=dict)  # row name -> label, value
    links: list[dict[str, str]] = field(default_factory=list)
    comment: str = ""


def _data_of(sheet: etree._Element) -> dict[str, dict[str, str]]:
    out = {}
    for sec in sheet.findall(f"{NS}Section[@N='Property']"):
        for row in sec.findall(f"{NS}Row"):
            vals = {c.get("N"): c.get("V") or "" for c in row.findall(f"{NS}Cell")}
            out[row.get("N")] = {"label": vals.get("Label", ""), "value": vals.get("Value", "")}
    return out


def _links_of(sheet: etree._Element) -> list[dict[str, str]]:
    out = []
    for sec in sheet.findall(f"{NS}Section[@N='Hyperlink']"):
        for row in sec.findall(f"{NS}Row"):
            vals = {c.get("N"): c.get("V") or "" for c in row.findall(f"{NS}Cell")}
            out.append({"address": vals.get("Address", ""), "sub_address": vals.get("SubAddress", ""), "description": vals.get("Description", ""), "new_window": vals.get("NewWindow") == "1"})
    return out


def written_page_data(vsdx: Path) -> list[dict[str, dict[str, str]]]:
    """Shape Data of every foreground page sheet, in document order."""
    with zipfile.ZipFile(vsdx) as zf:
        pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
    return [_data_of(pe.find(f"{NS}PageSheet")) for pe in pages.iter(f"{NS}Page") if pe.get("Background") != "1"]


def page_roots(vsdx: Path) -> list[etree._Element]:
    """``PageContents`` of every foreground page, in document order."""
    out = []
    with zipfile.ZipFile(vsdx) as zf:
        pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
        rels = etree.fromstring(zf.read("visio/pages/_rels/pages.xml.rels"))
        targets = {r.get("Id"): r.get("Target") for r in rels}
        for pe in pages.iter(f"{NS}Page"):
            if pe.get("Background") == "1":
                continue
            rid = pe.find(f"{NS}Rel").get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            out.append(etree.fromstring(zf.read("visio/pages/" + targets[rid])))
    return out


def written_pages(vsdx: Path) -> list[dict[int, Written]]:
    """Per page (document order): shape ID -> Written, recursing into groups."""
    out: list[dict[int, Written]] = []
    for root in page_roots(vsdx):
        if True:
            shapes: dict[int, Written] = {}
            for sh in root.iter(f"{NS}Shape"):
                w = Written(int(sh.get("ID")))
                for c in sh.findall(f"{NS}Cell"):
                    if c.get("N") in XFORM and c.get("V") not in (None, ""):
                        try:
                            w.cells[c.get("N")] = float(c.get("V"))
                        except ValueError:
                            pass
                w.oned = "BeginX" in w.cells
                geo = sh.find(f"{NS}Section[@N='Geometry']")
                if geo is not None and w.oned:
                    for row in geo.findall(f"{NS}Row"):
                        vals = {c.get("N"): c.get("V") for c in row.findall(f"{NS}Cell")}
                        if "X" in vals and "Y" in vals:
                            w.geometry.append((float(vals["X"]), float(vals["Y"])))
                t = sh.find(f"{NS}Text")
                w.text = "".join(t.itertext()) if t is not None else ""
                w.data = _data_of(sh)
                w.links = _links_of(sh)
                com = sh.find(f"{NS}Cell[@N='Comment']")
                w.comment = com.get("V") if com is not None else ""
                shapes[w.id] = w
            out.append(shapes)
    return out


def _close(a: float | None, b: float | None, tol: float = TOL) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def check_opened(res: dict) -> list[str]:
    probs = []
    if res.get("missing"):
        return ["Visio produced no result for this file (job crashed?)"]
    if not res.get("opened"):
        probs.append(f"Visio could not open the file: {res.get('open_error')}")
    for log in res.get("repair_logs") or []:
        probs.append(f"Visio wrote a log while opening (repair?): {log.get('name')}: {(log.get('text') or '')[:300]}")
    return probs


def check_unchanged(res: dict, vsdx: Path) -> list[str]:
    """Positions, sizes, connector ends and routes are what we wrote (Visio did not
    reroute/resize anything on open)."""
    probs: list[str] = []
    written = written_pages(vsdx)
    pages = res.get("pages") or []
    if len(pages) != len(written):
        return [f"page count: Visio {len(pages)}, written {len(written)}"]
    for page, ours in zip(pages, written):
        seen = {s["id"]: s for s in page["shapes"]}
        for sid, w in ours.items():
            s = seen.get(sid)
            if s is None:
                probs.append(f"p{page['index']}: shape {sid} missing in Visio")
                continue
            for name, val in w.cells.items():
                got = (s.get(name) or {}).get("v")
                if name in ("Width", "Height") and w.oned:
                    continue  # GUARD(EndX-BeginX): checked through the ends
                if not _close(got, val, 1e-3):
                    probs.append(f"p{page['index']}: shape {sid} {name}: Visio {got}, written {val}")
            if w.oned and w.geometry:
                geo = [tuple(p) for p in s.get("geometry") or []]
                if len(geo) != len(w.geometry) or any(not (_close(a[0], b[0], 1e-3) and _close(a[1], b[1], 1e-3)) for a, b in zip(geo, w.geometry)):
                    probs.append(f"p{page['index']}: connector {sid} route changed on open: written {_pts(w.geometry)}, Visio {_pts(geo)}")
    return probs


def _pts(pts) -> str:
    return "[" + ", ".join(f"({x:.3f},{y:.3f})" for x, y in pts) + "]"


def check_glue(res: dict, vsdx: Path) -> list[str]:
    """Visio's Connects table == the one we wrote."""
    probs: list[str] = []
    ours_pages = [
        {(int(c.get("FromSheet")), c.get("FromCell"), int(c.get("ToSheet")), c.get("ToCell")) for c in root.iter(f"{NS}Connect")}
        for root in page_roots(vsdx)
    ]
    for page, ours in zip(res.get("pages") or [], ours_pages):
        got = {(c["from"], c["from_cell"], c["to"], c["to_cell"]) for c in page.get("connects") or []}
        if got != ours:
            probs.append(f"p{page['index']}: glue differs: missing {sorted(ours - got)}, extra {sorted(got - ours)}")
    return probs


def check_drag(res: dict) -> list[str]:
    """After moving a glued shape by (dx, dy): the glued end of each connector moved with it,
    the route stays attached (geometry starts at Begin), labels anchored to the line moved."""
    probs: list[str] = []
    for page in res.get("pages") or []:
        if page.get("drag_error"):
            probs.append(f"p{page['index']}: drag test failed: {page['drag_error']}")
        for rec in page.get("drag") or []:
            if not rec.get("restored"):
                probs.append(f"p{page['index']}: undo after moving shape {rec['shape']} did not restore it")
            ends = {}
            for c in rec["connectors"]:
                b, a = c["before"], c["after"]
                i = 0 if c["end"] == "begin" else 2
                d = math.hypot(a[i] - b[i], a[i + 1] - b[i + 1])
                if d < 0.05:
                    probs.append(f"p{page['index']}: connector {c['id']} {c['end']} did not follow shape {rec['shape']} (moved {d:.3f} in)")
                ends[c["id"]] = (b, a)
            for lb in rec.get("labels") or []:
                if lb.get("connector") not in ends:
                    continue
                b, a = ends[lb["connector"]]
                f = lb.get("formula") or ""
                if "BeginX" in f and "EndX" in f:
                    ex, ey = ((a[0] + a[2]) - (b[0] + b[2])) / 2, ((a[1] + a[3]) - (b[1] + b[3])) / 2
                elif "BeginX" in f:
                    ex, ey = a[0] - b[0], a[1] - b[1]
                else:
                    ex, ey = a[2] - b[2], a[3] - b[3]
                gx, gy = lb["after"][0] - lb["before"][0], lb["after"][1] - lb["before"][1]
                if math.hypot(gx - ex, gy - ey) > 0.01:
                    probs.append(
                        f"p{page['index']}: label {lb['id']} moved ({gx:.3f},{gy:.3f}) in, its anchor on connector {lb['connector']} moved ({ex:.3f},{ey:.3f})"
                    )
    return probs


def check_text_fits(res: dict, case: Case, wrap_tol: float = 0.02) -> list[str]:
    """Labels that draw.io does not wrap (no ``whiteSpace=wrap``) must not wrap in Visio:
    Visio's own TEXTWIDTH of the text must fit the text block width."""
    probs: list[str] = []
    for page, nowrap in zip(res.get("pages") or [], case.nowrap):
        texts = {s["id"]: s.get("text") or "" for s in page["shapes"]}
        for t in page.get("text") or []:
            if "error" in t or t.get("block_width") is None or t["id"] not in nowrap:
                continue
            if t["text_width"] > t["block_width"] + wrap_tol:
                txt = texts.get(t["id"], "").replace("\n", " ")[:40]
                probs.append(
                    f"p{page['index']}: shape {t['id']} '{txt}': text needs {t['text_width']:.3f} in, block is {t['block_width']:.3f} in -> Visio wraps it"
                )
    return probs


@dataclass
class Case:
    """One converted file: the .vsdx and what the converter knows about it."""

    source: Path
    vsdx: Path
    shape_ids: list[dict[str, int]] = field(default_factory=list)  # per page: draw.io id -> Visio ID
    nowrap: list[set[int]] = field(default_factory=list)  # per page: Visio IDs of unwrapped labels


def convert_case(source: Path, out_dir: Path, name: str | None = None, icons: str = "image") -> Case:
    """Convert ``source`` with the package defaults and collect the id mapping."""
    import tools

    from drawio2vsdx.reader.parse import parse_file
    from drawio2vsdx.report import Report
    from drawio2vsdx.writer.package import WriteOptions, write_vsdx

    out_dir.mkdir(parents=True, exist_ok=True)
    doc = parse_file(source)
    ids: list[dict[str, int]] = []
    vsdx = out_dir / (name or source.name.split(".")[0] + ".vsdx")
    write_vsdx(doc, vsdx, WriteOptions(drawio=tools.drawio(), icons=icons), report=Report(), shape_ids=ids)
    nowrap = []
    for page, m in zip(doc.pages, ids):
        sel = set()
        for cid, vid in m.items():
            c = page.cells.get(cid)
            if c is not None and c.label and any(p.text.strip() for p in c.label) and c.style.get("whiteSpace") != "wrap":
                sel.add(vid)
        nowrap.append(sel)
    return Case(source, vsdx, ids, nowrap)


def check_data(res: dict, vsdx: Path) -> list[str]:
    """Visio reads back the Shape Data, hyperlinks and screen tips we wrote, unchanged."""
    probs = []
    for page, written, pdata in zip(res.get("pages") or [], written_pages(vsdx), written_page_data(vsdx), strict=False):
        if (page.get("data") or {}) != pdata:
            probs.append(f"page {page['index']}: page Shape Data {page.get('data')} != written {pdata}")
        got = {s["id"]: s for s in page["shapes"]}
        for sid, w in written.items():
            s = got.get(sid)
            if s is None:
                continue
            if (s.get("data") or {}) != w.data:
                probs.append(f"page {page['index']} shape {sid}: Shape Data {s.get('data')} != written {w.data}")
            if (s.get("links") or []) != w.links:
                probs.append(f"page {page['index']} shape {sid}: hyperlinks {s.get('links')} != written {w.links}")
            if (s.get("comment") or "") != w.comment:
                probs.append(f"page {page['index']} shape {sid}: screen tip {s.get('comment')!r} != written {w.comment!r}")
    return probs


CHECKS = {
    "opened": lambda r, c: check_opened(r),
    "unchanged": lambda r, c: check_unchanged(r, c.vsdx),
    "glue": lambda r, c: check_glue(r, c.vsdx),
    "drag": lambda r, c: check_drag(r),
    "text": check_text_fits,
    "data": lambda r, c: check_data(r, c.vsdx),
}


def run_checks(res: dict, case: Case) -> dict[str, list[str]]:
    out = {}
    for name, fn in CHECKS.items():
        if name != "opened" and not res.get("opened"):
            out[name] = ["skipped: file did not open"]
            continue
        try:
            out[name] = fn(res, case)
        except Exception as exc:  # noqa: BLE001 - reported, the other checks still run
            out[name] = [f"check crashed: {exc!r}"]
    return out
