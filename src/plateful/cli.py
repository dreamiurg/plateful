"""plateful: re-pack the parts of a Bambu Studio project densely onto build plates."""

import argparse
import itertools
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Callable, Hashable
from dataclasses import dataclass, replace
from importlib.metadata import version
from pathlib import Path

import shapely
from shapely.errors import GEOSException

from plateful import algos
from plateful.estimate import model_seconds, totals
from plateful.model import Part, Placement, PlateSpec, placed
from plateful.pack import DoesNotFit, pack, utilization
from plateful.printer import (
    bambu_binary,
    bambu_check,
    plate_from_settings,
    plate_from_toml,
    prime_tower_keep_out,
    project_from_stls,
)
from plateful.report import write_report
from plateful.retarget import by_layer as to_by_layer
from plateful.retarget import find, printers, retarget
from plateful.threemf import Project, load, save

DEFAULT_CLEARANCE = 2.0
DEFAULT_TIME = 20


@dataclass
class Group:
    key: Hashable  # the group_key value shared by its parts
    label: str  # "1+2": the filaments its parts print with
    parts: list[Part]
    plate: PlateSpec  # what it was packed on: nozzle area, keep-outs and prime tower keep-out applied
    plates: list[int]  # 0-based destination plate indices; the packer's plate j is plates[j]
    nozzle: str  # nozzle area used: "both", "left" or "right"


@dataclass
class Packing:
    placements: list[Placement]  # plate = destination plate index in the output
    groups: list[Group]
    notes: list[str]  # summary lines: one per plate, spills onto more plates, nozzle fallbacks
    dropped: list[int]  # the project's plates left with nothing on them: `save` removes them, later plates move up

    def now(self, plate: int) -> int:
        """The output's index of the project's plate `plate` (one that is not dropped)."""
        return plate - sum(d < plate for d in self.dropped)


def _n(k: int, word: str) -> str:
    return f"{k} {word}{'' if k == 1 else 's'}"


