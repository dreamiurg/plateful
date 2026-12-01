"""Benchmark plateful against Bambu Studio's auto-arrange, hand layouts, and puzzles with a known one-plate answer.

    uv run python bench/run.py                      # both suites, the command's default time budget, 3 seeds
    uv run python bench/run.py --suite synthetic --seeds 5 --jobs 3 --force

Writes bench/results/{real,synthetic}/<case>.json and bench/results/summary.json, and prints the tables.
Restartable: a case whose JSON exists without an "error" key is skipped unless --force.
"""

import argparse
import hashlib
import itertools
import json
import math
import os
import random
import re
import resource
import subprocess
import sys
import tempfile
import time
import tomllib
import traceback
import zipfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from pathlib import Path

import shapely
from shapely import affinity
from shapely.geometry import Polygon, box

from plateful import threemf
from plateful.cli import DEFAULT_CLEARANCE, _parser, pack_and_save, pack_project
from plateful.model import Part, Placement, PlateSpec, placed
from plateful.pack import validate
from plateful.printer import bambu_binary, plate_from_settings, plate_from_toml, project_from_stls
from plateful.report import _path

sys.path.insert(0, str(Path(__file__).parents[1] / "tests"))
from make_fixtures import prism, write_stl

BENCH = Path(__file__).parent
RESULTS = BENCH / "results"
CLI = _parser()  # plateful runs with the command's own defaults
GAP_SLACK = 0.2  # Bambu's gap counts as "wider than ours" beyond DEFAULT_CLEARANCE + this
BAMBU_TIMEOUT = 300
SLICE_TIMEOUT = 900
FAMILIES = ("rects", "jigsaw", "nested")
FILLS = (50, 60, 70, 80, 90, 100)


# ---------- measuring a layout ----------


def by_plate(pairs):
    d = defaultdict(list)
    for plate, fp in pairs:
        d[plate].append(fp)
    return [d[k] for k in sorted(d)]


def min_gap(fps):
    if len(fps) < 2:
        return None
    _, dist = shapely.STRtree(fps).query_nearest(fps, exclusive=True, return_distance=True)
    return float(dist.min())


def layout(label, plates, usable_area, errors=()):
    """`usable_area` is the same for every layout of a case, so fills compare."""
    out = []
    for fps in plates:
        area = sum(f.area for f in fps)
        out.append({"paths": [_path(f) for f in fps], "area": area, "n": len(fps), "fill": round(area / usable_area, 4),
                    "bbox_area": round(box(*shapely.total_bounds(fps)).area, 1)})  # fmt: skip
    gaps = [g for g in map(min_gap, plates) if g is not None]
    return {"label": label, "plates": out, "plates_used": len(plates),
            "min_gap": round(min(gaps), 3) if gaps else None, "errors": list(errors)}  # fmt: skip


def plateful(project, clearance, budget):
    """pack_project with the command's defaults; returns (Packing, seconds)."""
    t = time.monotonic()
    packing = pack_project(project, clearance=clearance, time_budget=budget, rotation_step=CLI.get_default("rotation_step"),
                           algo=CLI.get_default("algo"), seed=CLI.get_default("seed"))  # fmt: skip
    return packing, round(time.monotonic() - t, 1)


def group_plates(packing, group):
    by_key = {p.key: p for p in group.parts}
    return by_plate((q.plate, placed(by_key[q.key], q)) for q in packing.placements if q.key in by_key)


# ---------- Bambu Studio ----------


def _unprintable(tag: str) -> str:
    if "printable=" in tag:
        return re.sub(r'printable="[^"]*"', 'printable="0"', tag)
    return tag.replace("<item", '<item printable="0"', 1)


def _rewrite(src: Path, out: Path, edit) -> Path:
    """A copy of the project with edit(entry name, bytes) -> bytes applied to every entry."""
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for info in zi.infolist():
            zo.writestr(info, edit(info.filename, zi.read(info.filename)))
    return out


