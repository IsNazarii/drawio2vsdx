# Python API

`drawio2vsdx` is also a library. Another Python program, such as a web service or a batch job, can convert diagrams without starting the command line tool.

- [Install as a dependency](#install-as-a-dependency)
- [Quick start](#quick-start)
- [`convert()`](#convert)
- [Options](#options)
- [The report](#the-report)
- [Errors](#errors)
- [Recipes](#recipes)
- [Running on a server](#running-on-a-server)
- [Calling the command line tool instead](#calling-the-command-line-tool-instead)
- [What is public](#what-is-public)

## Install as a dependency

Python 3.11 or newer. The only dependencies are `lxml` and `Pillow`, both installed from wheels, so nothing is compiled.

```
pip install https://github.com/IsNazarii/drawio2vsdx/releases/download/v0.3.0/drawio2vsdx-0.3.0-py3-none-any.whl
```

In `requirements.txt` or the `dependencies` of a `pyproject.toml`, the same release is pinned with:

```
drawio2vsdx @ https://github.com/IsNazarii/drawio2vsdx/releases/download/v0.3.0/drawio2vsdx-0.3.0-py3-none-any.whl
```

## Quick start

```python
from drawio2vsdx import convert

report = convert("network.drawio", "network.vsdx")
for entry in report.entries:
    print(entry.level.value, entry.code, entry.message)
```

With options:

```python
from drawio2vsdx import ConvertOptions, WriteOptions, convert

options = ConvertOptions(
    pages="1,Core",
    write=WriteOptions(icons="image", reroute="asneeded"),
)
report = convert("network.drawio", "network.vsdx", options)
```

## `convert()`

```python
convert(src, dst, options=None, report=None) -> Report
```

| argument | type | meaning |
|---|---|---|
| `src` | `str` or `Path` | the draw.io file: `.drawio`, `.xml`, `.drawio.svg`, `.drawio.png` (the format is detected from the content, not the name) |
| `dst` | `str`, `Path` or a binary file object | where the `.vsdx` goes; a file object (`io.BytesIO`, an open file, a temporary file) receives the bytes at its current position |
| `options` | `ConvertOptions` | see [Options](#options); default: all pages, default writer options |
| `report` | `Report` | a report to add entries to; default: a new one |

- **Return value.** It returns the report, the given one or the new one.
- **No partial output.** The whole package is built in memory and written to `dst` in one go. If conversion fails, nothing is written.
- **No shared state.** `convert()` keeps nothing between calls, so calls in several threads or processes do not affect each other. The only thing they share is the icon cache folder, and its writes are atomic, so several processes may share it.
- **Rendering icons.** If the diagram has icons (see the [user guide](user-guide.md#icons-and-stencils)), `convert()` runs draw.io Desktop once, unless every icon is already in the cache. It waits for draw.io to finish, so a call can take a few seconds.

## Options

### `ConvertOptions`

| field | default | meaning |
|---|---|---|
| `pages` | `"all"` | which pages: `"all"`, `"1,3"`, `"2-4"`, page names, or a mix; numbered from 1 |
| `write` | `WriteOptions()` | how the `.vsdx` is written |

### `WriteOptions`

| field | default | meaning | command line |
|---|---|---|---|
| `icons` | `"vector"` | `"vector"`, `"image"` or `"placeholder"`: how shapes without a Visio equivalent are written | `--icons` |
| `drawio` | `None` | path to draw.io Desktop; `None` looks for it as described in the [user guide](user-guide.md#drawio-desktop) | `--drawio` |
| `icon_cache` | `None` | icon cache folder; `None` is the user's cache folder | `--icon-cache` |
| `use_icon_cache` | `True` | `False` always draws icons again | `--no-icon-cache` |
| `icon_scale` | `3.0` | picture pixels per draw.io pixel (`3.0` = 288 dpi) | `--dpi` ÷ 96 |
| `fetch_images` | `False` | let draw.io download `http(s)` images | `--fetch-images` |
| `reroute` | `"never"` | `"never"`, `"asneeded"` or `"freely"`: how Visio may reroute lines later | `--reroute` |
| `scale` | `101.6` | draw.io pixels per inch | `--scale` |
| `use_page_size` | `False` | use the draw.io page size instead of the drawing's extent | `--page-size` |
| `paper` | `"auto"` | `"auto"`, `"a4"` or `"a3"`: paper each page is printed on, shrunk to fit one sheet | `--paper` |
| `template` | `None` | blank `.vsdx` saved by Visio to build the file from; `None` is the bundled one | `--template` |

## The report

`Report.entries` is a list of `Entry`. Each entry describes one thing that was simplified, lost or worth knowing:

| field | type | meaning |
|---|---|---|
| `level` | `Level` | `INFO`, `APPROX`, `WARNING`, `UNSUPPORTED` or `ERROR` (string values `"info"`, `"approx"`, …) |
| `code` | `str` | what it is about, e.g. `"edge-style"`; the codes are listed in the [user guide](user-guide.md#the-report) |
| `message` | `str` | a sentence in English |
| `file` | `str` or `None` | the value of `report.file` when the entry was added |
| `page` | `str` or `None` | page name |
| `cell` | `str` or `None` | the draw.io cell id, so the entry can be traced to a shape |

Useful members:

- `report.file = "name.drawio"`: stamps the following entries with a file name. Use it when one report collects several conversions.
- `report.has_warnings`: whether anything was simplified or lost (`APPROX`, `WARNING` or `UNSUPPORTED`).
- `report.count(Level.WARNING, Level.UNSUPPORTED)`: the number of entries with these levels.
- `report.to_json()`, `report.to_markdown()`: the report as text. `report.write(path)` writes `.json` or `.md`, chosen by the path's suffix.
- `drawio2vsdx.report.group(report.entries)`: identical entries grouped together, most serious first. This is what the command line prints.

The JSON form, which `--report FILE.json` also writes:

```json
{
  "summary": [
    {"level": "approx", "code": "edge-style", "count": 1,
     "message": "filled 'diamond' arrow drawn as an outline (Visio has no filled one)",
     "files": ["edges-style.drawio"]}
  ],
  "entries": [
    {"level": "approx", "code": "edge-style",
     "message": "filled 'diamond' arrow drawn as an outline (Visio has no filled one)",
     "file": "edges-style.drawio", "page": "Edge styles", "cell": "ar4"}
  ]
}
```

## Errors

| exception | when |
|---|---|
| `drawio2vsdx.DecodeError` | the input is not a draw.io file, or is damaged |
| `drawio2vsdx.ConversionError` | `pages` names a page that does not exist |
| `OSError` (`FileNotFoundError`, `PermissionError`, …) | the input cannot be read, or `dst` cannot be written (on Windows, e.g. because the file is open in Visio) |

- **Icons do not raise errors.** If draw.io Desktop is missing, fails or times out, `convert()` still succeeds. The icons become placeholders, and the report gets an `icons-not-rendered` warning.
- `RenderError` is exported for code that drives the icon renderer directly. `convert()` itself does not raise it.

## Recipes

### Convert bytes to bytes

Use this for an uploaded file, for example. The input must be a file, because draw.io files are detected and decoded from disk; the output can stay in memory.

```python
import io
import tempfile
from pathlib import Path

from drawio2vsdx import convert


def drawio_to_vsdx(data: bytes, name: str = "diagram.drawio") -> tuple[bytes, list[dict]]:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / Path(name).name      # keep the suffix and the name for the report
        src.write_bytes(data)
        out = io.BytesIO()
        report = convert(src, out)
    entries = [{"level": e.level.value, "code": e.code, "message": e.message, "page": e.page, "cell": e.cell}
               for e in report.entries]
    return out.getvalue(), entries
```

### Convert a folder with one report

```python
from pathlib import Path

from drawio2vsdx import ConvertOptions, DecodeError, Level, Report, convert

report = Report()
for src in Path("diagrams").rglob("*.drawio"):
    report.file = str(src)
    try:
        convert(src, src.with_suffix(".vsdx"), ConvertOptions(), report)
    except (DecodeError, OSError) as exc:
        report.add(Level.ERROR, "input", str(exc))
report.write(Path("report.md"))
```

### Check a produced file

```python
from drawio2vsdx.validate import check_vsdx

problems = check_vsdx("network.vsdx")   # a path or the file's bytes; [] means OK
```

These checks find the kind of problem that makes Visio offer to repair a file: parts or relationships missing from the package, malformed XML, duplicate page or shape IDs, connections to missing shapes, and shape sections out of order.

### Logging

The library logs through the standard `logging` module, under the `drawio2vsdx` logger. These are debug messages about the icon cache and icon drawings. It does not configure logging itself. Everything simplified goes to the report, not to the log.

## Running on a server

The conversion itself is pure Python and runs anywhere. Only icons need draw.io Desktop, an Electron program. On a Linux server without a display:

1. **Install draw.io Desktop** from the [`.deb` package](https://github.com/jgraph/drawio-desktop/releases):

   ```
   sudo apt-get install ./drawio-amd64-<version>.deb
   ```

2. **Install a virtual display** and the libraries Electron needs:

   ```
   sudo apt-get install xvfb libasound2t64 libgbm1 libnss3 libxss1 libsecret-1-0
   ```

   (On Ubuntu older than 24.04, the first library is `libasound2`.)

- **Running draw.io.** When neither `DISPLAY` nor `WAYLAND_DISPLAY` is set, the tool runs draw.io through `xvfb-run -a` automatically. It passes `--no-sandbox`, so it works under a service account.
- **Tested setup.** This is how the CI tests run on Ubuntu: draw.io renders the icons of every test diagram there.

**Resources**, measured on a network diagram with 18 icons:

| | time | memory |
|---|---|---|
| icons drawn by draw.io | 1.3–2.7 s | ≈ 230 MB for the largest draw.io process, a few hundred MB in all |
| icons from the cache | 0.2 s | ≈ 45 MB |

- **One draw.io run per conversion.** However many icons a diagram has, draw.io starts only once.
- **Limits.** A draw.io run is stopped after 300 s. Pictures are kept below 16 megapixels per run, so one huge image cannot exhaust memory.

**Concurrency:**

- `convert()` is synchronous. In an asynchronous web framework, run it in a worker thread or process (e.g. `await asyncio.to_thread(convert, src, out)`).
- Each conversion that draws icons starts its own draw.io. Limit the number of parallel conversions to what memory allows, for example with a fixed-size worker pool.
- Point every worker at the same cache with `WriteOptions(icon_cache=…)`. Writes to the cache are atomic, so workers can share it, and an icon drawn once serves every later diagram.

## Calling the command line tool instead

If a program would rather not import Python code, it can run the tool and read the JSON report:

```
drawio2vsdx input.drawio -o output.vsdx --report report.json -q
```

| exit code | meaning |
|---|---|
| `0` | converted |
| `1` | failed: the reason is on stderr; a file that was found but could not be converted also has an `error` entry in `report.json` |
| `2` | converted with simplifications (only with `--strict-warnings`) |

## What is public

These are the stable interface. Within one major version, they change only in ways that keep existing code working:

- the names exported by the package: `convert`, `ConvertOptions`, `WriteOptions`, `Report`, `Entry`, `Level`, `ConversionError`, `DecodeError`, `RenderError`, `__version__`;
- `drawio2vsdx.validate.check_vsdx` and `drawio2vsdx.report.group`;
- the command line options, the exit codes, and the JSON report format;
- the report codes. New ones may be added.

Everything else (`drawio2vsdx.reader`, `.mapping`, `.writer`, `.icons`, `.vector`, …) is internal and may change in any release. Report messages are meant for people: match on `code`, not on `message`.
