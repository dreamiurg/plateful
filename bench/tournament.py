"""Rank packing algorithms on one fixed set of instances, with the same time budget and seed for each.

    uv run python bench/tournament.py --algos rr,greedy --set quick
    uv run python bench/tournament.py --algos rr,greedy,mine --set full --corpus ~/path/corpus.toml --cache ~/shared/cache

Instances: the known-answer puzzles (bench/run.py's puzzle(), X1C plate) and the real projects of the corpus in both
modes. Real projects go through plateful.cli.pack_project(..., algo=NAME), so grouping, prime towers and budget
sharing are the command's; puzzles go through plateful.pack.pack(..., algo=NAME). No Bambu Studio: loaded projects
are cached on disk (pickle, keyed by the file's hash and mode), and Bambu's plate counts are read from the main
benchmark's results (--reference) as a reference column only.

Writes <results>/tournament/<algo>.json and prints a ranking table and a per-instance table.
"""

import argparse
import hashlib
import itertools
import json
import os
import pickle
import sys
import tempfile
import time
import tomllib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from run import CLI, FAMILIES, by_object, pooled_copy, puzzle, real_id

from plateful import algos, threemf
from plateful.cli import DEFAULT_CLEARANCE, pack_project
from plateful.model import Part
from plateful.pack import pack
from plateful.printer import plate_from_toml

BENCH = Path(__file__).parent
FILLS = {"quick": (70, 80, 90), "full": (60, 70, 80, 90, 100)}
QUICK_SEEDS = 2
# quick set: the owner's desk organizer, a 105-part kit, exact-fit grid boxes, a 65-part figure (first match each)
QUICK_REAL = ("ModularRotatingDeskOrganizer_PLA(2)", "Dummy+13", "Boxes H1", "Spartan")
MODES = ("per-filament", "pooled")


# ---------- instances ----------


def instances(which: str, seeds: int, corpus: Path) -> list[dict]:
    out = []
    s = range(min(seeds, QUICK_SEEDS) if which == "quick" else seeds)
    for fam, fill, seed in itertools.product(FAMILIES, FILLS[which], s):
        out.append({"id": f"puzzle/{fam}-{fill}-s{seed}", "kind": "puzzle", "family": fam, "fill": fill, "seed": seed})
    if not corpus.exists():
        sys.exit(f"{corpus} is missing: pass --corpus, or copy bench/corpus.example.toml to bench/corpus.toml")
    paths = tomllib.loads(corpus.read_text())["projects"]
    if which == "quick":
        paths = [next(p for p in paths if k in p) for k in QUICK_REAL if any(k in p for p in paths)]
    for path, mode in itertools.product(paths, MODES if which == "full" else MODES[:1]):
        out.append({"id": real_id(path, mode), "kind": "real", "path": path, "mode": mode})
    return out


def load_project(inst: dict, cache: Path):
    """The loaded project (pooled copy in pooled mode), from the cache when there; None if it prints by object."""
    src = Path(inst["path"]).expanduser()
    f = cache / f"{hashlib.md5(src.read_bytes()).hexdigest()}-{inst['mode']}.pkl"
    if f.exists():  # pickle is safe here: the cache holds only files this script wrote; never point --cache elsewhere
        return pickle.loads(f.read_bytes())  # nosemgrep: python.lang.security.deserialization.pickle.avoid-pickle
    with tempfile.TemporaryDirectory() as d:
        project = threemf.load(pooled_copy(src, Path(d) / "pooled.3mf") if inst["mode"] == "pooled" else src)
    project = None if by_object(project) else project
    cache.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_bytes(pickle.dumps(project))  # nosemgrep: python.lang.security.deserialization.pickle.avoid-pickle
    os.replace(tmp, f)
    return project


# ---------- one run ----------


