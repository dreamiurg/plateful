"""Dense packing by true outline: the engine every packing algorithm shares, and `pack`, the single entry point.
Algorithms live in plateful.algos."""

import math
import random
import time
from dataclasses import dataclass, field

import numpy as np
import shapely
from scipy import fft
from shapely import affinity

from plateful import algos
from plateful.model import Part, Placement, PlateSpec, placed

TOL = 1e-6
# Shapely's round buffer is an inscribed polygon, slightly short of the true radius;
# this margin keeps the raster conservative so raster-feasible implies valid.
MARGIN = 0.01
# mm; raster cells. The tight raster only proposes (exact geometry decides), so it can be coarse; the conservative
# raster's positions are final, and its margin grows with its cell.
CELLS = (1.0, 1.0, 0.5, 0.5)  # coarse proposer, coarse optimist, tight, conservative
PAD = 0.25  # mm added to the coarse proposer's buffer, so fewer of its proposals fail the exact check


@dataclass
class Item:
    """One placed part."""

    part: int  # index into Engine.parts
    angle: float  # degrees counter-clockwise about the origin, then...
    dx: float  # ...this translation: the same transform as model.Placement
    dy: float
    geom: object  # the placed footprint (Shapely, prepared); read it, do not change it
    _stamps: tuple  # the part's cells in both rasters


@dataclass
class Plate:
    """One plate of a layout. Read `items`, `area` and `bbox`; change a plate only through the Engine."""

    _grids: list  # cells blocked in each raster (float32 0/1, so FFTs need no conversion)
    _spectra: dict = field(default_factory=dict)  # FFT of each grid, dropped when the grid changes
    bbox: tuple | None = None  # (x0, y0, x1, y1) of the footprints on the plate
    area: float = 0.0  # summed footprint area
    items: list = field(default_factory=list)  # Item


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


