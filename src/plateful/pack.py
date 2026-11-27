"""Dense packing by true outline: raster placement (FFT correlation) with an exact Shapely check."""

import math
import random
import time
from dataclasses import dataclass, field

import numpy as np
import shapely
from scipy import fft
from shapely import affinity

from plateful.model import Part, Placement, PlateSpec, placed

TOL = 1e-6
# Shapely's round buffer is an inscribed polygon, slightly short of the true radius;
# this margin keeps the raster conservative so raster-feasible implies valid.
MARGIN = 0.01
CELL = 0.5  # mm; raster cell of the packer's search grid


@dataclass
class _Plate:
    tight: np.ndarray  # cells blocked for the tight raster (float 0/1, so FFTs need no conversion)
    safe: np.ndarray  # cells blocked for the conservative raster
    spectra: dict = field(default_factory=dict)  # FFT of each grid, dropped when the grid changes
    env: tuple | None = None  # bounding box of the footprints placed so far
    area: float = 0.0
    items: list = field(default_factory=list)  # _Item


@dataclass
class _Item:
    i: int  # part index
    angle: float
    dx: float
    dy: float
    geom: object  # placed footprint, prepared
    stamps: tuple  # ((grid, ti, tj) for the tight raster, the same for the conservative one)


def utilization(footprints, plate: PlateSpec) -> float:
    return sum(f.area for f in footprints) / plate.usable.area


def validate(parts: list[Part], placements: list[Placement], plate: PlateSpec, clearance: float) -> list[str]:
    by_key = {p.key: p for p in parts}
    errors = []
    if sorted(p.key for p in placements) != sorted(by_key):
        errors.append("placements do not cover every part exactly once")
    shapes = [(p.plate, by_key[p.key].name, placed(by_key[p.key], p)) for p in placements if p.key in by_key]
    for _, name, g in shapes:
        if not plate.usable.contains(g) or g.distance(plate.usable.boundary) < clearance / 2 - TOL:
            errors.append(f"{name} is closer than {clearance / 2:g} mm to the plate edge or a keep-out zone")
    # shortcut: O(n^2) pair checks, fine for tens of parts per call; use an STRtree if calls reach hundreds.
    for i, (pa, na, a) in enumerate(shapes):
        for pb, nb, b in shapes[i + 1 :]:
            if pa != pb:
                continue
            if a.intersection(b).area > TOL:
                errors.append(f"{na} and {nb} overlap on plate {pa}")
            elif a.distance(b) < clearance - TOL:
                errors.append(f"{na} and {nb} are {a.distance(b):.3f} mm apart on plate {pa}, need {clearance:g}")
    return errors


def _stamp(blocked, stamp):
    grid, ti, tj = stamp
    (ny, nx), (h, w) = blocked.shape, grid.shape
    y0, y1, x0, x1 = max(tj, 0), min(tj + h, ny), max(ti, 0), min(ti + w, nx)
    region = blocked[y0:y1, x0:x1]
    np.maximum(region, grid[y0 - tj : y1 - tj, x0 - ti : x1 - ti], out=region)


