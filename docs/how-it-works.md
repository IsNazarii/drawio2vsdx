# How it works

This page is for whoever changes the code. It explains how a draw.io file becomes a `.vsdx` file, and why it is done this way. The decisions behind each point, with the evidence, are in [DECISIONS.md](DECISIONS.md) (in Ukrainian; `D-0xx` numbers below refer to it).

## The pipeline

```
 .drawio / .svg / .png
        │  reader/decode.py   unpack: compressed XML, SVG and PNG containers
        ▼
 <mxGraphModel> per page
        │  reader/parse.py    cells, layers, absolute coordinates, placeholders
        │  reader/style.py    style strings + draw.io's default values
        │  reader/label.py    HTML labels → formatted text runs
        ▼
 IR (ir.py)                   Document → Page → Cell, format-neutral, draw.io pixels
        │  mapping/route.py   the route draw.io draws for each edge
        │  mapping/primitives.py  geometry of the basic shapes
        │  icons.py, vector.py    shapes draw.io must draw: pictures or Visio shapes
        ▼
 writer/package.py            .vsdx package from a template, page by page
        │  writer/content.py  which cell becomes which Visio shape, in z-order
        │  writer/shape.py, text.py, edge.py, data.py, page.py
        ▼
 .vsdx
```

`convert.py` connects the steps (`parse_file` → `select_pages` → `write_vsdx`), and `cli.py` is the command line around it. `report.py` collects what each step had to simplify.

## Principles

1. **The IR is in the middle.** The reader knows nothing about Visio, and the writer knows nothing about draw.io's file format. The IR (`ir.py`) uses draw.io pixels, the Y axis pointing down, and coordinates already absolute on the page. The writer alone converts to Visio's inches, Y axis pointing up, and group-relative coordinates.
2. **draw.io's own code is the specification.** A missing style key does not mean "nothing": it means draw.io's default. A route is not stored in the file: draw.io computes it when drawing. So the defaults (`reader/style.py`), shape geometry (`mapping/primitives.py`) and routing (`mapping/route.py`) are ported from draw.io / mxGraph (Apache-2.0, see [NOTICE](../NOTICE)), and the source of every port is named in the code.
3. **Visio is the judge.** A file that LibreOffice opens can still make Visio offer a repair. The cell formulas, section order and package layout are copied from files that Visio itself saved, and the tests check the results in desktop Visio (see [development.md](development.md#checks-in-visio)).
4. **Nothing is lost silently.** Every simplification goes into the report, with the cell id it concerns.

## Reading

- **`reader/decode.py`** finds the `<mxfile>`, whether it is the file itself, an SVG `content` attribute or a PNG text chunk. It then decodes compressed pages: base64, then raw deflate, then URL-decoding.
- **`reader/parse.py`**:
  - unwraps `<object>`/`<UserObject>`, whose attributes become Shape Data;
  - assigns cells to layers, which are the children of the root cell;
  - resolves coordinates relative to groups and containers into page coordinates;
  - replaces placeholders the way draw.io's `Graph.replacePlaceholders` does. Dates become Visio fields: `fields.py`, D-054.
- **`reader/style.py`** applies draw.io's style cascade: `defaultVertex`/`defaultEdge`, then named styles, then explicit keys.
- **`reader/label.py`** turns HTML labels into paragraphs of formatted runs, following browser rules for whitespace and line breaks.

## Shapes

- **Basic shapes.** `mapping/primitives.py` has one builder per draw.io shape, registered by name. Each builder draws with the canvas vocabulary of draw.io (`moveTo`, `lineTo`, `curveTo`, `arcTo`, …) in shape-local pixels. `writer/shape.py` turns each sub-path into a Visio `Geometry` section, and turns fill, line, shadow and transform into cells.
- **Other shapes.** A shape without a builder (stencils, images, JavaScript shapes) is drawn by draw.io Desktop itself (`icons.py`, D-041):
  - every unique icon of the document goes into one temporary diagram, which draw.io exports once;
  - for pictures, draw.io exports a PNG sheet with two calibration markers, and the sheet is cut into icons;
  - for `--icons vector` (`vector.py`, D-047), draw.io exports an SVG, and each painted element becomes a shape of a Visio group;
  - results are cached by a hash of the style and size.
- **Text** (`writer/text.py`):
  - Character and Paragraph sections, and the text block position;
  - labels that do not wrap get a text block as wide as Visio needs, measured with real Windows font metrics (`writer/fontmetrics.py`, D-052), so Visio does not break them into more lines.

## Lines

- **Routes.** draw.io stores only waypoints and connection constraints. `mapping/route.py` is a port of mxGraph's routing at scale 1 (D-028): edge styles, perimeters, ports and jetty sizes. It produces exactly the polyline draw.io draws. Routes are compared with draw.io's own SVG export, point by point.
- **Connectors.** `writer/edge.py` writes each edge as a standalone Visio dynamic connector (D-029):
  - the cells and formulas of Visio's *Dynamic connector* master are written out, because the template has no masters;
  - the ends are glued with `<Connect>` elements: to the shape for floating ends, to a connection point for fixed ones (D-030);
  - `ConFixedCode` keeps Visio from rerouting (D-031);
  - arrowheads are mapped to Visio's numbers, a table checked against arrows drawn by Visio itself (D-032, D-037).

## Structure

- **Groups** (`writer/content.py`). A vertex with children becomes a Visio group. Its children are placed with formulas relative to the group, so they scale with it (D-038). Edges stay on the page, glued to shapes inside groups.
- **Layers.** draw.io layers become Visio layers (D-039).
- **Background.** A page background colour becomes a Visio background page (D-040).
- **Data.** Shape Data, hyperlinks and screen tips are written as Visio writes them (`writer/data.py`, D-043).

## The package

`writer/package.py` does not write a `.vsdx` from scratch. It starts from `template/blank.vsdx`, a blank drawing saved by Visio (D-025):

- document settings, styles, theme and properties are kept from the template as they are;
- pages, their relationships, media and content types are written new;
- the template's first page supplies the page defaults.

The whole package is built in memory and written in one go.

## Where to change what

| to … | change |
|---|---|
| support a new basic shape natively | add a builder with `@register("name")` in `mapping/primitives.py`, ported from the draw.io shape of the same name; add it to `tests/fixtures/make_fixtures.py` |
| fix a draw.io default | `reader/style.py` |
| fix a route | `mapping/route.py`, compared against draw.io's SVG (`tests/test_edges.py`) |
| change how a cell maps to Visio cells | `writer/shape.py` (shapes), `writer/edge.py` (lines), `writer/text.py` (text) |
| add a report entry | `self.note(Level…, "code", message, cell_id)` in `writer/content.py`, or `report.add(…)`; a new code goes in the [user guide](user-guide.md#the-report) |
| add a command line option | `cli.py` and `WriteOptions` (`writer/package.py`); document it in the user guide and [python-api.md](python-api.md#options) |
