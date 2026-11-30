"""Standalone comparison figures from bench/results, written to docs/images/ as SVG and PNG.

    uv run python bench/figures.py

PNGs are rendered by headless Google Chrome (no project dependency). Also writes docs/images/CREDITS.md from each
pictured project's own 3D/3dmodel.model metadata. The drawing helpers (strips of to-scale plate thumbnails) are
shared with bench/page.py.
"""

import json
import math
import re
import subprocess
import tempfile
import zipfile
from html import escape, unescape
from pathlib import Path

import shapely

BENCH = Path(__file__).parent
R = BENCH / "results"
OUT = BENCH.parent / "docs" / "images"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
W = 2000  # figure width, px
BG, INK, MUTED, BED, BED_LINE, KEEP, PART, PART_LINE = (
    "#f7f7f3", "#1b2420", "#5d6963", "#e4e7e1", "#8c968f", "#eab0aa", "#3f7fbf", "#17324f")  # fmt: skip
COLUMNS = ("Original (as saved)", "Bambu Studio auto-arrange", "plateful")
FONT = "Helvetica Neue, Helvetica, Arial, sans-serif"


# ---------- reading results ----------


def load(case: str) -> dict:
    return json.loads((R / f"{case}.json").read_text())


def columns(d: dict) -> list[list[tuple[dict, str]]]:
    """Saved, Bambu and like-for-like plateful plates of every group, each plate with its group name. The
    like-for-like run is the one at Bambu's gap when there is one (bench/run.py adds it only when that gap is wider)."""
    cols = [[], [], []]
    for g in d["groups"]:
        saved, bambu, ours, *matched = g["layouts"]
        for k, la in enumerate((saved, bambu, matched[0] if matched else ours)):
            cols[k] += [(p, g["name"]) for p in la["plates"]]
    return cols


def gap_note(d: dict) -> str:
    gaps = [g["bambu_gap"] for g in d["groups"] if len(g["layouts"]) > 3]
    return f"Bambu Studio left {max(gaps):.0f} mm between parts, so plateful ran at that gap too" if gaps else ""


def colours(d: dict) -> dict[str, str]:
    """Group name -> its first filament's colour from the project, for per-filament real cases; others default."""
    if d.get("mode") != "per-filament":
        return {}
    with zipfile.ZipFile(Path(d["project"]).expanduser()) as z:
        fc = json.loads(z.read("Metadata/project_settings.config")).get("filament_colour") or []
    out = {}
    for g in d["groups"]:
        first = int(re.findall(r"\d+", g["name"])[0])
        if first <= len(fc):
            out[g["name"]] = fc[first - 1][:7]
    return out


def credit(path: str) -> dict:
    with zipfile.ZipFile(Path(path).expanduser()) as z:
        text = z.read("3D/3dmodel.model")[:200_000].decode(errors="replace")
    meta = dict(re.findall(r'<metadata name="(Title|Designer|ProfileTitle|ProfileUserName)">([^<]*)</metadata>', text))
    return {k: unescape(meta.get(k, "")) for k in ("Title", "Designer", "ProfileTitle", "ProfileUserName")}


# ---------- drawing ----------


def simplify(path: str, tol=0.1) -> str:
    """Drawing only: each ring of an SVG path string simplified by `tol` mm, invisible at thumbnail scale."""
    out = []
    for ring in path.split("M")[1:]:
        pts = [tuple(map(float, p.split(","))) for p in ring.replace("Z", "").replace("L", " ").split()]
        if len(pts) > 8:
            pts = list(shapely.simplify(shapely.LineString(pts), tol, preserve_topology=False).coords)
        out.append("M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z")
    return " ".join(out)


def plate(d, p, x, y, w, fills=None, group=None):
    """One plate drawn to scale, `w` px wide, top-left at (x, y); y up inside, as on the printer."""
    s = w / d["width"]
    fill = (fills or {}).get(group, PART)
    parts = "".join(f'<path d="{simplify(q)}"/>' for q in p["paths"])
    return (f'<g transform="translate({x:.1f} {y + d["depth"] * s:.1f}) scale({s:.4f} {-s:.4f})" fill-rule="evenodd">'
            f'<rect width="{d["width"]}" height="{d["depth"]}" fill="{BED}" stroke="{BED_LINE}" stroke-width="{1 / s:.2f}"/>'
            f'<path d="{d["keepout"]}" fill="{KEEP}"/>'
            f'<g fill="{fill}" stroke="{PART_LINE}" stroke-width="{1.2 / s:.2f}" stroke-linejoin="round">{parts}</g></g>')  # fmt: skip


def text(x, y, s, size, weight=400, colour=INK, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size}" font-weight="{weight}" '
            f'fill="{colour}" text-anchor="{anchor}">{escape(s)}</text>')  # fmt: skip