class _Packer:
    """Two rasters propose positions. Tight: footprints buffered by clearance / 2, so raster-feasible means
    valid to within about half a cell; each proposal is checked in exact geometry. Conservative: buffered by
    a further half cell diagonal and a margin, so raster-feasible implies valid; the fallback when no tight
    proposal passes. Both grids hold every placed part."""

    TRIES = 12  # tight proposals checked in exact geometry per placement

    def __init__(self, parts, plate, clearance, cell, angles):
        self.parts, self.plate, self.clearance, self.cell, self.angles = parts, plate, clearance, cell, angles
        half_diag = cell * math.sqrt(2) / 2
        self.radii = (clearance / 2, clearance / 2 + half_diag + MARGIN)
        self.shape = (math.ceil(plate.depth / cell), math.ceil(plate.width / cell))
        ys, xs = (np.arange(n) * cell + cell / 2 for n in self.shape)
        centres = np.meshgrid(xs, ys)
        inner = plate.usable.buffer(-(half_diag + MARGIN), quad_segs=32)
        self.empty = tuple((~shapely.contains_xy(u, *centres)).astype(float) for u in (plate.usable, inner))
        self.empty_spectra = {k: fft.rfft2(g, workers=-1) for k, g in enumerate(self.empty)}
        shapely.prepare(plate.usable)
        self.edge = plate.usable.boundary
        shapely.prepare(self.edge)
        self.weight = 4 * (plate.width + plate.depth)
        self.rotated, self.masks = {}, {}

    def rotate(self, i, angle):
        if (i, angle) not in self.rotated:
            self.rotated[i, angle] = affinity.rotate(self.parts[i].footprint, angle, origin=(0, 0))
        return self.rotated[i, angle]

    def raster(self, g, tier, clip):
        """(grid, i0, j0): cells whose centre lies in g buffered by this tier's radius; i0, j0 is the first cell."""
        b = g.buffer(self.radii[tier], quad_segs=32)
        shapely.prepare(b)
        x0, y0, x1, y1 = b.bounds
        c, (ny, nx) = self.cell, self.shape
        i0, i1, j0, j1 = math.floor(x0 / c), math.ceil(x1 / c), math.floor(y0 / c), math.ceil(y1 / c)
        if clip:
            i0, i1, j0, j1 = max(i0, 0), min(i1, nx), max(j0, 0), min(j1, ny)
        xs, ys = (np.arange(i0, max(i1, i0)) + 0.5) * c, (np.arange(j0, max(j1, j0)) + 0.5) * c
        return shapely.contains_xy(b, *np.meshgrid(xs, ys)).astype(float), i0, j0

    def mask(self, i, angle, tier):
        if (i, angle, tier) not in self.masks:
            self.masks[i, angle, tier] = self.raster(self.rotate(i, angle), tier, clip=False)
        return self.masks[i, angle, tier]

    def proposals(self, plate, i, tier):
        """Yield (key, angle, dx, dy) for part i on this plate: per rotation, the best few feasible offsets."""
        ny, nx = self.shape
        keep = self.TRIES if tier == 0 else 1
        blocked = (plate.tight, plate.safe)[tier]
        if tier not in plate.spectra:
            plate.spectra[tier] = fft.rfft2(blocked, workers=-1)
        free_cells = blocked.size - blocked.sum()
        for angle in self.angles:
            grid, i0, j0 = self.mask(i, angle, tier)
            h, w = grid.shape
            if h > ny or w > nx or grid.sum() > free_cells:
                continue
            corr = fft.irfft2(plate.spectra[tier] * fft.rfft2(grid, s=self.shape, workers=-1).conj(), s=self.shape, workers=-1)
            free = corr[: ny - h + 1, : nx - w + 1] < 0.5
            bx0, by0, bx1, by1 = self.rotate(i, angle).bounds
            x0 = bx0 + (np.arange(free.shape[1]) - i0) * self.cell  # footprint left edge per column
            y0 = by0 + (np.arange(free.shape[0]) - j0) * self.cell
            if plate.env is None:
                growth = (bx1 - bx0) * (by1 - by0)
            else:
                ex0, ey0, ex1, ey1 = plate.env
                gx = np.maximum(x0 + (bx1 - bx0), ex1) - np.minimum(x0, ex0)
                gy = np.maximum(y0 + (by1 - by0), ey1) - np.minimum(y0, ey0)
                growth = gy[:, None] * gx[None, :] - (ex1 - ex0) * (ey1 - ey0)
            # one key: least envelope growth, then toward front-left; growth differences under ~0.25 mm^2 tie
            key = np.where(free, growth * self.weight + (y0[:, None] + x0[None, :]), np.inf).ravel()
            n = min(keep, key.size)
            for k in np.argpartition(key, n - 1)[:n]:
                if key[k] < np.inf:
                    tj, ti = divmod(int(k), free.shape[1])
                    yield key[k], angle, x0[ti] - bx0, y0[tj] - by0

    def fits(self, plate, g):
        """The exact rule validate applies, for footprint g against this plate's usable area and parts."""
        if not self.plate.usable.contains(g) or shapely.dwithin(self.edge, g, max(self.clearance / 2 - TOL, 0)):
            return False
        x0, y0, x1, y1 = g.bounds
        c = self.clearance
        near = [it.geom for it in plate.items if _boxes_meet(it.geom.bounds, (x0 - c, y0 - c, x1 + c, y1 + c))]
        return not shapely.dwithin(near, g, max(c - TOL, 0)).any()

    def place(self, i, angle, dx, dy):
        g = affinity.translate(self.rotate(i, angle), dx, dy)
        shapely.prepare(g)
        return g

    def best(self, plate, i):
        """Best (key, angle, dx, dy, geom) for part i on this plate, or None."""
        tight = sorted(self.proposals(plate, i, 0), key=lambda p: p[0])
        for key, angle, dx, dy in tight[: self.TRIES]:
            if self.fits(plate, g := self.place(i, angle, dx, dy)):
                return key, angle, dx, dy, g
        # a conservative fit is also a tight fit (bigger masks, more blocked cells), so no tight proposal: no fit
        safe = tight and min(self.proposals(plate, i, 1), default=None, key=lambda p: p[0])
        if safe:  # valid by construction of the conservative raster
            key, angle, dx, dy = safe
            return key, angle, dx, dy, self.place(i, angle, dx, dy)
        if not plate.items:  # the grid may not express a part that fits only just: try it centred
            ux0, uy0, ux1, uy1 = self.plate.usable.bounds
            for angle in self.angles:
                bx0, by0, bx1, by1 = self.rotate(i, angle).bounds
                dx, dy = (ux0 + ux1 - bx0 - bx1) / 2, (uy0 + uy1 - by0 - by1) / 2
                if self.fits(plate, g := self.place(i, angle, dx, dy)):
                    return 0.0, angle, dx, dy, g
        return None

    def slide(self, plate, i, angle, dx, dy, g):
        """Move an accepted position toward the front-left by up to one cell, so gaps close to the clearance."""
        for ux, uy in ((1, 0), (0, 1)):
            lo, hi = 0.0, self.cell
            t = hi
            for _ in range(5):  # the full cell, then bisection
                if self.fits(plate, h := self.place(i, angle, dx - ux * t, dy - uy * t)):
                    lo, moved = t, h
                    if t == hi:
                        break
                else:
                    hi = t
                t = (lo + hi) / 2
            if lo:
                dx, dy, g = dx - ux * lo, dy - uy * lo, moved
        return dx, dy, g

    def put(self, plate, i, cand):
        _, angle, dx, dy, g = cand
        dx, dy, g = self.slide(plate, i, angle, dx, dy, g)
        stamps = []
        for tier in (0, 1):
            grid, i0, j0 = self.mask(i, angle, tier)
            ti, tj = dx / self.cell + i0, dy / self.cell + j0
            if abs(ti - round(ti)) < 1e-6 and abs(tj - round(tj)) < 1e-6:
                stamps.append((grid, round(ti), round(tj)))
            else:  # off the grid (slid or centred): rasterise where it is
                stamps.append(self.raster(g, tier, clip=True))
        self.add(plate, _Item(i, angle, float(dx), float(dy), g, tuple(stamps)))

    def add(self, plate, item):
        _stamp(plate.tight, item.stamps[0])
        _stamp(plate.safe, item.stamps[1])
        plate.spectra = {}
        b = item.geom.bounds
        e = plate.env or b
        plate.env = (min(e[0], b[0]), min(e[1], b[1]), max(e[2], b[2]), max(e[3], b[3]))
        plate.area += self.parts[item.i].footprint.area
        plate.items.append(item)

    def new_plate(self):
        return _Plate(self.empty[0].copy(), self.empty[1].copy(), dict(self.empty_spectra))

    def rebuild(self, items):
        p = self.new_plate()
        for it in items:
            self.add(p, it)
        return p

    def insert(self, plates, i):
        """Put part i at its best position over all rotations and open plates, opening a plate if needed."""
        found = [(c, p) for p in plates if (c := self.best(p, i))]
        if found:
            cand, p = min(found, key=lambda f: f[0][0])
        else:
            p = self.new_plate()
            cand = self.best(p, i)
            plates.append(p)
        self.put(p, i, cand)

    def ruin_recreate(self, plates, rng):
        """A new layout: remove some parts from a copy of plates and re-insert them."""
        where = [(k, it) for k, p in enumerate(plates) for it in p.items]
        kind = rng.randrange(3) if len(plates) > 1 else rng.randrange(1, 3)
        if kind == 0:  # empty the least-filled plate, plus a part or two from elsewhere
            least = min(range(len(plates)), key=lambda k: plates[k].area)
            others = [it.i for k, it in where if k != least]
            out = {it.i for it in plates[least].items} | set(rng.sample(others, min(len(others), rng.randint(1, 2))))
        elif kind == 1:  # a random part and its nearest neighbours on its plate
            k, it = rng.choice(where)
            centre = _centre(it)
            near = sorted(plates[k].items, key=lambda o: math.dist(centre, _centre(o)))
            out = {o.i for o in near[: rng.randint(2, 4)]}
        else:
            out = set(rng.sample(range(len(self.parts)), min(len(self.parts), rng.randint(2, 4))))
        new = []
        for p in plates:
            keep = [it for it in p.items if it.i not in out]
            if len(keep) == len(p.items):
                new.append(_Plate(p.tight.copy(), p.safe.copy(), dict(p.spectra), p.env, p.area, list(p.items)))
            elif keep:
                new.append(self.rebuild(keep))
        for i in sorted(out, key=lambda i: -self.parts[i].footprint.area * rng.uniform(0.8, 1.25)):
            self.insert(new, i)
        return new

    def greedy(self, order):
        """Each part, in order, on the first plate where it fits, at its best position over all rotations."""
        plates = []
        for i in order:
            for p in plates:
                cand = self.best(p, i)
                if cand:
                    self.put(p, i, cand)
                    break
            else:
                p = self.new_plate()
                cand = self.best(p, i)
                if cand is None:
                    raise ValueError(f"part {self.parts[i].name!r} does not fit on an empty plate at any rotation")
                self.put(p, i, cand)
                plates.append(p)
        return plates


