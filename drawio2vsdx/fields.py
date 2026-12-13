"""Date/time placeholders (``%date%``, ``%time%``, ``%timestamp%``, ``%date{mask}%``) as
Visio text fields showing the current date (``NOW()``), as draw.io shows the viewing time.

A field travels through the label as ``FIELD_START + spec + FIELD_END`` (Unicode private
use characters): ``spec`` is ``#n`` for Visio's built-in format ``FIELDPICTURE(n)`` or a
Visio format picture. The writer turns it into ``<fld>`` and a ``Field`` section row.
"""

from __future__ import annotations

import datetime as _dt
import re

FIELD_START = ""
FIELD_END = ""
FIELD_RE = re.compile(f"{FIELD_START}([^{FIELD_END}]*){FIELD_END}")

# draw.io (Graph.getGlobalVariable) -> Visio built-in formats, as Visio writes them
# (reference: tests/visio/refs/fields.ps1): (FIELDPICTURE code, Format cell value)
BUILTIN = {
    "date": (20, "ddddd"),  # toLocaleDateString -> short date of the Windows locale
    "time": (30, "T"),  # toLocaleTimeString -> time of the Windows locale
    "timestamp": (0, "esc(0)"),  # toLocaleString -> general date and time
}
_BUILTIN_BY_CODE = {code: value for code, value in BUILTIN.values()}

# Graph.formatDate named masks
_MASKS = {
    "default": "ddd mmm dd yyyy HH:MM:ss",
    "shortDate": "m/d/yy",
    "mediumDate": "mmm d, yyyy",
    "longDate": "mmmm d, yyyy",
    "fullDate": "dddd, mmmm d, yyyy",
    "shortTime": "h:MM TT",
    "mediumTime": "h:MM:ss TT",
    "longTime": "h:MM:ss TT Z",
    "isoDate": "yyyy-mm-dd",
    "isoTime": "HH:MM:ss",
    "isoDateTime": "yyyy-mm-dd'T'HH:MM:ss",
    "isoUtcDateTime": "UTC:yyyy-mm-dd'T'HH:MM:ss'Z'",
}
_TOKEN = re.compile(r"d{1,4}|m{1,4}|yy(?:yy)?|([HhMsTt])\1?|[LloSZ]|\"[^\"]*\"|'[^']*'")
# draw.io token -> Visio picture token (draw.io: m = month, M = minutes; Visio: the other way)
_MAP = {
    "d": "d", "dd": "dd", "ddd": "ddd", "dddd": "dddd",
    "m": "M", "mm": "MM", "mmm": "MMM", "mmmm": "MMMM",
    "yy": "yy", "yyyy": "yyyy",
    "h": "h", "hh": "hh", "H": "H", "HH": "HH",
    "M": "m", "MM": "mm", "s": "s", "ss": "ss",
    "t": "t", "tt": "tt", "T": "t", "TT": "tt",
}  # fmt: skip
_PLAIN = set(" -/:.,()")


def _literal(text: str) -> str:
    return "".join(c if c in _PLAIN else "\\" + c for c in text)


def visio_picture(mask: str) -> tuple[str, list[str]]:
    """Visio format picture for a draw.io ``%date{mask}%`` + notes on what is lost."""
    notes: list[str] = []
    mask = _MASKS.get(mask, mask) or _MASKS["default"]
    if mask.startswith("UTC:"):
        mask = mask[4:]
        notes.append("UTC date shown in local time")
    out, last = [], 0
    for m in _TOKEN.finditer(mask):
        out.append(_literal(mask[last : m.start()]))
        tok = m.group(0)
        if tok in _MAP:
            out.append(_MAP[tok])
        elif tok[0] in "\"'":
            out.append(_literal(tok[1:-1]))
        else:
            notes.append(f"date format token '{tok}' has no Visio equivalent: left out")
        last = m.end()
    out.append(_literal(mask[last:]))
    return "".join(out), notes


def field_marker(name: str) -> tuple[str, list[str]] | None:
    """Marker for placeholder ``name`` (date, time, timestamp, date{mask}), or None."""
    if name in BUILTIN:
        return f"{FIELD_START}#{BUILTIN[name][0]}{FIELD_END}", []
    if name.startswith("date{") and name.endswith("}"):
        pic, notes = visio_picture(name[5:-1])
        return f"{FIELD_START}{pic}{FIELD_END}", notes
    return None


def field_format(spec: str) -> tuple[str, str | None]:
    """(Format cell value, Format cell formula) of a field spec."""
    if spec.startswith("#") and spec[1:].isdigit():
        code = int(spec[1:])
        return _BUILTIN_BY_CODE.get(code, "esc(0)"), f"FIELDPICTURE({code})"
    return spec, None


def sample(spec: str, now: _dt.datetime | None = None) -> str:
    """The text a field shows now (US English, as a stand-in for the Windows locale)."""
    now = now or _dt.datetime.now()
    if spec.startswith("#"):
        code = spec[1:]
        if code == "20":
            return f"{now.month}/{now.day}/{now.year}"
        if code == "30":
            return now.strftime("%I:%M:%S %p").lstrip("0")
        return f"{now.month}/{now.day}/{now.year} " + now.strftime("%I:%M:%S %p").lstrip("0")
    return _format_picture(spec, now)


_PIC = re.compile(r"\\.|d{1,4}|M{1,4}|y{4}|yy|HH?|hh?|mm?|ss?|tt?|.", re.DOTALL)


def _format_picture(pic: str, now: _dt.datetime) -> str:
    out = []
    for tok in _PIC.findall(pic):
        if tok.startswith("\\"):
            out.append(tok[1:])
        elif tok[0] == "d":
            out.append({1: str(now.day), 2: f"{now.day:02}", 3: now.strftime("%a"), 4: now.strftime("%A")}[len(tok)])
        elif tok[0] == "M":
            out.append({1: str(now.month), 2: f"{now.month:02}", 3: now.strftime("%b"), 4: now.strftime("%B")}[len(tok)])
        elif tok[0] == "y":
            out.append(str(now.year) if len(tok) == 4 else f"{now.year % 100:02}")
        elif tok[0] == "H":
            out.append(f"{now.hour:02}" if len(tok) == 2 else str(now.hour))
        elif tok[0] == "h":
            h = now.hour % 12 or 12
            out.append(f"{h:02}" if len(tok) == 2 else str(h))
        elif tok[0] == "m":
            out.append(f"{now.minute:02}" if len(tok) == 2 else str(now.minute))
        elif tok[0] == "s":
            out.append(f"{now.second:02}" if len(tok) == 2 else str(now.second))
        elif tok[0] == "t":
            ampm = "AM" if now.hour < 12 else "PM"
            out.append(ampm if len(tok) == 2 else ampm[0])
        else:
            out.append(tok)
    return "".join(out)


def expand(text: str, now: _dt.datetime | None = None) -> str:
    """``text`` with every field marker replaced by the text it shows now."""
    if FIELD_START not in text:
        return text
    return FIELD_RE.sub(lambda m: sample(m.group(1), now), text)