def pooled_copy(src: Path, out: Path) -> Path:
    """Every part on filament 1: every extruder set to 1 and colour painting removed, for both packers."""

    def edit(name, data):
        if name == threemf.MODEL_SETTINGS:
            return re.sub(rb'key="extruder" value="\d+"', b'key="extruder" value="1"', data)
        if name.endswith(".model"):
            return re.sub(rb' paint_color="[^"]*"', b"", data)
        return data

    return _rewrite(src, out, edit)


def bambu_arrange(src: Path, keep: set[int], binary: str | None = None) -> threemf.Project:
    """Bambu Studio's global auto-arrange of a temp copy of `src` whose build items not in `keep` are unprintable,
    so Bambu arranges them apart and the loader ignores them. With one filament left Bambu reserves no prime tower.
    `binary` runs a fork with the same CLI instead, such as OrcaSlicer."""

    def edit(name, data):
        if name != threemf.MODEL:
            return data
        text, n = data.decode(), itertools.count()
        b = text.index("<build")
        tail = threemf.ITEM_TAG.sub(lambda m: m.group() if next(n) in keep else _unprintable(m.group()), text[b:])
        return (text[:b] + tail).encode()

    with tempfile.TemporaryDirectory() as d:
        inp = _rewrite(src, Path(d) / "in.3mf", edit)
        cmd = [binary or bambu_binary(), "--debug", "1", "--arrange", "1", "--allow-rotations", "--outputdir", d,
               "--export-3mf", "arr.3mf", str(inp)]  # fmt: skip
        subprocess.run(cmd, capture_output=True, timeout=BAMBU_TIMEOUT, check=True)
        return threemf.load(Path(d) / "arr.3mf")


def bambu_layout(src, parts, usable_area):
    try:
        arr = bambu_arrange(src, {p.key for p in parts})
    except (subprocess.SubprocessError, OSError, ValueError, shapely.errors.GEOSException) as e:
        return layout("Bambu auto-arrange [failed]", [], usable_area, [f"{type(e).__name__}: {e}"])
    errors = []
    if len(arr.parts) != len(parts):
        errors.append(f"Bambu left {len(parts) - len(arr.parts)} of {len(parts)} parts off every plate")
    want, got = sum(p.footprint.area for p in parts), sum(p.footprint.area for p in arr.parts)
    if abs(got - want) > 0.01 * want:
        errors.append(f"Bambu's footprints total {got:.0f} mm2, expected {want:.0f}")
    return layout("Bambu auto-arrange", by_plate((p.plate, p.footprint) for p in arr.parts), usable_area, errors)


def bambu_slice(path: Path) -> dict:
    """Bambu Studio's verdict on slicing every plate of `path`: "ok", "exit N" with its error text, or "timeout"."""
    with tempfile.TemporaryDirectory() as d:
        cmd = [bambu_binary(), "--slice", "0", "--outputdir", d, "--export-3mf", "sliced.3mf", str(path)]
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=SLICE_TIMEOUT)
        except subprocess.TimeoutExpired:
            return {"verdict": "timeout", "detail": f"no result in {SLICE_TIMEOUT} s"}
        res = json.loads(f.read_text()) if (f := Path(d) / "result.json").exists() else {}
        return {"verdict": "ok" if r.returncode == 0 else f"exit {r.returncode}",
                "detail": res.get("error_string", "").strip()[:200], "plates": len(res.get("sliced_plates", []))}  # fmt: skip


# ---------- one case: every group of a project, four layouts each ----------


def by_object(project) -> bool:
    """As plateful's CLI decides: the project's or any plate's own print sequence."""
    return "by object" in [
        project.settings.get("print_sequence"),
        *(kv.get("print_sequence") for kv in project.plate_settings),
    ]


