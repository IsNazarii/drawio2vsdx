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

As of 2026-12-13 (autonomous night run; commits are local, **not pushed** — ask before pushing):

- **All stages 0–6 implemented.** Stages 0–1 manually accepted (D-022a). Stages 2–6 are checked automatically in desktop Visio (D-036) and are **awaiting the user's manual check**: `out/manual-check/ПЕРЕВІРКА.md` (checklist, Ukrainian) + `.vsdx` files there; Visio-vs-draw.io report `out/visio-check/index.html` (`-vector` for `--icons vector`). `out/` is git-ignored: regenerate with the CLI / `tests/visio/run.py`.
  - Stage 2 edges (D-028…D-035, D-037 arrows verified in Visio).
  - Stage 3 groups/containers/swimlanes/tables as Visio groups, layers, background pages (D-038…D-040).
  - Stage 4 icons as pictures drawn by draw.io, one batch run, cache, committed fixture cache (D-041, D-042).
  - Stage 5 Shape Data, hyperlinks, screen tips, placeholders, grouped report, several inputs, Windows Send To package + release on tag (D-043…D-046).
  - Stage 6 `--icons vector` from draw.io's SVG export (D-047).
- **Automated Visio checks:** `VISIO_SSH=PC@localhost:2222 pytest -m visio` (or `tests/visio/run.py`) — the user's Win10 VM in GNOME Boxes, Visio 2024 COM via a scheduled task (memory: windows-vm). All 161 Visio tests pass; full suite ≈ 376 tests.
- The user has **desktop Visio (licensed)**, no Visio web. Template = their Visio-saved blank (D-025, `scripts/install_template.py` strips personal metadata — never commit their name). Real topology: `tests/fixtures/real/ring-censored.drawio` (git-ignored, private). `tests/fixtures/features/house-style.drawio` is a synthetic topology in their house style (committable).
- **Waiting on the user:** manual check above; approval to push (CI then builds `drawio2vsdx-windows.zip`; tag `v*` publishes a release); reference files from brief §8 and more real topologies → `tests/fixtures/real/`; whether `--icons vector` should become the default.
- **VM incident 2026-12-13 01:34:** a template-corpus job of mine (huge icon sheet) exhausted host memory; the OOM killer killed the VM (`win10` shut off; the user allows me to start it myself when needed: `virsh --connect qemu:///session start win10`). Root cause fixed (D-049). Commits after `1ed5f83` (perimeters, swimlane colour, label tables, memory bounds) are **not yet checked in Visio**: after the VM is back, run `VISIO_SSH=PC@localhost:2222 pytest -m visio` and the template corpus (D-048: extract templates from draw.io's `app.asar`, `tests/visio/run.py <files> --drag-limit 15`), under `systemd-run --user --scope -p MemoryMax=3G`.
- **Not verified:** the exe and Send To on the user's real Windows laptop; draw.io Desktop discovery on Windows (no draw.io on the VM — installing software there needs the user's OK).
- Dev machine notes: Fedora (not Ubuntu); draw.io AppImages extracted in `~/tools` (current + 26.0.16) — set `DRAWIO_PATH=~/tools/drawio-current/squashfs-root/drawio` for CLI runs; system LibreOffice; `uv` venv in `.venv`; lint with `uvx ruff check`. Route checks: draw.io's SVG export carries `data-cell-id` per cell.

The user communicates in Ukrainian.