def pack_project(
    project: Project,
    *,
    clearance: float,
    rotation_step: float,
    time_budget: float,
    algo: str,
    seed: int,
    nozzle: str = "both",
    config: str | Path | None = None,
    group_key: Callable[[Part], Hashable] | None = None,
    keep: set[int] | None = None,
) -> Packing:
    """Pack every movable part, each group (by default: parts with the same filaments) on plates of its own, the
    groups on consecutive plates that are neither locked nor holding unprintable items. `time_budget` is shared by
    the groups in proportion to their part counts. With nozzle="both", a group that does not fit where both nozzles
    reach is packed on the left nozzle's area, else the right's. The project's `supported` plates and the plates in
    `keep` keep their parts where they are. A plate nothing is left on is dropped and the plates after it move up,
    as when it is deleted in Bambu Studio, whose command line refuses to slice a project with an empty plate."""

    def plate_for(nz: str, tower) -> PlateSpec:
        p = plate_from_toml(config, nz) if config else plate_from_settings(project.settings, nz)
        return p if tower is None else replace(p, usable=p.usable.difference(tower))

    if config and ((p := plate_for(nozzle, None)).width, p.depth) != tuple(project.plate_size):
        raise ValueError(
            f"{config} is for a {p.width:g} x {p.depth:g} mm plate, the project's is "
            f"{project.plate_size[0]:g} x {project.plate_size[1]:g} mm: --config only sets keep-outs and nozzle reach"
        )

    def tower_settings(part: Part) -> tuple[float, ...]:
        """What Bambu Studio wants equal for every object on a plate with a prime tower ("The prime tower requires
        that all objects have the same layer heights", "...the same number of raft layers")."""
        own = project.object_settings.get(part.key, {})
        return tuple(float(own.get(k, project.settings.get(k)) or 0) for k in ("layer_height", "raft_layers"))

    # With the prime tower on, Bambu Studio applies that rule to every plate, also one that prints a single filament
    # (seen with Bambu Studio 2.9), so parts share a plate only with parts of the same settings.
    tower_on = str(project.settings.get("enable_prime_tower")) in ("1", "true")
    group_key = group_key or (lambda p: (p.filaments, tower_settings(p)) if tower_on else p.filaments)
    groups: dict[Hashable, list[Part]] = {}
    stay: dict[int, list[Part]] = {}  # plates left as they are (Project.supported), each with its parts
    for part in project.parts:
        if part.plate in project.supported or part.plate in (keep or ()):
            stay.setdefault(part.plate, []).append(part)
        else:
            groups.setdefault(group_key(part), []).append(part)
    filaments = {k: frozenset().union(*(p.filaments for p in v)) for k, v in groups.items()}
    # Each plate has its own tower position and `save` gives a new plate the first one (a short wipe_tower_x
    # repeats it), so a multi-filament group keeps clear of all of them, wherever it lands.
    known = max(project.plate_count, len(project.settings.get("wipe_tower_x") or []), 1)
    towers = [prime_tower_keep_out(project.settings, k) for k in range(known)]
    tower = shapely.union_all(towers) if all(t is not None for t in towers) else None
    total = sum(map(len, groups.values()))
    packed = []  # (key, label, PlateSpec, nozzle area, placements on the group's own plates 0, 1, ...)
    for key in sorted(groups, key=lambda k: (sorted(filaments[k]), str(k))):
        parts = groups[key]
        label = "+".join(map(str, sorted(filaments[key])))
        if isinstance(key, tuple) and sum(filaments[k] == filaments[key] for k in groups) > 1:
            label += f" at {key[1][0]:g} mm layers"  # same filaments, other settings: plates of their own
        multi = len(filaments[key]) > 1
        single = len(parts) == 1

        def run(plate):
            return pack(
                parts,  # noqa: B023 - run() is only called within this iteration
                plate,
                clearance=clearance,
                rotation_step=rotation_step,
                time_budget=0 if single else time_budget * len(parts) / total,  # noqa: B023 - same
                algo=algo,
                seed=seed,
            )

        nz, plate = nozzle, plate_for(nozzle, tower if multi else None)
        try:
            result = run(plate)
        except ValueError as e:
            # H2D: a part too wide for the strip both nozzles reach may still fit one nozzle's wider strip
            if nozzle != "both" or "does not fit" not in str(e):
                raise
            for nz in ("left", "right"):
                try:
                    plate = plate_for(nz, tower if multi else None)
                    result = run(plate)
                    break
                except ValueError:  # does not fit there either, or the printer has one nozzle
                    continue
            else:
                raise e
        packed.append((key, label, plate, nz, result))
    slots = [k for k in range(project.plate_count) if k not in project.fixed and k not in stay]
    need = sum(max(q.plate for q in result) + 1 for *_, result in packed)
    # the plates past what the groups need; never all of them: a project has at least one plate
    packing = Packing([], [], [], slots[need:][: project.plate_count - 1])
    placements, out, notes = packing.placements, packing.groups, packing.notes
    free = itertools.chain(map(packing.now, slots[:need]), itertools.count(project.plate_count - len(packing.dropped)))
    for k, parts in sorted(stay.items()):
        label = "+".join(map(str, sorted(frozenset().union(*(q.filaments for q in parts)))))
        notes.append(f"plate {packing.now(k) + 1}: filament {label}, {_n(len(parts), 'part')}, left as it is")
        placements += [Placement(q.key, packing.now(k), 0.0, 0.0, 0.0) for q in parts]
        out.append(Group(("stay", k), label, parts, plate_for(nozzle, None), [packing.now(k)], nozzle))
    if held := sorted(packing.now(k) for k in stay if k in project.supported):
        notes.append(
            f"plate{'s' * (len(held) > 1)} {', '.join(str(k + 1) for k in held)} "
            f"{'are' if len(held) > 1 else 'is'} left as "
            f"{'they are' if len(held) > 1 else 'it is'}: parts there print with supports, which reach past a "
            "part's outline, so only the layout the project came with is known to keep them clear. Turn supports "
            "off for the parts that do not need them and Plateful can pack those plates"
        )
    for key, label, plate, nz, result in packed:
        parts, multi = groups[key], len(filaments[key]) > 1
        by_key = {q.key: q for q in parts}
        dest = [next(free) for _ in range(max(q.plate for q in result) + 1)]
        for j, k in enumerate(dest):
            footprints = [placed(by_key[q.key], q) for q in result if q.plate == j]
            notes.append(
                f"plate {k + 1}: filament {label}, {_n(len(footprints), 'part')}, "
                f"{utilization(footprints, plate):.0%} used"
            )
        if len(dest) > 1:
            notes.append(f"filament {label} did not fit on one plate: it takes {len(dest)} plates")
        if nz != nozzle:
            x0, _, x1, _ = plate.usable.bounds
            notes.append(
                f"filament {label} has a part too wide for the area both nozzles reach, so "
                f"plate{'s' * (len(dest) > 1)} {', '.join(str(k + 1) for k in dest)} use{'s' * (len(dest) == 1)} "
                f"only the {nz} nozzle's area (x {x0:g} to {x1:g} mm): "
                f"load filament{'s' * multi} {label} on the {nz} nozzle"
            )
        placements += [replace(q, plate=dest[q.plate]) for q in result]
        out.append(Group(key, label, parts, plate, dest, nz))
    if packing.dropped:
        notes.append(
            f"{_n(len(packing.dropped), 'plate')} had nothing left on {'it' if len(packing.dropped) == 1 else 'them'} "
            f"and {'was' if len(packing.dropped) == 1 else 'were'} removed: plates are numbered as in the packed project"
        )
    return packing


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="plateful",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Re-pack the parts of a Bambu Studio project onto as few build plates as possible, by their true "
        "outlines.\nWrites <input>.packed.3mf and <input>.packed.html (a before/after report) beside the input, "
        "which is never changed.",
        epilog="examples:\n"
        "  plateful project.3mf                 pack, then open project.packed.3mf in Bambu Studio\n"
        "  plateful project.3mf --verify        also slice the result with Bambu Studio to check it\n"
        "  plateful project.3mf --printer a1m   pack for another Bambu Lab printer (here an A1 mini)\n"
        "  plateful stls/ --printer x1c         build a project from a folder of STL files first",
    )
    ap.add_argument("input", type=Path, help="Bambu Studio project (.3mf) or a folder of .stl files")
    ap.add_argument(
        "-o", "--output", type=Path, metavar="OUT", help="output .3mf (default: <input>.packed.3mf beside the input)"
    )
    ap.add_argument("--time", type=float, metavar="SECONDS", help="use timed search for this many seconds (0: greedy)")
    ap.add_argument(
        "--clearance",
        type=float,
        metavar="MM",
        help=f"mm between parts; parts sit half of it from the plate edge (default {DEFAULT_CLEARANCE:g})",
    )
    ap.add_argument(
        "--rotation-step",
        type=float,
        default=15.0,
        metavar="DEGREES",
        help="degrees between tried rotations (default 15)",
    )
    ap.add_argument(
        "--algo",
        choices=["auto", *algos.names()],
        default="auto",
        metavar="NAME",
        help=f"auto uses quick unless --time is set. Timed algorithms default to {DEFAULT_TIME} seconds. "
        + "; ".join(f"{n}: {algos.describe(n).rstrip('.')}" for n in algos.names()).replace("%", "%%"),
    )
    ap.add_argument(
        "--nozzle", choices=["both", "left", "right"], default="both", help="H2D: area the parts must lie in"
    )
    ap.add_argument(
        "--config",
        type=Path,
        metavar="FILE",
        help="printer TOML with keep-out zones and nozzle reach (same plate size)",
    )
    ap.add_argument(
        "--printer",
        metavar="NAME",
        help="for a .3mf: write the packed copy for this Bambu Lab printer instead of the file's own (a name or id "
        "such as x1c, p1s, a1, a1m or 'A1 mini', h2d); for a folder of STL files: x1c, h2d or a printer TOML path",
    )
    ap.add_argument(
        "--by-layer", action="store_true", help="switch a project that prints by object to by layer in the packed copy"
    )
    ap.add_argument("--seed", type=int, default=0, help="random seed for rr (default 0)")
    ap.add_argument("--verify", action="store_true", help="slice the output with Bambu Studio and check every plate")
    ap.add_argument("--open", action="store_true", help="open the output in Bambu Studio")
    ap.add_argument("--version", action="version", version=f"plateful {version('plateful')}")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    if not (sys.argv[1:] if argv is None else argv):
        ap.print_help()
        return 2
    args = ap.parse_args(argv)
    start = time.monotonic()
    src = args.input
    out = args.output or src.with_name((src.name if src.is_dir() else src.stem) + ".packed.3mf")
    if not src.exists():
        ap.error(f"{src} does not exist")
    if src.is_dir() and not args.printer:
        ap.error(f"{src} is a folder of STL files: say which printer they are for, e.g. --printer x1c or --printer h2d")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            if src.is_dir():
                src = project_from_stls(src, args.printer, Path(tmp) / "base.3mf")
            return _run(args, load(src), out, start)
    except (ValueError, RuntimeError, OSError, zipfile.BadZipFile, GEOSException, subprocess.TimeoutExpired) as e:
        print(f"plateful: {e}", file=sys.stderr)
        return 1


