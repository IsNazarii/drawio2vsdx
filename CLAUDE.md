# drawio2vsdx — notes for Claude

Converter from draw.io (`.drawio`) to Visio (`.vsdx`). Python package + CLI, Windows exe built via PyInstaller in CI.

- Brief / requirements: `docs/BRIEF.md` (stages, reference-file list in §8)
- Decisions log: `docs/DECISIONS.md` (D-001…) — append new decisions there, don't re-litigate existing ones
- Repo: github.com/IsNazarii/drawio2vsdx, work on `main`; CI: Ubuntu (py 3.11/3.13) + Windows (incl. exe build)

## Dev setup

- `python -m venv .venv && .venv/bin/pip install -e .` (plus test deps from `pyproject.toml`)
- Render tests need draw.io + LibreOffice; install via `scripts/setup-dev-tools.sh`. Without them those tests skip — rely on CI.
- Oracle files (`tests/oracle/*.vsdx`) are git-ignored, regenerate with `python scripts/make_oracle.py`.
- `out/` is git-ignored scratch output (e.g. `out/manual-check/`), regenerate with the CLI.

## Status (keep this section up to date when finishing a work session)

As of 2026-12-12:

- **Stages 0–1 done** (manual check in desktop Visio passed «на перший погляд все ок», D-022a). **Stage 2 implemented** (awaiting manual check): edge routes ported from mxGraph (`mapping/route.py`, matches draw.io's SVG paths for all 77 test edges incl. the real ring), dynamic connectors without master + glue/connection points/arrows/labels (`writer/edge.py`), `--reroute`. Decisions D-028…D-034. Groups/containers, stencils/images are still reported (stages 3–4).
- The user has **desktop Visio (licensed)**, no Visio web. Template = their Visio-saved blank (D-025, `scripts/install_template.py` strips personal metadata — never commit their name). Real topology: `tests/fixtures/real/ring-censored.drawio` (git-ignored, private; network house style: `mxgraph.cisco19.rect` icons, port pills, containers, orthogonal edges with exit/entry points).
- **Waiting on the user:**
  1. Manual check of stage 2 in desktop Visio: `out/manual-check/stage2-edges-routes.vsdx`, `stage2-edges-style.vsdx`, `ring-censored.vsdx` — routes as in draw.io, lines **follow shapes when dragged**, glue to connection points, arrows, labels draggable (D-030/031/032 [VERIFY]). `out/` is git-ignored: regenerate with the CLI.
  2. Reference files from brief §8 (`ref-basic`, `ref-connectors`, …; the user asks colleagues), more real topologies → `tests/fixtures/real/`.
- **Next: stage 3** — real Visio groups, containers (swimlane), layers. Then stage 4 (stencil icons as images).
- Dev machine notes: Fedora (not Ubuntu); draw.io AppImages extracted in `~/tools` (current + 26.0.16), system LibreOffice; `uv` venv in `.venv`; lint with `uvx ruff check`. Route checks: draw.io's SVG export carries `data-cell-id` per edge.

The user communicates in Ukrainian.
