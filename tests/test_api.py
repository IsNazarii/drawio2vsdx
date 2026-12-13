"""The public Python API (docs/python-api.md): names importable from the package root,
outputs to paths and file objects, the report, errors, the shared icon cache."""

from __future__ import annotations

import io
import threading
import zipfile
from pathlib import Path

import pytest

import drawio2vsdx
from drawio2vsdx import (
    ConversionError,
    ConvertOptions,
    DecodeError,
    Level,
    Report,
    WriteOptions,
    convert,
)
from drawio2vsdx.icons import _cache_put
from drawio2vsdx.validate import check_vsdx

FEATURES = Path(__file__).parent / "fixtures" / "features"
OFFLINE = ConvertOptions(write=WriteOptions(icons="placeholder"))


def test_public_names():
    assert set(drawio2vsdx.__all__) >= {"convert", "ConvertOptions", "WriteOptions", "Report", "Level", "ConversionError", "DecodeError", "RenderError"}
    assert WriteOptions().icons == "vector"  # D-057


def test_convert_to_str_path(tmp_path):
    out = tmp_path / "out.vsdx"
    report = convert(str(FEATURES / "data.drawio"), str(out), OFFLINE)
    assert isinstance(report, Report)
    assert check_vsdx(out) == []


@pytest.mark.parametrize("kind", ["bytesio", "file"])
def test_convert_to_file_object(kind, tmp_path):
    with io.BytesIO() if kind == "bytesio" else open(tmp_path / "x.vsdx", "w+b") as f:
        convert(FEATURES / "multipage-compressed.drawio", f, ConvertOptions(pages="1"))
        f.seek(0)
        with zipfile.ZipFile(f) as zf:
            assert "visio/pages/page1.xml" in zf.namelist()


def test_report_is_shared_and_json(tmp_path):
    report = Report()
    report.file = "a.drawio"
    convert(FEATURES / "data.drawio", io.BytesIO(), OFFLINE, report)
    assert report.entries and all(e.file == "a.drawio" for e in report.entries)
    assert all(isinstance(e.level, Level) for e in report.entries)
    import json

    data = json.loads(report.to_json())
    assert set(data) == {"summary", "entries"}
    assert {"level", "code", "count", "message", "files"} <= set(data["summary"][0])


def test_errors(tmp_path):
    bad = tmp_path / "bad.drawio"
    bad.write_text("<html/>", encoding="utf-8")
    with pytest.raises(DecodeError):
        convert(bad, io.BytesIO())
    with pytest.raises(ConversionError):
        convert(FEATURES / "data.drawio", io.BytesIO(), ConvertOptions(pages="99"))
    out = tmp_path / "never.vsdx"
    with pytest.raises(ConversionError):
        convert(FEATURES / "data.drawio", out, ConvertOptions(pages="nope"))
    assert not out.exists()


def test_cache_writes_are_atomic(tmp_path):
    """Several workers sharing one cache folder: every reader sees a whole file."""
    target = tmp_path / "cache" / "k.png"
    blobs = [bytes([i]) * 200_000 for i in range(8)]
    seen: list[bytes] = []
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            if target.exists():
                seen.append(target.read_bytes())

    t = threading.Thread(target=reader)
    t.start()
    writers = [threading.Thread(target=_cache_put, args=(target, b)) for b in blobs * 5]
    for w in writers:
        w.start()
    for w in writers:
        w.join()
    stop.set()
    t.join()
    assert target.read_bytes() in blobs
    assert all(s in blobs for s in seen)
    assert list(target.parent.iterdir()) == [target]  # no temporary files left


def test_cache_not_writable_is_not_an_error(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_bytes(b"")
    _cache_put(blocker / "k.png", b"data")  # parent is a file: ignored
    assert list(tmp_path.iterdir()) == [blocker]
