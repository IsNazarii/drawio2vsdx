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

- **Stage 0 complete** — skeleton: CLI, reader, IR, template-based VSDX writer, tests, CI green.
- **Waiting on the user:**
  1. Manual check in Visio (web) of `out/manual-check/stage0-empty.vsdx` and `out/manual-check/stage0-3pages-cyrillic.vsdx`: must open without a repair prompt; 3 pages "Overview", "Схема мережі", "Empty".
  2. Reference files from brief §8: `blank.vsdx` saved by Visio (replaces the provisional template derived from draw.io VsdxExport.js, see D-001), ref-basic/connectors/structure/image/data `.vsdx`, and 3–5 real topologies into `tests/fixtures/real/`.
- **Next: stage 1** — primitives, styles (incl. draw.io defaults), text/HTML labels, rotation/flip. Reference sources: `VsdxExport.js`, `mxVsdxCanvas2D.js`, `importer.js` from jgraph/drawio tag **v24.7.17** (removed by v26.0.16).
- At session start: ask the user for the manual-check result and §8 files; if not available yet, stage 1 can start on synthetic fixtures + oracle.

The user communicates in Ukrainian.
