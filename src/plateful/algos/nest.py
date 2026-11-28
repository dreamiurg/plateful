"""Holes first: freeze small parts inside the through-holes of frames and rings, pack those composites with rr, keep the better of that and plain rr."""

import math
import time

import shapely
from shapely import affinity
from shapely.geometry import Polygon

from plateful.algos import rr
from plateful.model import Part, PlateSpec
from plateful.pack import TOL, Engine


def run(engine, *, time_budget, rng):
    start = time.monotonic()
    units = nest(engine, deadline=start + time_budget / 4)
    left = lambda: max(0.0, start + time_budget - time.monotonic())  # noqa: E731
    if all(len(u) == 1 for u in units):  # nothing nested: exactly rr
        return rr.run(engine, time_budget=left(), rng=rng)
    t = time.monotonic()
    greedy = engine.greedy()
    took = time.monotonic() - t
    if left() < 2 * took:  # no time for a second greedy start (the composites') and some search: plain rr only
        return rr.run(engine, time_budget=left(), rng=rng, initial=greedy)
    plain = rr.run(engine, time_budget=left() / 2, rng=rng, initial=greedy)
    parts = [Part(n, f"unit{n}", _footprint(engine, u), frozenset(), 0) for n, u in enumerate(units)]
    derived = Engine(parts, engine.plate, engine.clearance, _step(engine))
    nested = expand(engine, rr.run(derived, time_budget=left(), rng=rng), units)
    return nested if nested is not None and engine.score(nested) < engine.score(plain) else plain


def nest(engine, deadline):
    """Units: per unit, the members (part, angle, dx, dy) in the frame of its first member, the host. Every part
    starts as its own unit; holes are filled smallest first, so a ring holding a disc can then go into a frame."""
    c = engine.clearance
    units = [[(i, 0.0, 0.0, 0.0)] for i in range(len(engine.parts))]
    parts = [Part(u, f"unit{u}", engine.parts[u].footprint, frozenset(), 0) for u in range(len(units))]
    free = set(range(len(units)))
    radius = {}
    holes = [(Polygon(r), i) for i, p in enumerate(engine.parts) for g in getattr(p.footprint, "geoms", [p.footprint])
             for r in g.interiors]  # fmt: skip
    for hole, h in sorted(holes, key=lambda t: t[0].area):
        if time.monotonic() > deadline:
            break
        room = hole.buffer(-c / 2)
        cands = sorted((u for u in free if u != h and _area(engine, units[u]) <= room.area),
                       key=lambda u: (-_area(engine, units[u]), u))  # fmt: skip
        if h not in free or room.is_empty or not cands:
            continue
        hx, hy, hx1, hy1 = hole.bounds
        local = affinity.translate(room, -hx, -hy)
        sub = Engine(parts, PlateSpec(hx1 - hx, hy1 - hy, local), c, _step(engine))
        # pieces where a further guest's whole footprint could lie: a guest needs one at least as large and as wide
        layout, pieces = [], _pieces(local.buffer(-c / 2))
        for u in cands:
            if u not in radius:
                radius[u] = _radius(parts[u].footprint)
            a = _area(engine, units[u])
            if time.monotonic() > deadline:
                break
            if any(qa >= a and qr >= radius[u] for _, qa, qr in pieces) and sub.insert_on(layout, 0, u):
                taken = layout[0].items[-1].geom.buffer(c)
                pieces = [q for f, *_ in pieces for q in _pieces(f.difference(taken))]
        before = len(units[h])
        for it in layout[0].items if layout else ():
            if parts[h].footprint.distance(affinity.translate(it.geom, hx, hy)) < c - TOL:
                continue  # the eroded room is exact only for convex holes
            units[h] += compose(units[it.part], it.angle, it.dx + hx, it.dy + hy)
            free.discard(it.part)
        if len(units[h]) > before:  # the host's shape changed: a new part
            parts[h] = Part(h, f"unit{h}", _footprint(engine, units[h]), frozenset(), 0)
            radius.pop(h, None)
    return [units[u] for u in sorted(free)]


def compose(members, angle, dx, dy):
    """The members of a unit placed at (angle, dx, dy): rotation about the origin, then translation, as Placement."""
    co, si = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    return [(i, (a + angle) % 360, dx + co * x - si * y, dy + si * x + co * y) for i, a, x, y in members]


def expand(engine, layout, units):
    """The layout of composites as a layout of the original parts, or None if any member fails the exact check."""
    out = []
    for k, p in enumerate(layout):
        for it in p.items:
            for i, a, x, y in compose(units[it.part], it.angle, it.dx, it.dy):
                if not engine.place(out, k, i, a, x, y):
                    return None
    return out


def _footprint(engine, unit):
    fps = engine.parts
    return shapely.union_all([affinity.translate(affinity.rotate(fps[i].footprint, a, origin=(0, 0)), x, y)
                              for i, a, x, y in unit])  # fmt: skip


def _area(engine, unit):
    return sum(engine.parts[i].footprint.area for i, *_ in unit)


def _step(engine):
    return engine.angles[1] - engine.angles[0] if len(engine.angles) > 1 else 360.0


def _pieces(g):
    """(polygon, area, inscribed radius plus slack) for each polygon of g."""
    return [(q, q.area, _radius(q) + 0.5) for q in getattr(g, "geoms", [g]) if not q.is_empty]


def _radius(g):
    return shapely.maximum_inscribed_circle(g, 0.1).length
