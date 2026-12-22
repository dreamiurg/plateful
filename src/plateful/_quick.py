"""Repeatable search with a fixed amount of work instead of a timer."""

import math
from itertools import islice

import numpy as np
from scipy import fft

# mm; cells of the four rasters (see Engine). Proposers only propose, as exact geometry decides, so the first can
# be coarse; the conservative raster's positions are final, and its margin grows with its cell.
CELLS = (2.0, 1.0, 0.5, 0.5)  # coarse proposer, coarse optimist, tight proposer, conservative
TIGHT = 2  # the fine tight raster, the one `Engine.stamp` reads
CELL = CELLS[TIGHT]
WALL = 1e6  # weight of the area outside the usable plate: a hard limit in practice
WMAX = 1e4  # pair weights stop growing here, so FFT noise stays far below one cell
_STEPS = (0, 0.125, -0.125, 0.25, -0.25, 0.375, -0.375, 0.5, -0.5)
NUDGES = sorted(((x, y) for x in _STEPS for y in _STEPS), key=lambda d: math.hypot(*d))  # mm, nearest first


def run(engine, *, rng):
    best = engine.initial_layout()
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
    best = _refine(engine, best, rng, islice(progress, sweep))
    if len(best) == 1:
        return _refine(engine, best, rng, progress)

    while len(best) > 1 and area <= (len(best) - 1) * usable:
        fewer = _attempt(engine, best, rng, max_moves=2 * work + 1)  # include the exact check
        if fewer is None:
            break
        best = fewer
    return best


def _refine(engine, best, rng, progress):
    """One removal and reinsertion per progress fraction, cooling from 0 (start) to 1 (end)."""
    best_score = engine.score(best)
    area = engine.plate.usable.area

    def energy(s):  # scalar stand-in for the lexicographic score, used only for acceptance odds
        return s[0] + 0.5 * s[1] / area + 0.1 * s[2] / (s[0] * area)

    cur, cur_score = best, best_score
    for fraction in progress:
        layout = _ruin_recreate(engine, cur, rng)
        s = engine.score(layout)
        temp = 0.02 * (1 - fraction) + 1e-4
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


# Guided local search in the spirit of sparrow (Gardeyn and Wauters, 2025), on the engine's tight raster: the
# overlap of a part with everything else at every translation is one FFT correlation per rotation. Pair weights
# grow while a pair keeps overlapping, so the search leaves local minima. Left out from sparrow: its pool of
# infeasible solutions, item swaps, the compression phase, sampling and coordinate descent (the FFT map is exhaustive
# on the grid), and penetration depth (overlap here is a cell count).


class _Search:
    """Parts on `plates` raster plates, overlaps allowed. pos[i] = (plate, angle, grid, ti, tj) or None."""

    def __init__(self, engine, plates):
        self.e, self.plates = engine, plates
        n = len(engine.parts)
        self.pos = [None] * n
        self.w = np.ones((n, n))  # pair weights
        self.o = np.zeros((n, n))  # pair overlaps, in cells
        self.out = np.zeros(n)  # cells outside the usable plate
        self.masks = {}
        self.grown = set()  # parts the exact rule refused at a raster-feasible position
        self.moves = 0
        ny, nx = engine.shapes[TIGHT]
        # ties go toward the front-left; the bias stays under 0.11, below one overlapping cell
        self.bias = 1e-4 * (np.arange(ny)[:, None] + np.arange(nx)[None, :])

    def mask(self, i, angle):
        """(grid, i0, j0) of part i's tight mask at this rotation, one cell bigger all round once i is in `grown`."""
        key = i, angle, i in self.grown
        if key not in self.masks:
            g, i0, j0 = self.e.stamp(i, angle, 0.0, 0.0)
            if key[2]:
                p = np.pad(g, 1)
                g = np.max([np.roll(p, (dy, dx), (0, 1)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)], axis=0)
                i0, j0 = i0 - 1, j0 - 1
            self.masks[key] = g, i0, j0
        return self.masks[key]

    def set(self, i, pos):
        self.pos[i] = pos
        q, _, g, ti, tj = pos
        h, w = g.shape
        self.out[i] = (self.e.empty[TIGHT][tj : tj + h, ti : ti + w] * g).sum()
        for j, p in enumerate(self.pos):
            self.o[i, j] = self.o[j, i] = 0.0 if j == i or p is None or p[0] != q else _meet(pos, p)

    def weighted(self, i, q):
        """The plate grid part i is scored against: the outside wall plus every other part, by pair weight."""
        G = WALL * self.e.empty[TIGHT].astype(float)  # the engine's grids are float32: too coarse for these weights
        for j, p in enumerate(self.pos):
            if j != i and p is not None and p[0] == q:
                _, _, g, ti, tj = p
                h, w = g.shape
                G[tj : tj + h, ti : ti + w] += self.w[i, j] * g
        return G

    def move(self, i):
        """Put part i where its weighted overlap is least, over every rotation and plate; stay if already there."""
        self.moves += 1
        ny, nx = self.e.shapes[TIGHT]
        angles = [a for a in self.e.angles if all(s <= m for s, m in zip(self.mask(i, a)[0].shape, (ny, nx)))]
        if not angles:
            return False
        stack = np.zeros((len(angles), ny, nx))
        for k, a in enumerate(angles):
            g = self.mask(i, a)[0]
            stack[k, : g.shape[0], : g.shape[1]] = g
        spectra = fft.rfft2(stack, workers=-1)
        np.conjugate(spectra, out=spectra)
        cur = self.pos[i]
        best = (math.inf,)  # (key, plate, angle, ti, tj, overlap)
        stay = math.inf
        for q in range(self.plates):
            G = self.weighted(i, q)
            if cur is not None and cur[0] == q:
                _, _, g, ti, tj = cur
                stay = (G[tj : tj + g.shape[0], ti : ti + g.shape[1]] * g).sum()
            spectra_q = spectra * fft.rfft2(G, workers=-1)
            corr = fft.irfft2(spectra_q, s=(ny, nx), workers=-1)
            for k, a in enumerate(angles):
                h, w = self.mask(i, a)[0].shape
                corr[k, ny - h + 1 :] = corr[k, :, nx - w + 1 :] = math.inf  # the mask would wrap around
            corr += self.bias  # FFT noise (about 1e-9) is far below the bias step, a real overlap far above it
            k, tj, ti = np.unravel_index(int(np.argmin(corr)), corr.shape)
            if corr[k, tj, ti] < best[0]:
                best = (corr[k, tj, ti], q, angles[k], int(ti), int(tj), corr[k, tj, ti] - self.bias[tj, ti])
        if best[0] == math.inf or (cur is not None and stay <= best[5] + 0.5):
            return False
        _, q, a, ti, tj, _ = best
        self.set(i, (q, a, self.mask(i, a)[0], ti, tj))
        return True

    def colliding(self):
        return [i for i in range(len(self.pos)) if self.out[i] > 0 or self.o[i].any()]

    def reweigh(self):
        """sparrow's rule: overlapping pairs gain 1.2x to 2x by relative severity, the others decay to 1."""
        top = self.o.max()
        hit = self.o > 0
        grow = np.minimum(self.w * (1.2 + 0.8 * self.o / max(top, 1.0)), WMAX)
        self.w = np.where(hit, grow, np.maximum(1.0, 0.95 * self.w))


