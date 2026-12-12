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

- **Stage 0 complete.** **Stage 1 implemented** (awaiting manual check): effective styles with draw.io defaults (`reader/style.py`), HTML/plain labels (`reader/label.py`), primitive geometry registry (`mapping/primitives.py`, `mapping/geometry.py`), Visio shape/text writer (`writer/shape.py`, `writer/text.py`, `writer/content.py`). Decisions D-013…D-027. Edges, groups/containers, stencils/images are reported (stages 2–4).
- The user has **desktop Visio (licensed)**, no Visio web yet. **Template replaced** by their Visio-saved blank (D-025, `scripts/install_template.py` strips personal metadata — never commit their name). First real topology: `tests/fixtures/real/ring-censored.drawio` (git-ignored, private; network house style: `mxgraph.cisco19.rect` icons, port pills, containers, orthogonal edges with exit/entry points).
- **Waiting on the user:**
  1. Manual check in desktop Visio: `out/manual-check/stage0-empty.vsdx`, `stage0-3pages-cyrillic.vsdx`, `stage1-all.vsdx` (4 pages: Primitives, Styles, Text, Transform; compare with `stage1-all.drawio`). `out/` is git-ignored: regenerate with the CLI (`stage1-all.drawio` = the four stage-1 fixtures merged).
  2. Reference files from brief §8: `ref-basic`…`ref-data` (the user will ask colleagues for Visio examples), more real topologies → `tests/fixtures/real/`.
- **Next: stage 2** — connectors (route, arrows, glue, connection points, labels, reroute behaviour). Close stage-1 [VERIFY]s (D-016/017/021, LinePattern, gradient) on `ref-basic.vsdx` when it arrives.
- Dev machine notes: Fedora (not Ubuntu); draw.io AppImages extracted in `~/tools` (current + 26.0.16), system LibreOffice; `uv` venv in `.venv`.

The user communicates in Ukrainian.
