"""Shapes without native Visio geometry (stencils such as ``mxgraph.cisco19.*``, images)
rendered to PNG by draw.io Desktop and embedded as images (brief §6.4, stage 4).

* One draw.io run per document: every unique icon is placed on one page in a grid with a
  magenta marker in two corners; the PNG of the page (``-s scale -t --border 0``) is cut
  into icons. The markers calibrate the pixel mapping, so draw.io's sub-pixel offsets and
  the extra border pixel do not matter.
* Cache: key = hash(style without text keys, rotation and flips, size, scale); files are
  kept in the user cache folder and reused by later conversions.
* ``data:image/png|jpeg`` images are embedded as they are, without draw.io.

The label is not part of the picture: the Visio shape keeps it as editable text.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import io
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import quoteattr

from lxml import etree

from .reader.style import STYLE_NAMES, get_float, is_true
from .vector import VectorIcon

log = logging.getLogger(__name__)

# style keys that only affect the label (the label stays Visio text) or the placement that
# Visio applies itself (Angle, FlipX/FlipY)
TEXT_KEYS = {
    "fontColor", "fontFamily", "fontSize", "fontStyle", "align", "verticalAlign", "labelPosition",
    "verticalLabelPosition", "labelBackgroundColor", "labelBorderColor", "labelPadding", "spacing",
    "spacingTop", "spacingLeft", "spacingBottom", "spacingRight", "whiteSpace", "html", "overflow",
    "textOpacity", "textDirection", "horizontal", "noLabel", "rotation", "flipH", "flipV",
    "textShadow", "fontSource", "autosize", "resizable", "movable", "editable", "deletable",
    "connectable", "pointerEvents", "points", "portConstraint", "aspect", "container", "collapsible",
    "locked", "metaEdit", "tooltip", "link", "placeholders",
}
MARKER = "#FF00FF"
CELL_GAP = 12.0  # px between grid cells (room for strokes and shadows)
VERSION = "1"  # bump to invalidate caches when rendering changes
# Memory bounds for draw.io and Pillow: pixels of one rendered sheet, and of one icon (big
# icons, e.g. a background image of a whole page, are drawn at a lower resolution).
MAX_SHEET_PX = 16_000_000
MAX_ICON_PX = 8_000_000


@dataclass
class Icon:
    """A rendered picture. ``pad`` px of the picture lie outside the shape on every side."""

    data: bytes
    ext: str  # png | jpeg
    width_px: int
    height_px: int
    pad: float = 0.0  # draw.io px
    rendered: bool = True  # False: the file's own picture, embedded as it is

    @property
    def key(self) -> str:
        return hashlib.sha256(self.data).hexdigest()[:20]


@dataclass
class IconRequest:
    style: str  # draw.io style string to render (no label keys)
    width: float
    height: float
    pad: float

    def key(self, scale: float, kind: str = "png") -> str:
        raw = f"{VERSION}|{self.style}|{self.width:.3f}|{self.height:.3f}|{scale:g}|{self.pad:g}"
        if kind != "png":
            raw += "|" + kind
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def render_style(raw: dict[str, str]) -> str:
    """Style string for the icon picture: the file's own keys minus the label/placement keys."""
    parts = [n for n in raw.get(STYLE_NAMES, "").split(";") if n]
    parts += [f"{k}={v}" for k, v in raw.items() if k != STYLE_NAMES and k not in TEXT_KEYS]
    parts.append("noLabel=1")
    return ";".join(parts) + ";"


def picture_pad(style: dict[str, str]) -> float:
    """Room (px) around the shape for its stroke and shadow, as drawn by draw.io."""
    pad = math.ceil(get_float(style, "strokeWidth", 1) / 2) + 1
    if is_true(style, "shadow"):
        pad += 4
    return float(pad)


