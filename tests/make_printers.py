"""Regenerate src/plateful/printers/bambu.json, the printers `--printer` can move a project to, from the installed
Bambu Studio's own profiles.

    uv run python tests/make_printers.py            # everything; takes a few minutes
    uv run python tests/make_printers.py --prepare  # only each printer's start-up time (`prepare_s`)

For each Bambu Lab printer with a 0.4 mm nozzle preset it has Bambu Studio's CLI build a small project once per
process preset, and keeps the printer settings and the process settings exactly as Bambu Studio wrote them in
Metadata/project_settings.config (the profiles spell some values differently: "1.0" for "1", "0.5x0.5" for "0.5,0.5").
Exception: the CLI caps a few machine limits (`cli_safe_*` in cli_config.json) that the app itself does not, so those
keep the profile's values. Takes a few minutes.
"""

import json
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from make_fixtures import prism, write_stl
from shapely.geometry import box

from plateful.printer import _flat_profile, _profiles, _run, bambu_binary
from plateful.retarget import DATA, STATE_KEYS

META = {
    "name",
    "from",
    "type",
    "instantiation",
    "setting_id",
    "inherits",
    "include",
    "description",
    "compatible_printers",
}


def flat(kind: str, name: str) -> dict:
    return _flat_profile(_profiles() / kind / f"{name}.json")


def instantiable(kind: str) -> dict[str, Path]:
    out = {}
    for p in sorted((_profiles() / kind).glob("*.json")):
        j = json.loads(p.read_text())
        if j.get("instantiation") == "true":
            out[j["name"]] = p
    return out


def state(machine: dict) -> dict:
    """What Bambu Studio takes from a connected printer with two extruders or a nozzle rack (H2C, H3C); without it
    a CLI-made project fails to slice with "No valid nozzle found". One nozzle of the printer's default type on each
    extruder, as Bambu Studio itself saves an H2D project."""
    n = len(machine["nozzle_diameter"])
    if n == 1 and all(c == "1" for c in machine.get("extruder_max_nozzle_count") or ["1"]):
        return {}
    kinds = [*(machine.get("default_nozzle_volume_type") or [])[:n], *["Standard"] * n][:n]
    return {
        "extruder_nozzle_stats": [f"{k}#1" for k in kinds],
        "extruder_nozzle_count": ["1"] * n,
        "extruder_nozzle_volume_type": kinds,
        "extruder_nozzle_slot": [str(i) for i in range(n)],
    }


def project_settings(machine: dict, process: Path, filament: Path, stl: Path, d: Path) -> dict:
    files = []
    for kind, cfg in (("machine", machine), ("process", _flat_profile(process)), ("filament", _flat_profile(filament))):
        files.append(d / f"{kind}.json")
        files[-1].write_text(json.dumps(cfg))
    _run(["--load-settings", f"{files[0]};{files[1]}", "--load-filaments", str(files[2]), "--arrange", "1",
          "--outputdir", str(d), "--export-3mf", "p.3mf", str(stl)], d)  # fmt: skip
    with zipfile.ZipFile(d / "p.3mf") as z:
        return json.loads(z.read("Metadata/project_settings.config"))


def prepare_seconds(model: str, d: Path) -> int | None:
    """Bambu Studio's own estimate of what one plate costs on this printer before the first part starts (heating,
    bed levelling, purge): total estimated time minus model printing time in the G-code of a small sliced project.
    None when the project does not slice."""
    from plateful.cli import pack_and_save
    from plateful.threemf import load

    out, sliced = d / "prepare.packed.3mf", d / "prepare-sliced"
    sliced.mkdir(exist_ok=True)
    try:
        pack_and_save(load(Path(__file__).parent / "fixtures" / "x1c.3mf"), out, title="prepare", time_budget=0,
                      algo="greedy", printer=model)  # fmt: skip
        subprocess.run([bambu_binary(), "--slice", "0", "--outputdir", str(sliced), "--export-3mf", "o.3mf", str(out)],
                       capture_output=True, timeout=300, check=True)  # fmt: skip
        with zipfile.ZipFile(sliced / "o.3mf") as z:
            head = z.read("Metadata/plate_1.gcode")[:4000].decode(errors="replace")
    except (ValueError, OSError, KeyError, subprocess.SubprocessError):
        return None
    m = re.search(r"model printing time: ([^;]+); total estimated time: ([^\n]+)", head)
    if not m:
        return None

    def seconds(text: str) -> int:
        unit = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        return sum(int(n) * unit[u] for n, u in re.findall(r"(\d+)([dhms])", text))

    return seconds(m.group(2)) - seconds(m.group(1))