def pack_and_save(
    project: Project,
    out: Path,
    *,
    title: str,
    time_budget: float,
    clearance: float | None = None,
    rotation_step: float = 15.0,
    algo: str = "auto",
    seed: int = 0,
    nozzle: str = "both",
    config: str | Path | None = None,
    printer: str | None = None,
    by_layer: bool = False,
) -> tuple[Packing, int, str, list[str]]:
    """Pack `project`, save it to `out` and the before/after report beside it (`out` with .html). Returns the
    packing, the output's plate count, the one-line summary and the notes. clearance=None means the default, and
    then a project that prints by object is refused (ValueError) unless `by_layer` switches the output to by-layer
    printing. `printer` moves the output to another Bambu Lab printer (see plateful.retarget)."""
    out = Path(out)
    original = project
    notes = []
    if printer:
        project = retarget(project, printer)
        notes += _moved(original, project)
    if by_layer and by_object(project):
        notes.append(f"switched to by-layer printing: {_where(by_object(project))}")
        project = to_by_layer(project)
    if where := by_object(project):
        msg = (
            f"{_where(where)} prints by object, and Plateful packs for by-layer printing: it does not keep the gantry "
            "clearance by-object printing needs"
        )
        if clearance is None:
            raise ValueError(
                msg
                + ". Switch it to by layer in Bambu Studio, pass --by-layer to have Plateful switch the packed copy, "
                "or pass --clearance to pack anyway"
            )
        print(f"Warning: {msg}; packing with the --clearance you gave")
    clearance = DEFAULT_CLEARANCE if clearance is None else clearance

    every = {p.plate for p in project.parts}

    def run(keep: set[int]) -> Packing:
        return pack_project(
            project,
            clearance=clearance,
            rotation_step=rotation_step,
            time_budget=0 if keep >= every else time_budget,
            algo=algo,
            seed=seed,
            nozzle=nozzle,
            config=config,
            keep=keep,
        )

    here = plate_from_toml(config, nozzle) if config else plate_from_settings(project.settings, nozzle)
    tower_on = str(project.settings.get("enable_prime_tower")) in ("1", "true")
    if project.variable_layers and tower_on and not printer:
        # shortcut: Bambu Studio wants one variable layer height per plate with a prime tower, and the profile file
        # names objects by a running number this loader does not map to parts; upgrade by mapping them, so parts
        # with the same profile can be packed together.
        packing = run(every)
        packing.notes.append(
            "some parts print with variable layer height, and with the prime tower on Bambu Studio wants every part "
            "on a plate to share it, so every plate is left as it is"
        )
    else:
        # A part that fits no empty plate with this gap (one that sits nearer the edge than half the gap, say) stays
        # where it is, and its plate with it, as long as it is on the bed there. On another printer it has to fit.
        tight: dict[int, str] = {}
        while True:
            try:
                packing = run(set(tight))
                break
            except DoesNotFit as e:
                if printer or e.part.plate in tight or not here.usable.contains(e.part.footprint):
                    raise
                tight[e.part.plate] = e.part.name
        packing.notes += [
            f"{name} fits no empty plate with a {clearance:g} mm gap (parts keep half of it from the plate edge), so "
            f"it stays where it is and plate {packing.now(k) + 1} is left as it is"
            for k, name in sorted(tight.items())
        ]
    # Packing can take more plates than the project has: each filament set gets plates of its own, and so does
    # each layer height. At the default gap and on the same printer that is a result worse than the input, so the
    # project's own layout is kept, as long as its parts are on the bed (a part that is not has to move anyway).
    had, took = len(every), len({p.plate for p in packing.placements})
    on_bed = all(here.usable.contains(p.footprint) for p in project.parts)
    if took > had and not printer and clearance == DEFAULT_CLEARANCE and on_bed:
        packing = run(every)
        packing.notes.append(
            f"packing would take {_n(took, 'plate')}, more than the {had} the project has (each filament, and each "
            "layer height, gets plates of its own), so every plate is left as it is"
        )
    plates = save(project, packing.placements, out, packing.dropped)
    summary = f"{_n(len(project.parts), 'part')}: {_n(project.plate_count, 'plate')} -> {_n(plates, 'plate')}"
    notes += packing.notes
    used = {p.plate for p in packing.placements}
    # each plate the output keeps carries its own settings along: the output's plate -> those settings
    kept = [kv for k, kv in enumerate(project.plate_settings) if k not in packing.dropped]
    own = [
        k + 1
        for k in sorted(used)
        if k < len(kept)
        and (not kept[k].get("filament_map_mode", "Auto").startswith("Auto") or "print_sequence" in kept[k])
    ]
    if own:
        notes.append(
            f"plate{'s' * (len(own) > 1)} {', '.join(map(str, own))} keep their own manual filament-to-nozzle "
            "map or print sequence, which now applies to different parts: check them in Bambu Studio"
        )
    brims = [
        float(kv.get("brim_width", project.settings.get("brim_width")) or 0)
        for kv in (project.object_settings[p.key] for p in project.parts)
        if kv.get("brim_type", project.settings.get("brim_type", "no_brim")) not in ("no_brim", "auto_brim")
    ]
    if (brim := max(brims, default=0)) > clearance / 2:
        notes.append(
            f"brims are up to {brim:g} mm wide: parts sit {clearance:g} mm apart and {clearance / 2:g} mm from the "
            "plate edge, so neighbouring brims merge, as they do in Bambu Studio's own arrange; "
            f"use --clearance {2 * brim:g} to keep them apart"
        )

    # the plates as they are, on the project's own printer
    base = plate_from_toml(config, nozzle) if config and not printer else plate_from_settings(original.settings, nozzle)
    colours = project.settings.get("filament_colour") or []
    write_report(
        out.with_suffix(".html"), title, summary, notes, plates_before(original, base), plates_after(packing), colours
    )
    return packing, plates, summary, notes


