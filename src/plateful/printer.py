"""Plate geometry (from a project's settings or a TOML preset) and Bambu Studio CLI helpers."""

import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

from shapely import union_all
from shapely.geometry import Polygon, box

from plateful.model import PlateSpec

BAMBU_MAC = "/Applications/BambuStudio.app/Contents/MacOS/BambuStudio"
BAMBU_WINDOWS = r"C:\Program Files\Bambu Studio\bambu-studio.exe"  # untested: default installer path
# TODO: two printer catalogs: these TOML presets (x1c, h2d) for STL folders and --config, and printers/bambu.json
# (every Bambu Lab printer, for --printer on a .3mf). Build STL projects from bambu.json and keep the TOMLs for
# --config only.
PRESETS = Path(__file__).parent / "printers"
TIMEOUT = 600  # seconds; a Bambu CLI run has been seen to hang
PRIME_TOWER_MARGIN = 3.0


def _points(s: str | list[str]) -> list[tuple[float, ...]]:
    """'0x0,325x0,..' or a list of 'XxY' strings -> [(x, y), ..]."""
    items = s.split(",") if isinstance(s, str) else s
    return [tuple(float(v) for v in p.split("x")) for p in items]


def _plate(plate: Polygon, keep_out: list[Polygon], reach: list[Polygon], nozzle: str) -> PlateSpec:
    if nozzle == "both":
        areas = reach
    elif nozzle in ("left", "right"):
        if len(reach) < 2:
            raise ValueError(f"nozzle={nozzle!r} needs a two-nozzle printer")
        areas = [reach[0 if nozzle == "left" else 1]]
    else:
        raise ValueError(f"nozzle must be both, left or right, not {nozzle!r}")
    usable = plate
    for k in keep_out:
        usable = usable.difference(k)
    for a in areas:
        usable = usable.intersection(a)
    x0, y0, x1, y1 = plate.bounds
    return PlateSpec(width=x1 - x0, depth=y1 - y0, usable=usable, exclusion=union_all(keep_out))


def plate_from_settings(settings: dict, nozzle: str = "both") -> PlateSpec:
    """Plate from a project's Metadata/project_settings.config."""
    exclude = _points(settings.get("bed_exclude_area") or [])
    keep_out = [Polygon(exclude[i : i + 4]) for i in range(0, len(exclude) - 3, 4)]  # rectangles, 4 points each
    reach = [Polygon(_points(a)) for a in settings.get("extruder_printable_area") or [] if a]
    return _plate(Polygon(_points(settings["printable_area"])), keep_out, reach, nozzle)


def _preset(name_or_path: str | Path) -> dict:
    path = Path(name_or_path)
    if not path.suffix:
        path = PRESETS / f"{name_or_path}.toml"
    if not path.is_file():
        names = ", ".join(sorted(p.stem for p in PRESETS.glob("*.toml")))
        raise ValueError(
            f"unknown printer {str(name_or_path)!r}: use one of {names}, or the path to a printer .toml file"
        )
    return tomllib.loads(path.read_text())


def plate_from_toml(name_or_path: str | Path, nozzle: str = "both") -> PlateSpec:
    """Plate from a preset name ("x1c", "h2d") or a TOML file path."""
    cfg = _preset(name_or_path)
    reach = cfg.get("reach", {})
    return _plate(
        box(0, 0, cfg["width"], cfg["depth"]),
        [box(*k) for k in cfg.get("keep_out", [])],
        [box(*reach[n]) for n in ("left", "right") if n in reach],
        nozzle,
    )


def prime_tower_keep_out(settings: dict, plate_index: int) -> Polygon | None:
    """Plate-local area the prime tower takes on that plate, or None when there is no tower."""
    if str(settings.get("enable_prime_tower")) not in ("1", "true"):
        return None
    xs, ys = settings["wipe_tower_x"], settings["wipe_tower_y"]
    x = float(xs[plate_index] if plate_index < len(xs) else xs[0])
    y = float(ys[plate_index] if plate_index < len(ys) else ys[0])
    w = float(settings["prime_tower_width"])
    m = PRIME_TOWER_MARGIN
    # shortcut: depth taken as equal to the width; the real depth depends on filament count and purge volume and is
    # only known after slicing (27 mm seen for a 20 mm wide tower). Upgrade by reading the tower size from a slice
    # (bambu_check) when packing gets tight.
    return box(x - m, y - m, x + w + m, y + w + m)