def compare(project, src, budget, saved=None, saved_label="As saved", out_file=None):
    """Per group (plateful's own grouping): the saved layout, Bambu's, plateful's at 2 mm, and plateful's at Bambu's
    gap when that is wider. `saved` overrides the project's own placement (synthetic: the known answer). With
    `out_file` the 2 mm layout is the command's whole run (`pack_and_save`), written there for the slicer. A plate
    plateful leaves as it is has no Bambu run: it counts the same on both sides."""
    base = plate_from_settings(project.settings)
    usable = base.usable.area
    info = {}
    if out_file:
        t = time.monotonic()
        packing, plates, _, notes = pack_and_save(project, out_file, title=src.stem, time_budget=budget)
        seconds = round(time.monotonic() - t, 1)
        info = {"packed": str(out_file), "packed_plates": plates, "notes": notes}
    else:
        packing, seconds = plateful(project, DEFAULT_CLEARANCE, budget)
    groups = []
    for g in packing.groups:
        left = isinstance(g.key, tuple) and g.key[0] == "stay"
        fps = saved if saved is not None else by_plate((p.plate, p.footprint) for p in g.parts)
        bambu = layout("Bambu auto-arrange [not run]", fps, usable) if left else bambu_layout(src, g.parts, usable)
        mine = layout(f"plateful, {DEFAULT_CLEARANCE:g} mm gap [{seconds:.0f}s]", group_plates(packing, g), usable)
        out = {"name": f"filament {g.label}", "parts": len(g.parts), "nozzle": g.nozzle, "left": left,
               "area_bound": math.ceil(sum(p.footprint.area for p in g.parts) / usable - 1e-9),
               "bambu_gap": None if left else bambu["min_gap"], "layouts": []}  # fmt: skip
        out["layouts"] = [layout(saved_label, fps, usable), bambu, mine]
        gap = out["bambu_gap"]
        if gap is not None and gap > DEFAULT_CLEARANCE + GAP_SLACK:
            gap = math.floor(gap * 100) / 100
            share = budget * len(g.parts) / len(project.parts)  # the group's share of the budget, as pack_project gives
            try:
                m, s = plateful(replace(project, parts=g.parts), gap, share)
                out["layouts"].append(
                    layout(f"plateful, {gap:g} mm gap [{s:.0f}s]", group_plates(m, m.groups[0]), usable)
                )
                out["nozzle_matched"] = m.groups[0].nozzle
            except (ValueError, RuntimeError) as e:
                out["layouts"].append(
                    layout(f"plateful, {gap:g} mm gap [failed]", [], usable, [f"{type(e).__name__}: {e}"])
                )
        groups.append(out)
    return {**page_frame(base), **info, "plateful_seconds": seconds, "groups": groups}


def page_frame(plate: PlateSpec) -> dict:
    """The keys the results page builder reads besides `groups`."""
    return {"width": plate.width, "depth": plate.depth, "usable_area": plate.usable.area,
            "keepout": _path(box(0, 0, plate.width, plate.depth).difference(plate.usable))}  # fmt: skip


def real_case(path: str, mode: str, budget: float, out_file: Path) -> dict:
    """Per filament, the project goes through the command's whole run and its file is kept at `out_file`."""
    src = Path(path).expanduser()
    with tempfile.TemporaryDirectory() as d:
        if mode == "pooled":
            src = pooled_copy(src, Path(d) / "pooled.3mf")
        project = threemf.load(src)
        info = {"project": path, "mode": mode, "parts": len(project.parts),
                "saved_plates_total": len({p.plate for p in project.parts})}  # fmt: skip
        if by_object(project):
            return info | {"skipped": "prints by object"}
        if not project.parts:
            return info | {"skipped": "no part Plateful can move (every plate is locked)"}
        return info | compare(project, src, budget, out_file=out_file if mode == "per-filament" else None)


# ---------- synthetic puzzles ----------


def slabs(usable) -> list[Polygon]:
    """A rectilinear usable area cut into rectangles along every vertex y."""
    polys = getattr(usable, "geoms", [usable])
    ys = sorted({y for g in polys for _, y in g.exterior.coords})
    x0, _, x1, _ = usable.bounds
    out = []
    for a, b in itertools.pairwise(ys):
        s = usable.intersection(box(x0, a, x1, b))
        out += [g for g in getattr(s, "geoms", [s]) if isinstance(g, Polygon) and g.area > 0]
    return out


