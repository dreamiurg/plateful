"""Move a project to another Bambu Lab printer, and switch a by-object project to by-layer printing.

The printers come from printers/bambu.json, made from Bambu Studio's own profiles by tests/make_printers.py. A move
writes, into the output's project_settings.config:
- every printer setting of the target's 0.4 mm nozzle preset (bed, keep-outs, height, start and end G-code, motion
  limits, nozzle and extruder lists), as Bambu Studio writes them for a project of that printer;
- the target's process preset of the same name ("0.20mm Standard @BBL X1C" -> "0.20mm Standard @BBL A1M"), with the
  process settings the project had changed from its preset carried over: Bambu Studio's CLI refuses a project whose
  process preset is not one of the printer's;
- the nozzle state Bambu Studio otherwise takes from a connected printer (one nozzle of the default type per extruder).
Filament presets stay as they are, as in Bambu Studio's own printer switch. Moves that cannot be made safely raise
ValueError instead of writing a doubtful file."""

import json
import re
from dataclasses import replace
from functools import cache
from pathlib import Path

from plateful.printer import PRIME_TOWER_MARGIN
from plateful.threemf import Project, plate_origin

DATA = Path(__file__).parent / "printers" / "bambu.json"
# set from the connected printer in Bambu Studio; a two-nozzle printer will not slice without them
STATE_KEYS = ["extruder_nozzle_count", "extruder_nozzle_slot", "extruder_nozzle_stats", "extruder_nozzle_stats_new",
              "extruder_nozzle_volume_type", "nozzle_volume_type"]  # fmt: skip


@cache
def _data() -> dict:
    return json.loads(DATA.read_text())


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.casefold())


def printers() -> list[dict]:
    """Every printer a project can move to, by name: {"name": "Bambu Lab A1 mini", "id": "a1m",
    "bed": [180.0, 180.0], "height": 180.0, "nozzles": 1}."""
    return [{"name": name, "id": p["id"], "bed": p["bed"], "height": p["height"], "nozzles": p["nozzles"], "prepare_s": p.get("prepare_s")}
            for name, p in _data()["printers"].items()]  # fmt: skip


def find(name: str) -> tuple[str, dict]:
    """A printer by its name ("Bambu Lab A1 mini"), model ("A1 mini", "a1mini"), short id ("a1m") or 0.4 mm preset
    name, ignoring case, spaces and punctuation."""
    want = _compact(name)
    for model, p in _data()["printers"].items():
        if want in {_compact(model), _compact(model.removeprefix("Bambu Lab ")), p["id"], _compact(p["preset"])}:
            return model, p
    names = ", ".join(f"{m.removeprefix('Bambu Lab ')} ({p['id']})" for m, p in _data()["printers"].items())
    raise ValueError(f"unknown printer {name!r}: use one of {names}")


def retarget(project: Project, printer: str) -> Project:
    """The project as it would be for `printer`: settings, bed and the edits `save` writes. The same printer model
    returns the project unchanged."""
    model, t = find(printer)
    s = project.settings
    if s.get("printer_model") == model:
        return project
    if set(s.get("nozzle_diameter") or []) != {"0.4"}:
        raise ValueError(f"the project is set up for a {'/'.join(s.get('nozzle_diameter') or ['?'])} mm nozzle: "
                         "Plateful moves only 0.4 mm projects to another printer")  # fmt: skip
    if "printable_area" in project.edits:
        raise ValueError("the project was already moved to another printer: move the project as loaded")
    edits = dict(t["machine"]) | {k: t["state"].get(k) for k in STATE_KEYS}  # None: the target has no such key
    edits |= _process(s, t, model)

    # filaments stay; a two-nozzle map has to collapse onto one nozzle, and only Bambu's automatic map can do that
    if t["nozzles"] == 1 and len(s.get("nozzle_diameter")) > 1:
        manual = [
            k + 1
            for k, kv in enumerate(project.plate_settings)
            if not kv.get("filament_map_mode", "Auto").startswith("Auto")
        ]
        if not str(s.get("filament_map_mode", "Auto")).startswith("Auto") or manual:
            where = f"plate{'s' * (len(manual) > 1)} {', '.join(map(str, manual))}" if manual else "the project"
            raise ValueError(f"{where} map filaments to nozzles by hand, which {model} (one nozzle) cannot follow: "
                             "set the filament map to automatic in Bambu Studio first")  # fmt: skip
        edits["filament_map"] = ["1"] * len(s.get("filament_map") or [])
    if t["nozzles"] != len(s.get("nozzle_diameter")):
        # per-nozzle flushing, as Bambu Studio's own printer switch resizes it: the first nozzle's for each nozzle
        block = len(s.get("filament_settings_id") or [None]) ** 2
        for k, size in (("flush_multiplier", 1), ("flush_multiplier_fast", 1), ("flush_volumes_matrix", block)):
            if s.get(k):
                edits[k] = s[k][:size] * t["nozzles"]
    edits |= _towers(s | edits, t["bed"], project._bed)

    # what stays where it is must fit: items on locked plates or that do not print, and every item's height
    w, d = t["bed"]
    n = project.plate_count
    w0, d0 = project._bed
    movable = {p.key for p in project.parts}
    # on two nozzles of different reach (H2D: 320 and 325 mm) the lower one, since the packer does not choose which
    # nozzle prints a part
    heights = [float(h) for h in t["machine"].get("extruder_printable_height") or []] or [t["height"]]
    limit = min(heights)
    for key, (_, plate, bounds, name, top) in enumerate(project._items):
        if plate is None:
            continue
        if top > limit + 1e-6:
            raise ValueError(f"{name!r} is {top:g} mm tall, and {model} prints up to {limit:g} mm" + (
                f" with every nozzle (its nozzles reach {' and '.join(f'{h:g}' for h in heights)} mm, and Plateful "
                "cannot tell which one Bambu Studio will print the part with)" if len(set(heights)) > 1 else ""
            ))  # fmt: skip
        ox, oy = plate_origin(plate, n, w0, d0)
        x0, y0, x1, y1 = bounds[0] - ox, bounds[1] - oy, bounds[2] - ox, bounds[3] - oy
        if key not in movable and not (x0 >= -1e-6 and y0 >= -1e-6 and x1 <= w + 1e-6 and y1 <= d + 1e-6):
            raise ValueError(f"{name!r} stays where it is on plate {plate + 1} (the plate is locked or the item does "
                             f"not print) and lies outside {model}'s {w:g} x {d:g} mm bed")  # fmt: skip
    edits = {k: v for k, v in edits.items() if s.get(k) != v}
    settings = {k: v for k, v in (s | edits).items() if v is not None}
    return replace(project, settings=settings, plate_size=(w, d), edits=project.edits | edits)


