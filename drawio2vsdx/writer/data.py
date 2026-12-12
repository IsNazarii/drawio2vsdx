"""Shape Data (``Property``), hyperlinks (``Hyperlink``) and screen tips (``Comment``).

Formats as Visio writes them (reference: ``tests/visio/refs/data.ps1``)::

    <Cell N='Comment' V='tooltip text'/>
    <Section N='Property'><Row N='ip'><Cell N='Value' V='10.0.0.1' U='STR'/>
        <Cell N='Label' V='ip label'/> ... </Row></Section>
    <Section N='Hyperlink'><Row N='Row_1'><Cell N='Description' V='…'/>
        <Cell N='Address' V='https://…'/><Cell N='SubAddress' V='Page name'/> ... </Row></Section>
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote

from lxml import etree

from .xmlutil import v

_ROW_NAME_BAD = re.compile(r"[^A-Za-z0-9_]")


@dataclass
class Link:
    address: str = ""  # URL or file
    sub_address: str = ""  # page (and shape) inside the document
    description: str = ""
    new_window: bool = False


def row_names(keys: list[str]) -> list[str]:
    """Visio row names (``Prop.<name>``): ASCII letters, digits and ``_``, unique, not
    starting with a digit. The original name is kept as the row's ``Label``."""
    out: list[str] = []
    used: set[str] = set()
    for i, key in enumerate(keys, 1):
        name = _ROW_NAME_BAD.sub("_", key).strip("_") or f"Row_{i}"
        if name[0].isdigit():
            name = "P" + name
        base, n = name, 2
        while name.lower() in used:  # Visio names are case-insensitive
            name = f"{base}_{n}"
            n += 1
        used.add(name.lower())
        out.append(name)
    return out


def _section_anchor(shape: etree._Element) -> etree._Element | None:
    """Data sections go before the shape's other sections (Visio's order) and always
    before Text/ForeignData/Shapes."""
    return next((ch for ch in shape if ch.tag in (v("Section"), v("Text"), v("ForeignData"), v("Shapes"), v("Data1"))), None)


def _insert(shape: etree._Element, el: etree._Element) -> None:
    anchor = _section_anchor(shape)
    if anchor is not None:
        anchor.addprevious(el)
    else:
        shape.append(el)


def _cell(row: etree._Element, name: str, value: str, unit: str | None = None) -> None:
    c = etree.SubElement(row, v("Cell"), N=name, V=value)
    if unit:
        c.set("U", unit)


def property_section(data: dict[str, str]) -> etree._Element:
    sec = etree.Element(v("Section"), N="Property")
    for name, (key, value) in zip(row_names(list(data)), data.items(), strict=True):
        row = etree.SubElement(sec, v("Row"), N=name)
        _cell(row, "Value", value, "STR")
        _cell(row, "Prompt", "")
        _cell(row, "Label", key)
        _cell(row, "Format", "")
        _cell(row, "SortKey", "")
        _cell(row, "Type", "0")  # string
        _cell(row, "Invisible", "0")
        _cell(row, "Verify", "0")
    return sec


def hyperlink_section(links: list[Link]) -> etree._Element:
    sec = etree.Element(v("Section"), N="Hyperlink")
    for i, link in enumerate(links, 1):
        row = etree.SubElement(sec, v("Row"), N=f"Row_{i}")
        _cell(row, "Description", link.description)
        _cell(row, "Address", link.address)
        _cell(row, "SubAddress", link.sub_address)
        _cell(row, "NewWindow", "1" if link.new_window else "0")
        _cell(row, "Default", "1" if i == 1 else "0")
        _cell(row, "Invisible", "0")
        _cell(row, "SortKey", "")
    return sec


def add_data(shape: etree._Element, data: dict[str, str], links: list[Link], tooltip: str | None) -> None:
    """Add a screen tip, Shape Data and hyperlinks to a shape (or page sheet)."""
    if tooltip:
        el = etree.Element(v("Cell"), N="Comment", V=tooltip)
        cells = [ch for ch in shape if ch.tag == v("Cell")]
        if cells:
            cells[-1].addnext(el)
        else:
            shape.insert(0, el)
    if data:
        _insert(shape, property_section(data))
    if links:
        _insert(shape, hyperlink_section(links))


def resolve_link(href: str, page_names: dict[str, str]) -> tuple[Link | None, str | None]:
    """draw.io link -> Visio hyperlink, or (None, reason it is not written).

    ``data:page/id,<diagram id>`` is a jump to another page; ``data:action/json,…`` are
    draw.io actions (show/hide layers, …) with no Visio equivalent.
    """
    href = href.strip()
    if not href:
        return None, None
    if href.startswith("data:page/id,"):
        pid = unquote(href[len("data:page/id,"):])
        name = page_names.get(pid)
        if name is None:
            return None, f"link to a page that is not in the output ({pid})"
        return Link(sub_address=name, description=name), None
    if href.startswith("data:action/json,"):
        return None, "draw.io action link (show/hide/select…) has no Visio equivalent"
    if href.startswith("data:"):
        return None, "link with embedded data"
    return Link(address=href, description=href), None
