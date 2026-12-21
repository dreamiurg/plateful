"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: describe a loaded project and its plates as they
are, pack it with Plateful's public `pack_and_save`, which writes the .3mf and the report beside it, and check the
result by reloading it.

The page draws the plates itself, so it can move each part from its old place to its new one: every part is one
outline in its own frame (centred on its centroid, y up, mm), and a layout gives each part a pose
[plate index, x, y, angle in degrees counter-clockwise] that puts that centre at (x, y) on the plate."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import box

from plateful import retarget
from plateful.cli import DEFAULT_CLEARANCE, by_object, pack_and_save, plates_after, plates_before
from plateful.estimate import model_seconds
from plateful.model import Solid
from plateful.pack import utilization
from plateful.printer import plate_from_settings
from plateful.report import _colour, _path  # the report's own path and colour helpers, so page and report agree
from plateful.threemf import load

MAX_PREVIEW_TRIANGLES = 3_000_000  # 36 MB of triangle indices, plus up to 36 MB of XYZ floats


def printers() -> list[dict]:
    """The printer picker's choices, by name: [{"name": "Bambu Lab A1 mini", "id": "a1m",
    "plate": "180 × 180 mm", "nozzles": 1}, ..]. Pass `name` or `id` to pack(printer=...)."""
    return [{"name": p["name"], "id": p["id"], "plate": f"{p['bed'][0]:g} × {p['bed'][1]:g} mm", "nozzles": p["nozzles"], "prepare_s": p["prepare_s"]}
            for p in retarget.printers()]  # fmt: skip


def load_project(src: str, progress=None, on_mesh=None):
    """Load `src`, reusing the outlines an earlier load of the same file left in `src`.traced (the page hands them to
    a fresh worker after a Cancel, so it need not trace again), and leave this load's outlines there. Stream
    indexed meshes one part at a time to avoid keeping another copy of the project in WebAssembly memory."""
    triangles_left = vertices_left = MAX_PREVIEW_TRIANGLES

    def preview(vs, fs, world, footprint):
        nonlocal triangles_left, vertices_left
        triangles_left -= sum(map(len, fs))
        vertices_left -= sum(map(len, vs))
        if triangles_left < 0 or vertices_left < 0:
            return
        try:
            centre = footprint.centroid
            offset = world[:3, 3] - (centre.x, centre.y, 0)
            vertices = (np.concatenate(vs) @ world[:3, :3].T + offset).astype(np.float32)
            if not np.isfinite(vertices).all():
                triangles_left = -1
                return
            on_mesh((vertices.ravel(), np.concatenate(fs).astype(np.uint32).ravel()))
        except Exception:  # a preview allocation or JS transfer failure must not prevent packing
            triangles_left = -1

    cache = Path(src + ".traced")
    rows = json.loads(cache.read_text()) if cache.exists() else []
    traced = {
        key: (shapely.from_wkb(wkb), set(painted), top, Solid(*solid), by_hand)
        for key, wkb, painted, top, solid, by_hand in rows
    }
    project = load(src, progress=progress, traced=traced, on_mesh=preview if on_mesh is not None else None)
    cache.write_text(
        json.dumps([[k, shapely.to_wkb(g, hex=True), sorted(p), top, s, e] for k, (g, p, top, s, e) in traced.items()])
    )
    return project


def describe(project) -> dict:
    """What the page shows before packing: the printer (its name, and its picker id, or None for a printer not in
    the list), the counts, each plate as it is now, drawn as the report draws its Before column, and where the
    project prints by object ("by_object": [] none, [0] the whole project, else the 1-based plates that do), and
    "model_s": a ballpark of the seconds the printer spends on the parts, the same before and after packing (add each
    printed plate's start-up, printers()' "prepare_s"), or None when plateful.estimate gives none."""
    s = project.settings
    w, d = project.plate_size
    colours = s.get("filament_colour") or []
    outlines = [
        # simplified by 0.05 mm, far below what a screen shows, to keep ~100 parts' paths small
        [_path(affinity.translate(p.footprint.simplify(0.05), -c.x, -c.y)), _colour(colours, min(p.filaments))]
        for p, c in ((p, p.footprint.centroid) for p in project.parts)
    ]
    before = {
        "poses": [[p.plate, *_xy(p.footprint.centroid), 0] for p in project.parts],
        "plates": _plates(plates_before(project, plate_from_settings(s, "both"))),
    }
    ids = {p["name"]: p["id"] for p in retarget.printers()}
    return {
        "printer": s.get("printer_model") or "",
        "printer_id": ids.get(s.get("printer_model")),
        "plate": f"{w:g} × {d:g} mm",
        "parts": len(project.parts),
        "plates": project.plate_count,
        "by_object": by_object(project),
        "model_s": None if (m := model_seconds(project)) is None else round(m),
        "scene": {"w": w, "d": d, "parts": outlines, "before": before},
    }


def pack(project, out: str, algo: str, seconds: float, gap: float = DEFAULT_CLEARANCE, printer: str | None = None,
         by_layer: bool = False) -> dict:  # fmt: skip
    """Pack into `out` with `gap` mm between parts; return the summary, the notes, the plate count, the plates left
    as they are, and the packed layout (poses in `describe`'s part order, and its plates on the bed the parts go on). `printer` (a name or id
    from printers(); None: the file's own) writes the packed copy for that printer; `by_layer` switches a by-object
    project to by-layer printing. Raises ValueError for projects Plateful refuses."""
    # the default gap goes in as None, so a by-object project is refused as on the command line
    clearance = None if gap == DEFAULT_CLEARANCE else gap
    try:
        with redirect_stdout(io.StringIO()) as said:  # a warning the command line prints becomes a note here
            packing, plates, summary, notes = pack_and_save(project, Path(out), title=Path(out).name.removesuffix(".packed.3mf"),
                                                      time_budget=seconds, algo=algo, clearance=clearance,
                                                      printer=printer, by_layer=by_layer)  # fmt: skip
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
            poses.append(
                [
                    pl.plate,
                    *_xy(affinity.translate(affinity.rotate(c, pl.angle, origin=(0, 0)), pl.dx, pl.dy)),
                    round(pl.angle, 2),
                ]
            )
    after = plates_after(packing)
    w, d = (after[0][2].width, after[0][2].depth) if after else project.plate_size  # another printer's bed after a move
    return {
        "summary": summary,
        "notes": [_web(n) for n in notes],
        "plates": plates,
        # 1-based plates left as they are (parts with supports, or packing that would take more plates)
        "left": sorted(g.plates[0] + 1 for g in packing.groups if isinstance(g.key, tuple) and g.key[0] == "stay"),
        "after": {"w": w, "d": d, "poses": poses, "plates": _plates(after)},
    }


def _xy(point) -> list[float]:
    return [round(point.x, 2), round(point.y, 2)]


def _plates(plates) -> list:
    """[plate index, parts on it, % of its usable area used, path of its keep-out zones] for each plate in a layout."""
    return [
        [
            n - 1,
            len(parts),
            round(100 * utilization([f for f, _ in parts], spec)),
            _path(box(0, 0, spec.width, spec.depth).difference(spec.usable)),
        ]
        for n, parts, spec in sorted(plates, key=lambda p: p[0])
    ]


def _web(text: str) -> str:
    """The command line's advice, in the page's words."""
    for cli, web in [("the --clearance you gave", "the Gap you set"),
                     ("pass --by-layer to have Plateful switch the packed copy", "have Plateful switch the packed copy to by layer"),
                     ("pass --clearance", "set a different Gap"), ("use --clearance ", "set Gap to ")]:  # fmt: skip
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