class Engine:
    """What every packing algorithm shares. A layout is a list of Plate; each Plate lists its placed Items.

    Engine(parts, plate, clearance, rotation_step) prepares the rasters for these parts on this plate.
    Parts are named by their index into `engine.parts`. Read-only attributes: `parts` (list[Part]), `plate`
    (PlateSpec, with the `usable` polygon), `clearance` (mm), `angles` (the rotations tried, in degrees).

    - greedy(order=None) -> layout: each part in `order` (default: largest footprint first) on the first plate
      where it fits, opening plates as needed. Raises ValueError if a part fits no empty plate.
    - insert(layout, i): put part i at its best position over all rotations and all plates of `layout`; opens a
      plate if it fits none. Changes `layout` in place. Raises ValueError if it fits no empty plate either.
    - insert_on(layout, k, i, angles=None) -> bool: put part i at its best position on plate k only, trying only
      `angles` if given; k == len(layout) opens a new plate. False, and `layout` unchanged, if it does not fit there.
    - place(layout, k, i, angle, dx, dy) -> bool: put part i on plate k at exactly this transform (rotate by
      `angle` about the origin, then translate) if that is valid by the exact rule; k == len(layout) opens a
      plate. False, and `layout` unchanged, otherwise.
    - remove(layout, parts): take these part indices off their plates, in place; plates left empty are dropped.
    - copy(layout) -> layout: an independent copy, cheap enough to take every iteration.
    - score(layout) -> tuple: lower is better, compare with < and ==: (plate count, footprint area on the
      least-filled plate, summed bounding-box area of the plates).

    "Best position" means least growth of the plate's bounding box, then toward the front-left, over a
    raster proposal checked in exact geometry, then slid into contact. Every position the engine places is
    valid: at least `clearance` between parts, at least clearance / 2 from the edge of `plate.usable`.

    How it works: two rasters propose positions. Tight: footprints buffered by clearance / 2, so raster-feasible
    means valid to within about half a cell; each proposal is checked in exact geometry. Conservative: buffered
    by a further half cell diagonal and a margin, so raster-feasible implies valid; the fallback when no tight
    proposal passes. Both grids hold every placed part."""

    TRIES = 12  # tight proposals checked in exact geometry per placement

    def __init__(self, parts: list[Part], plate: PlateSpec, clearance: float, rotation_step: float):
        self.parts, self.plate, self.clearance = parts, plate, clearance
        self.angles = [float(a) for a in np.arange(0, 360, rotation_step)]
        half_diag = CELLS[3] * math.sqrt(2) / 2
        # the optimist's cells lie wholly inside the true buffers, so where it finds no room, no position is valid
        optimist = clearance / 2 - CELLS[1] * math.sqrt(2) / 2 - MARGIN
        self.radii = (clearance / 2 + PAD, optimist, clearance / 2, clearance / 2 + half_diag + MARGIN)
        self.shapes = [(math.ceil(plate.depth / c), math.ceil(plate.width / c)) for c in CELLS]
        inner = plate.usable.buffer(-(half_diag + MARGIN), quad_segs=32)
        self.empty = tuple(
            (~shapely.contains_xy(u, *np.meshgrid(*((np.arange(n) + 0.5) * c for n in shape[::-1])))).astype(np.float32)
            for u, c, shape in zip((plate.usable, plate.usable, plate.usable, inner), CELLS, self.shapes)
        )
        self.empty_spectra = {k: fft.rfft2(g, workers=1) for k, g in enumerate(self.empty)}
        shapely.prepare(plate.usable)
        self.edge = plate.usable.boundary
        shapely.prepare(self.edge)
        self.weight = 4 * (plate.width + plate.depth)
        self.rotated, self.masks = {}, {}
        self._spectra_of, self._spectra = None, {}

    def _rotate(self, i, angle):
        if (i, angle) not in self.rotated:
            self.rotated[i, angle] = affinity.rotate(self.parts[i].footprint, angle, origin=(0, 0))
        return self.rotated[i, angle]

    def _raster(self, g, tier, clip):
        """(grid, i0, j0): cells whose centre lies in g buffered by this tier's radius; i0, j0 is the first cell."""
        b = g.buffer(self.radii[tier], quad_segs=32)
        shapely.prepare(b)
        x0, y0, x1, y1 = b.bounds
        c, (ny, nx) = CELLS[tier], self.shapes[tier]
        i0, i1, j0, j1 = math.floor(x0 / c), math.ceil(x1 / c), math.floor(y0 / c), math.ceil(y1 / c)
        if clip:
            i0, i1, j0, j1 = max(i0, 0), min(i1, nx), max(j0, 0), min(j1, ny)
        xs, ys = (np.arange(i0, max(i1, i0)) + 0.5) * c, (np.arange(j0, max(j1, j0)) + 0.5) * c
        return shapely.contains_xy(b, *np.meshgrid(xs, ys)).astype(np.float32), i0, j0

    def _mask(self, i, angle, tier):
        if (i, angle, tier) not in self.masks:
            self.masks[i, angle, tier] = self._raster(self._rotate(i, angle), tier, clip=False)
        return self.masks[i, angle, tier]

    def _mask_spectrum(self, i, angle, tier):
        # kept for the current part only: an insert correlates it with every plate, and memory stays small
        if self._spectra_of != i:
            self._spectra_of, self._spectra = i, {}
        if (angle, tier) not in self._spectra:
            grid = self._mask(i, angle, tier)[0]
            self._spectra[angle, tier] = fft.rfft2(grid, s=self.shapes[tier], workers=1).conj()
        return self._spectra[angle, tier]

    def _proposals(self, plate, i, tier, bound=math.inf, angles=None):
        """(key, angle, dx, dy) for part i on this plate, lowest key first: per rotation, the best few feasible
        offsets. Rotations that cannot reach a key below `bound`, or below the keys already kept, are skipped."""
        (ny, nx), cell = self.shapes[tier], CELLS[tier]
        keep = 1 if tier == 3 else self.TRIES
        blocked = plate._grids[tier]
        if tier not in plate._spectra:
            plate._spectra[tier] = fft.rfft2(blocked, workers=1)
        free_cells = blocked.size - blocked.sum()
        # a rotation's key is at least its least possible envelope growth, plus the front-left term at the corner
        # (less a cell each way: a raster proposal may overhang the usable area by part of a cell)
        corner = sum(self.plate.usable.bounds[:2]) - 2 * cell
        lows = sorted((self._least_growth(plate, i, a) * self.weight + corner, k, a) for k, a in enumerate(angles or self.angles))
        found = []
        for low, k, angle in lows:
            if low > bound or (len(found) >= keep and low > found[keep - 1][0]):
                break
            grid, i0, j0 = self._mask(i, angle, tier)
            h, w = grid.shape
            if h > ny or w > nx or grid.sum() > free_cells:
                continue
            corr = fft.irfft2(plate._spectra[tier] * self._mask_spectrum(i, angle, tier), s=(ny, nx), workers=1)
            free = corr[: ny - h + 1, : nx - w + 1] < 0.5
            bx0, by0, bx1, by1 = self._rotate(i, angle).bounds
            x0 = bx0 + (np.arange(free.shape[1]) - i0) * cell  # footprint left edge per column
            y0 = by0 + (np.arange(free.shape[0]) - j0) * cell
            if plate.bbox is None:
                growth = (bx1 - bx0) * (by1 - by0)
            else:
                ex0, ey0, ex1, ey1 = plate.bbox
                gx = np.maximum(x0 + (bx1 - bx0), ex1) - np.minimum(x0, ex0)
                gy = np.maximum(y0 + (by1 - by0), ey1) - np.minimum(y0, ey0)
                growth = gy[:, None] * gx[None, :] - (ex1 - ex0) * (ey1 - ey0)
            # one key: least envelope growth, then toward front-left; growth differences under ~0.25 mm^2 tie
            key = np.where(free, growth * self.weight + (y0[:, None] + x0[None, :]), np.inf).ravel()
            n = min(keep, key.size)
            for m in np.argpartition(key, n - 1)[:n]:
                if key[m] < np.inf:
                    tj, ti = divmod(int(m), free.shape[1])
                    found.append((key[m], k, angle, x0[ti] - bx0, y0[tj] - by0))
            found.sort()  # by key, then by rotation order, as an unpruned scan would break ties
        return [(key, angle, dx, dy) for key, _, angle, dx, dy in found[:keep]]

    def _room(self, plate, i, angle):
        """False only if part i has no valid position at this rotation on this plate (the optimist's test)."""
        (ny, nx), blocked = self.shapes[1], plate._grids[1]
        grid = self._mask(i, angle, 1)[0]
        h, w = grid.shape
        if h > ny or w > nx:
            return False
        if 1 not in plate._spectra:
            plate._spectra[1] = fft.rfft2(blocked, workers=1)
        corr = fft.irfft2(plate._spectra[1] * self._mask_spectrum(i, angle, 1), s=(ny, nx), workers=1)
        return bool((corr[: ny - h + 1, : nx - w + 1] < 0.5).any())

    def _least_growth(self, plate, i, angle):
        x0, y0, x1, y1 = self._rotate(i, angle).bounds
        if plate.bbox is None:
            return (x1 - x0) * (y1 - y0)
        ex0, ey0, ex1, ey1 = plate.bbox
        return max(x1 - x0, ex1 - ex0) * max(y1 - y0, ey1 - ey0) - (ex1 - ex0) * (ey1 - ey0)

    def _fits(self, plate, g):
        """The exact rule validate applies, for footprint g against this plate's usable area and parts."""
        if not self.plate.usable.contains(g) or shapely.dwithin(self.edge, g, max(self.clearance / 2 - TOL, 0)):
            return False
        x0, y0, x1, y1 = g.bounds
        c = self.clearance
        near = [it.geom for it in plate.items if _boxes_meet(it.geom.bounds, (x0 - c, y0 - c, x1 + c, y1 + c))]
        return not shapely.dwithin(near, g, max(c - TOL, 0)).any()

    def _geom(self, i, angle, dx, dy):
        g = affinity.translate(self._rotate(i, angle), dx, dy)
        shapely.prepare(g)
        return g

    def _best(self, plate, i, bound=math.inf, angles=None):
        """Best (key, angle, dx, dy, geom) for part i on this plate with a key under `bound`, or None."""
        # the coarse proposer first; where nothing it proposes holds, the fine raster, at rotations with room
        for tier in (0, 2):
            if tier == 2:
                angles = [a for a in angles or self.angles if self._room(plate, i, a)]
                if not angles:
                    return None
            tight = self._proposals(plate, i, tier, bound, angles)
            for key, angle, dx, dy in tight:
                if self._fits(plate, g := self._geom(i, angle, dx, dy)):
                    return key, angle, dx, dy, g
        # a conservative fit is also a tight fit (bigger masks, more blocked cells), so no tight proposal: no fit
        safe = tight and next(iter(self._proposals(plate, i, 3, bound, angles)), None)
        # valid by construction of the conservative raster; checked anyway, as single-precision FFTs round
        if safe and self._fits(plate, g := self._geom(i, *safe[1:])):
            return *safe, g
        if not plate.items:  # the grid may not express a part that fits only just: try it centred
            ux0, uy0, ux1, uy1 = self.plate.usable.bounds
            for angle in angles or self.angles:
                bx0, by0, bx1, by1 = self._rotate(i, angle).bounds
                dx, dy = (ux0 + ux1 - bx0 - bx1) / 2, (uy0 + uy1 - by0 - by1) / 2
                if self._fits(plate, g := self._geom(i, angle, dx, dy)):
                    return 0.0, angle, dx, dy, g
        return None

    def _slide(self, plate, i, angle, dx, dy, g):
        """Move an accepted position toward the front-left by up to one cell, so gaps close to the clearance."""
        for ux, uy in ((1, 0), (0, 1)):
            lo, hi = 0.0, CELLS[0]
            t = hi
            for _ in range(5):  # the full cell, then bisection
                if self._fits(plate, h := self._geom(i, angle, dx - ux * t, dy - uy * t)):
                    lo, moved = t, h
                    if t == hi:
                        break
                else:
                    hi = t
                t = (lo + hi) / 2
            if lo:
                dx, dy, g = dx - ux * lo, dy - uy * lo, moved
        return dx, dy, g

    def _put(self, plate, i, cand, slide=True):
        _, angle, dx, dy, g = cand
        if slide:
            dx, dy, g = self._slide(plate, i, angle, dx, dy, g)
        stamps = []
        for tier in range(len(CELLS)):
            grid, i0, j0 = self._mask(i, angle, tier)
            ti, tj = dx / CELLS[tier] + i0, dy / CELLS[tier] + j0
            if abs(ti - round(ti)) < 1e-6 and abs(tj - round(tj)) < 1e-6:
                stamps.append((grid, round(ti), round(tj)))
            else:  # off the grid (slid or centred): rasterise where it is
                stamps.append(self._raster(g, tier, clip=True))
        self._add(plate, Item(i, angle, float(dx), float(dy), g, tuple(stamps)))

    def _add(self, plate, item):
        for grid, stamp in zip(plate._grids, item._stamps):
            _stamp(grid, stamp)
        plate._spectra = {}
        b = item.geom.bounds
        e = plate.bbox or b
        plate.bbox = (min(e[0], b[0]), min(e[1], b[1]), max(e[2], b[2]), max(e[3], b[3]))
        plate.area += self.parts[item.part].footprint.area
        plate.items.append(item)

    def _new_plate(self):
        return Plate([g.copy() for g in self.empty], dict(self.empty_spectra))

    def greedy(self, order=None):
        layout = []
        if order is None:
            order = sorted(range(len(self.parts)), key=lambda i: -self.parts[i].footprint.area)
        for i in order:
            if not any(self.insert_on(layout, k, i) for k in range(len(layout) + 1)):
                raise ValueError(f"part {self.parts[i].name!r} does not fit on an empty plate at any rotation")
        return layout

    def insert(self, layout, i):
        cand = None
        for q in layout:  # a plate must beat the best so far, which lets it skip rotations that cannot
            if (c := self._best(q, i, cand[0] if cand else math.inf)) and (cand is None or c[0] < cand[0]):
                cand, p = c, q
        if cand is None:
            p = self._new_plate()
            if (cand := self._best(p, i)) is None:
                raise ValueError(f"part {self.parts[i].name!r} does not fit on an empty plate at any rotation")
            layout.append(p)
        self._put(p, i, cand)

    def insert_on(self, layout, k, i, angles=None):
        p = layout[k] if k < len(layout) else self._new_plate()
        if (cand := self._best(p, i, angles=angles)) is None:
            return False
        if k == len(layout):
            layout.append(p)
        self._put(p, i, cand)
        return True

    def place(self, layout, k, i, angle, dx, dy):
        p = layout[k] if k < len(layout) else self._new_plate()
        if not self._fits(p, g := self._geom(i, angle, dx, dy)):
            return False
        if k == len(layout):
            layout.append(p)
        self._put(p, i, (0.0, angle, dx, dy, g), slide=False)
        return True

    def remove(self, layout, parts):
        parts = set(parts)
        for k, p in enumerate(layout):
            keep = [it for it in p.items if it.part not in parts]
            if len(keep) < len(p.items):
                layout[k] = self._new_plate()
                for it in keep:
                    self._add(layout[k], it)
        layout[:] = [p for p in layout if p.items]

    def copy(self, layout):
        return [Plate([g.copy() for g in p._grids], dict(p._spectra), p.bbox, p.area, list(p.items)) for p in layout]

    def score(self, layout):
        if not layout:
            return (0, 0.0, 0.0)
        # rounded so that summation order (float noise) never decides a comparison
        bbox = sum((b[2] - b[0]) * (b[3] - b[1]) for b in (p.bbox for p in layout))
        return (len(layout), round(min(p.area for p in layout), 6), round(bbox, 6))