def _boxes_meet(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _centre(item):
    x0, y0, x1, y1 = item.geom.bounds
    return ((x0 + x1) / 2, (y0 + y1) / 2)


def _score(plates):
    # rounded so that summation order (float noise) never decides a comparison
    bbox = sum((e[2] - e[0]) * (e[3] - e[1]) for e in (p.env for p in plates))
    return (len(plates), round(min(p.area for p in plates), 6), round(bbox, 6))


def pack(
    parts: list[Part],
    plate: PlateSpec,
    *,
    clearance=2.0,
    rotation_step=15.0,
    time_budget=15.0,
    strategy="rr",
    seed=0,
) -> list[Placement]:
    if strategy not in ("rr", "greedy"):
        raise ValueError(f"unknown strategy {strategy!r}")
    deadline = time.monotonic() + time_budget
    angles = [float(a) for a in np.arange(0, 360, rotation_step)]
    packer = _Packer(parts, plate, clearance, CELL, angles)
    order = sorted(range(len(parts)), key=lambda i: -parts[i].footprint.area)
    best = packer.greedy(order)
    best_score = _score(best) if best else None

    if best and strategy == "rr" and time_budget > 0:
        rng = random.Random(seed)
        area = plate.usable.area

        def energy(s):  # scalar stand-in for the lexicographic score, used only for acceptance odds
            return s[0] + 0.5 * s[1] / area + 0.1 * s[2] / (s[0] * area)

        cur, cur_score, start = best, best_score, time.monotonic()
        while (now := time.monotonic()) < deadline:
            plates = packer.ruin_recreate(cur, rng)
            s = _score(plates)
            temp = 0.02 * (1 - (now - start) / (deadline - start)) + 1e-4
            if s <= cur_score or rng.random() < math.exp(-(energy(s) - energy(cur_score)) / temp):
                cur, cur_score = plates, s
                if s < best_score:
                    best, best_score = plates, s

    result = []
    ux0, uy0, ux1, uy1 = plate.usable.bounds
    for k, p in enumerate(best or []):
        mine = [Placement(parts[it.i].key, k, it.angle, it.dx, it.dy) for it in p.items]
        ex0, ey0, ex1, ey1 = p.env
        sx, sy = (ux0 + ux1 - ex0 - ex1) / 2, (uy0 + uy1 - ey0 - ey1) / 2
        shifted = [Placement(q.key, k, q.angle, q.dx + sx, q.dy + sy) for q in mine]
        if not validate([parts[it.i] for it in p.items], shifted, plate, clearance):
            mine = shifted
        result += mine
    errors = validate(parts, result, plate, clearance)
    if errors:
        raise RuntimeError("packer produced an invalid layout (bug): " + "; ".join(errors))
    return result