def guillotine(r: Polygon, rng, lo, hi) -> list[Polygon]:
    x0, y0, x1, y1 = r.bounds
    w, h = x1 - x0, y1 - y0
    if max(w, h) <= rng.uniform(lo, hi):
        return [r]
    length = max(w, h)
    m = max(0.3 * length, lo / 2)
    t = round(rng.uniform(m, length - m) * 2) / 2
    a, b = (
        (box(x0, y0, x0 + t, y1), box(x0 + t, y0, x1, y1))
        if w >= h
        else (box(x0, y0, x1, y0 + t), box(x0, y0 + t, x1, y1))
    )
    return guillotine(a, rng, lo, hi) + guillotine(b, rng, lo, hi)


def _edges(a, b, rng):
    n = max(1, round((b - a) / 20))
    step = (b - a) / n
    return [a] + [a + i * step + rng.uniform(-2.5, 2.5) for i in range(1, n)]


def jigsaw(usable, rng, exclusion) -> list[Polygon]:
    """Polyomino-like pieces of 1-6 cells grown at random on a grid of ~20 mm cells aligned to the usable area. No
    piece grows around an exclusion zone: a part's convex hull has to stay clear of it."""
    coords = [c for g in getattr(usable, "geoms", [usable]) for c in g.exterior.coords]
    grid = []
    for axis in (0, 1):
        breaks = sorted({c[axis] for c in coords})
        grid.append([e for a, b in itertools.pairwise(breaks) for e in _edges(a, b, rng)] + [breaks[-1]])
    xe, ye = grid
    cells = {(i, j): box(xe[i], ye[j], xe[i + 1], ye[j + 1])
             for i in range(len(xe) - 1) for j in range(len(ye) - 1)}  # fmt: skip
    free = {k for k, c in cells.items() if usable.contains(c.centroid)}
    seeds = sorted(free)
    rng.shuffle(seeds)
    pieces = []
    for s in seeds:
        if s not in free:
            continue
        piece, size = [s], rng.choice([3, 4, 4, 5, 5, 6])
        free.discard(s)
        while len(piece) < size:
            nbrs = sorted({(i + di, j + dj) for i, j in piece for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1))} & free)
            hull = shapely.union_all([cells[c] for c in piece]).convex_hull
            nbrs = [c for c in nbrs if hull.union(cells[c]).convex_hull.intersection(exclusion).area < 1e-6]
            if not nbrs:
                break
            c = rng.choice(nbrs)
            piece.append(c)
            free.discard(c)
        pieces.append(shapely.union_all([cells[c] for c in piece]))
    return pieces


def nested(usable, rng) -> list[Polygon]:
    """Rectangular frames with their holes cut into pieces, square frames with a round hole holding a ring that
    holds a disc (or two half discs), and ordinary rectangles around them."""
    pieces = []
    for r in slabs(usable):
        for big in guillotine(r, rng, 60, 120):
            x0, y0, x1, y1 = big.bounds
            s = min(x1 - x0, y1 - y0)
            if s < 45:
                pieces += guillotine(big, rng, 20, 60)
                continue
            t = rng.uniform(5, 9)
            if rng.random() < 0.5:
                inner = box(x0 + t, y0 + t, x1 - t, y1 - t)
                pieces += [big.difference(inner), *guillotine(inner, rng, 12, 30)]
                continue
            c, radius, t2 = big.centroid, s / 2 - t, rng.uniform(5, 9)
            hole = c.buffer(radius, quad_segs=16)
            pieces.append(big.difference(hole))
            if radius - t2 < 10:
                pieces.append(hole)
                continue
            core = c.buffer(radius - t2, quad_segs=16)
            pieces.append(hole.difference(core))
            if rng.random() < 0.5:
                pieces.append(core)
            else:
                pieces += [core.intersection(box(x0, y0, c.x, y1)), core.intersection(box(c.x, y0, x1, y1))]
    return pieces