def run_one(inst: dict, algo: str, budget: float, cache: str) -> dict:
    """plates and least-filled-plate area (mm2, the packer's own tie-breaker) for one instance, or an error."""
    seed = CLI.get_default("seed")
    try:
        if inst["kind"] == "puzzle":
            plate = plate_from_toml("x1c")
            _, scrambled, _ = puzzle(inst["family"], inst["fill"], inst["seed"], plate)
            parts = [Part(i, f"p{i:03d}", fp, frozenset({1}), 0) for i, fp in enumerate(scrambled)]
            t = time.monotonic()
            res = pack(parts, plate, clearance=DEFAULT_CLEARANCE, rotation_step=CLI.get_default("rotation_step"),
                       time_budget=budget, algo=algo, seed=seed)  # fmt: skip
        else:
            project = load_project(inst, Path(cache))
            if project is None:
                return {"skipped": "prints by object"}
            parts = project.parts
            t = time.monotonic()
            res = pack_project(project, clearance=DEFAULT_CLEARANCE, rotation_step=CLI.get_default("rotation_step"),
                               time_budget=budget, algo=algo, seed=seed).placements  # fmt: skip
        seconds = time.monotonic() - t
    except Exception as e:  # a loss for this algorithm, never a silent skip
        return {"error": f"{type(e).__name__}: {e}"[:500]}
    if not res:
        return {"skipped": "no movable parts"}
    area = {p.key: p.footprint.area for p in parts}
    per_plate = Counter()
    for q in res:
        per_plate[q.plate] += area[q.key]
    return {"plates": len(per_plate), "least_area": round(min(per_plate.values()), 1), "seconds": round(seconds, 2)}


def score(r: dict | None):
    """The packer's lexicographic order: plates, then least-filled-plate area. A failure ranks last."""
    return (float("inf"), 0) if r is None or "plates" not in r else (r["plates"], r["least_area"])


def reference(inst: dict, results: Path) -> int | None:
    """Bambu's plate count from the main benchmark (bench/run.py) when that result is there."""
    rid = inst["id"] if inst["kind"] == "real" else f"synthetic/x1c-{inst['family']}-{inst['fill']}-s{inst['seed']}"
    f = results / f"{rid}.json"
    try:
        groups = json.loads(f.read_text())["groups"]
        return sum(next(la for la in g["layouts"] if la["label"].startswith("Bambu"))["plates_used"] for g in groups)
    except (OSError, ValueError, KeyError, StopIteration):
        return None


# ---------- reporting ----------


