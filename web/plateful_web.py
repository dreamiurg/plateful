"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: describe a loaded project and draw its plates
as they are, pack it with Plateful's public `pack_and_save`, which writes the .3mf and the report beside it, and
check the result by reloading it."""

import io
from contextlib import redirect_stdout
from pathlib import Path

from shapely.geometry import box

from plateful import retarget
from plateful.cli import DEFAULT_CLEARANCE, by_object, pack_and_save, plates_after, plates_before
from plateful.printer import plate_from_settings
from plateful.report import plate_svg
from plateful.threemf import load


def printers() -> list[dict]:
    """The printer picker's choices, in Bambu Studio's order: [{"name": "Bambu Lab A1 mini", "id": "a1m",
    "plate": "180 × 180 mm", "nozzles": 1}, ..]. Pass `name` or `id` to pack(printer=...)."""
    return [{"name": p["name"], "id": p["id"], "plate": f"{p['bed'][0]:g} × {p['bed'][1]:g} mm", "nozzles": p["nozzles"]}
            for p in retarget.printers()]  # fmt: skip


def describe(project) -> dict:
    """What the page shows before packing: the printer (its name, and its picker id, or None for a printer not in
    the list), the counts, each plate as it is now, drawn as the report draws its Before column, and where the
    project prints by object ("by_object": [] none, [0] the whole project, else the 1-based plates that do)."""
    s = project.settings
    w, d = project.plate_size
    ids = {p["name"]: p["id"] for p in retarget.printers()}
    return {"printer": s.get("printer_model") or "", "printer_id": ids.get(s.get("printer_model")),
            "plate": f"{w:g} × {d:g} mm", "parts": len(project.parts), "plates": project.plate_count,
            "by_object": by_object(project),
            "before": _svgs(project, plates_before(project, plate_from_settings(s, "both")))}  # fmt: skip


def pack(project, out: str, algo: str, seconds: float, gap: float = DEFAULT_CLEARANCE, printer: str | None = None,
         by_layer: bool = False) -> dict:  # fmt: skip
    """Pack into `out` with `gap` mm between parts; return the summary, the notes, the plate count and the packed
    plates drawn as the report draws its After column. `printer` (a name or id from printers(); None: the file's
    own) writes the packed copy for that printer; `by_layer` switches a by-object project to by-layer printing.
    Raises ValueError for projects Plateful refuses."""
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
    return {"summary": summary, "notes": [_web(n) for n in notes], "plates": plates,
            "after": _svgs(project, plates_after(packing))}


def _svgs(project, plates) -> list[str]:
    colours = project.settings.get("filament_colour") or []
    return [plate_svg(n, parts, spec, colours) for n, parts, spec in plates]


def _web(text: str) -> str:
    """The command line's advice, in the page's words."""
    for cli, web in [("the --clearance you gave", "the Gap you set"),
                     ("pass --by-layer to have Plateful switch the packed copy", "have Plateful switch the packed copy to by layer"),
                     ("pass --clearance", "set a different Gap"), ("use --clearance ", "set Gap to ")]:  # fmt: skip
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
