"""Convert draw.io diagrams to Microsoft Visio .vsdx files.

Public API (see docs/python-api.md)::

    from drawio2vsdx import convert, ConvertOptions, WriteOptions, Report

    report = convert("in.drawio", "out.vsdx")
"""

__version__ = "0.3.0"

from .convert import ConversionError, ConvertOptions, convert
from .icons import RenderError
from .reader.decode import DecodeError
from .report import Entry, Level, Report
from .writer.package import WriteOptions

__all__ = [
    "ConversionError",
    "ConvertOptions",
    "DecodeError",
    "Entry",
    "Level",
    "RenderError",
    "Report",
    "WriteOptions",
    "__version__",
    "convert",
]
