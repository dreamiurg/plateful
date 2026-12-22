"""Mesh to XY silhouette."""

import os
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import shapely
from shapely.geometry import MultiPolygon, Polygon

MIN_HOLE = 1.0  # mm2; smaller holes are noise or too small to put a part in
SIMPLIFY = 0.005  # mm
SNAP = 1e-6  # mm; fixed-precision (snap-rounding) overlay, used only when the float overlay fails


def silhouette(vertices: np.ndarray, faces: np.ndarray, matrix: np.ndarray) -> Polygon | MultiPolygon:
    """XY outline of a mesh after the 4x4 `matrix`: the union of its projected triangles, holes kept as interior rings."""
    xy = vertices @ matrix[:2, :3].T + matrix[:2, 3]
    tri = xy[faces]
    u, v = tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]
    tri = tri[np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) > 1e-9]  # edge-on and degenerate triangles add nothing
    order = np.argsort(tri[:, :, 0].sum(axis=1))
    # Close each triangle explicitly. Shapely's implicit ring closure can fail under Pyodide on iOS.
    polys = shapely.polygons(tri[order[:, None], [0, 1, 2, 0]])
    shape = _robust(_union, polys)
    polys = [
        Polygon(p.exterior, [r for r in p.interiors if Polygon(r).area >= MIN_HOLE])
        for p in getattr(shape, "geoms", [shape])
        if not p.is_empty
    ]
    return _robust(lambda g, grid: shapely.union_all(g, grid_size=grid), polys).simplify(SIMPLIFY)


def _robust(union, geoms):
    try:
        return union(geoms, None)
    except shapely.errors.GEOSException:  # TopologyException ("non-noded intersection") on near-coincident edges
        return union(geoms, SNAP)


def _union(polys: np.ndarray, grid: float | None):
    """Union in x-sorted strips on threads (GEOS releases the GIL), then join the strips: 4-5x faster on 1M faces."""
    if (n := os.cpu_count() or 1) == 1:  # also Pyodide (WebAssembly), which cannot start threads
        return shapely.union_all(polys, grid_size=grid)
    with ThreadPoolExecutor() as pool:
        strips = list(pool.map(lambda c: shapely.union_all(c, grid_size=grid), np.array_split(polys, n)))
    return shapely.union_all(strips, grid_size=grid)
