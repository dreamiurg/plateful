"""Repeatable search with a fixed amount of work instead of a timer."""

from itertools import islice

from plateful.algos import overlap, rr


def run(engine, *, time_budget, rng):
    best = engine.greedy()
    area = sum(p.footprint.area for p in engine.parts)
    usable = engine.plate.usable.area
    if len(best) <= 1 or area > (len(best) - 1) * usable:
        return best

    # Each move scans the plate grids. Budget for 16 moves on two 256 mm beds, scaled by raster area.
    raster_area = len(best) * engine.plate.width * engine.plate.depth
    work = max(1, min(32, int(32 * 256**2 / raster_area)))
    sweep = min(len(engine.parts), work)
    steps = 7 * sweep
    progress = (i / (2 * steps) for i in range(steps))
    best = rr.refine(engine, best, rng, islice(progress, sweep))
    if len(best) == 1:
        return rr.refine(engine, best, rng, progress)

    while len(best) > 1 and area <= (len(best) - 1) * usable:
        fewer = overlap._attempt(engine, best, None, rng, max_moves=2 * work + 1)  # include the exact check
        if fewer is None:
            break
        best = fewer
    return best
