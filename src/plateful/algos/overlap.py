"""Overlap minimisation: rr, then empty its least-filled plate into the others, overlaps allowed, and move parts to their least weighted overlap until none is left."""

# Guided local search in the spirit of sparrow (Gardeyn and Wauters, 2025), on the engine's tight raster: the
# overlap of a part with everything else at every translation is one FFT correlation per rotation. Pair weights
# grow while a pair keeps overlapping, so the search leaves local minima. Left out from sparrow: its pool of
# infeasible solutions, item swaps, the compression phase, sampling and coordinate descent (the FFT map is exhaustive
# on the grid), and penetration depth (overlap here is a cell count).

import logging
import math
import time

import numpy as np
from scipy import fft

from plateful.algos import rr
from plateful.pack import CELLS, TIGHT

CELL = CELLS[TIGHT]

RR_SHARE = 0.3  # of the budget, for the valid layout the search starts from
WALL = 1e6  # weight of the area outside the usable plate: a hard limit in practice
WMAX = 1e4  # pair weights stop growing here, so FFT noise stays far below one cell
_STEPS = (0, 0.125, -0.125, 0.25, -0.25, 0.375, -0.375, 0.5, -0.5)
NUDGES = sorted(((x, y) for x in _STEPS for y in _STEPS), key=lambda d: math.hypot(*d))  # mm, nearest first
log = logging.getLogger(__name__)


def run(engine, *, time_budget, rng):
    deadline = time.monotonic() + time_budget
    best = rr.run(engine, time_budget=time_budget * RR_SHARE, rng=rng)
    area = sum(p.footprint.area for p in engine.parts)
    while len(best) > 1 and area <= (len(best) - 1) * engine.plate.usable.area and time.monotonic() < deadline:
        # stop a fruitless attempt early enough that rr still has time to improve the best layout
        fewer = _attempt(engine, best, deadline - (deadline - time.monotonic()) / 4, rng)
        if fewer is None:
            break
        best = fewer
    return rr.run(engine, time_budget=max(0.0, deadline - time.monotonic()), rng=rng, initial=best)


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
        self.moves, self.move_s = 0, 0.0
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
        t = time.monotonic()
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
        self.move_s += time.monotonic() - t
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


def _attempt(engine, layout, deadline, rng, *, max_moves=None):
    """Try to empty one plate within a fixed move budget or a deadline."""
    drop = min(range(len(layout)), key=lambda q: layout[q].area)
    if max_moves is not None and len(layout[drop].items) > max_moves:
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
    passes = finishes = refused = 0

    def exhausted():
        return time.monotonic() >= deadline if max_moves is None else s.moves + finishes >= max_moves

    while not exhausted():
        hit = s.colliding()
        if not hit:
            finishes += 1
            done, failed = _finish(engine, s, exact)
            if done is not None:
                _log(s, passes, finishes, refused, "converged")
                return done
            refused += len(failed)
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
        passes += 1
    _log(s, passes, finishes, refused, f"stopped with {s.o.sum() / 2 + s.out.sum():.0f} cells of overlap")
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


def _log(s, passes, finishes, refused, outcome):
    ms = 1000 * s.move_s / max(s.moves, 1)
    log.info(f"{s.plates} plates, {s.moves} moves ({ms:.0f} ms each), {passes} passes, "
             f"{finishes} exact finishes tried ({refused} parts refused): {outcome}")  # fmt: skip
