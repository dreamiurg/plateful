"""Genetic search (BRKGA) over part order and a rotation per part, seeded by greedy, decoded on every core in parallel."""

import os
import pickle
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait

import numpy as np
from shapely import affinity

from plateful.pack import Engine

PROCS = os.cpu_count() or 1  # decoder processes
SHORTLIST = 4  # rotations a gene chooses from: greedy's, then the tightest bounding boxes
ELITE, MUTANT, BIAS = 0.2, 0.15, 0.7  # BRKGA shares of the population, and the elite parent's gene odds

_pool = None
_worker = {}  # in a decoder process: the one engine it holds, by run token


def run(engine, *, time_budget, rng):
    deadline = time.monotonic() + time_budget
    pool = _start() if len(engine.parts) > 2 and time_budget > 1 else None
    t = time.monotonic()
    best = engine.greedy()
    run.stats = {"generations": 0, "evaluations": 0}  # read by the bench scripts
    if pool is None:
        return best
    reserve = (time.monotonic() - t) / 4  # time kept for the final decode here; a decode tries one rotation, not all
    n = len(engine.parts)
    seed, shortlist = _seed(engine, best)
    token = f"{os.getpid()}-{time.time()}"
    # pickled here, unpickled in our own decoder processes only
    payload = pickle.dumps(  # nosemgrep: python.lang.security.deserialization.pickle.avoid-pickle
        (engine.parts, engine.plate, engine.clearance, engine.angles, shortlist, time.time() + time_budget)
    )

    brood = 2 * PROCS  # chromosomes decoded per generation: a whole number of waves over the processes
    elites = max(1, round(brood * ELITE / (1 - ELITE)))
    gen = np.random.default_rng(rng.getrandbits(64))
    pop = [_perturb(seed, gen, n, s) for s in np.linspace(1, max(2, n // 4), brood).astype(int)]
    scored = [(engine.score(best), seed)]
    while True:
        results, slowest = _evaluate(pool, (token, payload), pop, deadline - reserve)
        reserve = max(reserve, 1.5 * slowest)
        run.stats["evaluations"] += len(results)
        scored = sorted(scored + results, key=lambda r: r[0])[: elites + brood]
        if len(results) < len(pop):
            break
        run.stats["generations"] += 1
        elite = [c for _, c in scored[:elites]]
        others = [c for _, c in scored[elites:]] or elite
        pop = [_perturb(elite[gen.integers(elites)], gen, n, gen.integers(1, max(2, n // 4)))
               for _ in range(round(MUTANT * brood))]  # fmt: skip
        while len(pop) < brood:
            a, b = elite[gen.integers(elites)], others[gen.integers(len(others))]
            pop.append(np.where(gen.random(2 * n) < BIAS, a, b))
    top_score, top = scored[0]
    if top is seed:
        return best
    layout = _decode(engine, top, shortlist)
    run.stats["redecoded_same"] = engine.score(layout) == top_score
    return layout if engine.score(layout) < engine.score(best) else best


def _seed(engine, greedy):
    """The chromosome of `greedy` (engine.greedy()'s layout), and each part's rotation shortlist. It decodes to
    that layout except where greedy fell back to the conservative raster: one rotation leaves room to check more
    of its tight positions, so the decode can differ there, usually by a better position."""
    n = len(engine.parts)
    where = {it.part: it.angle for p in greedy for it in p.items}
    order = sorted(range(n), key=lambda i: -engine.parts[i].footprint.area)  # greedy()'s default order
    seed = np.empty(2 * n)
    seed[order] = (np.arange(n) + 0.5) / n
    seed[n:] = 0.5 / SHORTLIST  # every part at greedy's own rotation, first in its shortlist
    return seed, [_shortlist(engine, i, where[i]) for i in range(n)]


def _shortlist(engine, i, first):
    """Greedy's rotation for part i, then the others with the smallest bounding box."""

    def box(a):
        x0, y0, x1, y1 = affinity.rotate(engine.parts[i].footprint, a, origin=(0, 0)).bounds
        return (x1 - x0) * (y1 - y0)

    return [first] + sorted((a for a in engine.angles if a != first), key=box)[: SHORTLIST - 1]


def _perturb(c, gen, n, swaps):
    """c with `swaps` pairs of order keys exchanged and as many rotation genes redrawn."""
    c = c.copy()
    for _ in range(swaps):
        i, j = gen.integers(n, size=2)
        c[i], c[j] = c[j], c[i]
        c[n + gen.integers(n)] = gen.random()
    return c


def _decode(engine, c, shortlist):
    """Each part in key order, at its gene's rotation, on the first plate where it fits."""
    n = len(engine.parts)
    layout = []
    for i in np.argsort(c[:n], kind="stable"):
        angle = shortlist[i][min(int(c[n + i] * len(shortlist[i])), len(shortlist[i]) - 1)]
        if not any(engine.insert_on(layout, k, i, [angle]) for k in range(len(layout) + 1)):
            engine.insert(layout, i)  # that rotation fits no empty plate: any rotation that does
    return layout


def _evaluate(pool, payload, pop, stop):
    """([(score, chromosome)] for those decoded before monotonic time `stop`, the slowest decode in seconds)."""
    futures = {pool.submit(_remote, *payload, c): c for c in pop}
    out, slowest = [], 0.0
    while futures and (left := stop - time.monotonic()) > 0:
        done, _ = wait(futures, timeout=left, return_when=FIRST_COMPLETED)
        for f in done:
            c = futures.pop(f)
            if (r := f.result()) is not None:
                out.append((r[0], c))
                slowest = max(slowest, r[1])
    for f in futures:
        f.cancel()
    return out, slowest


def _remote(token, payload, c):
    """In a decoder process: (score of chromosome c, seconds it took), or None past the run's deadline."""
    if _worker.get("token") != token:
        # nosemgrep: python.lang.security.deserialization.pickle.avoid-pickle
        parts, plate, clearance, angles, shortlist, end = pickle.loads(payload)
        engine = Engine(parts, plate, clearance, 360)
        engine.angles = angles
        _worker.clear()
        _worker.update(token=token, engine=engine, shortlist=shortlist, end=end)
    if (t := time.time()) > _worker["end"]:
        return None
    return _worker["engine"].score(_decode(_worker["engine"], c, _worker["shortlist"])), time.time() - t


def _start():
    global _pool
    if _pool is None or _pool._max_workers != PROCS:
        _pool = ProcessPoolExecutor(PROCS)
        for _ in range(PROCS):  # start every process now, while greedy runs here
            _pool.submit(time.sleep, 0)
    return _pool