def bambu_binary() -> str:
    """$BAMBU_STUDIO if set, else the macOS app, `bambu-studio` on PATH (Linux, untested) or the Windows default
    install (untested)."""
    if env := os.environ.get("BAMBU_STUDIO"):
        candidates = [env]
    else:
        candidates = [BAMBU_MAC, shutil.which("bambu-studio"), BAMBU_WINDOWS]
    for path in filter(None, candidates):
        if Path(path).is_file():
            return path
    raise FileNotFoundError(
        "--verify and STL input need Bambu Studio, which was not found"
        + (f" at BAMBU_STUDIO={candidates[0]}" if os.environ.get("BAMBU_STUDIO") else "")
        + ". Install it from bambulab.com, or set BAMBU_STUDIO to the Bambu Studio program file"
    )


def _profiles() -> Path:
    """Bambu Studio's bundled BBL profiles: Contents/Resources on macOS; resources/ beside the program elsewhere
    (Windows and Linux layouts untested)."""
    exe = Path(bambu_binary()).resolve()
    for d in (exe.parents[1] / "Resources", exe.parent / "resources", exe.parents[1] / "resources"):
        if (d / "profiles/BBL").is_dir():
            return d / "profiles/BBL"
    raise FileNotFoundError(f"Bambu Studio's printer profiles (profiles/BBL) were not found next to {exe}")


def _run(args: list[str], outdir: Path) -> dict:
    proc = subprocess.run([bambu_binary(), *args], capture_output=True, text=True, timeout=TIMEOUT)
    result_file = outdir / "result.json"
    if not result_file.exists():
        raise RuntimeError(f"Bambu Studio exited {proc.returncode} without result.json: {proc.stderr[-2000:]}")
    result = json.loads(result_file.read_text())
    if result.get("return_code") != 0:
        raise RuntimeError(f"Bambu Studio failed ({result.get('return_code')}): {result.get('error_string')}")
    return result


def _flat_profile(path: Path) -> dict:
    """A Bambu profile with its `inherits` chain and `include` templates merged in. The CLI follows neither: given
    the X1C machine file as is, it made a project with a 200x200 bed and a generic 577-character start G-code."""
    own = json.loads(path.read_text())
    parent = own.pop("inherits", None)
    cfg = _flat_profile(path.with_name(f"{parent}.json")) if parent else {}
    for name in own.pop("include", []):
        cfg |= _flat_profile(path.with_name(f"{name}.json"))
    return cfg | own


def project_from_stls(folder: str | Path, printer: str | Path, out_path: str | Path) -> Path:
    """Build a Bambu Studio project from every *.stl in `folder` with the preset's profiles, all parts on plate 1."""
    stls = sorted(str(p) for p in Path(folder).glob("*.stl"))
    if not stls:
        raise FileNotFoundError(f"{folder} holds no .stl files; point Plateful at a folder of STL files or a .3mf")
    preset = _preset(printer)
    prof = preset["profiles"]
    bbl = _profiles()
    out_path = Path(out_path)
    with tempfile.TemporaryDirectory() as d:
        flat = {}
        for kind in ("machine", "process", "filament"):
            flat[kind] = Path(d) / f"{kind}.json"
            cfg = _flat_profile(bbl / kind / prof[kind])
            if kind == "machine":
                cfg |= preset.get("machine_settings", {})
            flat[kind].write_text(json.dumps(cfg))
        _run(
            [
                "--load-settings", f"{flat['machine']};{flat['process']}",
                "--load-filaments", str(flat["filament"]),
                "--arrange", "0", "--outputdir", d, "--export-3mf", "base.3mf", *stls,
            ],
            Path(d),
        )  # fmt: skip
        shutil.move(Path(d) / "base.3mf", out_path)
    return out_path


def bambu_check(path: str | Path) -> dict[int, list[dict]]:
    """Slice every plate with Bambu Studio; returns {0-based plate index: [{name, bbox: {x, y, width, depth, ..}}]}.
    Raises RuntimeError with Bambu's error_string when slicing fails (collisions, an empty plate, ..)."""
    with tempfile.TemporaryDirectory() as d:
        result = _run(
            ["--debug", "1", "--slice", "0", "--outputdir", d, "--export-3mf", "o.3mf", str(Path(path).resolve())],
            Path(d),
        )
    return {p["id"] - 1: p["objects"] for p in result["sliced_plates"]}
