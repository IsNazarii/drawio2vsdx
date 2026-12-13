drawio2vsdx - convert draw.io diagrams to Microsoft Visio (.vsdx)
================================================================

Files
  drawio2vsdx.exe          the converter (command line; no Python needed)
  drawio2vsdx-sendto.cmd   used by the Send To menu entry
  install-sendto.cmd       double click: adds "Send to -> drawio2vsdx (Visio)" to Explorer
  install-sendto.ps1       the same (PowerShell); -Uninstall removes it

Send To
  1. Keep the files of this folder together (e.g. in C:\Tools\drawio2vsdx).
  2. Double click install-sendto.cmd once.
  3. Right click one or more .drawio files (or a folder) -> Send to -> drawio2vsdx (Visio).
     The .vsdx files appear next to them.

Command line
  drawio2vsdx.exe "schema 1.drawio"                 -> "schema 1.vsdx" next to it
  drawio2vsdx.exe folder -r -o out --report out\report.md
  drawio2vsdx.exe --help                            all options

With Python instead of the exe
  The same tool is also a Python package (Python 3.11 or newer):
  py -m pip install https://github.com/IsNazarii/drawio2vsdx/releases/download/v0.1.0/drawio2vsdx-0.1.0-py3-none-any.whl
  py -m drawio2vsdx "schema 1.drawio"

Icons (shapes without a Visio equivalent, e.g. Cisco stencils) are drawn by draw.io
Desktop when it is installed (found automatically, or --drawio PATH), and become
editable Visio shapes (--icons image: pictures instead). Without draw.io Desktop they
become dashed placeholders; the report lists every simplification.

Full documentation: https://github.com/IsNazarii/drawio2vsdx#readme
