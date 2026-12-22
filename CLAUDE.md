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

As of 2026-12-13 (pushed to `main` with the user's OK; the user said to keep working on my own):

- **All stages 0–6 implemented.** Stages 0–1 manually accepted (D-022a). Stages 2–6 are checked automatically in desktop Visio (D-036) and are **awaiting the user's manual check**: `out/manual-check/ПЕРЕВІРКА.md` (checklist, Ukrainian) + `.vsdx` files there; Visio-vs-draw.io report `out/visio-check/index.html` (`-vector` for `--icons vector`). `out/` is git-ignored: regenerate with the CLI / `tests/visio/run.py`.
  - Stage 2 edges (D-028…D-035, D-037 arrows verified in Visio).
  - Stage 3 groups/containers/swimlanes/tables as Visio groups, layers, background pages (D-038…D-040).
  - Stage 4 icons as pictures drawn by draw.io, one batch run, cache, committed fixture cache (D-041, D-042).
  - Stage 5 Shape Data, hyperlinks, screen tips, placeholders, grouped report, several inputs, Windows Send To package + release on tag (D-043…D-046).
  - Stage 6 `--icons vector` from draw.io's SVG export (D-047).
- **Automated Visio checks:** `VISIO_SSH=PC@localhost:2222 pytest -m visio` (or `tests/visio/run.py`) — the user's Win10 VM in GNOME Boxes, Visio 2024 COM via a scheduled task (memory: windows-vm). All 168 Visio tests pass; full suite ≈ 404 tests.
- The user has **desktop Visio (licensed)**, no Visio web. Template = their Visio-saved blank (D-025, `scripts/install_template.py` strips personal metadata — never commit their name). Real topology: `tests/fixtures/real/ring-censored.drawio` (git-ignored, private). `tests/fixtures/features/house-style.drawio` is a synthetic topology in their house style (committable).
- **Waiting on the user:** manual check above (copies on the VM Desktop: `drawio2vsdx-check`); whether to tag a release (`v*`); reference files from brief §8 and more real topologies → `tests/fixtures/real/`; whether `--icons vector` should become the default.
- **Visio re-check 2026-12-13 (after the VM incident, D-049):** all 167 Visio tests pass; template corpus (D-048) 155/155 OK in Visio after D-052 (exact font metrics for non-wrapping labels; `writer/fontmetrics.py` from Windows TTFs via `scripts/make_fontmetrics.py`). Corpus run: `tests/visio/run.py <templates dir> --drag-limit 15 -o out/visio-templates` under `systemd-run --user --scope -p MemoryMax=3G` (templates extracted from draw.io's `app.asar`, kept only in a scratchpad). The VM may be started by me when needed: `virsh --connect qemu:///session start win10`.
- **After the user's first look (2026-12-13):** top-aligned labels +5 px (draw.io baseSpacingTop, D-053), links in labels blue/underlined (D-053), date/time placeholders as Visio `NOW()` fields (D-054, user's request), Python package as the second delivery way with its own CI job `python-package` and wheel/sdist in releases (D-055, user's request). Full suite 404 passed (168 in Visio).
- **Release v0.1.0** (2026-12-13): zip (exe + Send To), wheel, sdist. On the VM the release zip was installed per README (`C:\Tools\drawio2vsdx`, Send To shortcut left installed), the Send To shortcut converted Cyrillic-named files, Visio opened them; draw.io Desktop 32.8.0 is now on the VM (installed 2026-12-13 10:49, not by me) and was found automatically. The README pip command was run as written (Linux). Manual checklist automated: `VISIO_SSH=… python tests/visio/checklist.py` → `out/manual-check/АВТОПЕРЕВІРКА.md` (32/32).
- **v0.2.0 (2026-12-13, released; CI green; the VM's `C:\Tools\drawio2vsdx` updated to it, Send To gives vector icons, Visio opens without repair):** the user prefers vector icons → `--icons vector` is the default (D-057); full docs written (D-058): `docs/user-guide.md`, `docs/python-api.md`, `docs/how-it-works.md`, `docs/development.md`, `CHANGELOG.md`; public API exported from `drawio2vsdx/__init__.py` (keep it stable: it is documented as the public interface); atomic icon-cache writes.
- **2026-12-21 (unreleased, D-059, D-060):** one-sheet print setup, page breaks hidden, 50 px margin, no explicit `TextBkgnd=0`; 2026-12-22: `--paper`, centring, `print-scale` warning. Checked on the user's Windows laptop (desktop Visio + draw.io): 3 SSIM tests failed there because of the screen-resolution export, fixed (D-063); label baselines (D-061) and dash patterns (D-062) corrected; 160 Visio tests pass. LibreOffice is not on that laptop: its tests run in CI only. `tests/visio/check.ps1` kills every running Visio: never run it as is on the user's own computer.
- **Not verified:** the user's real work laptop (policies, locale, their own files); `py -m pip` on Windows outside CI (no Python on the VM).
- Dev machine notes: Fedora (not Ubuntu); draw.io AppImages extracted in `~/tools` (current + 26.0.16) — set `DRAWIO_PATH=~/tools/drawio-current/squashfs-root/drawio` for CLI runs; system LibreOffice; `uv` venv in `.venv`; lint with `uvx ruff check`. Route checks: draw.io's SVG export carries `data-cell-id` per cell.

The user communicates in Ukrainian.
