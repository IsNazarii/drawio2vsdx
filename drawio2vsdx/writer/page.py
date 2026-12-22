"""Page geometry: draw.io pixels -> Visio inches, and the ``PageSheet``.

Shapes are written by :mod:`.content`.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass

from lxml import etree

from ..ir import Page, Rect
from .xmlutil import NSMAP, cell, set_cell, v

DEFAULT_SCALE = 40 * 2.54  # px per inch; mxVsdxUtils (importer) and VsdxExport.CONVERSION_FACTOR
PAGE_MARGIN_PX = 50.0  # ~0.5 in: wider than the template's 0.25 in print margins

# Print setup (D-059): Visio PaperKind -> portrait size in inches
PAPER_A4, PAPER_A3 = 9, 8
PAPER_SIZES = {PAPER_A4: (8.27, 11.69), PAPER_A3: (11.69, 16.54)}
PRINT_MARGIN_IN = 0.25  # Visio's default PageLeftMargin etc.
MIN_A4_SCALE = 0.75  # shrunk further than this, small labels are hard to read: use A3
MIN_READABLE_SCALE = 0.5  # shrunk further than this, the report warns
PAPERS = {"a4": (PAPER_A4,), "a3": (PAPER_A3,), "auto": (PAPER_A4, PAPER_A3)}


@dataclass
class PageLayout:
    """Mapping from draw.io page pixels to Visio page inches."""

    scale: float  # px per inch
    origin_x: float  # draw.io x that maps to Visio x = 0
    origin_y: float  # draw.io y that maps to the top edge of the Visio page
    width_in: float
    height_in: float

    def x(self, px: float) -> float:
        return (px - self.origin_x) / self.scale

    def y(self, py: float) -> float:
        # draw.io Y grows down from the top; Visio Y grows up from the bottom.
        return self.height_in - (py - self.origin_y) / self.scale

    def length(self, px: float) -> float:
        return px / self.scale


def compute_layout(page: Page, scale: float = DEFAULT_SCALE, use_page_size: bool = False, extra: list[Rect] | None = None) -> PageLayout:
    """``extra``: areas the IR does not know about (computed edge routes and labels)."""
    bounds = page.content_bounds()
    for r in extra or []:
        bounds = r if bounds is None else bounds.union(r)
    if use_page_size or bounds is None:
        box = Rect(0, 0, page.page_width, page.page_height)
        if bounds is not None:
            box = box.union(bounds)
    else:
        m = PAGE_MARGIN_PX
        box = Rect(bounds.x - m, bounds.y - m, bounds.width + 2 * m, bounds.height + 2 * m)
    return PageLayout(
        scale=scale,
        origin_x=box.x,
        origin_y=box.y,
        width_in=max(box.width, 1.0) / scale,
        height_in=max(box.height, 1.0) / scale,
    )


def print_setup(width_in: float, height_in: float, paper: str = "auto") -> tuple[int, bool, float]:
    """(PaperKind, landscape, scale) that put the whole drawing on one sheet; scale <= 1.

    ``paper``: ``a4``, ``a3``, or ``auto`` (A4, or A3 if A4 needs less than MIN_A4_SCALE)."""
    if paper not in PAPERS:
        raise ValueError(f"paper must be one of {', '.join(PAPERS)}, not {paper!r}")
    landscape = width_in > height_in

    def fit(kind: int) -> float:
        pw, ph = PAPER_SIZES[kind]
        if landscape:
            pw, ph = ph, pw
        return min(1.0, (pw - 2 * PRINT_MARGIN_IN) / width_in, (ph - 2 * PRINT_MARGIN_IN) / height_in)

    first, last = PAPERS[paper][0], PAPERS[paper][-1]
    kind = first if fit(first) >= MIN_A4_SCALE else last
    return kind, landscape, fit(kind)


def build_page_sheet(
    template_sheet: etree._Element | None,
    layout: PageLayout,
    layers: list[tuple[str, bool, bool]] | None = None,
    paper: str = "auto",
) -> etree._Element:
    """``layers``: (name, visible, locked) per Visio layer, in index order (``LayerMember``)."""
    sheet = deepcopy(template_sheet) if template_sheet is not None else etree.Element(v("PageSheet"), nsmap=NSMAP)
    for sec in list(sheet.iterchildren(v("Section"))):
        if sec.get("N") == "Layer":
            sheet.remove(sec)
    set_cell(sheet, "PageWidth", layout.width_in)
    set_cell(sheet, "PageHeight", layout.height_in)
    # 3 = visCustom: keep our page size; 0 (same as printer, Visio's default) would let Visio resize it.
    set_cell(sheet, "DrawingSizeType", 3)
    # 1:1 drawing scale; the template's units (e.g. MM from a metric Visio) are kept.
    scales = {c.get("N"): c for c in sheet.iterchildren(v("Cell")) if c.get("N") in ("PageScale", "DrawingScale")}
    if len(scales) != 2 or scales["PageScale"].get("V") != scales["DrawingScale"].get("V"):
        set_cell(sheet, "PageScale", 1, "IN_F")
        set_cell(sheet, "DrawingScale", 1, "IN_F")
    kind, landscape, print_scale = print_setup(layout.width_in, layout.height_in, paper)
    set_cell(sheet, "PaperKind", kind)
    set_cell(sheet, "PrintPageOrientation", 2 if landscape else 1)
    set_cell(sheet, "OnPage", int(print_scale < 1))  # 1 = fit to PagesX x PagesY sheets
    set_cell(sheet, "PagesX", 1)
    set_cell(sheet, "PagesY", 1)
    set_cell(sheet, "CenterX", 1)
    set_cell(sheet, "CenterY", 1)
    if layers:
        # as Visio writes it (Color 255 = shapes keep their own colours)
        sec = etree.SubElement(sheet, v("Section"), N="Layer")
        for ix, (name, visible, locked) in enumerate(layers):
            row = etree.SubElement(sec, v("Row"), IX=str(ix))
            for n, val in (
                ("Name", name), ("Color", 255), ("Status", 0), ("Visible", int(visible)), ("Print", int(visible)),
                ("Active", 0), ("Lock", int(locked)), ("Snap", 1), ("Glue", 1), ("NameUniv", name), ("ColorTrans", 0),
            ):
                cell(row, n, val)
    return sheet
