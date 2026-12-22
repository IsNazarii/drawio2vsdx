"""Command line interface."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from ._console import utf8_stdio
from .convert import ConversionError, ConvertOptions, convert
from .reader.decode import DecodeError
from .report import Level, Report, group
from .writer.package import WriteOptions
from .writer.page import DEFAULT_SCALE, PAPERS

log = logging.getLogger("drawio2vsdx")

INPUT_SUFFIXES = (".drawio", ".dio", ".drawio.xml", ".drawio.svg", ".drawio.png")
EXIT_OK, EXIT_ERROR, EXIT_WARNINGS = 0, 1, 2


def _stem(path: Path) -> str:
    name = path.name
    for suffix in (".drawio.svg", ".drawio.png", ".drawio.xml", ".drawio", ".dio", ".xml", ".svg", ".png"):
        if name.lower().endswith(suffix):
            return name[: -len(suffix)]
    return path.stem


def _collect_inputs(src: Path, recursive: bool) -> list[Path]:
    if src.is_file():
        return [src]
    if src.is_dir():
        it = src.rglob("*") if recursive else src.glob("*")
        return sorted(p for p in it if p.is_file() and p.name.lower().endswith(INPUT_SUFFIXES))
    raise FileNotFoundError(f"input not found: {src}")


def _output_for(src: Path, root: Path, out: Path | None, many: bool) -> Path:
    name = _stem(src) + ".vsdx"
    if out is None:
        return src.with_name(name)
    if many or out.is_dir() or out.suffix.lower() != ".vsdx":
        rel = src.parent.relative_to(root) if root.is_dir() else Path()
        return out / rel / name
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="drawio2vsdx", description="Convert draw.io diagrams to Visio .vsdx")
    p.add_argument(
        "input", type=Path, nargs="+", help=".drawio/.xml/.drawio.svg/.drawio.png files or folders (Explorer's Send To passes several)"
    )
    p.add_argument("-o", "--output", type=Path, help=".vsdx file or output folder")
    p.add_argument("-r", "--recursive", action="store_true", help="process folders recursively")
    p.add_argument("--pages", default="all", help="all | 1,3 | 2-4 | page name (default: all)")
    p.add_argument("--scale", type=float, default=DEFAULT_SCALE, help=f"pixels per inch (default {DEFAULT_SCALE:g})")
    p.add_argument("--page-size", action="store_true", help="use draw.io pageWidth/pageHeight instead of content bounds")
    p.add_argument(
        "--paper",
        choices=tuple(PAPERS),
        type=str.lower,
        default="auto",
        help="sheet each page is printed on, shrunk to fit (default: auto = A4, or A3 when A4 would shrink it below 75%%)",
    )
    p.add_argument(
        "--reroute",
        choices=("never", "asneeded", "freely"),
        default="never",
        help="how Visio may reroute connectors later (default: never; the draw.io route is kept)",
    )
    p.add_argument(
        "--icons",
        choices=("image", "vector", "placeholder"),
        default="vector",
        help="shapes without a native Visio shape (stencils, images): editable Visio shapes from draw.io's drawing "
        "(vector, default; a picture where that is not possible), a picture drawn by draw.io (image), or a dashed placeholder",
    )
    p.add_argument("--drawio", type=Path, help="path to draw.io Desktop (default: DRAWIO_PATH, PATH, usual install places)")
    p.add_argument("--icon-cache", type=Path, help="folder for rendered icon pictures (default: user cache folder)")
    p.add_argument("--no-icon-cache", action="store_true", help="always render icons again")
    p.add_argument("--dpi", type=float, default=288, help="icon picture resolution (default 288: sharp when zoomed to 300%%)")
    p.add_argument("--fetch-images", action="store_true", help="let draw.io download http(s) images (default: placeholder)")
    p.add_argument("--template", type=Path, help="blank .vsdx saved by Visio to use as package template")
    p.add_argument("--report", type=Path, help="write a report (.json or .md) of simplified/lost elements")
    p.add_argument("--strict", action="store_true", help="fail on unsupported elements instead of warning")
    p.add_argument("--strict-warnings", action="store_true", help="exit with code 2 if anything was simplified")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    utf8_stdio()
    args = build_parser().parse_args(argv)
    level = logging.WARNING if args.quiet else logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(level=level, format="%(message)s")

    report = Report()
    jobs: list[tuple[Path, Path]] = []  # (input file, the argument it came from)
    for arg in args.input:
        try:
            found = _collect_inputs(arg, args.recursive)
        except FileNotFoundError as exc:
            log.error("error: %s", exc)
            return EXIT_ERROR
        if not found and arg.is_dir():
            log.error("error: no draw.io files found in %s", arg)
        jobs += [(f, arg) for f in found]
    if not jobs:
        if not any(a.is_dir() for a in args.input):
            log.error("error: no draw.io files given")
        return EXIT_ERROR
    many = len(jobs) > 1 or any(a.is_dir() for a in args.input)
    if args.output is not None and many and args.output.suffix.lower() == ".vsdx":
        log.error("error: several inputs need an output folder, not %s", args.output)
        return EXIT_ERROR

    options = ConvertOptions(
        pages=args.pages,
        write=WriteOptions(
            scale=args.scale,
            use_page_size=args.page_size,
            paper=args.paper,
            template=args.template,
            reroute=args.reroute,
            icons=args.icons,
            drawio=args.drawio,
            icon_cache=args.icon_cache,
            use_icon_cache=not args.no_icon_cache,
            icon_scale=max(args.dpi, 24) / 96,  # draw.io pixel = 1/96 inch at 100 %
            fetch_images=args.fetch_images,
        ),
    )
    failed = 0
    used: dict[Path, Path] = {}
    for src, root in jobs:
        dst = _output_for(src, root, args.output, many=many)
        report.file = str(src)
        key = dst.resolve()
        if key in used:
            report.add(Level.ERROR, "output-collision", f"{dst} is also the output of {used[key]}")
            log.error("error: %s: output %s already written for %s", src, dst, used[key])
            failed += 1
            continue
        used[key] = src
        before = len(report.entries)
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            convert(src, dst, options, report)
        except (DecodeError, ConversionError) as exc:
            report.add(Level.ERROR, "input", str(exc))
            log.error("error: %s: %s", src, exc)
            failed += 1
            continue
        except PermissionError:
            report.add(Level.ERROR, "output-locked", f"cannot write {dst}")
            log.error("error: cannot write %s - is it open in Visio or another program?", dst)
            failed += 1
            continue
        new = report.entries[before:]
        if args.strict and any(e.level == Level.UNSUPPORTED for e in new):
            dst.unlink(missing_ok=True)
            log.error("error: %s: unsupported elements (--strict); see report", src)
            failed += 1
            continue
        log.info("%s -> %s", src, dst)
        if args.verbose:
            for e in new:
                log.log(logging.WARNING if e.level != Level.INFO else logging.DEBUG, "  %s [%s] %s%s%s", e.level.value, e.code,
                        f"page '{e.page}' " if e.page else "", f"cell {e.cell}: " if e.cell else "", e.message)
        else:
            for g in group(new):
                if g.level == Level.INFO:
                    continue
                cells = g.cells
                where = ""
                if cells:
                    where = f" (cell{'s' if len(cells) > 1 else ''} {', '.join(cells[:3])}{', …' if len(cells) > 3 else ''})"
                count = f"{len(g.entries)}× " if len(g.entries) > 1 else ""
                log.warning("  %s [%s] %s%s%s", g.level.value, g.code, count, g.message, where)

    if args.report:
        report.write(args.report)
    if failed:
        return EXIT_ERROR
    if args.strict_warnings and report.has_warnings:
        return EXIT_WARNINGS
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
