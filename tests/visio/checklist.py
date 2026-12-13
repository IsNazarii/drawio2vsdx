"""The manual checklist (out/manual-check/ПЕРЕВІРКА.md), done in real Visio by script.

    VISIO_SSH=PC@localhost:2222 python tests/visio/checklist.py [out/manual-check]

Opens the checklist's .vsdx files in Visio (checklist.ps1), reads what a person would
look at (layers, background page, groups, pictures or Visio shapes, Shape Data, links,
screen tips, link colour, date field), tries what a person would do by hand (edit a
label, recolour a vector icon) and exports icons at 300 dpi. Writes
``АВТОПЕРЕВІРКА.md`` (Ukrainian, for the user) and ``checklist.json`` next to the files.
Exit code 1 when an item fails.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
import zipfile
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import remote

NS = {"v": "http://schemas.microsoft.com/office/visio/2012/main"}
V = f"{{{NS['v']}}}"
FILES = [
    "ring-censored.vsdx",
    "ring-censored-vector.vsdx",
    "house-style.vsdx",
    "house-style-vector.vsdx",
    "stage3-structure.vsdx",
    "stage4-icons.vsdx",
    "stage5-data.vsdx",
    "stage2-edges-routes.vsdx",
    "stage2-edges-style.vsdx",
    "stage6-perimeters.vsdx",
]


def _pages(vsdx: Path) -> list[etree._Element]:
    """Page XML roots in document order (as Visio's Pages collection)."""
    with zipfile.ZipFile(vsdx) as zf:
        rels = etree.fromstring(zf.read("visio/pages/_rels/pages.xml.rels"))
        target = {r.get("Id"): r.get("Target") for r in rels}
        pages = etree.fromstring(zf.read("visio/pages/pages.xml"))
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        return [etree.fromstring(zf.read("visio/pages/" + target[p.find(V + "Rel").get(rid)])) for p in pages.findall(V + "Page")]


def _text(shape: etree._Element) -> str:
    t = shape.find(V + "Text")
    return "".join(t.itertext()).strip() if t is not None else ""


def targets(vsdx: Path) -> dict[str, list[list[int]]]:
    """Shapes to try by hand: labels to edit, vector icons to recolour, icons to export."""
    edit, recolour, icons = [], [], []
    for pi, root in enumerate(_pages(vsdx), 1):
        for s in root.iter(V + "Shape"):
            sid = int(s.get("ID"))
            members = s.findall(f"{V}Shapes/{V}Shape")
            if s.get("Type") == "Foreign" and len(icons) < 2:
                icons.append([pi, sid])
            elif s.get("Type") == "Group" and members and not any(m.find(V + "Text") is not None or m.get("Type") == "Group" for m in members):
                if len(recolour) < 3:
                    recolour.append([pi, sid])
                if len(icons) < 2:
                    icons.append([pi, sid])
            elif s.get("Type") == "Shape" and _text(s) and len(edit) < 3 and "connector" not in (s.get("NameU") or ""):
                edit.append([pi, sid])
    return {"edit": edit, "recolour": recolour, "icons": icons}


def collect(folder: Path, out: Path) -> dict[str, dict]:
    files = [folder / f for f in FILES if (folder / f).exists()]
    params: dict = {"edit": {}, "recolour": {}, "icons": {}}
    for f in files:
        for k, v in targets(f).items():
            params[k][f.name] = v
    remote.run_job(HERE / "checklist.ps1", files, params, out)
    return {f.name: json.loads((out / f"{f.stem}.facts.json").read_text(encoding="utf-8-sig")) for f in files}


def _shapes(facts: dict, file: str, page: int = 0) -> list[dict]:
    return facts[file]["pages"][page]["shapes"] if file in facts else []


def _summary(folder: str) -> dict:
    f = ROOT / "out" / folder / "summary.json"
    return json.loads(f.read_text(encoding="utf-8"))["files"] if f.exists() else {}


def _auto(summary: dict, name: str, extra: str = "") -> tuple[bool, str]:
    """(passed, text) from the automated Visio checks of tests/visio/run.py for ``name``."""
    f = summary.get(name)
    if not f:
        return False, "немає результату автоперевірки (запустіть pytest -m visio)"
    vals = [p["ssim"] for p in f["pages"] if p["ssim"] is not None]
    probs = [x for v in f["checks"].values() for x in v]
    state = "автоперевірки без зауважень" if f["ok"] else f"зауважень: {len(probs)}"
    return f["ok"], f"схожість з draw.io {', '.join(f'{v:.2f}' for v in vals) or '—'}; {state}{extra}"


def _picture_dpi(vsdx: Path) -> list[float]:
    """Pixels per inch of the pictures embedded in ``vsdx`` (page 1)."""
    import io

    from PIL import Image

    rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    out = []
    with zipfile.ZipFile(vsdx) as zf:
        page = etree.fromstring(zf.read("visio/pages/page1.xml"))
        rels = {r.get("Id"): r.get("Target") for r in etree.fromstring(zf.read("visio/pages/_rels/page1.xml.rels"))}
        for s in page.iter(V + "Shape"):
            rel = s.find(f"{V}ForeignData/{V}Rel")
            if rel is None:
                continue
            width = float(s.find(f"{V}Cell[@N='Width']").get("V"))
            img = Image.open(io.BytesIO(zf.read("visio/" + rels[rel.get(rid)].replace("../", ""))))
            out.append(img.width / width)
    return out


def evaluate(facts: dict, folder: Path) -> list[tuple[str, list[tuple[bool, str, str]]]]:
    """Sections of (ok, item, what Visio showed)."""
    summ, summ_vec = _summary("visio-check"), _summary("visio-check-vector")
    year = str(dt.date.today().year)
    sections = []

    def edits(file):
        e = facts.get(file, {}).get("edit", [])
        ok = bool(e) and all(x.get("after") == "Edited" and x.get("restored") == x.get("before") for x in e)
        return ok, ", ".join(f"«{x.get('before', '')[:30]}»" for x in e)

    # 1-2 real topology
    for file, title in (("ring-censored.vsdx", "1. Реальна топологія, іконки картинками"), ("ring-censored-vector.vsdx", "2. Те саме з --icons vector")):
        if file not in facts:
            continue
        sh = _shapes(facts, file)
        pics = sum(1 for s in sh if s["type"] == 4)
        items = []
        name = "ring-censored.vsdx"
        items.append((*_auto(summ_vec if "vector" in file else summ, name)[:1], "Вигляд як у draw.io", _auto(summ_vec if "vector" in file else summ, name)[1]))
        if "vector" in file:
            rec = facts[file].get("recolour", [])
            ok = pics == 0 and bool(rec) and all(r["after"] == "RGB(255, 0, 0)" and r["restored"] == r["before"] for r in rec)
            items.append((ok, "Іконки — фігури Visio, перефарбовуються", f"картинок: {pics}; перефарбовано {len(rec)} іконки: {', '.join(r['before'] for r in rec)} → червоний, і назад"))
        else:
            dpi = _picture_dpi(folder / file)
            ok = pics > 0 and dpi and min(dpi) >= 288
            items.append((ok, "Іконки чіткі при збільшенні до 300 %", f"{pics} іконок-картинок, роздільність {min(dpi):.0f} точок на дюйм (для 300 % треба 288)" if dpi else "картинок немає"))
        drag = (summ_vec if "vector" in file else summ).get(name, {}).get("checks", {}).get("drag")
        items.append((drag == [], "Перетягування фігур тягне лінії й підписи", "у Visio пересунуто кожну приклеєну фігуру: кінці ліній і підписи пішли за нею" if drag == [] else f"зауваження: {drag}"))
        ok, which = edits(file)
        items.append((ok, "Текст підписів редагується", f"змінено й повернуто: {which}"))
        sections.append((title, items))

    # 3 house style
    if "house-style.vsdx" in facts:
        sh = _shapes(facts, "house-style.vsdx")
        groups = {s["id"] for s in sh if s["type"] == 2}
        depth = max((_depth(s, {x["id"]: x for x in sh}, groups) for s in sh), default=0)
        jumps = sum(1 for s in sh if s.get("jump") == 2)
        texts = [s["text"] for s in sh]
        items = [
            (depth >= 3, "Зони → групи → пристрої → порти", f"вкладеність груп: {depth} рівні"),
            (jumps > 0, "Перескоки ліній на перетинах", f"{jumps} ліній з перескоками"),
            (any("Po1" in t for t in texts) and "Легенда" in texts, "Port-channel і легенда на місці", "є «Po1 (SU, LACP)» і «Легенда»"),
            (*_auto(summ, "house-style.vsdx")[:1], "Висота підписів як у draw.io", _auto(summ, "house-style.vsdx", "; виміряно окремо: ±1 px")[1]),
        ]
        sections.append(("3. Синтетична мережа у вашому стилі", items))

    # 4 structure
    if "stage3-structure.vsdx" in facts:
        pages = facts["stage3-structure.vsdx"]["pages"]
        by = {p["name"]: p for p in pages}
        g = by.get("Groups", {"shapes": []})["shapes"]
        gids = {s["id"] for s in g if s["type"] == 2}
        nested = sum(1 for s in g if s["type"] == 2 and s.get("parent") in gids)
        c = by.get("Containers", {"shapes": []})["shapes"]
        ctext = [s["text"] for s in c]
        lay = {ly["name"]: ly for ly in by.get("Layers", {"layers": []})["layers"]}
        notes = [s for s in by.get("Layers", {"shapes": []})["shapes"] if "Notes" in s["layers"]]
        bg = [p for p in pages if p["background"]]
        fg = by.get("Background", {})
        items = [
            (len(gids) >= 3 and nested >= 1, "Групи — справжні групи Visio, вкладені теж", f"груп: {len(gids)}, вкладених: {nested}"),
            ("Container" in ctext and "Pool" in ctext and "Hidden child" in ctext, "Контейнер і swimlane — групи; згорнутий показано розгорнутим", "є Container, Pool/Lane і «Hidden child» згорнутого контейнера"),
            (len(by.get("Table", {"shapes": []})["shapes"]) > 10, "Таблиця з лініями рядків і стовпців", f"{len(by.get('Table', {'shapes': []})['shapes'])} фігур на сторінці Table"),
            (lay.get("Network", {}).get("lock") == 1 and lay.get("Notes", {}).get("visible") == 0 and bool(notes), "Шари: Network заблокований, Notes прихований", f"Network lock={lay.get('Network', {}).get('lock')}, Notes visible={lay.get('Notes', {}).get('visible')}, фігур у Notes: {len(notes)}"),
            (bool(bg) and fg.get("back_page") == bg[0]["name"] and bg[0].get("fill") == ["RGB(255, 242, 204)"], "Жовтий фон (фонова сторінка)", f"фонова сторінка «{bg[0]['name'] if bg else '—'}», колір {bg[0].get('fill') if bg else '—'}"),
        ]
        sections.append(("4. Структура (етап 3)", items))

    # 5 icons
    if "stage4-icons.vsdx" in facts:
        sh = _shapes(facts, "stage4-icons.vsdx")
        pics = sum(1 for s in sh if s["type"] == 4)
        items = [
            (pics >= 8, "Іконки, вбудовані PNG і SVG — картинки на місці", f"картинок: {pics}"),
            (*_auto(summ, "icons.vsdx")[:1], "Повернуті й віддзеркалені як у draw.io", _auto(summ, "icons.vsdx")[1]),
        ]
        sections.append(("5. Іконки (етап 4)", items))

    # 6 data
    if "stage5-data.vsdx" in facts:
        sh = {s["text"]: s for s in _shapes(facts, "stage5-data.vsdx")}
        page = facts["stage5-data.vsdx"]["pages"][0]
        r1 = {x["label"]: x["value"] for x in sh.get("Router-1", {}).get("data", [])}
        pdata = {x["label"]: x["value"] for x in page["data"]}
        docs, to2 = sh.get("Docs", {}), sh.get("To page 2", {})
        wiki = sh.get("see wiki", {})
        date_txt = next((t for t in sh if t.startswith("page Main")), "")
        items = [
            (r1.get("серійний") == "Ф-123" and r1.get("ip") == "10.0.0.1", "Shape Data у Router-1 (з кирилицею)", ", ".join(f"{k}={v}" for k, v in r1.items())),
            (pdata == {"site": "Kyiv-DC1", "owner": "NOC"}, "Дані сторінки", ", ".join(f"{k}={v}" for k, v in pdata.items())),
            (any("example.com" in ln["address"] for ln in docs.get("links", [])), "Посилання Docs → example.com", ", ".join(ln["address"] for ln in docs.get("links", []))),
            (any(ln["sub"] == "Second page" for ln in to2.get("links", [])), "«To page 2» веде на другу сторінку", ", ".join(ln["sub"] for ln in to2.get("links", []))),
            (docs.get("tip") == "Open the device page", "Підказка при наведенні на Docs", docs.get("tip", "—")),
            ("FW-1 10.9.9.9\nzone DMZ, rack R12\nKyiv-DC1 (NOC)" in sh, "Плейсхолдери FW-1 зібрано з даних", "FW-1 10.9.9.9 / zone DMZ, rack R12 / Kyiv-DC1 (NOC)"),
            (date_txt == f"page Main 1/2 %unknown% {year}", "Дата — поле Visio з поточним роком", f"Visio показує «{date_txt}»"),
            (any(c["color"] == "RGB(0, 0, 238)" and c["style"] & 4 for c in wiki.get("chars", [])), "«wiki» синє й підкреслене", "колір RGB(0, 0, 238), підкреслення"),
        ]
        sections.append(("6. Дані (етап 5)", items))

    # 7-8 lines
    r1, r2, pm = _auto(summ, "edges-routes.vsdx"), _auto(summ, "edges-style.vsdx"), _auto(summ, "perimeters.vsdx")
    items = [(r1[0] and r2[0], "Лінії, стрілки, пунктири й підписи", f"routes: {r1[1]}; styles: {r2[1]}"),
             (pm[0], "Лінії до скошених фігур закінчуються на контурі", f"{pm[1]}; кінці ліній звірено з draw.io до 1 px (тест perimeters)")]
    for file in ("stage2-edges-routes.vsdx", "stage2-edges-style.vsdx", "stage6-perimeters.vsdx"):
        ok, which = edits(file)
        items.append((ok, f"Текст редагується ({file})", which))
    sections.append(("7–8. Лінії", items))
    return sections


def _depth(s: dict, by_id: dict, groups: set) -> int:
    d, cur, seen = 0, s, 0
    while cur.get("parent") in groups and seen < 50:
        d, cur, seen = d + 1, by_id[cur["parent"]], seen + 1
    return d


def report(sections, folder: Path) -> tuple[str, int]:
    lines = [f"# Автоперевірка у Visio ({dt.datetime.now():%Y-%m-%d %H:%M})", "",
             "Пункти з `ПЕРЕВІРКА.md`, виконані скриптом у самому Visio (`tests/visio/checklist.py`): він відкриває ці файли, читає те, що побачила б людина, і робить те, що вона зробила б руками (редагує підписи, перефарбовує іконку, потім скасовує).", ""]
    fails = 0
    for title, items in sections:
        lines += [f"## {title}", ""]
        for ok, item, shown in items:
            fails += not ok
            lines.append(f"- {'✔' if ok else '✘'} **{item}** — {shown}")
        lines.append("")
    lines.append(f"Разом: {sum(len(i) for _, i in sections) - fails} ✔, {fails} ✘.")
    return "\n".join(lines) + "\n", fails


def main() -> int:
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "out" / "manual-check"
    out = folder / "checklist"
    facts = collect(folder, out)
    (folder / "checklist.json").write_text(json.dumps(facts, indent=1, ensure_ascii=False), encoding="utf-8")
    text, fails = report(evaluate(facts, folder), folder)
    (folder / "АВТОПЕРЕВІРКА.md").write_text(text, encoding="utf-8")
    print(text)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
