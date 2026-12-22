"""Checks in real Microsoft Visio (desktop, Windows over SSH; see tests/visio/remote.py).

Skipped unless ``VISIO_SSH=user@host[:port]`` points at a reachable Windows machine with
Visio. One Visio job converts and checks every fixture (tests/visio/run.py); each test
reads its part of the result:

* the file opens without errors or repair logs;
* positions, sizes, connector ends and routes are what we wrote (no reroute on open);
* Visio's glue table equals ours;
* moving a glued shape drags connector ends and the labels anchored to them;
* labels that draw.io does not wrap fit their text block (Visio does not wrap them);
* Visio's own render is similar to draw.io's (SSIM).

The full HTML report of the run lands in ``out/visio-check`` (git-ignored).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import all_fixtures

pytestmark = pytest.mark.visio

ROOT = Path(__file__).resolve().parent.parent
CHECKS = ("opened", "unchanged", "glue", "drag", "text", "data")
# fixture -> minimal SSIM of Visio's render against draw.io's (both at 3 px per draw.io px; measured
# on Windows 11 with Visio and draw.io Desktop, 2026-12-22, minus a margin)
SSIM_VISIO: dict[str, float] = {
    "edge-basic.vsdx": 0.95,
    "edges-routes.vsdx": 0.98,
    "edges-style.vsdx": 0.94,
    "group.vsdx": 0.96,
    "primitives.vsdx": 0.96,
    "styles.vsdx": 0.95,
    "text.vsdx": 0.97,
    "transform.vsdx": 0.96,
    "one-page.vsdx": 0.93,
    "ring-censored.vsdx": 0.97,  # with stage 4 icons: 0.991
    "icons.vsdx": 0.95,
    "data.vsdx": 0.90,
    "house-style.vsdx": 0.94,
    # pages: groups, containers, table, layers (hidden layer widens the Visio page), background
    "structure.vsdx": 0.70,
}


@pytest.fixture(scope="session")
def visio_run():
    import sys

    sys.path.insert(0, str(Path(__file__).parent / "visio"))
    import remote
    import run

    if not os.environ.get("VISIO_SSH"):
        pytest.skip("VISIO_SSH not set (Windows machine with Visio, see tests/visio/remote.py)")
    if not remote.available():
        pytest.skip(f"Visio machine {os.environ['VISIO_SSH']} not reachable")
    return run.run(all_fixtures(), ROOT / "out" / "visio-check")


def _name(p: Path) -> str:
    return p.name.split(".")[0] + ".vsdx"


@pytest.mark.parametrize("fixture", all_fixtures(), ids=lambda p: p.name)
@pytest.mark.parametrize("check", CHECKS)
def test_visio(visio_run, fixture, check):
    assert not visio_run["conversion_errors"], visio_run["conversion_errors"]
    f = visio_run["files"][_name(fixture)]
    problems = f["checks"][check]
    assert not problems, "\n".join(problems[:40])


@pytest.mark.parametrize("name", sorted(SSIM_VISIO))
def test_visio_render_similar(visio_run, name):
    f = visio_run["files"].get(name)
    if f is None:
        pytest.skip(f"{name} not among the fixtures")
    scores = [p["ssim"] for p in f["pages"] if p["ssim"] is not None]
    if not scores:
        pytest.skip("no draw.io render (draw.io Desktop not installed?)")
    assert min(scores) >= SSIM_VISIO[name], f"SSIM {scores} < {SSIM_VISIO[name]}"


# --- --icons vector (stage 6): the icon fixtures again, icons as Visio shapes ---------------------
VECTOR_SSIM = {"icons.vsdx": 0.92, "house-style.vsdx": 0.94, "ring-censored.vsdx": 0.97}  # measured 0.945 / 0.963 / (at screen resolution) 0.991


def _vector_fixtures() -> list[Path]:
    return [p for p in all_fixtures() if _name(p) in VECTOR_SSIM]


@pytest.fixture(scope="session")
def visio_vector_run(visio_run):  # after the main run (one Visio job at a time)
    import run

    return run.run(_vector_fixtures(), ROOT / "out" / "visio-check-vector", icons="vector")


@pytest.mark.parametrize("fixture", _vector_fixtures(), ids=lambda p: p.name)
def test_visio_vector_icons(visio_vector_run, fixture):
    assert not visio_vector_run["conversion_errors"], visio_vector_run["conversion_errors"]
    f = visio_vector_run["files"][_name(fixture)]
    problems = [f"{k}: {p}" for k, v in f["checks"].items() for p in v]
    assert not problems, "\n".join(problems[:40])
    scores = [p["ssim"] for p in f["pages"] if p["ssim"] is not None]
    if scores:
        assert min(scores) >= VECTOR_SSIM[_name(fixture)], scores


def test_visio_date_field(visio_run):
    """%date{yyyy}% (data.drawio) is a Visio date field: Visio shows the current year."""
    import datetime as dt
    import json

    raw = json.loads((ROOT / "out" / "visio-check" / "visio" / "data.json").read_text(encoding="utf-8-sig"))
    shown = [s.get("shown") for p in raw["pages"] for s in p["shapes"] if (s.get("text") or "").startswith("page Main")]
    assert shown == [f"page Main 1/2 %unknown% {dt.date.today().year}"]
