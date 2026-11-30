"""Fit plateful.estimate's constants to Bambu Studio's own print-time estimates.

    uv run python bench/print_time.py                     # the projects in bench/corpus.toml
    uv run python bench/print_time.py A.3mf B.3mf --check 3 --held C.3mf D.3mf

Slices each project once with the Bambu Studio CLI (one at a time; cached in bench/results/time/ by file hash), reads
each plate's "model printing time" from its G-code, fits the constants on the single-filament, supports-off plates of
all but every `--check`-th project (and the `--held` ones), and prints, per project, Bambu's time beside the
estimate: fitted, held out, and, with the same constants, the plates with several filaments or supports, which
plateful.estimate does not estimate. Last, each printer's start-up (total less model time). Paste the constants it
prints into src/plateful/estimate.py.
"""

import argparse
import hashlib
import json
import re
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

import numpy as np

from plateful import estimate
from plateful.printer import bambu_binary
from plateful.threemf import load

BENCH = Path(__file__).parent
CACHE = BENCH / "results" / "time"
TIMEOUT = 900  # seconds per project; a Bambu CLI run has been seen to hang
HEADER = re.compile(r"; model printing time: ([^;]+); total estimated time: (.+)")


def seconds(text: str) -> float:
    """'1d 2h 3m 4s' -> seconds."""
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    return float(sum(float(n) * units[u] for n, u in re.findall(r"([\d.]+)([dhms])", text)))