def _attempt(engine, layout, rng, *, max_moves):
    """Try to empty one plate within a fixed move budget."""
    drop = min(range(len(layout)), key=lambda q: layout[q].area)
    if len(layout[drop].items) > max_moves:
        return None
    keep = [q for q in range(len(layout)) if q != drop]
    s = _Search(engine, len(keep))
    exact = {}  # parts still at their transform in `layout`
    for q, k in enumerate(keep):
        for it in layout[k].items:
            s.set(it.part, (q, it.angle, *_crop(engine.stamp(it.part, it.angle, it.dx, it.dy), engine.shapes[TIGHT])))
            exact[it.part] = (it.angle, it.dx, it.dy)
    for i in sorted((it.part for it in layout[drop].items), key=lambda i: -engine.parts[i].footprint.area):
        if not s.move(i):  # no on-grid spot at all (a part that fits only centred): not for this search
            return None
    finishes = 0

    def exhausted():
        return s.moves + finishes >= max_moves

    while not exhausted():
        hit = s.colliding()
        if not hit:
            finishes += 1
            done, failed = _finish(engine, s, exact)
            if done is not None:
                return done
            ny, nx = engine.shapes[TIGHT]
            for i in failed:  # one cell bigger from now on, so the search moves it clear by the raster's error
                s.grown.add(i)
                q, a, _, ti, tj = s.pos[i]
                g = s.mask(i, a)[0]
                if g.shape[0] > ny or g.shape[1] > nx:
                    return None
                s.set(i, (q, a, g, min(max(ti - 1, 0), nx - g.shape[1]), min(max(tj - 1, 0), ny - g.shape[0])))
            continue
        rng.shuffle(hit)
        for i in hit:
            if exhausted():
                break
            if (s.out[i] > 0 or s.o[i].any()) and s.move(i):
                exact.pop(i, None)
        s.reweigh()
    return None


def _finish(engine, s, exact):
    """(layout, []) built through the engine from the search's positions, or (None, parts the exact rule refused)."""
    layout, index = [], {}

    def put(i):
        q, a, _, ti, tj = s.pos[i]
        _, i0, j0 = s.mask(i, a)
        angle, dx, dy = exact.get(i) or (a, (ti - i0) * CELL, (tj - j0) * CELL)
        k = index.get(q, len(layout))
        # the tight raster is right to within about half a cell, so a refused spot often has a valid one beside it
        if any(engine.place(layout, k, i, angle, dx + ox, dy + oy) for ox, oy in NUDGES):
            index[q] = k
            return True
        return False

    order = sorted(range(len(s.pos)), key=lambda i: (i not in exact, -engine.parts[i].footprint.area))
    failed = [i for i in order if not put(i)]
    refused = [i for i in failed if not any(engine.insert_on(layout, k, i) for k in range(len(layout)))]
    return (None, refused) if refused else (layout, [])


def _crop(stamp, shape):
    """The stamp without its cells off the plate grid (a part flush with the usable edge may reach past it)."""
    g, ti, tj = stamp
    (ny, nx), (h, w) = shape, g.shape
    x0, y0 = max(-ti, 0), max(-tj, 0)
    return g[y0 : min(h, ny - tj), x0 : min(w, nx - ti)], ti + x0, tj + y0


def _meet(a, b):
    """Cells two raster positions share."""
    _, _, ga, ia, ja = a
    _, _, gb, ib, jb = b
    x0, x1 = max(ia, ib), min(ia + ga.shape[1], ib + gb.shape[1])
    y0, y1 = max(ja, jb), min(ja + ga.shape[0], jb + gb.shape[0])
    if x0 >= x1 or y0 >= y1:
        return 0.0
    return float((ga[y0 - ja : y1 - ja, x0 - ia : x1 - ia] * gb[y0 - jb : y1 - jb, x0 - ib : x1 - ib]).sum())