def add_prepare_times() -> None:
    """Measure `prepare_s` for every printer in the data file and write it back; `--prepare` runs only this."""
    data = json.loads(DATA.read_text())
    with tempfile.TemporaryDirectory() as d:
        for model, p in data["printers"].items():
            p["prepare_s"] = prepare_seconds(model, Path(d))
            print(f"{model}: prepare {p['prepare_s']} s", file=sys.stderr)
    DATA.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")


def main() -> None:
    bbl = _profiles()
    with tempfile.TemporaryDirectory() as d:  # it writes a result.json into the current directory
        help_text = subprocess.run([bambu_binary(), "--help"], capture_output=True, text=True, cwd=d, timeout=60).stdout
    app = re.search(r"BambuStudio-([\d.]+)", help_text)
    capped = {k.replace("cli_safe_", "machine_max_") for p in json.loads((bbl / "cli_config.json").read_text())["printer"].values()
              for k in p.get("machine_limits", {})}  # fmt: skip
    presets = [
        f"{m['name']} 0.4 nozzle" for m in json.loads((bbl.parent / "BBL.json").read_text())["machine_model_list"]
    ]
    presets = [p for p in presets if (bbl / "machine" / f"{p}.json").is_file()]
    machines = {p: flat("machine", p) for p in presets}
    machine_keys = set().union(*machines.values()) - META | {"printer_settings_id"}
    filament_keys = set().union(*(json.loads(p.read_text()) for p in (bbl / "filament").glob("*.json")))
    processes = instantiable("process")
    process_keys = set().union(*(_flat_profile(p) for p in processes.values())) - META - filament_keys
    process_keys |= {"print_settings_id", "print_compatible_printers"}
    filaments = instantiable("filament")

    out = {"bambu_studio": app.group(1), "profiles": json.loads((bbl.parent / "BBL.json").read_text())["version"],
           "variant_keys": set(), "printers": {}}  # fmt: skip
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        write_stl(d / "cube.stl", prism(box(0, 0, 10, 10)))
        for preset, m in machines.items():
            mine = {n: p for n, p in processes.items() if preset in (_flat_profile(p).get("compatible_printers") or [])}
            default = m["default_print_profile"]
            fil = filaments.get(m["default_filament_profile"][0]) or next(  # P1P's default is not instantiable
                p for p in filaments.values() if preset in json.loads(p.read_text()).get("compatible_printers", [])
            )
            settings = {}
            for name, path in mine.items():
                print(f"{preset}: {name}", file=sys.stderr)
                settings[name] = project_settings(m | state(m), path, fil, d / "cube.stl", d)
            s = settings[default]
            machine = {k: s[k] for k in sorted(machine_keys) if k in s}
            for k in capped & set(machine) & set(m):
                machine[k] = m[k]
            for k in sorted(set(machine) & set(m) - capped):
                if machine[k] != m[k]:
                    print(f"  note {k}: profile {str(m[k])[:40]!r}, project {str(machine[k])[:40]!r}", file=sys.stderr)
            procs = {n: {k: v[k] for k in sorted(process_keys) if k in v} for n, v in settings.items()}
            n_variants = len(s["print_extruder_variant"])
            if n_variants > 2:  # long enough that a list of that length is a per-variant value, not a coincidence
                out["variant_keys"] |= {
                    k for k, v in procs[default].items() if isinstance(v, list) and len(v) == n_variants
                }
            pts = [[float(v) for v in p.split("x")] for p in machine["printable_area"]]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            label = lambda n: n.split(" @")[0]  # noqa: E731
            out["printers"][m["printer_model"]] = {
                "preset": preset,
                "code": default.split("@BBL ")[-1],  # Bambu's short name in preset names; see ids below
                "bed": [max(xs) - min(xs), max(ys) - min(ys)],
                "height": float(machine["printable_height"]),
                "nozzles": len(m["nozzle_diameter"]),
                "machine": machine,
                "state": {k: s[k] for k in STATE_KEYS if k in s},
                "process": label(default),
                "processes": {
                    label(n): p if n == default else {k: v for k, v in p.items() if procs[default].get(k) != v}
                    for n, p in procs.items()
                },
            }
    out["variant_keys"] = sorted(out["variant_keys"])
    # short ids: Bambu's code ("A1M") where it names one printer or starts that printer's name (X1C for the X1
    # Carbon; the X1, X1E and P1S share its presets), else the model name ("x1e")
    codes = [p["code"] for p in out["printers"].values()]
    for model, p in out["printers"].items():
        short = re.sub(r"[^a-z0-9]", "", model.removeprefix("Bambu Lab ").casefold())
        code = p.pop("code").casefold()
        p["id"] = code if codes.count(code.upper()) == 1 or short.startswith(code) else short
    DATA.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"wrote {DATA}: {len(out['printers'])} printers", file=sys.stderr)
    add_prepare_times()  # needs the data file written: it moves a fixture to each printer and slices it


if __name__ == "__main__":
    add_prepare_times() if "--prepare" in sys.argv else main()