def sliced(path: Path) -> dict:
    """Bambu Studio's per-plate times for a project, from the cache or a fresh slice: {"plates": [{"id", "model_s",
    "total_s", "objects", "grams", "features", "changes"}]} or {"error": ..}."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    cache = CACHE / f"{digest}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    with tempfile.TemporaryDirectory() as d:
        try:
            subprocess.run(
                [bambu_binary(), "--slice", "0", "--outputdir", d, "--export-3mf", "o.3mf", str(path.resolve())],
                capture_output=True,
                timeout=TIMEOUT,
            )
            result = json.loads((Path(d) / "result.json").read_text())
            if result.get("return_code") != 0:
                raise RuntimeError(result.get("error_string"))
            plates = []
            with zipfile.ZipFile(Path(d) / "o.3mf") as z:
                for p in result["sliced_plates"]:
                    head = z.read(f"Metadata/plate_{p['id']}.gcode")[:4000].decode(errors="replace")
                    model, total = HEADER.search(head).groups()
                    plates.append(
                        {
                            "id": p["id"] - 1,
                            "model_s": seconds(model),
                            "total_s": seconds(total),
                            "objects": [o["name"] for o in p["objects"]],
                            "grams": sum(f["total_used_g"] for f in p["filaments"]),
                            "features": p.get("feature_type_times", {}),
                            "changes": p.get("filament_change_times", 0),
                        }
                    )
            out = {"name": path.name, "plates": plates}
        except subprocess.TimeoutExpired as e:
            return {"name": path.name, "error": f"timed out: {e}"}  # not cached: a busy machine may slice it next time
        except (RuntimeError, OSError, KeyError, AttributeError, zipfile.BadZipFile) as e:
            out = {"name": path.name, "error": f"{type(e).__name__}: {e}"}
    CACHE.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(out, indent=1))
    return out


def plates(path: Path) -> list[dict]:
    """The project's plates Bambu Studio sliced whose parts Plateful read the same: {"kind", "x" (summed
    estimate.features), "model_s", "prepare_s", "printer"}. kind: "single" (one filament, no supports, which the
    estimate covers), "multi" or "supports"."""
    s = sliced(path)
    if "error" in s:
        print(f"{path.name}: skipped, {s['error']}")
        return []
    project = load(path)
    rows = []
    for p in s["plates"]:
        parts = [q for q in project.parts if q.plate == p["id"]]
        if not parts or p["id"] in project.fixed or sorted(q.name for q in parts) != sorted(p["objects"]):
            continue  # a locked plate, or Bambu Studio's objects differ from Plateful's parts
        sets = {q.filaments for q in parts}
        kind = "multi" if len(sets) > 1 or len(next(iter(sets))) > 1 else "single"
        if any(estimate._setting(project, q.key, "enable_support") in ("1", "true") for q in parts):
            kind = "supports"
        rows.append(
            {
                "kind": kind,
                "x": sum(estimate.features(project, q) for q in parts),
                "model_s": p["model_s"],
                "prepare_s": p["total_s"] - p["model_s"],
                "printer": project.settings.get("printer_model"),
            }
        )
    return rows


def fit(rows: list[dict]) -> np.ndarray:
    """Least absolute relative error, by reweighted least squares: each plate counts the same, long or short, and a
    few plates the terms do not describe (long straight walls print faster) do not pull the rest off."""
    a = np.array([r["x"] / r["model_s"] for r in rows])
    w = np.ones(len(rows))
    for _ in range(50):
        coef = np.linalg.lstsq(a * w[:, None], w, rcond=None)[0]
        w = 1 / np.sqrt(np.maximum(np.abs(a @ coef - 1), 0.02))
    return coef


def hm(s: float) -> str:
    return f"{int(s // 3600)}h{int(s % 3600 // 60):02d}"


def table(title: str, projects: dict[Path, list[dict]], coef: np.ndarray, kind: str) -> list[float]:
    """Per project: Bambu's model time over its `kind` plates beside the estimate; returns the errors in %."""
    print(f"\n{title} ({kind} plates)\n{'project':44} plates   Bambu  estimate  error")
    errors = []
    for path, rows in projects.items():
        rows = [r for r in rows if r["kind"] == kind]
        if rows:
            bambu = sum(r["model_s"] for r in rows)
            ours = float(coef @ sum(r["x"] for r in rows))
            errors.append(100 * (ours - bambu) / bambu)
            print(f"{path.name[:44]:44} {len(rows):6} {hm(bambu):>7} {hm(ours):>9} {errors[-1]:+6.0f}%")
    if errors:
        e = np.abs(errors)
        print(f"median |error| {np.median(e):.0f}%, worst {e.max():.0f}%, {len(e)} projects")
    return errors


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("projects", nargs="*", type=Path, help="Bambu Studio projects (default: bench/corpus.toml)")
    ap.add_argument("--check", type=int, default=3, help="hold out every N-th usable project (default 3)")
    ap.add_argument("--held", nargs="+", type=Path, default=[], help="hold out these projects as well")
    args = ap.parse_args()
    paths = args.projects or [
        Path(p).expanduser() for p in tomllib.loads((BENCH / "corpus.toml").read_text())["projects"]
    ]
    usable = {path: rows for path in paths if (rows := plates(path))}
    held = {n: usable[n] for i, n in enumerate(list(usable)) if i % args.check == args.check - 1}
    usable |= {path: rows for path in args.held if (rows := plates(path))}
    held |= {path: usable[path] for path in args.held if path in usable}
    fitted = {n: rows for n, rows in usable.items() if n not in held}
    coef = fit([r for rows in fitted.values() for r in rows if r["kind"] == "single"])
    print("COEFFICIENTS =", np.array2string(coef, separator=", ", precision=6))
    table("Fitted on", fitted, coef, "single")
    table("Held out", held, coef, "single")
    for kind in ("multi", "supports"):
        table("All", usable, coef, kind)
    prep: dict[str, list[float]] = {}
    for rows in usable.values():
        for r in rows:
            prep.setdefault(r["printer"], []).append(r["prepare_s"])
    print("\nstart-up (total - model time) per printer:")
    for printer, v in sorted(prep.items()):
        print(f"  {printer}: median {np.median(v):.0f} s, {min(v):.0f} to {max(v):.0f} s over {len(v)} plates")


if __name__ == "__main__":
    main()
