# User guide

This guide covers using `drawio2vsdx` from the command line or from the Windows **Send to** menu. To call it from Python code, see [python-api.md](python-api.md). To install it, see the [README](../README.md#install).

- [Converting files](#converting-files)
- [Icons and stencils](#icons-and-stencils)
- [What is converted, and how](#what-is-converted-and-how)
- [The report](#the-report)
- [Command reference](#command-reference)
- [Troubleshooting](#troubleshooting)

## Converting files

```
drawio2vsdx "my diagram.drawio"
```

This writes `my diagram.vsdx` next to the input. Open it in Microsoft Visio 2013 or newer (the tool is checked against desktop Visio 2024).

On Windows, if the `drawio2vsdx` command is not found, run it through Python instead (`py -m drawio2vsdx …`). With the Windows package, run `drawio2vsdx.exe …`, or use the right-click menu: **Send to → drawio2vsdx (Visio)**.

### Inputs

| file | what it is |
|---|---|
| `.drawio`, `.xml` | a draw.io file: compressed or plain, one or many pages; a bare `<mxGraphModel>` also works |
| `.drawio.svg`, `.svg` | an SVG exported by draw.io with **Include a copy of my diagram** ticked |
| `.drawio.png`, `.png` | a PNG exported by draw.io with **Include a copy of my diagram** ticked |
| a folder | every draw.io file in it; add `-r` to include subfolders |

You can give several inputs at once. Explorer's **Send to** passes all the selected files this way.

### Outputs

- **One input:** the result is written next to it. With `-o out.vsdx`, it is written to that file; with `-o folder`, into that folder.
- **Several inputs or a folder:** `-o` must be a folder. The subfolders of a folder input are recreated under it.
- An existing `.vsdx` is overwritten. If the file is open in Visio, Windows locks it: the tool reports `cannot write … is it open in Visio?` and moves on to the next file.
- A file is written only when its conversion succeeded. A failed conversion leaves no partial file behind.

### Choosing pages

```
drawio2vsdx network.drawio --pages 2-4          # pages 2, 3 and 4
drawio2vsdx network.drawio --pages "1,Core"     # page 1 and the page named Core
```

Pages are numbered from 1. Page names keep their spelling, Cyrillic included.

### Page size and scale

- By default, each Visio page is as large as the drawing on it, plus a margin of about 0.5 in. `--page-size` uses the draw.io page size instead, if the diagram has one.
- The scale is 101.6 px per inch (40 px per cm), the same as draw.io's own Visio import. A diagram converted to Visio and imported back into draw.io keeps its size. Change it with `--scale`.
- Printing is set up so that the whole drawing fits on one sheet, portrait or landscape: A4, or A3 when A4 would shrink it below 75%. `--paper a4` or `--paper a3` always uses that paper. The drawing is centred on the sheet, and the report warns when it prints below 50%. To change the setup later, use **Design → Size** or **File → Print → Page Setup** in Visio.
- Files open with page breaks hidden. To see where sheets end, turn on **View → Page Breaks**.

## Icons and stencils

Visio has no built-in equivalent for draw.io's stencil libraries (Cisco, AWS, Azure, network, …) or for embedded images. The tool asks **draw.io Desktop** to draw these shapes, and puts the drawing into Visio. There are three ways to do it:

| `--icons` | result in Visio | use when |
|---|---|---|
| `vector` (default) | a group of Visio shapes, one per colour or element of the icon | you want icons you can recolour and that stay sharp at any zoom |
| `image` | a picture, an exact copy of what draw.io draws (288 dpi, sharp up to 300 % zoom) | you want fewer shapes, or an exact copy |
| `placeholder` | a dashed rectangle with the shape name | draw.io Desktop is not available, or icons do not matter |

In every mode:

- the shape keeps its position, size, rotation and label;
- the label stays editable Visio text;
- lines stay glued to the shape.

In `vector` mode, an icon whose drawing contains a bitmap or text is written as a picture, because Visio shapes cannot hold those.

### draw.io Desktop

- **Finding it.** The tool looks for draw.io Desktop in this order:
  1. the path given with `--drawio PATH`;
  2. the `DRAWIO_PATH` environment variable;
  3. `drawio` or `draw.io` on `PATH`;
  4. the usual install folders: `Program Files\draw.io` and `%LOCALAPPDATA%\Programs\draw.io` on Windows, `/opt/drawio` and `/usr/bin` on Linux, `/Applications` on macOS.
- **No draw.io Desktop.** Conversion still works: icons become placeholders, and the tool prints a warning.
- **Speed.** draw.io is started once per input file, however many icons there are. A typical network diagram takes about 2 seconds. Without a display on Linux, `xvfb-run` is used automatically if it is installed.
- **Cache.** Drawn icons are cached per user, so a second conversion of the same icons does not start draw.io at all:
  - Windows: `%LOCALAPPDATA%\drawio2vsdx\icons`
  - Linux: `~/.cache/drawio2vsdx/icons`
  - macOS: `~/Library/Caches/drawio2vsdx/icons`
- **Shared cache.** `--icon-cache DIR` uses another folder, for example one shared by a team. A computer without draw.io then still gets every icon drawn there before. `--no-icon-cache` always draws again.

### Images from the web

An image given by an `http(s)://` address is not downloaded by default: it becomes a placeholder, and the report says so. `--fetch-images` lets draw.io download it while drawing.

## What is converted, and how

The aim is a Visio drawing that looks like the draw.io one and works like a drawing made in Visio. Shapes move, lines follow them, and text can be edited. Every case where the result is not exact is listed in the [report](#the-report).

| draw.io | Visio | notes |
|---|---|---|
| pages | pages, same names and order | |
| page background colour | a background page with that colour | |
| basic shapes: rectangle, rounded, ellipse, double ellipse, rhombus, triangle, hexagon, parallelogram, trapezoid, step, card, note, process, document, cylinder, data store, cloud, internal storage, line, text, partial rectangle | shapes with native Visio geometry | the geometry is ported from draw.io's own drawing code |
| fill, outline, line width, dashes, opacity, rounded corners, shadow | the same Visio cells | gradients become the nearest Visio gradient pattern |
| labels: font, size, colour, bold, italic, underline, strike, alignment, spacing, wrapping, lists, line breaks | Visio text with the same formatting | text widths are measured with the Windows fonts, so labels break into lines as in draw.io |
| labels outside the shape (`labelPosition`), vertical text | text block moved or rotated, part of the same shape | |
| links inside a label | blue underlined text; the link becomes the shape's hyperlink | Visio has no links on part of a text |
| rotation, flips, `direction` | `Angle`, `FlipX`, `FlipY` | |
| lines (connectors) | Visio dynamic connectors, glued to their shapes | the route is exactly the one draw.io draws, for every edge style, with waypoints and fixed connection points |
| arrows | Visio arrowheads, checked against those Visio draws itself | an arrow Visio lacks (e.g. a filled diamond) becomes the nearest one |
| line labels | text of the connector, movable with its handle; extra labels become text shapes that follow the line | |
| line jumps (`jumpStyle`) | Visio line jumps | |
| curved lines | a close polyline | |
| groups, containers, swimlanes, tables | Visio groups; members scale with the group | collapsed containers are written expanded |
| layers, including hidden and locked | Visio layers with the same visibility and lock | |
| stencils and images | see [Icons and stencils](#icons-and-stencils) | |
| Edit Data properties (`<object>` attributes) | Shape Data, on shapes, lines, groups and pages | Cyrillic names and values are kept |
| link on a shape: web address or another page | Visio hyperlink | draw.io actions (`data:action/json`) are not converted |
| tooltip | Visio screen tip (shown on mouse-over) | |
| placeholders (`%name%`, with `placeholders=1`) | replaced by the value | `%date%`, `%time%`, `%timestamp%`, `%date{…}%` become Visio date fields that show the current date, as draw.io shows it |
| hidden cells (`visible=0`) | not written | draw.io does not draw them either; shapes on a hidden *layer* are written, on a hidden Visio layer |
| animated lines (`flowAnimation`) | dashed lines | Visio does not animate |

Not converted: draw.io plugins and their data, and view settings such as the grid and zoom.

## The report

After every file, the tool prints what it had to simplify. Identical entries are grouped:

```
edges-style.drawio -> edges-style.vsdx
  approx [edge-label] 2× additional edge label written as a separate text shape that follows the line (cells lab1s, lab1t)
  approx [edge-style] filled 'diamond' arrow drawn as an outline (Visio has no filled one) (cell ar4)
```

`-v` lists every entry with its page and cell id. `-q` prints errors only. `--report FILE.md` (readable) or `--report FILE.json` (for programs) writes everything to a file: a summary first, then every entry.

Each entry has a **level**:

| level | meaning |
|---|---|
| `info` | worth knowing, nothing lost (e.g. line jumps are drawn by Visio) |
| `approx` | converted, but not exactly (e.g. the nearest arrowhead) |
| `warning` | partly lost (e.g. an icon not drawn because draw.io was not found) |
| `unsupported` | not converted at all (e.g. a draw.io action link) |
| `error` | the file was not converted |

The **code** says what the entry is about:

| code | about |
|---|---|
| `shape-vector`, `shape-image`, `shape-placeholder` | an icon written as Visio shapes, a picture, or a placeholder |
| `icons-not-rendered`, `image-not-fetched` | draw.io was not found or failed; a web image was not downloaded |
| `style` | a fill, line or text style Visio cannot show exactly |
| `edge-style`, `edge-route`, `edge-label`, `edge-unglued`, `edge-skipped`, `line-jumps` | lines: arrowheads, curves, extra labels, ends that could not be glued, lines without a route, jumps |
| `print-scale` | a page so large that it prints below 50% on one sheet |
| `collapsed`, `hidden`, `no-geometry` | structure: collapsed containers, hidden cells, cells without position |
| `link`, `label-link`, `placeholder` | data: links, links inside labels, placeholders and date formats |
| `input`, `output-locked`, `output-collision` | errors: unreadable input, output open in another program, two inputs with the same output |

### Exit codes

| code | meaning |
|---|---|
| `0` | every file converted |
| `1` | at least one file failed (the others are still converted) |
| `2` | every file converted, but something was simplified (only with `--strict-warnings`) |

`--strict` makes a file with `unsupported` entries fail instead.

## Command reference

```
drawio2vsdx INPUT... [-o OUTPUT] [options]
```

| option | meaning |
|---|---|
| `INPUT...` | files or folders, see [Inputs](#inputs) |
| `-o, --output PATH` | `.vsdx` file for one input, otherwise a folder (default: next to each input) |
| `-r, --recursive` | include subfolders of folder inputs |
| `--pages SPEC` | `all` (default), `1,3`, `2-4`, page names, or a mix |
| `--scale PX` | pixels per inch (default 101.6) |
| `--page-size` | use the draw.io page size instead of the drawing's extent |
| `--paper auto\|a4\|a3` | paper each page is printed on, see [Page size and scale](#page-size-and-scale) (default `auto`) |
| `--reroute never\|asneeded\|freely` | how Visio may reroute lines later. `never` (default) keeps the draw.io route even when shapes move; `asneeded` lets Visio reroute a line when a shape gets in its way; `freely` lets Visio reroute lines at any time |
| `--icons vector\|image\|placeholder` | how shapes without a Visio equivalent are written (default `vector`) |
| `--drawio PATH` | draw.io Desktop executable |
| `--icon-cache DIR` | icon cache folder |
| `--no-icon-cache` | always draw icons again |
| `--dpi N` | resolution of icon pictures (default 288) |
| `--fetch-images` | let draw.io download `http(s)` images |
| `--template FILE` | blank `.vsdx` saved by Visio to build the file from (default: the bundled one) |
| `--report FILE` | write the report to a `.md` or `.json` file |
| `--strict` | fail a file with `unsupported` entries |
| `--strict-warnings` | exit with code 2 if anything was simplified |
| `-v, --verbose` / `-q, --quiet` | every report entry / errors only |
| `--version` | print the version |

| environment variable | meaning |
|---|---|
| `DRAWIO_PATH` | draw.io Desktop executable, if not found automatically |
| `DRAWIO2VSDX_NOWAIT` | Windows **Send to**: close the window at once, even after an error |

Check a `.vsdx` file's package structure (the kind of problem that makes Visio offer a repair):

```
python -m drawio2vsdx.validate file.vsdx
```

## Troubleshooting

**Icons are dashed rectangles.**
draw.io Desktop was not found (the output says `icons-not-rendered`). Install it, or point to it with `--drawio` or `DRAWIO_PATH`.

**`cannot write … is it open in Visio?`**
Close the file in Visio and run the conversion again.

**Text breaks into more lines than in draw.io.**
The font is probably not installed on the computer that opens the file. Visio then substitutes another, wider font. The same happens when draw.io itself shows a font the computer lacks.

**A line takes a different route after moving a shape.**
With `--reroute never` (the default), the line keeps its draw.io route, and only the ends follow the shape. Convert with `--reroute asneeded` to let Visio route lines around shapes instead.

**The date shows in another format than in draw.io.**
`%date%` and `%time%` use the Windows regional format, as draw.io uses the browser's. A `%date{…}%` mask is converted to the same Visio format; the report lists any parts of a mask Visio cannot show.

**draw.io hangs or fails on a Linux server.**
Install `xvfb` (the tool runs draw.io through `xvfb-run` when there is no display) and the libraries Electron needs: `libasound2`, `libgbm1`, `libnss3`, `libxss1`, `libsecret-1-0`. See [python-api.md](python-api.md#running-on-a-server).
