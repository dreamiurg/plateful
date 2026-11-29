"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: describe a loaded project and draw its plates
as they are, pack it with plateful's public `pack_and_save`, which writes the .3mf and the report beside it, and
check the result by reloading it."""

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import shapely
from shapely.geometry import box

from plateful.cli import DEFAULT_CLEARANCE, pack_and_save, plates_after, plates_before
from plateful.printer import plate_from_settings
from plateful.report import plate_svg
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
    return {"printer": s.get("printer_model") or "", "plate": f"{w:g} × {d:g} mm", "parts": len(project.parts),
            "plates": project.plate_count, "before": _svgs(project, plates_before(project, plate_from_settings(s, "both")))}


def pack(project, out: str, algo: str, seconds: float, gap: float = DEFAULT_CLEARANCE) -> dict:
    """Pack into `out` with `gap` mm between parts; return the summary, the notes, the plate count and the packed
    plates drawn as the report draws its After column. Raises ValueError for projects plateful refuses."""
    # the default gap goes in as None, so a by-object project is refused as on the command line
    clearance = None if gap == DEFAULT_CLEARANCE else gap
    try:
        with redirect_stdout(io.StringIO()) as said:  # a warning the command line prints becomes a note here
            packing, plates, summary, notes = pack_and_save(project, Path(out), title=Path(out).name.removesuffix(".packed.3mf"),
                                                      time_budget=seconds, algo=algo, clearance=clearance)
    except ValueError as e:
        raise ValueError(_web(str(e))) from None
    notes = [line.removeprefix("Warning: ") for line in said.getvalue().splitlines() if line.strip()] + notes
    return {"summary": summary, "notes": [_web(n) for n in notes], "plates": plates,
            "after": _svgs(project, plates_after(packing))}


def _svgs(project, plates) -> list[str]:
    colours = project.settings.get("filament_colour") or []
    return [plate_svg(n, parts, spec, colours) for n, parts, spec in plates]


def _web(text: str) -> str:
    """The command line's advice, in the page's words."""
    for cli, web in [("the --clearance you gave", "the Gap you set"), ("pass --clearance", "set a different Gap"),
                     ("use --clearance ", "set Gap to ")]:
        text = text.replace(cli, web)
    return text


def check(project, out: str) -> str:
    """Reload `out` and check it: every part still there and on a plate, inside the plate, no two parts overlapping."""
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
    n = len({p.plate for p in packed.parts})
    return f"every part is on a plate ({len(packed.parts)} parts, {n} plate{'s' * (n != 1)}), none overlapping"
