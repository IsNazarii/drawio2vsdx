"""Cell labels -> paragraphs of formatted text runs (IR :class:`TextParagraph`).

Plain labels (``html`` not set): ``\\n`` separates paragraphs, whitespace is kept.

HTML labels (``html=1``) are what draw.io's rich-text editor produces: ``b/i/u/s``,
``font`` (``color``/``face``/``size``), ``span``/``div``/``p`` with inline CSS
(``font-weight``, ``font-style``, ``text-decoration``, ``color``, ``font-size``,
``font-family``, ``text-align``), ``br``, lists, ``sup``/``sub``. Unknown tags keep their
text. Like mxText, a literal ``\\n`` in an HTML label is a line break; other whitespace
collapses the way a browser collapses it. ``&nbsp;`` survives as U+00A0.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from html.parser import HTMLParser

from ..ir import TextParagraph, TextRun
from .style import parse_color

_BLOCK_TAGS = {
    "div", "p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "pre", "table", "tr", "section", "article", "header", "footer",
}  # fmt: skip
_SKIP_TAGS = {"style", "script", "head", "title"}
# <font size="N"> -> CSS px (browser defaults)
_FONT_SIZE_ATTR = {1: 10.0, 2: 13.0, 3: 16.0, 4: 18.0, 5: 24.0, 6: 32.0, 7: 48.0}
_WS = re.compile(r"[ \t\r\f\v]+")


@dataclass
class _Fmt:
    bold: bool | None = None
    italic: bool | None = None
    underline: bool | None = None
    strike: bool | None = None
    color: str | None = None
    size: float | None = None
    font: str | None = None
    position: int = 0
    align: str | None = None
    skip: bool = False
    list_kind: str | None = None  # "ul" | "ol"
    list_index: int = 0


def _css(style: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for decl in style.split(";"):
        if ":" in decl:
            k, _, v = decl.partition(":")
            out[k.strip().lower()] = v.strip()
    return out


def _css_size(value: str, base: float | None) -> float | None:
    v = value.strip().lower().replace("!important", "").strip()
    m = re.fullmatch(r"([\d.]+)\s*(px|pt|em|rem|%)?", v)
    if not m:
        return None
    num = float(m.group(1))
    unit = m.group(2) or "px"
    if unit == "px":
        return num
    if unit == "pt":
        return num * 96.0 / 72.0
    ref = base if base is not None else 12.0
    if unit in ("em", "rem"):
        return num * ref
    return num / 100.0 * ref


def _font_family(value: str) -> str | None:
    first = value.split(",")[0].strip().strip("'\"").strip()
    return first or None


class _LabelParser(HTMLParser):
    def __init__(self, base_size: float):
        super().__init__(convert_charrefs=True)
        self.base_size = base_size
        self.stack: list[tuple[str, _Fmt]] = [("", _Fmt())]
        self.paragraphs: list[TextParagraph] = [TextParagraph()]
        self.space_pending = False  # collapsed whitespace waiting for the next word
        self.space_fmt: _Fmt | None = None
        self.row_cells = 0  # <td>/<th> seen in the current table row (tab separated)
        self.cell_br = False  # <br> inside a table cell: a break only if more text follows

    # -- helpers --
    @property
    def fmt(self) -> _Fmt:
        return self.stack[-1][1]

    @property
    def para(self) -> TextParagraph:
        return self.paragraphs[-1]

    def _new_paragraph(self, force: bool = False) -> None:
        if force or self.para.runs:
            self.paragraphs.append(TextParagraph(align=self.fmt.align))
        else:
            self.para.align = self.fmt.align
        self.space_pending = False

    def _emit(self, text: str, fmt: _Fmt | None = None) -> None:
        if not text:
            return
        f = fmt or self.fmt
        run = TextRun(text, f.bold, f.italic, f.underline, f.strike, f.color, f.size, f.font, f.position)
        runs = self.para.runs
        if runs and replace(runs[-1], text="") == replace(run, text=""):
            runs[-1].text += text
        else:
            runs.append(run)

    # -- HTMLParser API --
    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "br":
            if any(t in ("td", "th") for t, _ in self.stack):
                self.cell_br = True  # browsers drop a <br> at the end of a cell
            else:
                self._new_paragraph(force=True)
            return
        if tag in ("img", "hr", "input", "wbr"):
            return
        if tag == "tr":
            self.row_cells = 0
        elif tag in ("td", "th"):
            self.cell_br = False
            # cells of an HTML table in a label (ER tables): one tab between columns
            if self.row_cells:
                self._emit("\t")
                self.space_pending = False
            self.row_cells += 1
        f = replace(self.fmt)
        if tag in _SKIP_TAGS:
            f.skip = True
        if tag in ("b", "strong") or tag in ("h1", "h2", "h3", "h4", "h5", "h6", "th"):
            f.bold = True
        elif tag in ("i", "em", "cite", "var"):
            f.italic = True
        elif tag in ("u", "ins"):
            f.underline = True
        elif tag in ("s", "strike", "del"):
            f.strike = True
        elif tag == "sup":
            f.position = 1
        elif tag == "sub":
            f.position = 2
        elif tag == "font":
            if a.get("color"):
                f.color = parse_color(a["color"], f.color)
            if a.get("face"):
                f.font = _font_family(a["face"]) or f.font
            size = a.get("size", "").strip()
            if size.lstrip("+-").isdigit():
                n = 3 + int(size) if size[0] in "+-" else int(size)  # +N/-N are relative to 3
                f.size = _FONT_SIZE_ATTR[max(1, min(7, n))]
        elif tag in ("ul", "ol"):
            f.list_kind, f.list_index = tag, 0
        elif tag == "a" and "href" in a:
            # draw.io has no CSS of its own for links: the browser's blue, underlined
            f.color, f.underline = "#0000EE", True
        if a.get("align"):
            f.align = a["align"].lower()
        css = _css(a.get("style", ""))
        if css:
            w = css.get("font-weight", "").lower()
            if w in ("bold", "bolder") or (w.isdigit() and int(w) >= 600):
                f.bold = True
            elif w in ("normal", "lighter") or (w.isdigit() and int(w) < 600):
                f.bold = False
            st = css.get("font-style", "").lower()
            if st in ("italic", "oblique"):
                f.italic = True
            elif st == "normal":
                f.italic = False
            deco = (css.get("text-decoration", "") + " " + css.get("text-decoration-line", "")).lower()
            if "underline" in deco:
                f.underline = True
            if "line-through" in deco:
                f.strike = True
            if deco.strip() == "none":
                f.underline = f.strike = False
            if "color" in css:
                f.color = parse_color(css["color"], f.color)
            if "font-size" in css:
                f.size = _css_size(css["font-size"], f.size or self.base_size) or f.size
            if "font-family" in css:
                f.font = _font_family(css["font-family"]) or f.font
            if "text-align" in css:
                f.align = css["text-align"].lower()
            va = css.get("vertical-align", "").lower()
            if va == "super":
                f.position = 1
            elif va == "sub":
                f.position = 2
        if tag in _BLOCK_TAGS:
            self.stack.append((tag, f))
            self._new_paragraph()
            if tag == "li":
                parent = next((fm for t, fm in reversed(self.stack[:-1]) if t in ("ul", "ol")), None)
                if parent is not None and parent.list_kind == "ol":
                    parent.list_index += 1
                    self._emit(f"{parent.list_index}. ")
                else:
                    self.para.bullet = True
            return
        self.stack.append((tag, f))

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in ("td", "th"):
            self.cell_br = False
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        else:
            return
        if tag in _BLOCK_TAGS:
            self._new_paragraph()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() not in ("br", "img", "hr", "input", "wbr"):
            self.handle_endtag(tag)

    def handle_data(self, data):
        if self.fmt.skip:
            return
        parts = data.split("\n")  # mxText.replaceLinefeeds: \n is <br>
        for i, part in enumerate(parts):
            if i:
                self._new_paragraph(force=True)
            words = _WS.split(part)
            if self.cell_br and any(words):
                self.cell_br = False
                self._new_paragraph(force=True)
            for j, word in enumerate(words):
                if j and not self.space_pending:
                    # a browser draws the collapsed space in the format of the text it is in
                    self.space_pending, self.space_fmt = True, self.fmt
                if word:
                    if self.space_pending and self.para.runs:
                        self._emit(" ", self.space_fmt)
                    self.space_pending = False
                    self._emit(word)


def _strip(paragraphs: list[TextParagraph]) -> list[TextParagraph]:
    out = list(paragraphs)
    for p in out:
        while p.runs and not p.runs[-1].text.rstrip(" "):
            p.runs.pop()
        if p.runs:
            p.runs[-1].text = p.runs[-1].text.rstrip(" ")
        while p.runs and not p.runs[0].text.lstrip(" "):
            p.runs.pop(0)
        if p.runs:
            p.runs[0].text = p.runs[0].text.lstrip(" ")
    while out and not out[-1].runs:
        out.pop()
    while out and not out[0].runs:
        out.pop(0)
    return out


def parse_label(value: str | None, style: dict[str, str]) -> list[TextParagraph]:
    if not value:
        return []
    if style.get("html") != "1":
        return [TextParagraph(runs=[TextRun(line)] if line else []) for line in value.replace("\r\n", "\n").split("\n")]
    try:
        base = float(style.get("fontSize", "12"))
    except ValueError:
        base = 12.0
    parser = _LabelParser(base)
    parser.feed(value)
    parser.close()
    return _strip(parser.paragraphs)


def plain_text(paragraphs: list[TextParagraph]) -> str:
    return "\n".join(p.text for p in paragraphs)


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            href = dict(attrs).get("href")
            if href and href not in self.links:
                self.links.append(href)


def label_links(value: str | None, style: dict[str, str]) -> list[str]:
    """``href`` of ``<a>`` elements in an HTML label, in order, without repeats."""
    if not value or style.get("html") != "1" or "<a" not in value.lower():
        return []
    p = _LinkParser()
    p.feed(value)
    p.close()
    return p.links