def data_image(style: dict[str, str]) -> Icon | None:
    """``image=data:image/png;base64,...`` (or jpeg) embedded without rendering."""
    img = style.get("image", "")
    if not img.startswith("data:image/"):
        return None
    head, _, body = img.partition(",")
    mime = head[5:].split(";")[0]
    ext = {"image/png": "png", "image/jpeg": "jpeg", "image/jpg": "jpeg"}.get(mime)
    # draw.io writes "data:image/png,<base64>" (';' separates style keys), so base64 is implied
    if ext is None:
        return None
    try:
        data = base64.b64decode(body.replace(" ", "+"), validate=False)
        from PIL import Image

        with Image.open(io.BytesIO(data)) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001 - a broken image falls back to rendering
        return None
    return Icon(data, ext, w, h, rendered=False)


def find_drawio(explicit: str | Path | None = None) -> Path | None:
    """draw.io Desktop: explicit path, ``DRAWIO_PATH``, PATH, then the usual install places."""
    cands: list[str | Path | None] = [explicit, os.environ.get("DRAWIO_PATH"), "drawio", "draw.io"]
    if sys.platform == "win32":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base:
                cands += [Path(base) / "draw.io" / "draw.io.exe", Path(base) / "Programs" / "draw.io" / "draw.io.exe"]
    elif sys.platform == "darwin":
        cands.append("/Applications/draw.io.app/Contents/MacOS/draw.io")
    else:
        cands += ["/opt/drawio/drawio", "/usr/bin/drawio", "/snap/bin/drawio", Path.home() / "Applications" / "drawio.AppImage"]
    for c in cands:
        if not c:
            continue
        p = Path(c)
        if p.is_file():
            return p
        w = shutil.which(str(c))
        if w:
            return Path(w)
    return None


def default_cache_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "drawio2vsdx" / "icons"