def puzzle(family: str, fill: int, seed: int, plate: PlateSpec):
    """(known placed pieces, scrambled pieces at the origin, nominal cell fill). Pieces tile the usable area, then each
    shrinks by half the clearance, so the known layout has exactly the clearance between parts and to the edge."""
    rng = random.Random(f"{family}-{fill}-{seed}")
    if family == "rects":
        cells = [p for r in slabs(plate.usable) for p in guillotine(r, rng, 20, 80)]
    else:
        cells = jigsaw(plate.usable, rng, plate.exclusion) if family == "jigsaw" else nested(plate.usable, rng)
    assert abs(sum(c.area for c in cells) - plate.usable.area) < 1e-3, "dissection does not cover the usable area"
    order = list(range(len(cells)))
    rng.shuffle(order)
    kept, area = set(order), plate.usable.area
    for k in order:
        if area <= fill / 100 * plate.usable.area + 1e-9:
            break
        kept.discard(k)
        area -= cells[k].area
    known, scrambled = [], []
    for i, k in enumerate(sorted(kept)):
        fp = cells[k].buffer(-DEFAULT_CLEARANCE / 2, join_style="mitre")
        assert isinstance(fp, Polygon) and not fp.is_empty, f"piece {k} split or vanished when shrunk"
        known.append(Part(i, f"p{i:03d}", fp, frozenset({1}), 0))
        g = affinity.rotate(fp, rng.choice([0, 90, 180, 270]), origin=(0, 0))
        x0, y0, *_ = g.bounds
        scrambled.append(affinity.translate(g, -x0, -y0))
    errors = validate(known, [Placement(p.key, 0, 0, 0, 0) for p in known], plate, DEFAULT_CLEARANCE)
    assert not errors, f"known layout is invalid: {errors[:3]}"  # the proof that one plate suffices
    return known, scrambled, area / plate.usable.area


def synthetic_case(printer: str, family: str, fill: int, seed: int, budget: float) -> dict:
    known, scrambled, cell_fill = puzzle(family, fill, seed, plate_from_toml(printer))
    with tempfile.TemporaryDirectory() as d:
        for i, fp in enumerate(scrambled):
            write_stl(Path(d) / f"p{i:03d}.stl", prism(fp))
        src = project_from_stls(d, printer, Path(d) / "base.3mf")
        project = threemf.load(src)
        want = sum(p.footprint.area for p in known)
        if abs(sum(p.footprint.area for p in project.parts) - want) > 0.01 * want:
            raise RuntimeError("the STL project's footprints do not match the puzzle pieces")
        res = compare(project, src, budget, [[p.footprint for p in known]], "As saved (known one-plate layout)")
    return res | {"printer": printer, "family": family, "fill": fill, "seed": seed, "cell_fill": round(cell_fill, 4),
                  "footprint_fill": round(want / res["usable_area"], 4)}  # fmt: skip


# ---------- running ----------


def run_case(case: dict, budget: float) -> tuple[str, str]:
    out = RESULTS / f"{case['id']}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    t = time.monotonic()
    try:
        if case["suite"] == "real":
            res = real_case(case["path"], case["mode"], budget, out.with_suffix(".3mf"))
        else:
            res = synthetic_case(case["printer"], case["family"], case["fill"], case["seed"], budget)
    except Exception as e:  # recorded as a failed row, never hidden; a rerun retries it
        res = {"error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()}
    res |= {"case": case, "budget": budget, "jobs": case["jobs"], "load_avg": os.getloadavg()[0],
            "seconds": round(time.monotonic() - t, 1)}  # fmt: skip
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(res))
    os.replace(tmp, out)
    return case["id"], res.get("error") or res.get("skipped") or "ok"


