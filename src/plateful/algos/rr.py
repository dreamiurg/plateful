"""Ruin and recreate: from the greedy layout, keep removing a few parts and re-inserting them, for the whole time."""

import math
import time


def run(engine, *, time_budget, rng, initial=None):
    """`initial`: a layout to start from (it is not changed) instead of greedy's."""
    deadline = time.monotonic() + time_budget
    best = engine.greedy() if initial is None else initial
    best_score = engine.score(best)
    if not best or time_budget <= 0:
        return best
    area = engine.plate.usable.area

    def energy(s):  # scalar stand-in for the lexicographic score, used only for acceptance odds
        return s[0] + 0.5 * s[1] / area + 0.1 * s[2] / (s[0] * area)

    cur, cur_score, start = best, best_score, time.monotonic()
    while (now := time.monotonic()) < deadline:
        layout = _ruin_recreate(engine, cur, rng)
        s = engine.score(layout)
        temp = 0.02 * (1 - (now - start) / (deadline - start)) + 1e-4
        if s <= cur_score or rng.random() < math.exp(-(energy(s) - energy(cur_score)) / temp):
            cur, cur_score = layout, s
            if s < best_score:
                best, best_score = layout, s
    return best


def _ruin_recreate(engine, layout, rng):
    """A new layout: remove some parts from a copy of `layout` and re-insert them."""
    where = [(k, it) for k, p in enumerate(layout) for it in p.items]
    kind = rng.randrange(3) if len(layout) > 1 else rng.randrange(1, 3)
    if kind == 0:  # empty the least-filled plate, plus a part or two from elsewhere
        least = min(range(len(layout)), key=lambda k: layout[k].area)
        others = [it.part for k, it in where if k != least]
        out = {it.part for it in layout[least].items} | set(rng.sample(others, min(len(others), rng.randint(1, 2))))
    elif kind == 1:  # a random part and its nearest neighbours on its plate
        k, it = rng.choice(where)
        centre = _centre(it)
        near = sorted(layout[k].items, key=lambda o: math.dist(centre, _centre(o)))
        out = {o.part for o in near[: rng.randint(2, 4)]}
    else:
        n = len(engine.parts)
        out = set(rng.sample(range(n), min(n, rng.randint(2, 4))))
    new = engine.copy(layout)
    engine.remove(new, out)
    for i in sorted(out, key=lambda i: -engine.parts[i].footprint.area * rng.uniform(0.8, 1.25)):
        engine.insert(new, i)
    return new


def _centre(item):
    x0, y0, x1, y1 = item.geom.bounds
    return ((x0 + x1) / 2, (y0 + y1) / 2)
