from __future__ import annotations

import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TESTS / "fixtures"))

FEATURES = TESTS / "fixtures" / "features"
REAL = TESTS / "fixtures" / "real"
SUFFIXES = (".drawio", ".xml", ".drawio.svg", ".drawio.png")


def all_fixtures() -> list[Path]:
    files = [p for p in sorted(FEATURES.iterdir()) if p.name.endswith(SUFFIXES)]
    if REAL.is_dir():
        files += [p for p in sorted(REAL.rglob("*")) if p.name.endswith(SUFFIXES)]
    return files


@pytest.fixture(params=all_fixtures(), ids=lambda p: p.name)
def fixture_file(request) -> Path:
    return request.param


@pytest.fixture(autouse=True)
def _icons_isolated(monkeypatch, tmp_path_factory, request):
    """Icon pictures (stage 4) need draw.io Desktop, which not every machine has.

    Unit tests run as if draw.io were missing (placeholders, deterministic); tests marked
    ``render``, ``visio`` or ``icons`` use the real draw.io found by tests/tools.py. The
    icon cache always goes to a temporary folder, never to the user's cache.
    """
    cache = tmp_path_factory.mktemp("user-cache")  # per test: no hits from earlier tests
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache))
    monkeypatch.setenv("LOCALAPPDATA", str(cache))
    if any(m in request.keywords for m in ("render", "visio", "icons")):
        import tools

        exe = tools.drawio()
        if exe is not None:
            monkeypatch.setenv("DRAWIO_PATH", str(exe))
    else:
        monkeypatch.setattr("drawio2vsdx.icons.find_drawio", lambda explicit=None: None)