def by_object(project: Project) -> list[int]:
    """Where the project prints by object: [0] for the whole project, else the 1-based plates that do."""
    if project.settings.get("print_sequence") == "by object":
        return [0]
    return [k + 1 for k, kv in enumerate(project.plate_settings) if kv.get("print_sequence") == "by object"]


def _where(where: list[int]) -> str:
    if where == [0]:
        return "this project"
    return f"plate{'s' * (len(where) > 1)} {', '.join(map(str, where))} of this project"


def _moved(before: Project, after: Project) -> list[str]:
    """Notes on a move to another printer: what changed and what Bambu Studio may ask about."""
    s, t = before.settings, after.settings
    if not after.edits.get("printer_model"):
        return []
    notes = [
        f"moved from the {s.get('printer_model')} to the {t['printer_model']}: Bambu Studio's printer settings "
        f"for it ({t['printer_settings_id']}) and its {t['print_settings_id']} process preset"
        + (", with the process settings you had changed" if (s.get("different_settings_to_system") or [""])[0] else "")
    ]
    if own := (s.get("different_settings_to_system") or [""])[-1]:
        notes.append(
            f"your own changes to the {s.get('printer_model')}'s printer settings are not carried over: "
            + ", ".join(k for k in own.split(";") if k)
        )
    names = sorted(set(t.get("filament_settings_id") or []))
    notes.append(
        f"filament presets kept as they were ({', '.join(names)}), as Bambu Studio's own printer switch keeps "
        "them: check them in Bambu Studio"
    )
    if "wipe_tower_x" in after.edits or "wipe_tower_y" in after.edits:
        notes.append(f"prime tower moved inside the {t['printer_model']}'s bed")
    return notes