def _boxes_meet(a, b):
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def choose(parts: list[Part], plate: PlateSpec, time_budget: float) -> str:
    """The algorithm algo="auto" runs."""
    # TODO: tune this rule from tournament data (bench); today it is the obvious one
    return "greedy" if len(parts) <= 1 or time_budget <= 0 else "rr"


def pack(
    parts: list[Part],
    plate: PlateSpec,
    *,
    clearance=2.0,
    rotation_step=15.0,
    time_budget=15.0,
    algo="auto",
    seed=0,
) -> list[Placement]:
    """Place every part on as few plates as possible with the named algorithm (see plateful.algos.names()),
    centre each plate's group, and check the result in exact geometry: an invalid layout raises RuntimeError."""
    start = time.monotonic()
    name = choose(parts, plate, time_budget) if algo == "auto" else algo
    if name not in algos.names():
        raise ValueError(f"unknown algorithm {algo!r}; choose from auto, {', '.join(algos.names())}")
    engine = Engine(parts, plate, clearance, rotation_step)
    remaining = max(0.0, time_budget - (time.monotonic() - start))
    layout = algos.get(name).run(engine, time_budget=remaining, rng=random.Random(seed))

    result = []
    ux0, uy0, ux1, uy1 = plate.usable.bounds
    for k, p in enumerate(layout):
        mine = [Placement(parts[it.part].key, k, it.angle, it.dx, it.dy) for it in p.items]
        ex0, ey0, ex1, ey1 = p.bbox
        sx, sy = (ux0 + ux1 - ex0 - ex1) / 2, (uy0 + uy1 - ey0 - ey1) / 2
        shifted = [Placement(q.key, k, q.angle, q.dx + sx, q.dy + sy) for q in mine]
        if not validate([parts[it.part] for it in p.items], shifted, plate, clearance):
            mine = shifted
        result += mine
    errors = validate(parts, result, plate, clearance)
    if errors:
        raise RuntimeError(f"algorithm {name!r} produced an invalid layout: " + "; ".join(errors))
    return result
