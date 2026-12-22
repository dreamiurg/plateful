"""Fixed moves for small groups (may exceed --time), then timed overlap search if they need multiple plates."""

import time
from itertools import islice

from plateful.algos import overlap, rr

MAX_PARTS = 16


def run(engine, *, time_budget, rng):
    deadline = time.monotonic() + time_budget
    best = engine.greedy()
    if len(best) <= 1:
        return best

    n = len(engine.parts)
    # Bound the raster work. A fixed seed alone cannot reproduce a timed search on a slower device.
    if n <= MAX_PARTS and max(engine.plate.width, engine.plate.depth) <= 256 and len(best) == 2:
        steps = 7 * n
        progress = (i / (2 * steps) for i in range(steps))
        # Cool halfway over seven moves per part. Only refine if the first sweep emptied a plate.
        best = rr.refine(engine, best, rng, islice(progress, n))
        if len(best) == 1:
            return rr.refine(engine, best, rng, progress)
    return overlap.run(engine, time_budget=max(0.0, deadline - time.monotonic()), rng=rng, initial=best)