def real_id(path: str, mode: str) -> str:
    """Result id of a real project: its name, a hash of its bytes (two downloads may share a name), and the mode."""
    src = Path(path).expanduser()
    tag = hashlib.md5(src.read_bytes()).hexdigest()[:6] if src.exists() else "missing"
    return f"real/{re.sub(r'[^A-Za-z0-9]+', '_', src.stem).strip('_')[:40]}-{tag}-{mode}"


def cases(suite, seeds, printer, jobs):
    out = []
    if suite in ("real", "all"):
        corpus = BENCH / "corpus.toml"
        if not corpus.exists():
            sys.exit("bench/corpus.toml is missing: copy bench/corpus.example.toml and list your own .3mf projects")
        for path in tomllib.loads(corpus.read_text())["projects"]:
            for mode in ("per-filament", "pooled"):
                out.append({"suite": "real", "id": real_id(path, mode), "path": path, "mode": mode})
    if suite in ("synthetic", "all"):
        for family, fill, seed in itertools.product(FAMILIES, FILLS, range(seeds)):
            out.append({"suite": "synthetic", "id": f"synthetic/{printer}-{family}-{fill}-s{seed}",
                        "printer": printer, "family": family, "fill": fill, "seed": seed})  # fmt: skip
    return [c | {"jobs": jobs} for c in out]


def _done(case) -> bool:
    try:
        r = json.loads((RESULTS / f"{case['id']}.json").read_text())
        failed = any(
            la["label"].startswith("Bambu auto-arrange [failed]") for g in r.get("groups", []) for la in g["layouts"]
        )
        return "error" not in r and not failed  # a Bambu run that failed (or hung) is retried too
    except (OSError, ValueError):
        return False


def _least_filled_bbox(la):
    return min(la["plates"], key=lambda p: p["fill"])["bbox_area"] if la["plates"] else None


def case_row(r) -> dict:
    """One row per case. `plateful` is like for like: the run at Bambu's gap wherever that gap is wider than 2 mm
    (+ GAP_SLACK); `plateful_2mm` is always the 2 mm run. status: ok, failed (with reason) or skipped."""
    c = r["case"]
    row = {"case": c["id"], "suite": c["suite"]}
    row |= {"project": Path(c["path"]).name, "mode": c["mode"]} if c["suite"] == "real" else {
        "family": c["family"], "fill": c["fill"], "seed": c["seed"]}  # fmt: skip
    if "error" in r:
        return row | {"status": "failed", "reason": r["error"]}
    row["parts"], row["saved"] = r.get("parts"), r.get("saved_plates_total")
    if "skipped" in r:
        return row | {"status": "skipped", "reason": r["skipped"]}
    groups, fails, flags = [], [], []
    for g in r["groups"]:
        saved, bambu, ours, *matched = g["layouts"]
        ll = matched[0] if matched else ours
        nozzle = g.get("nozzle_matched", g["nozzle"]) if matched else g["nozzle"]
        for la in (bambu, ll):
            if la["errors"]:
                fails.append(f"{g['name']}, {la['label']}: {la['errors'][0]}")
        if nozzle != "both":
            flags.append(f"{g['name']}: {nozzle} nozzle area")
        groups.append({"name": g["name"], "parts": g["parts"], "saved": saved["plates_used"], "bambu": bambu["plates_used"],
                       "left": g.get("left", False),
                       "plateful": ll["plates_used"], "plateful_2mm": ours["plates_used"], "area_bound": g["area_bound"],
                       "bambu_gap": g["bambu_gap"], "nozzle": nozzle,
                       "least_filled_bbox": [_least_filled_bbox(bambu), _least_filled_bbox(ll)]})  # fmt: skip
    if fails:
        row |= {"status": "failed", "reason": "; ".join(fails)}
    else:
        row["status"] = "ok"
    row |= {"groups": groups, "nozzle_flags": flags, "plateful_seconds": r["plateful_seconds"], "budget": r["budget"],
            "load_avg": r["load_avg"], "bambu_gap": max((g["bambu_gap"] for g in groups if g["bambu_gap"] is not None), default=None)}  # fmt: skip
    for k in ("bambu", "plateful", "plateful_2mm", "area_bound"):
        row[k] = sum(g[k] for g in groups)
    # left: plateful moved nothing, so there is nothing to compare. sliced: Bambu's verdict on the packed file
    row |= {"left": all(g["left"] for g in groups), "packed_plates": r.get("packed_plates"),
            "sliced": r.get("sliced", {}).get("verdict"), "original_sliced": r.get("original_sliced", {}).get("verdict")}  # fmt: skip
    if c["suite"] == "synthetic":
        row["footprint_fill"] = r["footprint_fill"]
    return row