def plates_before(project: Project, base: PlateSpec) -> list:
    """The project's plates as they are, for the report: [(plate number, [(footprint, filament)], PlateSpec)]. A part
    is drawn in its lowest-numbered filament."""
    return [
        (k + 1, [(p.footprint, min(p.filaments)) for p in project.parts if p.plate == k], base)
        for k in range(project.plate_count)
    ]


def plates_after(packing: Packing) -> list:
    """The packed plates, in the same form as `plates_before`, each with its group's plate."""
    after = []
    for g in packing.groups:
        by_key = {p.key: p for p in g.parts}
        for k in g.plates:
            mine = [p for p in packing.placements if p.plate == k and p.key in by_key]
            after.append((k + 1, [(placed(by_key[p.key], p), min(by_key[p.key].filaments)) for p in mine], g.plate))
    return after


def _run(args, project: Project, out: Path, start: float) -> int:
    if args.verify:
        bambu_binary()  # fail now, not after the packing
    algo = "quick" if args.algo == "auto" and args.time is None else args.algo
    budget = DEFAULT_TIME if args.time is None else args.time
    if algo != "quick":
        budget = max(0.0, budget - (time.monotonic() - start))
    packing, plates, summary, notes = pack_and_save(
        project,
        out,
        title=args.input.name if args.input.is_dir() else args.input.stem,
        time_budget=budget,
        clearance=args.clearance,
        rotation_step=args.rotation_step,
        algo=algo,
        seed=args.seed,
        nozzle=args.nozzle,
        config=args.config,
        printer=args.printer if not args.input.is_dir() else None,
        by_layer=args.by_layer,
    )
    moved = args.printer and not args.input.is_dir() and find(args.printer)[0] != project.settings.get("printer_model")
    print(f"Printer: {find(args.printer)[0] if moved else project.settings.get('printer_model')}"
          + (f" (the file's is the {project.settings.get('printer_model')})" if moved else ""))  # fmt: skip
    print(summary)
    if not moved and (line := _time_line(project, len({p.plate for p in packing.placements}))):
        print(line)  # shortcut: no line after a move to another printer, whose times were not checked
    print("\n".join(f"  {line}" for line in notes))
    print(f"Wrote {out}\nReport: {out.with_suffix('.html')}")

    if args.verify:
        names = {p.key: p.name for p in project.parts}
        expected = {}
        for p in packing.placements:
            expected.setdefault(p.plate, []).append(names[p.key])
        try:
            sliced = bambu_check(out)
            problems = [
                f"plate {k + 1}: expected {sorted(v)}, Bambu Studio has {sorted(o['name'] for o in sliced.get(k, []))}"
                for k, v in sorted(expected.items())
                if sorted(v) != sorted(o["name"] for o in sliced.get(k, []))
            ]
        except (RuntimeError, subprocess.TimeoutExpired) as e:
            problems = [str(e)]
        if problems:
            failed = out.with_name(out.stem + ".failed.3mf")
            os.replace(out, failed)
            print(
                "plateful: Bambu Studio rejected the layout:\n  "
                + "\n  ".join(problems)
                + f"\nThe output was moved to "
                f"{failed}, so nothing Bambu Studio rejected sits at {out}",
                file=sys.stderr,
            )
            return 1
        print(f"Verified: Bambu Studio sliced {_n(plates, 'plate')}; every part is where Plateful put it")
    if args.open:
        _open(out)
    return 0


def _time_line(project: Project, plates: int) -> str | None:
    """The line "Print time: about 14 h 30 min -> about 14 h 10 min (estimate)" for `plates` plates after packing,
    or None when plateful.estimate has no estimate or the printer's start-up time is not known."""
    prepare = {p["name"]: p["prepare_s"] for p in printers()}.get(project.settings.get("printer_model"))
    if prepare is None or (model := model_seconds(project)) is None:
        return None
    before, after = totals(model, len({p.plate for p in project.parts}), plates, prepare)
    return f"Print time: about {_duration(before)} -> about {_duration(after)} (estimate)"


def _duration(seconds: float) -> str:
    """'14 h 30 min', to the nearest 10 minutes past two hours, else to the minute."""
    m = round(seconds / 60)
    if m > 120:
        m = round(m / 10) * 10
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def _open(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", "-a", "BambuStudio", str(path)], check=False)
    elif sys.platform == "win32":  # untested: the file's default app, Bambu Studio once it owns .3mf
        os.startfile(path)
    else:  # untested: Linux desktop opener
        subprocess.run(["xdg-open", str(path)], check=False)