def _process(s: dict, t: dict, model: str) -> dict:
    """The target's process preset with the same name, plus the process settings the project changed."""
    group = s.get("inherits_group") or []
    name = (group[0] if group and group[0] else s.get("print_settings_id", "")).split(" @")[0]
    if name not in t["processes"]:
        raise ValueError(f"Bambu Studio has no {name!r} process preset for {model}: it has "
                         + ", ".join(t["processes"]))  # fmt: skip
    proc = t["processes"][t["process"]] | t["processes"][name]
    changed = [k for k in (s.get("different_settings_to_system") or [""])[0].split(";") if k in s]
    variant = set(_data()["variant_keys"])
    for k in changed:
        proc[k] = _variants(s, proc, k) if k in variant else s[k]
    out = dict(proc)
    if group:
        out["inherits_group"] = ["", *group[1:-1], ""]  # system process and printer now; filaments as they were
    diff = list(s.get("different_settings_to_system") or [])
    if diff:
        out["different_settings_to_system"] = [*diff[:-1], ""]  # the printer preset is Bambu's, unchanged
    return out


def _variants(s: dict, proc: dict, key: str) -> list:
    """A per-nozzle-variant process value the project changed, for the target's variants: the project's value for
    the same variant (same extruder if it has it), else the target preset's own."""
    if not isinstance(s[key], list) or "print_extruder_variant" not in s:  # saved before per-variant values
        return [s[key] if isinstance(s[key], str) else s[key][0]] * len(proc[key])
    exact, same = {}, {}  # (variant, extruder) -> value, variant -> value; the first one wins, as in a list scan
    for ext, var, v in zip(s["print_extruder_id"], s["print_extruder_variant"], s[key]):
        exact.setdefault((var, ext), v)
        same.setdefault(var, v)
    return [
        exact.get((var, ext), same.get(var, own))
        for ext, var, own in zip(proc["print_extruder_id"], proc["print_extruder_variant"], proc[key])
    ]


def _towers(s: dict, bed: list[float], before: tuple[float, float]) -> dict:
    """Prime tower positions on a smaller bed: a tower that would reach past the new bed's far edge keeps its
    distance from that edge instead. The others stay."""
    if not s.get("wipe_tower_x"):
        return {}
    width, m = float(s.get("prime_tower_width") or 0), PRIME_TOWER_MARGIN

    def fit(values, size, before):
        # shortcut: the tower's depth taken as its width (as prime_tower_keep_out does); a real tower can be deeper
        # (27 mm seen for a 20 mm wide one). Upgrade when a moved tower is seen to run off the smaller bed.
        return [
            v
            if float(v) + width <= size or size >= before
            else f"{max(m, min(float(v) - (before - size), size - width)):g}"
            for v in values
        ]

    return {
        "wipe_tower_x": fit(s["wipe_tower_x"], bed[0], before[0]),
        "wipe_tower_y": fit(s["wipe_tower_y"], bed[1], before[1]),
    }


def by_layer(project: Project) -> Project:
    """The project switched to by-layer printing: the project's print_sequence and every plate's own one."""
    edits = {"print_sequence": "by layer"} if project.settings.get("print_sequence") == "by object" else {}
    plates = {
        k: {"print_sequence": "by layer"}
        for k, kv in enumerate(project.plate_settings)
        if kv.get("print_sequence") == "by object"
    }
    return replace(
        project,
        settings=project.settings | edits,
        plate_settings=[kv | plates.get(k, {}) for k, kv in enumerate(project.plate_settings)],
        edits=project.edits | edits,
        plate_edits={
            k: project.plate_edits.get(k, {}) | plates.get(k, {}) for k in set(project.plate_edits) | set(plates)
        },
    )
