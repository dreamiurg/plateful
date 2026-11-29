"""plateful: re-pack the parts of a Bambu Studio project densely onto build plates."""

import argparse
import itertools
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from importlib.metadata import version
from collections.abc import Callable, Hashable
from dataclasses import dataclass, replace
from pathlib import Path

import shapely
from shapely.errors import GEOSException

from plateful import algos
from plateful.model import Part, Placement, PlateSpec, placed
from plateful.pack import pack, utilization
from plateful.printer import bambu_binary, bambu_check, plate_from_settings, plate_from_toml, prime_tower_keep_out, project_from_stls
from plateful.report import write_report
from plateful.threemf import Project, load, save

DEFAULT_CLEARANCE = 2.0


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
    placements: list[Placement]  # plate = destination plate index in the project
    groups: list[Group]
    notes: list[str]  # summary lines: one per plate, spills onto more plates, nozzle fallbacks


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
) -> Packing:
    """Pack every movable part, each group (by default: parts with the same filaments) on plates of its own, the
    groups on consecutive plates that are neither locked nor holding unprintable items. `time_budget` is shared by
    the groups in proportion to their part counts. With nozzle="both", a group that does not fit where both nozzles
    reach is packed on the left nozzle's area, else the right's."""

    def plate_for(nz: str, tower) -> PlateSpec:
        p = plate_from_toml(config, nz) if config else plate_from_settings(project.settings, nz)
        return p if tower is None else PlateSpec(p.width, p.depth, p.usable.difference(tower))

    if config and ((p := plate_for(nozzle, None)).width, p.depth) != tuple(project.plate_size):
        raise ValueError(
            f"{config} is for a {p.width:g} x {p.depth:g} mm plate, the project's is "
            f"{project.plate_size[0]:g} x {project.plate_size[1]:g} mm: --config only sets keep-outs and nozzle reach"
        )
    group_key = group_key or (lambda p: p.filaments)
    groups: dict[Hashable, list[Part]] = {}
    for p in project.parts:
        groups.setdefault(group_key(p), []).append(p)
    filaments = {k: frozenset().union(*(p.filaments for p in v)) for k, v in groups.items()}
    # Each plate has its own tower position and a new plate takes the first one (a short wipe_tower_x repeats
    # it), so a multi-filament group keeps clear of all of them, wherever it lands.
    known = max(project.plate_count, len(project.settings.get("wipe_tower_x") or []), 1)
    towers = [prime_tower_keep_out(project.settings, k) for k in range(known)]
    tower = shapely.union_all(towers) if all(t is not None for t in towers) else None
    free = (k for k in itertools.count() if k not in project.fixed)
    total = len(project.parts)
    placements, out, notes = [], [], []
    for key in sorted(groups, key=lambda k: (sorted(filaments[k]), str(k))):
        parts = groups[key]
        label = "+".join(map(str, sorted(filaments[key])))
        multi = len(filaments[key]) > 1
        single = len(parts) == 1

        def run(plate):
            return pack(
                parts,
                plate,
                clearance=clearance,
                rotation_step=rotation_step,
                time_budget=0 if single else time_budget * len(parts) / total,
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
        by_key = {p.key: p for p in parts}
        dest = [next(free) for _ in range(max(p.plate for p in result) + 1)]
        for j, k in enumerate(dest):
            footprints = [placed(by_key[p.key], p) for p in result if p.plate == j]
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
        placements += [replace(p, plate=dest[p.plate]) for p in result]
        out.append(Group(key, label, parts, plate, dest, nz))
    return Packing(placements, out, notes)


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
        "  plateful stls/ --printer x1c         build a project from a folder of STL files first",
    )
    ap.add_argument("input", type=Path, help="Bambu Studio project (.3mf) or a folder of .stl files")
    ap.add_argument("-o", "--output", type=Path, metavar="OUT", help="output .3mf (default: <input>.packed.3mf beside the input)")
    ap.add_argument("--time", type=float, default=20, metavar="SECONDS", help="seconds for the whole run (default 20)")
    ap.add_argument(
        "--clearance", type=float, metavar="MM", help=f"mm between parts; parts sit half of it from the plate edge (default {DEFAULT_CLEARANCE:g})"
    )
    ap.add_argument("--rotation-step", type=float, default=15.0, metavar="DEGREES", help="degrees between tried rotations (default 15)")
    ap.add_argument(
        "--algo",
        choices=["auto", *algos.names()],
        default="auto",
        metavar="NAME",
        help="packing algorithm: auto (default) picks one; "
        + "; ".join(f"{n}: {algos.describe(n).rstrip('.')}" for n in algos.names()).replace("%", "%%"),
    )
    ap.add_argument("--nozzle", choices=["both", "left", "right"], default="both", help="H2D: area the parts must lie in")
    ap.add_argument("--config", type=Path, metavar="FILE", help="printer TOML with keep-out zones and nozzle reach (same plate size)")
    ap.add_argument("--printer", metavar="NAME", help="for a folder of STL files: x1c, h2d or a printer TOML path")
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
) -> tuple[Packing, int, str, list[str]]:
    """Pack `project`, save it to `out` and the before/after report beside it (`out` with .html). Returns the
    packing, the output's plate count, the one-line summary and the notes. clearance=None means the default, and
    then a project that prints by object is refused (ValueError)."""
    out = Path(out)
    if "by object" in [project.settings.get("print_sequence"), *(kv.get("print_sequence") for kv in project.plate_settings)]:
        msg = (
            "this project prints by object, and plateful packs for by-layer printing: it does not keep the gantry "
            "clearance by-object printing needs"
        )
        if clearance is None:
            raise ValueError(msg + ". Switch the project to by layer in Bambu Studio, or pass --clearance to pack anyway")
        print(f"Warning: {msg}; packing with the --clearance you gave")
    clearance = DEFAULT_CLEARANCE if clearance is None else clearance

    packing = pack_project(
        project,
        clearance=clearance,
        rotation_step=rotation_step,
        time_budget=time_budget,
        algo=algo,
        seed=seed,
        nozzle=nozzle,
        config=config,
    )
    plates = save(project, packing.placements, out)
    summary = f"{_n(len(project.parts), 'part')}: {_n(project.plate_count, 'plate')} -> {_n(plates, 'plate')}"
    notes = list(packing.notes)
    used = {p.plate for p in packing.placements}
    if empty := [k + 1 for k in range(plates) if k not in used and k not in project.fixed]:
        notes.append(
            f"plate{'s' * (len(empty) > 1)} {', '.join(map(str, empty))} left empty: a locked plate or one with "
            "unprintable items comes later, so plateful cannot remove it; delete it in Bambu Studio if you like"
        )
    own = [
        k + 1
        for k in sorted(used)
        if k < len(project.plate_settings)
        and (
            not project.plate_settings[k].get("filament_map_mode", "Auto").startswith("Auto")
            or "print_sequence" in project.plate_settings[k]
        )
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

    base = plate_from_toml(config, nozzle) if config else plate_from_settings(project.settings, nozzle)
    colours = project.settings.get("filament_colour") or []
    write_report(out.with_suffix(".html"), title, summary, notes, plates_before(project, base), plates_after(packing), colours)
    return packing, plates, summary, notes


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
    packing, plates, summary, notes = pack_and_save(
        project,
        out,
        title=args.input.name if args.input.is_dir() else args.input.stem,
        time_budget=max(0.0, args.time - (time.monotonic() - start)),
        clearance=args.clearance,
        rotation_step=args.rotation_step,
        algo=args.algo,
        seed=args.seed,
        nozzle=args.nozzle,
        config=args.config,
    )
    print(summary)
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
                "plateful: Bambu Studio rejected the layout:\n  " + "\n  ".join(problems) + f"\nThe output was moved to "
                f"{failed}, so nothing Bambu Studio rejected sits at {out}",
                file=sys.stderr,
            )
            return 1
        print(f"Verified: Bambu Studio sliced {_n(plates, 'plate')}; every part is where plateful put it")
    if args.open:
        _open(out)
    return 0


def _open(path: Path) -> None:
    if sys.platform == "darwin":
        subprocess.run(["open", "-a", "BambuStudio", str(path)], check=False)
    elif sys.platform == "win32":  # untested: the file's default app, Bambu Studio once it owns .3mf
        os.startfile(path)  # noqa: S606
    else:  # untested: Linux desktop opener
        subprocess.run(["xdg-open", str(path)], check=False)
