"""A ballpark print time without a slicer: Bambu Studio's "model printing time" (the time the printer spends on the
parts, the G-code header's total less the plate's start-up), from each part's mesh sizes (model.Solid) and settings.

Each part adds three terms, each with a constant fitted to Bambu Studio's own estimates by bench/print_time.py:
- walls: wall loops times wall area over layer height, the length of the wall lines;
- infill: infill density times volume over layer height;
- layers: height over layer height, for each layer's travel, retraction and layer change.
Bambu's times follow line length: counting extruded volume instead (a flow rate) fitted worse, and a term for top and
bottom shells did not lower the error on held-out projects.

Packing leaves the parts' time as it is: on two projects Bambu's model time after packing (16 -> 6 and 8 -> 5 plates)
was within 1% of before, slightly less. So a plate saved saves its start-up (heating, levelling, purge), and `totals`
adds that per plate."""

import numpy as np

from plateful.model import Part
from plateful.threemf import Project

# Fitted by bench/print_time.py (Bambu Studio 02.09.01.70, 2026-11-29) on 11 projects, 49 single-filament plates on
# the A1, A1 mini, X1 Carbon and X2D at 0.12-0.2 mm layers: median error 8%, worst 51%. On 10 held-out projects (also
# the H2D, the P1S and 0.24 mm): median 28%, worst +102%, 5 of the 10 within 13%. Long straight walls (big boxes and
# bins) print faster than the fit assumes, lattices and small detailed parts slower.
COEFFICIENTS = np.array([0.006958, 0.083167, 1.393719])  # s per: mm of wall line, mm² of infill, layer


def _setting(project: Project, key: int, name: str) -> str:
    """A part's own setting, else the project's; the first nozzle's for a per-nozzle list."""
    v = project.object_settings.get(key, {}).get(name, project.settings.get(name))
    return str(v[0] if isinstance(v, list) else v)


def features(project: Project, part: Part) -> np.ndarray:
    """The three terms of a part (see the module's docstring)."""

    def get(name: str) -> float:
        return float(_setting(project, part.key, name).rstrip("%"))

    s, lh = part.solid, get("layer_height")
    return np.array([s.side * get("wall_loops"), get("sparse_infill_density") / 100 * s.volume, s.height]) / lh


def _unsupported(project: Project) -> str | None:
    """Why the estimate would not be trustworthy for this project, or None when it is."""
    if not project.parts:
        return "no parts"
    if project.locked:
        return "a plate is locked: its parts are not read"
    if any(str(d) != "0.4" for d in project.settings.get("nozzle_diameter") or ["0.4"]):
        return "a nozzle other than 0.4 mm, which no project in the fit used"
    plates: dict[int, set[frozenset[int]]] = {}
    for p in project.parts:
        if _setting(project, p.key, "enable_support") in ("1", "true"):
            return "supports are on"
        if _setting(project, p.key, "spiral_mode") in ("1", "true"):
            return "spiral vase mode"
        plates.setdefault(p.plate, set()).add(p.filaments)
    if any(len(fs) > 1 or len(next(iter(fs))) > 1 for fs in plates.values()):
        return "a plate prints with several filaments: filament changes and purging are not modelled"
    return None


def model_seconds(project: Project) -> float | None:
    """Seconds the printer spends on the project's parts, Bambu Studio's "model printing time" summed over the plates;
    None when `_unsupported`."""
    if _unsupported(project):
        return None
    return float(COEFFICIENTS @ sum(features(project, p) for p in project.parts))


def totals(model_s: float, plates_before: int, plates_after: int, prepare_s: float) -> tuple[float, float]:
    """Total print time before and after packing: the parts' time plus each plate's start-up."""
    return model_s + plates_before * prepare_s, model_s + plates_after * prepare_s