def _cache_put(path: Path, data: bytes) -> None:
    """Write a cache entry atomically: other processes sharing the cache folder never read
    a half-written file. A cache that cannot be written is not an error."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        os.replace(tmp, path)
    except OSError as exc:
        log.debug("icon cache not writable: %s", exc)
        with contextlib.suppress(OSError):
            tmp.unlink(missing_ok=True)


class RenderError(Exception):
    pass


@dataclass
class IconRenderer:
    drawio: Path | None
    cache_dir: Path | None = None
    scale: float = 3.0
    timeout: float = 300.0
    runs: int = field(default=0, init=False)  # draw.io launches (tests)

    def render(self, requests: list[IconRequest]) -> dict[str, Icon]:
        """Icons by request key; requests that fail are missing from the result."""
        out: dict[str, Icon] = {}
        todo: dict[str, IconRequest] = {}
        for r in requests:
            k = r.key(self.scale)
            if k in out or k in todo:
                continue
            cached = self._cached(k, r)
            if cached is not None:
                out[k] = cached
            else:
                todo[k] = r
        if todo:
            if self.drawio is None:
                raise RenderError("draw.io Desktop not found (install it or pass --drawio PATH)")
            for k, icon in self._render_batch(todo).items():
                out[k] = icon
                if self.cache_dir is not None:
                    _cache_put(self.cache_dir / f"{k}.png", icon.data)
        return out

    def _cached(self, k: str, r: IconRequest) -> Icon | None:
        if self.cache_dir is None:
            return None
        p = self.cache_dir / f"{k}.png"
        if not p.is_file():
            return None
        data = p.read_bytes()
        from PIL import Image

        try:
            with Image.open(io.BytesIO(data)) as im:
                w, h = im.size
        except OSError:
            return None
        return Icon(data, "png", w, h, r.pad)

    def render_vectors(self, requests: list[IconRequest]) -> dict[str, VectorIcon]:
        """``--icons vector``: draw.io's SVG drawing of each icon, as Visio-ready parts.
        Requests whose drawing cannot become geometry (images, text) are missing."""
        from .vector import NotVector, icon_from_svg

        out: dict[str, VectorIcon] = {}
        frags: dict[str, str] = {}
        todo: dict[str, IconRequest] = {}
        for r in requests:
            k = r.key(1, "svg")
            if k in frags or k in todo:
                continue
            p = self.cache_dir / f"{k}.svg" if self.cache_dir is not None else None
            if p is not None and p.is_file():
                frags[k] = p.read_text(encoding="utf-8")
            else:
                todo[k] = r
        if todo:
            if self.drawio is None:
                raise RenderError("draw.io Desktop not found (install it or pass --drawio PATH)")
            for k, frag in self._render_svg(todo).items():
                frags[k] = frag
                if self.cache_dir is not None:
                    _cache_put(self.cache_dir / f"{k}.svg", frag.encode("utf-8"))
        sizes = {r.key(1, "svg"): r for r in requests}
        for k, frag in frags.items():
            r = sizes[k]
            try:
                out[k] = icon_from_svg(frag, r.width, r.height)
            except (NotVector, etree.XMLSyntaxError, ValueError, IndexError, StopIteration) as exc:
                log.debug("icon not vector: %s", exc)
        return out

    def _layout(self, items: list[tuple[str, IconRequest]]) -> tuple[dict[str, tuple[float, float]], float, float, str]:
        """Grid page with every icon (rows of roughly equal width) and the two markers."""
        total = sum((r.width + 2 * r.pad + CELL_GAP) * (r.height + 2 * r.pad + CELL_GAP) for _, r in items)
        row_w = max(max(r.width + 2 * r.pad for _, r in items) + 2 * CELL_GAP, math.sqrt(total) * 1.2)
        x = y = CELL_GAP
        row_h = 0.0
        place: dict[str, tuple[float, float]] = {}
        for k, r in items:
            cw, ch = r.width + 2 * r.pad, r.height + 2 * r.pad
            if x + cw > row_w and x > CELL_GAP:
                x, y = CELL_GAP, y + row_h + CELL_GAP
                row_h = 0.0
            place[k] = (x + r.pad, y + r.pad)  # shape origin
            x += cw + CELL_GAP
            row_h = max(row_h, ch)
        page_w = max(row_w, max(place[k][0] + r.width + r.pad for k, r in items)) + CELL_GAP
        page_h = y + row_h + CELL_GAP
        cells = [
            _vertex("m0", f"fillColor={MARKER};strokeColor=none;", 0, 0, 1, 1),
            _vertex("m1", f"fillColor={MARKER};strokeColor=none;", page_w - 1, page_h - 1, 1, 1),
        ]
        for i, (k, r) in enumerate(items):
            px, py = place[k]
            cells.append(_vertex(f"i{i}", r.style, px, py, r.width, r.height))
        xml = (
            '<mxfile><diagram id="icons" name="icons"><mxGraphModel><root><mxCell id="0"/><mxCell id="1" parent="0"/>'
            + "".join(cells)
            + "</root></mxGraphModel></diagram></mxfile>"
        )
        return place, page_w, page_h, xml

    def _render_svg(self, todo: dict[str, IconRequest]) -> dict[str, str]:
        from .vector import split_svg

        items = list(todo.items())
        place, _, _, xml = self._layout(items)
        with tempfile.TemporaryDirectory(prefix="d2v-") as tmp:
            src = Path(tmp) / "icons.drawio"
            svg = Path(tmp) / "icons.svg"
            src.write_text(xml, encoding="utf-8")
            self._run(src, svg, "svg")
            data = svg.read_bytes()
        # the marker at (0, 0) makes SVG coordinates equal draw.io coordinates
        frags = split_svg(data, {f"i{i}": place[k] for i, (k, _) in enumerate(items)})
        return {k: frags[f"i{i}"] for i, (k, _) in enumerate(items) if f"i{i}" in frags}

    def _render_batch(self, todo: dict[str, IconRequest]) -> dict[str, Icon]:
        """Sheets of at most MAX_SHEET_PX pixels; an icon above MAX_ICON_PX gets a sheet of
        its own at a lower scale (draw.io and Pillow memory stay bounded)."""
        out: dict[str, Icon] = {}
        batch: dict[str, IconRequest] = {}
        area = 0.0
        for k, r in todo.items():
            px = (r.width + 2 * r.pad + CELL_GAP) * (r.height + 2 * r.pad + CELL_GAP) * self.scale**2
            if px > MAX_ICON_PX:
                out.update(self._render_sheet({k: r}, self.scale * math.sqrt(MAX_ICON_PX / px)))
                continue
            if batch and area + px > MAX_SHEET_PX:
                out.update(self._render_sheet(batch, self.scale))
                batch, area = {}, 0.0
            batch[k] = r
            area += px
        if batch:
            out.update(self._render_sheet(batch, self.scale))
        return out

    def _render_sheet(self, todo: dict[str, IconRequest], scale: float) -> dict[str, Icon]:
        from PIL import Image

        items = list(todo.items())
        place, page_w, page_h, xml = self._layout(items)
        with tempfile.TemporaryDirectory(prefix="d2v-") as tmp:
            src = Path(tmp) / "icons.drawio"
            png = Path(tmp) / "icons.png"
            src.write_text(xml, encoding="utf-8")
            self._run(src, png, scale=scale)
            with Image.open(png) as im:
                sheet = im.convert("RGBA")
        ox, oy, sx, sy = _calibrate(sheet, page_w, page_h)
        out: dict[str, Icon] = {}
        for k, r in items:
            px, py = place[k]
            box = (
                round(ox + (px - r.pad) * sx),
                round(oy + (py - r.pad) * sy),
                round(ox + (px + r.width + r.pad) * sx),
                round(oy + (py + r.height + r.pad) * sy),
            )
            crop = sheet.crop(box)
            buf = io.BytesIO()
            crop.save(buf, "PNG", optimize=True)
            out[k] = Icon(buf.getvalue(), "png", crop.width, crop.height, r.pad)
        return out

    def _run(self, src: Path, png: Path, fmt: str = "png", scale: float | None = None) -> None:
        if fmt == "png":
            s = f"{(scale or self.scale):.4g}"
            cmd = [str(self.drawio), "--no-sandbox", "-x", "-f", "png", "-s", s, "-t", "--border", "0", "-o", str(png), str(src)]
        else:
            cmd = [str(self.drawio), "--no-sandbox", "-x", "-f", "svg", "--border", "0", "-o", str(png), str(src)]
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY") and shutil.which("xvfb-run"):
            cmd = ["xvfb-run", "-a", *cmd]
        self.runs += 1
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=self.timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RenderError(f"draw.io did not run: {exc}") from exc
        if not png.is_file():
            raise RenderError(f"draw.io export failed ({res.returncode}): {(res.stderr or res.stdout)[-500:]}")


def _vertex(cid: str, style: str, x: float, y: float, w: float, h: float) -> str:
    return (
        f'<mxCell id="{cid}" value="" style={quoteattr(style)} vertex="1" parent="1">'
        f'<mxGeometry x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" as="geometry"/></mxCell>'
    )


def _calibrate(sheet, page_w: float, page_h: float) -> tuple[float, float, float, float]:
    """Pixel mapping (offset x, offset y, scale x, scale y) from the two corner markers."""
    w, h = sheet.size
    q = max(4, min(w, h) // 8)

    def corner(x0: int, y0: int) -> tuple[float, float]:
        region = sheet.crop((x0, y0, x0 + q, y0 + q))
        px = region.load()
        hits = [
            (x, y)
            for y in range(region.height)
            for x in range(region.width)
            if px[x, y][0] > 200 and px[x, y][1] < 80 and px[x, y][2] > 200 and px[x, y][3] > 20
        ]
        if not hits:
            raise RenderError("draw.io picture has no calibration marker")
        return float(x0 + min(x for x, _ in hits)), float(y0 + min(y for _, y in hits))

    x0, y0 = corner(0, 0)
    x1, y1 = corner(w - q, h - q)
    return x0, y0, (x1 - x0) / (page_w - 1), (y1 - y0) / (page_h - 1)
