"""Convert draw.io files, check them in real Visio (Windows over SSH), write an HTML report.

    VISIO_SSH=PC@localhost:2222 python tests/visio/run.py [files or folders ...] [-o out/visio-check]

Without arguments: every fixture in tests/fixtures/features and tests/fixtures/real.
The report (``index.html``) shows, per file: the checks of tests/visio/analyze.py, the
draw.io render next to the Visio render (``Page.Export``) and their SSIM, and the
converter's report. ``summary.json`` holds the same data for tests and scripts.
Exit code 1 when any check failed.
"""

from __future__ import annotations

import argparse
import html
import json
import shutil
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
ROOT = TESTS.parent
sys.path[:0] = [str(TESTS), str(HERE), str(ROOT)]

import analyze
import remote
import tools
from conftest import all_fixtures
from imgcompare import ssim

SUFFIXES = (".drawio", ".xml", ".drawio.svg", ".drawio.png")


def _inputs(args: list[str]) -> list[Path]:
    if not args:
        return all_fixtures()
    out: list[Path] = []
    for a in map(Path, args):
        if a.is_dir():
            out += sorted(p for p in a.rglob("*") if p.name.endswith(SUFFIXES))
        else:
            out.append(a)
    return out


def drawio_pngs(src: Path, n_pages: int, out_dir: Path) -> list[Path | None]:
    exe = tools.drawio()
    out_dir.mkdir(parents=True, exist_ok=True)
    if exe is None:
        return [None] * n_pages
    pngs: list[Path | None] = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:  # own profile: runs do not share a cache
        for i in range(n_pages):
            png = out_dir / f"{src.name.split('.')[0]}-drawio-p{i + 1}.png"
            try:  # scale 3: the resolution of check.ps1
                pngs.append(tools.drawio_export(exe, src, png, "png", page_index=i + 1, extra=["-s", "3", f"--user-data-dir={profile}"]))
            except (RuntimeError, OSError):
                pngs.append(None)
    return pngs


def run(inputs: list[Path], out: Path, drag_limit: int = 40, icons: str = "image") -> dict:
    if out.exists():
        shutil.rmtree(out)
    conv = out / "vsdx"
    cases: dict[str, analyze.Case] = {}
    conversion_errors: dict[str, str] = {}
    for src in inputs:
        name = src.name.split(".")[0] + ".vsdx"
        if name in cases:
            name = f"{src.parent.name}-{name}"
        try:
            cases[name] = analyze.convert_case(src, conv, name, icons)
        except Exception as exc:  # noqa: BLE001 - reported, the other files still run
            conversion_errors[str(src)] = repr(exc)
    t0 = time.monotonic()
    results = remote.check_files([c.vsdx for c in cases.values()], out / "visio", drag_limit=drag_limit) if cases else {}
    visio_secs = time.monotonic() - t0
    summary = {"visio_seconds": round(visio_secs, 1), "conversion_errors": conversion_errors, "files": {}}
    with ThreadPoolExecutor(4) as pool:
        renders = {
            name: pool.submit(drawio_pngs, case.source, len(results.get(name, {}).get("pages") or []), out / "drawio")
            for name, case in cases.items()
        }
    for name, case in cases.items():
        res = results.get(name, {"missing": True})
        checks = analyze.run_checks(res, case)
        pages = res.get("pages") or []
        refs = renders[name].result()
        imgs = []
        for page, ref in zip(pages, refs):
            vis = out / "visio" / page["png"] if page.get("png") else None
            score = ssim(ref, vis) if ref and vis and vis.exists() else None
            imgs.append({"page": page["index"], "name": page.get("name"), "drawio": _rel(ref, out), "visio": _rel(vis, out), "ssim": score})
        summary["files"][name] = {
            "source": str(case.source),
            "checks": checks,
            "ok": not any(checks.values()),
            "pages": imgs,
            "visio_copy": res.get("saved_copy"),
        }
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "index.html").write_text(render_html(summary), encoding="utf-8")
    return summary


def _rel(p: Path | None, base: Path) -> str | None:
    return str(p.relative_to(base)) if p else None


def render_html(summary: dict) -> str:
    e = html.escape
    rows = []
    for name, f in summary["files"].items():
        status = "ok" if f["ok"] else "fail"
        checks = "".join(
            f"<li class='{'fail' if probs else 'ok'}'><b>{e(k)}</b>: "
            + ("ok" if not probs else "<ul>" + "".join(f"<li>{e(p)}</li>" for p in probs[:30]) + (f"<li>… {len(probs) - 30} more</li>" if len(probs) > 30 else "") + "</ul>")
            + "</li>"
            for k, probs in f["checks"].items()
        )
        pages = "".join(
            f"<div class='page'><div>page {p['page']} {e(p['name'] or '')} — SSIM {_num(p['ssim'])}</div>"
            f"<div class='pair'><figure><figcaption>draw.io</figcaption>{_img(p['drawio'])}</figure>"
            f"<figure><figcaption>Visio</figcaption>{_img(p['visio'])}</figure></div></div>"
            for p in f["pages"]
        )
        rows.append(f"<section class='{status}'><h2>{e(name)} <small>{e(f['source'])}</small> — {status.upper()}</h2><ul>{checks}</ul>{pages}</section>")
    errs = "".join(f"<li>{e(k)}: {e(v)}</li>" for k, v in summary["conversion_errors"].items())
    n_ok = sum(f["ok"] for f in summary["files"].values())
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>drawio2vsdx — Visio check</title>
<style>body{{font-family:sans-serif;margin:20px}} section{{border-left:6px solid #2a2;padding:4px 12px;margin:16px 0}}
section.fail{{border-color:#c22}} li.fail{{color:#a00}} li.ok{{color:#070}} .pair{{display:flex;gap:12px;align-items:flex-start}}
figure{{margin:0;border:1px solid #ccc;padding:4px;max-width:48%}} img{{max-width:100%}} small{{color:#777;font-weight:normal}}</style></head>
<body><h1>Visio check: {n_ok}/{len(summary['files'])} files pass</h1><p>Visio time {summary['visio_seconds']} s</p>
{'<h2>Conversion errors</h2><ul>' + errs + '</ul>' if errs else ''}{''.join(rows)}</body></html>"""


def _num(x: float | None) -> str:
    return "" if x is None else f"{x:.3f}"


def _img(src: str | None) -> str:
    return f"<img src='{html.escape(src)}'>" if src else "<i>no image</i>"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="*")
    ap.add_argument("-o", "--output", type=Path, default=ROOT / "out" / "visio-check")
    ap.add_argument("--drag-limit", type=int, default=40, help="max shapes moved per page in the drag test")
    ap.add_argument("--icons", default="image", choices=("image", "vector", "placeholder"), help="how icons are converted")
    a = ap.parse_args(argv)
    if not remote.available():
        print("Visio machine not reachable: set VISIO_SSH=user@host[:port]", file=sys.stderr)
        return 2
    summary = run(_inputs(a.inputs), a.output, a.drag_limit, a.icons)
    bad = [n for n, f in summary["files"].items() if not f["ok"]]
    for n, f in summary["files"].items():
        print(f"{'OK  ' if f['ok'] else 'FAIL'} {n}  " + "  ".join(f"{k}:{len(v)}" for k, v in f["checks"].items() if v)
              + "  ssim " + " ".join("-" if p["ssim"] is None else f"{p['ssim']:.3f}" for p in f["pages"]))
    print(f"report: {a.output / 'index.html'}  (Visio {summary['visio_seconds']} s)")
    return 1 if bad or summary["conversion_errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
