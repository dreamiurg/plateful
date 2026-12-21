"""Bed geometry for loose models, independent of the slicer that will print them.

Most dimensions in printers/beds.json come from OrcaSlicer 2.5.3's bundled machine profiles.
After resolving inheritance, use only unambiguous model geometries. Move printable_area
and bed_exclude_area together to the front-left of the bounding box. Rectangles need
only dimensions, other beds keep the profile's polygon. Exclusions are [x0,y0,x1,y1].

For Prusa MK2S, MK2.5, MK2.5S, MK3, MK3.9, MK3.9S and CORE One L INDX (4T and 8T),
Prusa Research's FFF bundle gives the same bed_shape and max_print_height across
each model's nozzle profiles. These rectangles have no separate keep-outs.
https://github.com/prusa3d/PrusaSlicer-settings-prusa-fff/blob/c2fb1ad2f3af1c7eccdf10fd8906434690d2e250/PrusaResearch/2.5.20.ini

Bambu machines use the existing project catalog and the reach common to their nozzles.
"""

import json
from functools import cache

from shapely.geometry import Point, Polygon, box

from plateful import retarget
from plateful.model import PlateSpec
from plateful.printer import PRESETS, _plate, plate_from_settings


@cache
def _catalog() -> dict[str, dict]:
    catalog = json.loads((PRESETS / "beds.json").read_text())["printers"]
    for printer in retarget.printers():
        key = printer["id"]
        machine = retarget.find(key)[1]["machine"]
        heights = [float(z) for z in machine.get("extruder_printable_height") or []]
        catalog[key] = {
            "name": printer["name"],
            "bed": printer["bed"],
            "height": min([printer["height"], *heights]),
            "machine": machine,
        }
    return catalog


def beds() -> list[dict]:
    """Named beds only. Dimensions are bounding box sizes in mm, before keep-outs."""
    return [
        {"id": key, "name": row["name"], "bed": list(row["bed"]), "height": row["height"]}
        for key, row in sorted(_catalog().items(), key=lambda item: item[1]["name"].casefold())
    ]


def _dimension(name: str, value: float, limit: int) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 1 <= value <= limit:
        raise ValueError(f"Bed {name} must be between 1 and {limit} mm")
    return float(value)


def get_bed(bed_id: str, width: float = 0, depth: float = 0, height: float = 0) -> tuple[PlateSpec, float]:
    """Local XY packing plate and maximum Z. For 'round', width is the diameter."""
    if bed_id in ("custom", "round"):
        # The packer's finest grids use four cells per mm². Bound the size before allocating them.
        w = _dimension("diameter" if bed_id == "round" else "width", width, 500)
        z = _dimension("height", height, 1000)
        if bed_id == "round":
            r = w / 2
            return PlateSpec(w, w, Point(r, r).buffer(r, quad_segs=96)), z
        d = _dimension("depth", depth, 500)
        return PlateSpec(w, d, box(0, 0, w, d)), z

    row = _catalog().get(bed_id)
    if row is None:
        raise ValueError(f"Unknown printer bed {bed_id!r}. Choose a listed printer or enter custom dimensions")
    if "machine" in row:
        return plate_from_settings(row["machine"]), row["height"]
    plate = Polygon(row["outline"]) if "outline" in row else box(0, 0, *row["bed"])
    keep_out = [box(*bounds) for bounds in row.get("exclude", [])]
    return _plate(plate, keep_out, [], "both"), row["height"]