def summarize() -> dict:
    # only the two suites' folders: tournament output and copies of earlier runs share RESULTS
    found = (json.loads(f.read_text()) for d in ("real", "synthetic") for f in sorted((RESULTS / d).glob("*.json")))
    rows = [case_row(r) for r in found]
    real = [r for r in rows if r["suite"] == "real"]
    totals = {}
    for mode in ("per-filament", "pooled"):
        ok = [r for r in real if r["mode"] == mode and r["status"] == "ok"]
        packed = [r for r in ok if not r["left"]]
        totals[mode] = {
            "projects": len(ok), "of": sum(r["mode"] == mode for r in real),
            "failed": sum(r["mode"] == mode and r["status"] == "failed" for r in real),
            "skipped": sum(r["mode"] == mode and r["status"] == "skipped" for r in real),
            **{k: sum(r[k] for r in ok) for k in ("parts", "saved", "bambu", "plateful", "plateful_2mm", "area_bound")},
            "wins": sum(r["plateful"] < r["bambu"] for r in packed), "ties": sum(r["plateful"] == r["bambu"] for r in packed),
            "losses": sum(r["plateful"] > r["bambu"] for r in packed), "left": len(ok) - len(packed),
            "sliced_ok": sum(r["sliced"] == "ok" for r in ok), "sliced_failed": sum(r["sliced"] not in (None, "ok") for r in ok),
        }  # fmt: skip
    synth = defaultdict(list)
    for r in rows:
        if r["suite"] == "synthetic":
            synth[r["family"], r["fill"]].append(r)
    table = {}
    for (fam, fill), v in sorted(synth.items()):
        ok = [x for x in v if x["status"] == "ok"]
        table[f"{fam} {fill}"] = {
            "family": fam, "fill": fill, "n": len(ok), "failed": len(v) - len(ok),
            "bambu_one_plate": sum(x["bambu"] == 1 for x in ok) / len(ok) if ok else None,
            "plateful_one_plate": sum(x["plateful"] == 1 for x in ok) / len(ok) if ok else None,
            "plateful_2mm_one_plate": sum(x["plateful_2mm"] == 1 for x in ok) / len(ok) if ok else None,
            "footprint_fill": round(sum(x["footprint_fill"] for x in ok) / len(ok), 3) if ok else None,
        }  # fmt: skip
    summary = {"cases": rows, "real_totals": totals, "synthetic": table}
    (RESULTS / "summary.json").write_text(json.dumps(summary, indent=1))
    return summary


def sliced(r) -> str:
    """The slicer's verdict on a row's packed file, with the original's own verdict beside a failure."""
    if r["sliced"] in (None, "ok"):
        return r["sliced"] or ""
    return f"{r['sliced']} (original: {r['original_sliced']})"


