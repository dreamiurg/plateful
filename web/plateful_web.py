"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: describe a loaded project and its plates as they
are, pack it with Plateful's public `pack_and_save`, which writes the .3mf and the report beside it, and check the
result by reloading it.

The page draws the plates itself, so it can move each part from its old place to its new one: every part is one
outline in its own frame (centred on its centroid, y up, mm), and a layout gives each part a pose
[plate index, x, y, angle in degrees counter-clockwise] that puts that centre at (x, y) on the plate."""

import io
import json
import math
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import shapely
from shapely import affinity
from shapely.geometry import box

from plateful import retarget
from plateful.algos import quick
from plateful.beds import beds as model_beds
from plateful.beds import get_bed
from plateful.cli import DEFAULT_CLEARANCE, by_object, pack_and_save, plates_after, plates_before
from plateful.estimate import model_seconds
from plateful.footprint import SIMPLIFY, silhouette
from plateful.meshes import MAX_PARTS, MAX_TRIANGLES, MAX_VERTICES, Mesh, open_3mf, read_meshes, write_plate
from plateful.model import Part, Solid
from plateful.pack import DoesNotFit, utilization
from plateful.pack import pack as pack_parts
from plateful.printer import plate_from_settings
from plateful.report import UNKNOWN, _colour, _path  # same shapes and colours as the report
from plateful.threemf import MODEL_SETTINGS, PROJECT_SETTINGS, load

MAX_PROJECT_BYTES = 512 * 1024**2  # uncompressed WebAssembly working set, before XML parsing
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

    # Bound the ZIP directory before even asking the project reader to look for settings.
    # A partial project must not silently lose its settings by falling back to geometry.
    with open_3mf(Path(src)) as archive:
        if not {MODEL_SETTINGS, PROJECT_SETTINGS}.intersection(archive.namelist()):
            raise ValueError("GEOMETRY_ONLY")
        if sum(item.file_size for item in archive.infolist()) > MAX_PROJECT_BYTES:
            raise ValueError("This project exceeds 512 MB uncompressed. Try the command line for a project this large")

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


def _check_outline(mesh, shape):
    # The silhouette skips edge-on triangles. A loose wall can stick out or bridge a hole even
    # with all its vertices inside. Check the projected segments in batches, allowing for simplification.
    cover = shape.buffer(2 * SIMPLIFY)
    shapely.prepare(cover)
    for start in range(0, len(mesh.faces), 16_384):
        xy = mesh.vertices[mesh.faces[start : start + 16_384], :2]
        u, v = xy[:, 1] - xy[:, 0], xy[:, 2] - xy[:, 0]
        walls = xy[np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) <= 1e-9]
        if len(walls) and not shapely.covers(cover, shapely.linestrings(walls)).all():
            raise ValueError(f"{mesh.name} has faces outside its XY outline. Repair the mesh before packing")


def load_models(paths, progress=None, on_mesh=None):
    """Trace each standalone model once. Preview, packing and export share its centroid-relative, bed-level frame."""
    meshes = read_meshes([Path(path) for path in paths])
    models = []
    for mesh in meshes:
        shape = silhouette(mesh.vertices, mesh.faces, np.eye(4))
        if shape.is_empty or not shape.area:
            raise ValueError(f"{mesh.name} has no printable XY outline")
        _check_outline(mesh, shape)
        c = shape.centroid
        vertices = mesh.vertices - (c.x, c.y, mesh.vertices[:, 2].min())
        models.append((Mesh(mesh.name, vertices, mesh.faces), affinity.translate(shape, -c.x, -c.y)))
        if on_mesh is not None:
            try:
                on_mesh((vertices.astype(np.float32).ravel(), mesh.faces.astype(np.uint32).ravel()))
            except Exception:  # As for projects, a failed 3D preview can still use the top view.
                on_mesh = None
        if progress is not None:
            progress(len(models), len(meshes))
    return models


def describe_models(models) -> dict:
    """One preview tile per model. Loose geometry has neither a starting layout nor print settings."""
    bed = next(b for b in model_beds() if b["id"] == "x1c")
    w, d = bed["bed"]
    # Fit all previews at the same scale without showing any printer's keep-out zones.
    side = max(20, 2.3 * max(abs(x) for _, shape in models for x in shape.bounds))
    before = {
        "poses": [[i, side / 2, side / 2, 0] for i in range(len(models))],
        "plates": [[i, 1, None, ""] for i in range(len(models))],
    }
    return {
        "geometry": True,
        "bed_id": bed["id"],
        "printer": bed["name"],
        "printer_id": None,
        "plate": f"{w:g} × {d:g} mm",
        "parts": len(models),
        "plates": len(models),
        "by_object": [],
        "model_s": None,
        "scene": {
            "w": side,
            "d": side,
            # silhouette() already simplified these outlines. A second pass on the centred
            # shapes can fail in Pyodide's GEOS even for valid BentoBox parts.
            "parts": [[_path(s), UNKNOWN] for _, s in models],
            "before": before,
        },
    }


def _placed_mesh(mesh, placement):
    angle = math.radians(placement.angle)
    c, s = math.cos(angle), math.sin(angle)
    vertices = mesh.vertices.copy()
    vertices[:, :2] = vertices[:, :2] @ [[c, s], [-s, c]] + (placement.dx, placement.dy)
    return Mesh(mesh.name, vertices, mesh.faces)


def _model_parts(models, bed, limit, gap, copies):
    if not isinstance(copies, int) or not 1 <= copies <= 100:
        raise ValueError("Choose between 1 and 100 copies")
    if not 0 <= gap <= 50:
        raise ValueError("Choose a gap from 0 to 50 mm")
    if (
        len(models) * copies > MAX_PARTS
        or sum(len(m.faces) for m, _ in models) * copies > MAX_TRIANGLES
        or sum(len(m.vertices) for m, _ in models) * copies > MAX_VERTICES
    ):
        raise ValueError("Too many models or triangles for one export. Try fewer copies")

    items = models * copies
    parts = [Part(i, mesh.name, shape, frozenset({1}), i) for i, (mesh, shape) in enumerate(items)]
    # Engine caches rotated raster masks per part and full grids per plate. Even simple
    # slabs can exhaust WebAssembly memory. Budget one bed plus the square swept by each
    # bounding box, including clearance. 2 million mm² at 24 rotations and 9.25 float32 cells/mm²
    # would take ~1.8 GB for masks alone if all tiers were needed at all rotations.
    raster_area = bed.width * bed.depth
    for i, (mesh, _) in enumerate(models):
        z = mesh.vertices[:, 2].max()
        if z > limit + 1e-6:
            raise ValueError(f"{mesh.name} is {z:g} mm tall. The selected printer allows {limit:g} mm")
        # Reject enormous inputs before the packer allocates a raster for the full outline.
        extent = np.ptp(mesh.vertices[:, :2], axis=0)
        if extent.max() > math.hypot(bed.width, bed.depth):
            raise DoesNotFit(parts[i])
        raster_area += copies * (math.hypot(*extent) + gap) ** 2
    if raster_area > 2_000_000:
        raise ValueError("This layout is too large for browser memory. Try fewer copies or fewer models")
    return items, parts


def pack_models(models, out: str, algo: str, seconds: float, gap: float, bed_id: str,
                width: float, depth: float, height: float, fmt: str, copies: int = 1) -> dict:  # fmt: skip
    """Pack complete sets in input order. Each file contains only the geometry on one bed, ready for a slicer."""
    if fmt not in ("3mf", "stl"):
        raise ValueError("Choose 3MF or STL for the output")
    bed, limit = get_bed(bed_id, width, depth, height)
    items, parts = _model_parts(models, bed, limit, gap, copies)
    placements = pack_parts(parts, bed, clearance=gap, time_budget=seconds, algo=algo)
    groups = [[] for _ in range(1 + max(p.plate for p in placements))]
    poses = []
    for p in sorted(placements, key=lambda p: p.key):
        groups[p.plate].append(p)
        poses.append([p.plate, round(p.dx, 2), round(p.dy, 2), p.angle])

    def export(group):
        return write_plate([_placed_mesh(items[p.key][0], p) for p in group], fmt)

    count = len(groups)
    if count == 1:
        Path(out).write_bytes(export(groups[0]))
    else:
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED if fmt == "stl" else zipfile.ZIP_STORED) as archive:
            for i, group in enumerate(groups, 1):
                archive.writestr(f"plate-{i:02d}.{fmt}", export(group))
    plates = _plates((i, [(parts[p.key].footprint, 1) for p in group], bed) for i, group in enumerate(groups, 1))
    return {
        "summary": f"{len(parts)} model{'s' if len(parts) != 1 else ''} on {count} plate{'s' if count != 1 else ''}",
        "plates": count,
        "after": {"w": bed.width, "d": bed.depth, "poses": poses, "plates": plates},
        "notes": [],
        "left": [],
        "ext": fmt if count == 1 else "zip",
    }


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
    # Bound the total work across filament groups. Large jobs keep the timed search.
    if algo == "auto" and seconds == 10 and len(project.parts) <= quick.MAX_PARTS and not printer:
        algo = "quick"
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
