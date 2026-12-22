# drawio2vsdx

Convert [draw.io](https://www.drawio.com/) diagrams to Microsoft Visio `.vsdx` files that open in Visio without repair prompts and stay editable: shapes move, lines stay glued and follow them, text is editable.

- **Looks the same.** Shapes, styles, labels and the exact route of every line are taken from draw.io's own drawing code.
- **Works like a Visio drawing.** Lines are real Visio connectors glued to their shapes. Groups, containers and tables are Visio groups. Layers stay layers.
- **Icons included.** Cisco, AWS and other stencils become editable Visio shapes, drawn by draw.io Desktop if it is installed.
- **Keeps the data.** Shape Data, hyperlinks, tooltips and placeholders are converted.
- **Says what it changed.** Everything that could not be converted exactly is listed in a report.

Use it from the command line, from the Windows right-click menu, or as a Python library.

| documentation | for |
|---|---|
| [User guide](docs/user-guide.md) | using the tool: options, icons, what is converted and how, the report, troubleshooting |
| [Python API](docs/python-api.md) | using it from Python code or a service, including on a Linux server |
| [How it works](docs/how-it-works.md) | the design and the code, for whoever changes it |
| [Development](docs/development.md) | setup, tests, checks in Visio, releases |
| [Changelog](CHANGELOG.md) | what changed in each version |

## Install

There are two ways to get the `drawio2vsdx` command. Pick one:

- **Python** — if Python is installed, or you can install it. Works on Windows, Linux and macOS.
- **Windows package** — a ready `.exe`, nothing else to install, plus a right-click menu entry.

Both convert the same way. Visio is needed only to open the result, not to convert.

### Option 1: Python

1. **Check Python.** You need version 3.11 or newer:

   ```
   python --version
   ```

   On Windows the command may be `py --version`. If Python is missing, install it from [python.org](https://www.python.org/downloads/). On Windows, tick **"Add python.exe to PATH"** in the installer.

2. **Install drawio2vsdx** with one command (it downloads the package from this repository's Releases):

   ```
   pip install https://github.com/IsNazarii/drawio2vsdx/releases/download/v0.3.0/drawio2vsdx-0.3.0-py3-none-any.whl
   ```

   - On Windows, if `pip` is not found, use `py -m pip install …` with the same link.
   - The dependencies (`lxml`, `Pillow`) are installed automatically; nothing is compiled.
   - On Linux, if pip refuses with "externally-managed-environment", install into a virtual environment (`python -m venv ~/.venvs/drawio2vsdx`, then use its `bin/pip`).

3. **Convert a diagram:**

   ```
   drawio2vsdx "my diagram.drawio"
   ```

   `my diagram.vsdx` appears next to the input file.

   If Windows says the `drawio2vsdx` command is not found, run it through Python instead. It is the same tool:

   ```
   py -m drawio2vsdx "my diagram.drawio"
   ```

To update, run the `pip install` command with the newer version's link. To remove the tool: `pip uninstall drawio2vsdx`.

### Option 2: Windows package (no Python)

1. Download `drawio2vsdx-windows.zip` from [Releases](https://github.com/IsNazarii/drawio2vsdx/releases).
2. Unpack it into a folder you keep, e.g. `C:\Tools\drawio2vsdx`. The menu entry points to this folder, so do not move it later.
3. Double click `install-sendto.cmd` once. This adds **Send to → drawio2vsdx (Visio)** to the right-click menu of Windows Explorer.
4. To convert, right click `.drawio` files or a folder → **Send to → drawio2vsdx (Visio)**.
   - The `.vsdx` files appear next to them.
   - If something goes wrong, a window stays open and says what happened.

The `.exe` also works from the command line: `C:\Tools\drawio2vsdx\drawio2vsdx.exe "my diagram.drawio"`.

To remove the menu entry, run `install-sendto.cmd -Uninstall`, then delete the folder.

### Icons: draw.io Desktop (optional, both options)

Shapes that Visio has no equivalent for (Cisco, AWS and other stencils, images) are drawn by [draw.io Desktop](https://github.com/jgraph/drawio-desktop/releases):

- If draw.io Desktop is installed, it is found automatically. Otherwise point to it with `--drawio PATH` or the `DRAWIO_PATH` variable.
- Without draw.io Desktop, these shapes become dashed placeholders, and the tool says so.
- Drawn icons are cached, so the same icons are drawn only once.

More in the [user guide](docs/user-guide.md#icons-and-stencils).

## Usage

```
drawio2vsdx INPUT... [-o OUTPUT] [options]
```

(`python -m drawio2vsdx …`, or `py -m drawio2vsdx …` on Windows, is the same command; `drawio2vsdx.exe …` with the Windows package.)

```
drawio2vsdx "schema 1.drawio"                          # -> "schema 1.vsdx" next to it
drawio2vsdx diagrams -r -o out --report out/report.md  # a whole folder tree, with a report
drawio2vsdx topology.drawio --pages 2-3                # only pages 2 and 3
drawio2vsdx topology.drawio --icons image              # icons as pictures instead of Visio shapes
```

After each file, the tool prints what it had to simplify (Visio has no filled diamond arrowhead, for example). `--report FILE.md` writes the full list. All options are in the [user guide](docs/user-guide.md#command-reference).

From Python:

```python
from drawio2vsdx import convert

report = convert("network.drawio", "network.vsdx")
```

See [Python API](docs/python-api.md).

## License notice

- Default styles, edge routing and the geometry of the basic shapes are derived from draw.io / mxGraph (jgraph/drawio, Apache-2.0); see [NOTICE](NOTICE).
- The package template (`drawio2vsdx/template/blank.vsdx`) is a blank drawing saved by Visio. Replace it with `python scripts/install_template.py FILE.vsdx` (personal metadata is stripped).