def slice_packed():
    """Slice every packed file that has no verdict yet, one at a time and after all packing, so the slicer never
    shortens a timed search. A file that fails gets its original sliced too: some projects fail on their own."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    # Bambu opens many files on a many-plate project
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 4096), hard))
    for f in sorted((RESULTS / "real").glob("*.json")):
        r = json.loads(f.read_text())
        if "packed" not in r or "sliced" in r:
            continue
        r["sliced"] = bambu_slice(Path(r["packed"]))
        if r["sliced"]["verdict"] != "ok":
            r["original_sliced"] = bambu_slice(Path(r["project"]).expanduser())
        f.write_text(json.dumps(r))
        print(f"sliced {f.stem}: {sliced(case_row(r))}", flush=True)


def print_tables(s):
    print("\n## Real projects (plates; plateful = like for like, at Bambu's gap where it is wider than 2 mm)\n")
    print(
        "| project | mode | parts | saved | Bambu | plateful | plateful 2 mm | area bound | Bambu gap | sliced | notes |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for r in s["cases"]:
        if r["suite"] != "real":
            continue
        if r["status"] != "ok":
            print(
                f"| {r['project'][:40]} | {r['mode']} | {r.get('parts') or ''} | | | | | | | | {r['status']}: {r['reason'][:150]} |"
            )
            continue
        print(f"| {r['project'][:40]} | {r['mode']} | {r['parts']} | {r['saved']} | {r['bambu']} | {r['plateful']} | "
              f"{r['plateful_2mm']} | {r['area_bound']} | {'' if r['bambu_gap'] is None else format(r['bambu_gap'], '.1f')} | "
              f"{sliced(r)} | {'; '.join(r['nozzle_flags'] + ['left as it is'] * r['left'])} |")  # fmt: skip
    print(
        "\n| mode | projects | saved | Bambu | plateful | plateful 2 mm | wins / ties / losses | left as they are | sliced ok / failed | failed | skipped |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for mode, t in s["real_totals"].items():
        print(f"| {mode} | {t['projects']} of {t['of']} | {t['saved']} | {t['bambu']} | {t['plateful']} | "
              f"{t['plateful_2mm']} | {t['wins']} / {t['ties']} / {t['losses']} | {t['left']} | "
              f"{t['sliced_ok']} / {t['sliced_failed']} | {t['failed']} | {t['skipped']} |")  # fmt: skip
    print("\n## Synthetic: share of instances on one plate (known best: 1 plate)\n")
    print("| family fill% | n | failed | footprint fill | Bambu | plateful |\n|---|---|---|---|---|---|")
    for k, v in sorted(s["synthetic"].items(), key=lambda kv: (kv[1]["family"], kv[1]["fill"])):
        pct = lambda x: "" if x is None else f"{x:.0%}"  # noqa: E731
        print(
            f"| {k} | {v['n']} | {v['failed']} | {pct(v['footprint_fill'])} | {pct(v['bambu_one_plate'])} | {pct(v['plateful_one_plate'])} |"
        )
    bad = [r for r in s["cases"] if r["suite"] == "synthetic" and r["status"] != "ok"]
    for r in bad:
        print(f"- {r['case']}: {r['status']}: {r['reason'][:200]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--suite", choices=["real", "synthetic", "all"], default="all")
    ap.add_argument("--time", type=float, default=CLI.get_default("time"),
                    help="plateful seconds for a whole project, as the command's --time (default %(default)s)")  # fmt: skip
    ap.add_argument("--seeds", type=int, default=3, help="synthetic instances per family and fill level (default 3)")
    # pack's FFTs use every core, so parallel cases share the CPU; few jobs keep each search's budget meaningful
    ap.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--printer", choices=["x1c", "h2d"], default="x1c", help="plate for the synthetic suite")
    ap.add_argument("--force", action="store_true", help="rerun cases that already have a result")
    args = ap.parse_args()
    todo = [c for c in cases(args.suite, args.seeds, args.printer, args.jobs) if args.force or not _done(c)]
    print(f"{len(todo)} cases to run, {args.jobs} jobs, load {os.getloadavg()[0]:.1f}", flush=True)
    with ProcessPoolExecutor(args.jobs) as ex:
        futs = [ex.submit(run_case, c, args.time) for c in todo]
        for k, f in enumerate(as_completed(futs), 1):
            cid, status = f.result()
            print(f"[{k}/{len(todo)}] {cid}: {status}", flush=True)
    if args.suite != "synthetic":
        slice_packed()
    print_tables(summarize())


if __name__ == "__main__":
    main()
