"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: describe a loaded project and its plates as they
are, pack it with plateful's public `pack_and_save`, which writes the .3mf and the report beside it, and check the
result by reloading it.

The page draws the plates itself, so it can move each part from its old place to its new one: every part is one
outline in its own frame (centred on its centroid, y up, mm), and a layout gives each part a pose
[plate index, x, y, angle in degrees counter-clockwise] that puts that centre at (x, y) on the plate."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import shapely
from shapely import affinity
from shapely.geometry import box

from plateful.cli import DEFAULT_CLEARANCE, pack_and_save, plates_after, plates_before
from plateful.pack import utilization
from plateful.printer import plate_from_settings
from plateful.report import _colour, _path  # the report's own path and colour helpers, so page and report agree
from plateful.threemf import load


def load_project(src: str, progress=None):
    """Load `src`, reusing the outlines an earlier load of the same file left in `src`.traced (the page hands them to
    a fresh worker after a Cancel, so it need not trace again), and leave this load's outlines there."""
    cache = Path(src + ".traced")
    rows = json.loads(cache.read_text()) if cache.exists() else []
    traced = {key: (shapely.from_wkb(wkb), set(painted)) for key, wkb, painted in rows}
    project = load(src, progress=progress, traced=traced)
    cache.write_text(json.dumps([[k, shapely.to_wkb(g, hex=True), sorted(p)] for k, (g, p) in traced.items()]))
    return project


def describe(project) -> dict:
    """What the page shows before packing: the printer, the counts and each plate as it is now, drawn as the
    report draws its Before column."""
    s = project.settings
    w, d = project.plate_size
    colours = s.get("filament_colour") or []
    outlines = [
        # simplified by 0.05 mm, far below what a screen shows, to keep ~100 parts' paths small
        [_path(affinity.translate(p.footprint.simplify(0.05), -c.x, -c.y)), _colour(colours, min(p.filaments))]
        for p, c in ((p, p.footprint.centroid) for p in project.parts)
    ]
    before = {"poses": [[p.plate, *_xy(p.footprint.centroid), 0] for p in project.parts],
              "plates": _plates(plates_before(project, plate_from_settings(s, "both")), w, d)}
    return {"printer": s.get("printer_model") or "", "plate": f"{w:g} × {d:g} mm", "parts": len(project.parts),
            "plates": project.plate_count, "scene": {"w": w, "d": d, "parts": outlines, "before": before}}


def pack(project, out: str, algo: str, seconds: float, gap: float = DEFAULT_CLEARANCE) -> dict:
    """Pack into `out` with `gap` mm between parts; return the summary, the notes, the plate count and the packed
    layout (poses in `describe`'s part order, and its plates). Raises ValueError for projects plateful refuses."""
    # the default gap goes in as None, so a by-object project is refused as on the command line
    clearance = None if gap == DEFAULT_CLEARANCE else gap
    try:
        with redirect_stdout(io.StringIO()) as said:  # a warning the command line prints becomes a note here
            packing, plates, summary, notes = pack_and_save(project, Path(out), title=Path(out).name.removesuffix(".packed.3mf"),
                                                      time_budget=seconds, algo=algo, clearance=clearance)
    except ValueError as e:
        raise ValueError(_web(str(e))) from None
    notes = [line.removeprefix("Warning: ") for line in said.getvalue().splitlines() if line.strip()] + notes
    placements = {pl.key: pl for pl in packing.placements}
    poses = []
    for p in project.parts:
        c = p.footprint.centroid
        pl = placements.get(p.key)
        if pl is None:  # not moved
            poses.append([p.plate, *_xy(c), 0])
        else:  # the centre goes where `placed` takes it: turned about the plate origin, then shifted
            poses.append([pl.plate, *_xy(affinity.translate(affinity.rotate(c, pl.angle, origin=(0, 0)), pl.dx, pl.dy)), round(pl.angle, 2)])
    w, d = project.plate_size
    return {"summary": summary, "notes": [_web(n) for n in notes], "plates": plates,
            "after": {"poses": poses, "plates": _plates(plates_after(packing), w, d)}}


def _xy(point) -> list[float]:
    return [round(point.x, 2), round(point.y, 2)]


def _plates(plates, w: float, d: float) -> list:
    """[plate index, parts on it, % of its usable area used, path of its keep-out zones] for each plate in a layout."""
    return [
        [n - 1, len(parts), round(100 * utilization([f for f, _ in parts], spec)), _path(box(0, 0, w, d).difference(spec.usable))]
        for n, parts, spec in plates
    ]


def _web(text: str) -> str:
    """The command line's advice, in the page's words."""
    for cli, web in [("the --clearance you gave", "the Gap you set"), ("pass --clearance", "set a different Gap"),
                     ("use --clearance ", "set Gap to ")]:
        text = text.replace(cli, web)
    return text


def check(project, out: str, after: dict | None = None) -> str:
    """Reload `out` and check it: every part still there and on a plate, inside the plate, no two parts overlapping;
    with `after` (what `pack` returned), also that the page draws each part on the plate and spot it was saved to."""
    packed = load(out)
    assert len(packed.parts) == len(project.parts), f"{len(project.parts)} parts in, {len(packed.parts)} on plates out"
    w, d = packed.plate_size
    plate = box(0, 0, w, d).buffer(1e-6)
    for p in packed.parts:
        assert plate.contains(p.footprint), f"{p.name} sticks out of plate {p.plate + 1}"
    for i, a in enumerate(packed.parts):
        for b in packed.parts[i + 1 :]:
            if a.plate == b.plate:
                assert a.footprint.intersection(b.footprint).area < 1e-3, f"{a.name} overlaps {b.name}"
    if after:
        poses = dict(zip((p.key for p in project.parts), after["poses"]))
        for p in packed.parts:
            k, x, y, _ = poses[p.key]
            c = p.footprint.centroid  # traced again from the turned mesh, so it can differ a little
            assert k == p.plate and abs(c.x - x) < 0.5 and abs(c.y - y) < 0.5, (
                f"{p.name}: drawn on plate {k + 1} at ({x}, {y}), saved on plate {p.plate + 1} at ({c.x:.2f}, {c.y:.2f})"
            )
    n = len({p.plate for p in packed.parts})
    return f"every part is on a plate ({len(packed.parts)} parts, {n} plate{'s' * (n != 1)}), none overlapping"