def report(runs: dict[str, dict], insts: list[dict], baseline: str, results: Path, jobs: int):
    names = list(runs)
    rows = []
    for a in names:
        res = runs[a]["results"]
        real = [res[i["id"]] for i in insts if i["kind"] == "real" and "skipped" not in res[i["id"]]]
        ok = [r for r in real if "plates" in r]
        failed = sum("error" in r for r in res.values())
        share = {}
        for fill in sorted({i["fill"] for i in insts if i["kind"] == "puzzle"}):
            v = [res[i["id"]] for i in insts if i["kind"] == "puzzle" and i["fill"] == fill]
            share[fill] = sum(r.get("plates") == 1 for r in v) / len(v)
        wtl = [0, 0, 0]
        if a != baseline and baseline in runs:
            for i in insts:
                mine, base = score(res.get(i["id"])), score(runs[baseline]["results"].get(i["id"]))
                wtl[0 if mine < base else 1 if mine == base else 2] += 1
        times = [r["seconds"] for r in res.values() if "seconds" in r]
        rows.append({"algo": a, "real_plates": sum(r["plates"] for r in ok), "real_ok": len(ok), "real_n": len(real),
                     "failed": failed, "share": share, "least_area": round(sum(r["least_area"] for r in ok)),
                     "mean_s": sum(times) / len(times) if times else 0, "wtl": wtl})  # fmt: skip
    rows.sort(key=lambda r: (r["failed"], r["real_plates"], -sum(r["share"].values()), r["least_area"]))
    fills = list(rows[0]["share"]) if rows else []
    print(
        f"\n## Ranking (baseline {baseline}; budget {runs[names[0]]['time']:g} s per instance, seed {CLI.get_default('seed')})\n"
    )
    print("| rank | algo | real plates | failed | " + " | ".join(f"1 plate @{f}%" for f in fills)
          + " | least-filled area mm2 | mean s | W / T / L vs baseline |")  # fmt: skip
    print("|---|---|---|---|" + "---|" * len(fills) + "---|---|---|")
    for k, r in enumerate(rows, 1):
        wtl = "baseline" if r["algo"] == baseline else " / ".join(map(str, r["wtl"]))
        print(f"| {k} | {r['algo']} | {r['real_plates']} ({r['real_ok']} of {r['real_n']}) | {r['failed']} | "
              + " | ".join(f"{r['share'][f]:.0%}" for f in fills)
              + f" | {r['least_area']} | {r['mean_s']:.1f} | {wtl} |")  # fmt: skip
    print("\nReal plates count only instances the algorithm finished; a failure is a loss in W / T / L.")
    if jobs > 1:
        print(f"Ran {jobs} instances in parallel: timings are not comparable with runs made under a different load.")
    for a in names:
        print(f"{a}: load {runs[a]['load_start']:.1f} at start, {runs[a]['load_end']:.1f} at end; {algos.describe(a)}")
    print("\n## Per instance (plates; least-filled plate area in mm2 for ties)\n")
    print("| instance | Bambu (ref) | " + " | ".join(names) + " |\n|---|---|" + "---|" * len(names))
    for i in insts:
        cells = []
        for a in names:
            r = runs[a]["results"].get(i["id"], {})
            cells.append(f"{r['plates']} ({r['least_area']:.0f})" if "plates" in r else r.get("skipped") or "FAILED")
        ref = reference(i, results)
        print(f"| {i['id']} | {'' if ref is None else ref} | " + " | ".join(cells) + " |")
    errs = [(a, iid, r["error"]) for a in names for iid, r in runs[a]["results"].items() if "error" in r]
    for a, iid, e in errs:
        print(f"- {a} failed on {iid}: {e[:200]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--algos", required=True, help=f"comma-separated, from: {', '.join(algos.names())}")
    ap.add_argument(
        "--time", type=float, default=CLI.get_default("time"), help="seconds per instance (default %(default)s)"
    )
    ap.add_argument("--seeds", type=int, default=3, help="puzzles per family and fill level (quick uses at most 2)")
    ap.add_argument("--jobs", type=int, default=1, help="instances in parallel (default 1, for fair timing)")
    ap.add_argument("--set", choices=["quick", "full"], default="quick", dest="which")
    ap.add_argument("--baseline", default="rr")
    ap.add_argument("--corpus", type=Path, default=BENCH / "corpus.toml")
    ap.add_argument("--cache", type=Path, default=BENCH / "results" / "cache", help="loaded projects, shareable")
    ap.add_argument("--reference", type=Path, default=BENCH / "results", help="bench/run.py results, for Bambu")
    ap.add_argument("--out", type=Path, default=BENCH / "results" / "tournament")
    args = ap.parse_args()
    names = args.algos.split(",")
    if bad := [a for a in names if a not in algos.names()]:
        sys.exit(f"unknown algorithm {bad}; available: {', '.join(algos.names())}")
    insts = instances(args.which, args.seeds, args.corpus.expanduser())
    args.out.mkdir(parents=True, exist_ok=True)
    runs = {}
    for a in names:
        print(f"{a}: {len(insts)} instances, {args.time:g} s each, {args.jobs} job(s)", flush=True)
        start, load_start = time.monotonic(), os.getloadavg()[0]
        with ProcessPoolExecutor(args.jobs) as ex:
            out = list(
                ex.map(
                    run_one, insts, itertools.repeat(a), itertools.repeat(args.time), itertools.repeat(str(args.cache))
                )
            )
        runs[a] = {"algo": a, "set": args.which, "time": args.time, "seeds": args.seeds, "jobs": args.jobs,
                   "load_start": load_start, "load_end": os.getloadavg()[0], "wall": round(time.monotonic() - start),
                   "results": {i["id"]: r for i, r in zip(insts, out)}}  # fmt: skip
        (args.out / f"{a}.json").write_text(json.dumps(runs[a], indent=1))
        print(f"{a}: done in {runs[a]['wall']} s", flush=True)
    report(runs, insts, args.baseline, args.reference, args.jobs)


if __name__ == "__main__":
    main()
