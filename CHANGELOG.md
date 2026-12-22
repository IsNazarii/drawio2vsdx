# Changelog

All notable changes. Versions follow [semantic versioning](https://semver.org/) for the public interface described in [docs/python-api.md](docs/python-api.md#what-is-public).

## 0.3.0 — 2026-12-22

- **Prints on one sheet.** Paper (A4 or A3) and orientation are chosen from the drawing's size, and the drawing is shrunk to fit and centred. `--paper a4` or `--paper a3` (`WriteOptions.paper`) fixes the paper. The report warns (`print-scale`) when a page prints below 50%. Before, anything larger than A4 was split over several sheets.
- **No dashed lines or frame over the drawing.** Files open with Visio's page breaks hidden, and the margin around the drawing is wider (50 px instead of 20 px).
- **Labels no longer black in LibreOffice.** The text background is written only when a label has one.
- **Labels at draw.io's height.** Visio puts the baseline at the same height for every font, a browser does not: labels were up to 0.12 em too high (Segoe UI, Verdana, Tahoma), about 0.05 em for Arial. Now they are within about 1 px.
- **Dashes like draw.io's.** The nearest Visio line pattern is chosen for every `dashPattern`. Default dashes were twice as long as in draw.io, dots too sparse.

## 0.2.0 — 2026-12-13

- **Icons are editable Visio shapes by default** (`--icons vector`). `--icons image` gives the previous pictures.
- **Public Python API.** `convert`, `ConvertOptions`, `WriteOptions`, `Report`, `Level` and the error types can be imported from `drawio2vsdx` directly. `convert()` accepts `str` paths and writes to any binary file object.
- **Shared icon cache.** Writes to the cache are atomic, so several processes can share one cache folder.
- **Documentation:**
  - [user guide](docs/user-guide.md);
  - [Python API](docs/python-api.md), including running on a Linux server;
  - [how it works](docs/how-it-works.md);
  - [development](docs/development.md).

## 0.1.0 — 2026-12-13

First release.

- **What is converted:**
  - pages, basic shapes with native Visio geometry, styles, formatted labels, rotation and flips;
  - lines with the exact draw.io route, glued to their shapes, with arrows and labels;
  - groups, containers, swimlanes and tables as Visio groups, layers, background colour;
  - stencils and images drawn by draw.io Desktop: pictures, or Visio shapes with `--icons vector`;
  - Shape Data, hyperlinks, screen tips, placeholders, and date fields.
- **Report** of everything simplified, in the console, in Markdown or in JSON.
- **Delivery:**
  - Windows package (`drawio2vsdx.exe` with an Explorer **Send to** entry);
  - Python package (wheel and sdist).
- Checked in desktop Visio 2024: files open without repair, lines follow moved shapes, data reads back.
