# drawio2vsdx

Convert [draw.io](https://www.drawio.com/) diagrams to Microsoft Visio `.vsdx` files that open in Visio without repair prompts and stay editable: shapes move, lines stay glued and follow them, text is editable.

**What is converted**

- **Pages** with their names; the page background colour becomes a Visio background page.
- **Basic shapes** as native Visio geometry: rectangle, rounded, ellipse, rhombus, triangle, hexagon, parallelogram, trapezoid, step, card, note, process, document, cylinder, cloud, internal storage, double ellipse, line, text, partial rectangle.
- **Style**: fill, outline, dashes, opacity, shadow, gradients (approximated).
- **Labels**, including HTML formatting (bold/italic/underline/strike, colour, size, font, alignment, lists), outside labels and vertical text.
- **Transforms**: rotation, flips and `direction`.
- **Connectors**:
  - the exact route draw.io draws, for every edge style, with waypoints and exit/entry points;
  - glued to shapes, so they follow when a shape is moved;
  - arrows (checked against Visio's own), and labels that move with the line.
  - `--reroute` sets how Visio may reroute them later.
- **Structure**:
  - groups, containers, swimlanes and tables become real Visio groups;
  - draw.io layers become Visio layers, keeping hidden and locked;
  - collapsed containers are written expanded.
- **Shapes without a Visio equivalent** (Cisco/AWS/… stencils, images) are embedded as pictures:
  - draw.io Desktop draws them, all in one run, and they are cached;
  - the label stays editable text, and lines glue to them as to any shape;
  - `data:` images are embedded as they are.
  - With `--icons vector` they become editable Visio shapes instead: a group with one shape per colour/element of draw.io's drawing, recolourable and sharp at any zoom. Drawings with images or text stay pictures.
- **Shape Data**: `Edit Data` attributes go to Visio Shape Data on shapes, connectors, groups and pages. Hyperlinks (web or other pages) and tooltips (Visio screen tips) are converted too. Placeholders (`%name%`) are resolved.

Everything that is not converted exactly is listed in the report (`--report`), with a summary.

## Install

Two equivalent ways: a Windows package that needs nothing else, or the Python package (any OS). Both give the same `drawio2vsdx` command.

**Windows, no Python:**

1. Download `drawio2vsdx-windows.zip` from [Releases](https://github.com/IsNazarii/drawio2vsdx/releases).
2. Unpack it, e.g. to `C:\Tools\drawio2vsdx`.
3. Double click `install-sendto.cmd`.

To convert, right click `.drawio` files or a folder → **Send to → drawio2vsdx (Visio)**. The `.vsdx` files appear next to them. Run `install-sendto.cmd -Uninstall` to remove the menu entry.

**With Python 3.11+** (Windows, Linux, macOS). Any of these installs the `drawio2vsdx` command; dependencies (`lxml`, `Pillow`) come as ready wheels, nothing is compiled.

```
pipx install drawio2vsdx-VERSION-py3-none-any.whl   # wheel from Releases (no git needed)
pipx install https://github.com/IsNazarii/drawio2vsdx/archive/refs/heads/main.zip   # latest main, no git needed
pipx install git+https://github.com/IsNazarii/drawio2vsdx
```

Without `pipx`, `pip` does the same: on Windows `py -m pip install --user drawio2vsdx-VERSION-py3-none-any.whl` (the command lands in Python's user `Scripts` folder; `py -m drawio2vsdx` works either way).

**Icon pictures** need [draw.io Desktop](https://github.com/jgraph/drawio-desktop/releases).

- It is found automatically, or set it with `--drawio PATH` or `DRAWIO_PATH`.
- Without it, these shapes become dashed placeholders and the report says so.
- Pictures are cached per user. `--icon-cache DIR` can point to a shared folder, so a machine without draw.io still gets pictures for icons rendered before.

## Usage

```
drawio2vsdx INPUT... [-o OUTPUT] [options]
python -m drawio2vsdx INPUT... [-o OUTPUT] [options]      # the same, through Python (py -m … on Windows)
```

For example:

```
drawio2vsdx "schema 1.drawio"                          # -> "schema 1.vsdx" next to it
drawio2vsdx diagrams -r -o out --report out/report.md  # a whole folder tree, with a report
drawio2vsdx topology.drawio --icons vector             # icons as editable Visio shapes
```

| option | meaning |
|---|---|
| `INPUT...` | `.drawio`, `.xml`, `.drawio.svg`, `.drawio.png` (with embedded diagram) files or folders |
| `-o, --output` | `.vsdx` file, or output folder for several inputs (default: next to each input) |
| `-r, --recursive` | process folders recursively |
| `--pages` | `all` (default), `1,3`, `2-4`, or page names |
| `--scale` | pixels per inch (default 101.6, same as draw.io's VSDX importer) |
| `--page-size` | use draw.io page size instead of content bounds |
| `--reroute never\|asneeded\|freely` | how Visio may reroute connectors later (default `never`: keep the draw.io route) |
| `--icons image\|vector\|placeholder` | shapes without a Visio equivalent: picture drawn by draw.io (default), editable Visio shapes from draw.io's drawing, or dashed placeholder |
| `--drawio PATH` | draw.io Desktop executable |
| `--icon-cache DIR` / `--no-icon-cache` | where icon pictures are cached / always render again |
| `--dpi N` | icon picture resolution (default 288) |
| `--fetch-images` | let draw.io download `http(s)` images (default: placeholder, reported) |
| `--template` | blank `.vsdx` saved by Visio to use as package template |
| `--report` | write a `.json` or `.md` report of everything simplified or lost |
| `--strict` | fail instead of warning on unsupported elements |
| `--strict-warnings` | exit code 2 if anything was simplified |
| `-v` / `-q` | every report entry / errors only |

Exit codes: `0` success, `1` error, `2` success with warnings (only with `--strict-warnings`).

Check a produced file's package structure: `python -m drawio2vsdx.validate out.vsdx`.

## Development

```
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
pytest
```

Render tests need draw.io Desktop and LibreOffice; without them they are skipped.

On Ubuntu without root:

```
scripts/setup-dev-tools.sh          # draw.io (current + v26.0.16 oracle) and LibreOffice into ~/tools
pytest -m render -rs
python scripts/make_oracle.py       # draw.io v26.0.16 VSDX export of the fixtures -> tests/oracle/
```

- **Fixtures:**
  - synthetic fixtures are generated by `python tests/fixtures/make_fixtures.py`;
  - their icon pictures (`tests/fixtures/icon-cache/`) by `python tests/fixtures/make_icon_cache.py`;
  - private real topologies go into `tests/fixtures/real/` (git-ignored) and are picked up by the tests automatically.
- **Checks in Microsoft Visio**, on a Windows machine reachable over SSH (see `tests/visio/`, D-036 in [docs/DECISIONS.md](docs/DECISIONS.md)):
  - every fixture is opened in Visio (no repair), compared with draw.io's rendering, and saved by Visio;
  - shapes are dragged to check that lines follow, text is measured, and Shape Data, links and screen tips are read back;
  - commands:
    ```
    VISIO_SSH=user@host:port python tests/visio/run.py        # HTML report in out/visio-check/
    VISIO_SSH=user@host:port pytest -m visio
    ```

Design notes and verified facts: [docs/DECISIONS.md](docs/DECISIONS.md).

## License notice

- Default styles, edge routing and the geometry of the basic shapes are derived from draw.io / mxGraph (jgraph/drawio, Apache-2.0); see [NOTICE](NOTICE).
- The package template (`drawio2vsdx/template/blank.vsdx`) is a blank drawing saved by Visio. Replace it with `python scripts/install_template.py FILE.vsdx` (personal metadata is stripped).
