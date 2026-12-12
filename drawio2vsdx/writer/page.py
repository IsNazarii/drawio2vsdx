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
PAGE_MARGIN_PX = 20.0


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


def build_page_sheet(
    template_sheet: etree._Element | None,
    layout: PageLayout,
    layers: list[tuple[str, bool, bool]] | None = None,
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
