"""Glue the page's worker (and node-check.mjs) runs inside Pyodide: pack a loaded project with plateful's public
`pack_and_save`, which writes the .3mf and the report beside it, and check the result by reloading it."""

from pathlib import Path

from shapely.geometry import box

from plateful.cli import pack_and_save
from plateful.threemf import load


def pack(project, out: str, algo: str, seconds: float) -> dict:
    """Pack into `out`; return the summary and the report HTML. Raises ValueError for projects plateful refuses."""
    _, _, summary, _ = pack_and_save(project, Path(out), title=Path(out).name.removesuffix(".packed.3mf"),
                                         time_budget=seconds, algo=algo)
    return {"summary": summary, "report": Path(out).with_suffix(".html").read_text()}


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