def plural(n, word="plate"):
    return f"{n} {word}{'' if n == 1 else 's'}"


def frame(body: str, height: float, title: str, subtitle: str, footer: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height:.0f}" viewBox="0 0 {W} {height:.0f}">'
            f'<rect width="100%" height="100%" fill="{BG}"/>' + text(60, 78, title, 46, 700) + text(60, 124, subtitle, 26, 400, MUTED)
            + body + text(60, height - 34, footer, 20, 400, MUTED)
            + text(W - 60, height - 34, "plateful", 30, 700, PART, "end") + "</svg>")  # fmt: skip


def three_columns(d: dict, title: str, subtitle: str, footer: str, first="Original (as saved)") -> str:
    """Three columns of plate thumbnails in a wrapping grid, each headed by its plate count."""
    cols, fills = columns(d), colours(d)
    gap, top, colw = 22, 175, (W - 120 - 2 * 60) / 3
    n = max(len(c) for c in cols)
    per_row = max(1, math.ceil(math.sqrt(n)))
    tw = (colw - (per_row - 1) * gap) / per_row
    th = tw * d["depth"] / d["width"]
    rows = math.ceil(n / per_row)
    body = ""
    for k, (name, col) in enumerate(zip((first, *COLUMNS[1:]), cols)):
        x0 = 60 + k * (colw + 60)
        body += text(x0, top, name, 28, 600) + text(x0, top + 62, plural(len(col)), 54, 700, PART if k == 2 else INK)
        for i, (p, grp) in enumerate(col):
            body += plate(d, p, x0 + (i % per_row) * (tw + gap), top + 90 + (i // per_row) * (th + gap), tw, fills, grp)
    return frame(body, top + 90 + rows * (th + gap) + 70, title, subtitle, footer)


def hero(d: dict, title: str, footer: str) -> str:
    """Two rows, Bambu and plateful, every plate of each on one line, parts in their filament's colour."""
    cols, fills = columns(d), colours(d)
    gap, top = 24, 200
    n = max(len(cols[1]), len(cols[2]))
    tw = (W - 120 - (n - 1) * gap) / n
    th = tw * d["depth"] / d["width"]
    body = ""
    for r, k in enumerate((1, 2)):
        y = top + r * (th + 120)
        body += text(60, y, f"{COLUMNS[k]}: {plural(len(cols[k]))}", 34, 700, PART if k == 2 else INK)
        for i, (p, grp) in enumerate(cols[k]):
            body += plate(d, p, 60 + i * (tw + gap), y + 24, tw, fills, grp)
    return frame(
        body,
        top + 2 * (th + 120) + 30,
        title,
        "One filament per plate, 2 mm between parts, same parts in both rows",
        footer,
    )


def gallery(figs: list[tuple[str, dict, str]]) -> str:
    """Four comparisons tiled 2 x 2: each tile is a small three-column strip."""
    tile_w, gap, top = (W - 120 - 60) / 2, 60, 170
    body, y_next = "", [top, top]
    for i, (title, d, first) in enumerate(figs):
        col, x0 = i % 2, 60 + (i % 2) * (tile_w + 60)
        y = y_next[col]
        cols, fills = columns(d), colours(d)
        cw = (tile_w - 2 * 24) / 3
        n = max(len(c) for c in cols)
        per_row = max(1, math.ceil(math.sqrt(n)))
        tw = (cw - (per_row - 1) * 8) / per_row
        th = tw * d["depth"] / d["width"]
        gaps = [g["bambu_gap"] for g in d["groups"] if len(g["layouts"]) > 3]
        body += text(x0, y, title + (f", both at Bambu's {max(gaps):.0f} mm gap" if gaps else ""), 26, 700)
        for k, (name, c) in enumerate(zip((first, "Bambu Studio", "plateful"), cols)):
            cx = x0 + k * (cw + 24)
            body += text(cx, y + 36, name, 18, 600, MUTED) + text(
                cx, y + 74, plural(len(c)), 32, 700, PART if k == 2 else INK
            )
            for j, (p, grp) in enumerate(c):
                body += plate(d, p, cx + (j % per_row) * (tw + 8), y + 90 + (j // per_row) * (th + 8), tw, fills, grp)
        y_next[col] = y + 90 + math.ceil(n / per_row) * (th + 8) + gap
    return frame(
        body,
        max(y_next) + 40,
        "Same parts, fewer plates",
        "Original layout, Bambu Studio's auto-arrange, and plateful",
        "Plates drawn to scale; red: keep-out zones",
    )


def png(svg_path: Path) -> Path:
    """Render with headless Chrome at the SVG's own pixel size."""
    m = re.search(r'height="(\d+)"', svg_path.read_text()[:300])
    out = svg_path.with_suffix(".png")
    with tempfile.TemporaryDirectory() as d:
        page = Path(d) / "f.html"
        page.write_text(
            f'<html><body style="margin:0;background:{BG}"><img src="{svg_path.resolve().as_uri()}"></body></html>'
        )
        subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--screenshot={out}",
                        f"--window-size={W},{m.group(1)}", f"--user-data-dir={d}/u", page.as_uri()],
                       capture_output=True, timeout=120, check=True)  # fmt: skip
    return out


# ---------- the figure list ----------

DESK = "real/RecommendedConfig_ModularRotatingDeskOrg-683170"
FIGURES = [  # (file stem, case, title)
    ("desk-pooled", DESK + "-pooled", "Desk organizer, every part on one filament"),
    ("bathroom-drawers", "real/Master_Bathroom_Drawers-15887e-pooled", "Bathroom drawer inserts"),
    (
        "dummy13",
        "real/Dummy_13_200_MALE_FEMALE_weapons_stand_b-50553a-pooled",
        "Dummy 13 figure kit at 200%, 105 parts",
    ),
    ("spartan", "real/Spartan_Master_Chief-6665e8-pooled", "Spartan articulated figure, 65 parts"),
    ("boxes-h1", "real/Boxes_H1-3eba20-pooled", "Gridfinity boxes, 24 parts"),
    ("all-bins", "real/All_Bins-577b63-pooled", "Large storage bins on an H2D"),
    ("bentobox", "real/BentoBoxV2-131d1e-pooled", "BentoBox V2"),
]


def puzzle_case(family: str) -> str | None:
    """The highest fill level where plateful finds one plate and Bambu does not."""
    s = json.loads((R / "summary.json").read_text())
    hits = [r for r in s["cases"] if r["suite"] == "synthetic" and r["status"] == "ok" and r["family"] == family
            and r["plateful"] == 1 and r["bambu"] > 1]  # fmt: skip
    return max(hits, key=lambda r: (r["fill"], -r["seed"]))["case"] if hits else None


def footer_for(d: dict) -> str:
    if "project" not in d:
        return f"Synthetic puzzle: pieces cut from {d['fill']}% of the plate, then scrambled. Plates to scale; red: keep-out."
    c = credit(d["project"])
    who = f"{c['Title'] or 'model'} by {c['Designer']}" if c["Designer"] else (c["Title"] or Path(d["project"]).name)
    return f"Model: {who}. Outlines only, plates to scale; red: keep-out zones."


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    written, used = [], []
    d = load(DESK + "-per-filament")
    written.append(("hero", hero(d, "Desk organizer: plateful vs Bambu Studio's auto-arrange", footer_for(d))))
    used.append(d)
    figs = [(stem, case, title) for stem, case, title in FIGURES if (R / f"{case}.json").exists()]
    for fam in ("jigsaw", "nested"):
        if case := puzzle_case(fam):
            figs.append((f"puzzle-{fam}", case, f"Puzzle with a known answer: {fam} pieces"))
    picked = {}
    for stem, case, title in figs:
        d = load(case)
        if "groups" not in d:
            print(f"skip {stem}: {d.get('skipped') or d.get('error')}")
            continue
        first = "Known one-plate answer" if "family" in d else "Original (as saved)"
        sub = gap_note(d) or ("2 mm between parts in every layout" if "family" not in d else
                              f"{d['fill']}% of the plate cut into {d['groups'][0]['parts']} pieces, then scrambled; 2 mm gaps")  # fmt: skip
        written.append((stem, three_columns(d, title, sub, footer_for(d), first)))
        picked[stem] = (title, d, first)
        if "project" in d:
            used.append(d)
    four = [picked[k] for k in ("desk-pooled", "spartan", "dummy13", "puzzle-nested") if k in picked]
    written.append(("gallery", gallery(four)))
    for stem, svg in written:
        f = OUT / f"{stem}.svg"
        f.write_text(svg)
        p = png(f)
        print(f"{f} {f.stat().st_size // 1024} KB, {p} {p.stat().st_size // 1024} KB")
    lines = ["# Credits", "", "The figures in this folder show the outlines of other people's models, laid out on build plates.",
             "Titles and designers are as recorded in each project file's own metadata (3D/3dmodel.model).", ""]  # fmt: skip
    for path in sorted({d["project"] for d in used}):
        c = credit(path)
        nr = "not recorded in the file"
        lines += [f"- **{c['Title'] or nr}**, designer: {c['Designer'] or nr}; print profile: "
                  f"{c['ProfileTitle'] or nr}, by {c['ProfileUserName'] or nr}; file: `{Path(path).name}`"]  # fmt: skip
    lines += ["", "The puzzle figures show generated shapes, not anyone's model."]
    (OUT / "CREDITS.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
