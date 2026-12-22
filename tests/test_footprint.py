import itertools
import math

import numpy as np
import pytest
import shapely
from shapely.geometry import Point, Polygon, box

from plateful import footprint
from plateful.footprint import silhouette

HEIGHT = 4.0

SHAPES = {
    "l": Polygon([(0, 0), (40, 0), (40, 10), (10, 10), (10, 40), (0, 40)]),
    "ring": Point(0, 0).buffer(20, quad_segs=8).difference(Point(0, 0).buffer(10, quad_segs=8)),
    "disc": Point(0, 0).buffer(15, quad_segs=8),
    "bar": box(0, 0, 60, 8),
}


def prism(poly: Polygon) -> np.ndarray:
    """Closed triangle soup (n, 3, 3) of `poly` extruded from z=0 to HEIGHT, outward-facing."""
    tris = []
    for t in shapely.constrained_delaunay_triangles(poly).geoms:
        a, b, c = np.array(t.exterior.coords[:3])
        (ux, uy), (vx, vy) = b - a, c - a
        if ux * vy - uy * vx < 0:
            b, c = c, b
        tris.append([[*a, HEIGHT], [*b, HEIGHT], [*c, HEIGHT]])
        tris.append([[*a, 0], [*c, 0], [*b, 0]])
    for ring in [shapely.geometry.polygon.orient(poly).exterior, *shapely.geometry.polygon.orient(poly).interiors]:
        pts = np.array(ring.coords)  # orient(): exterior CCW, holes CW, so walls face out of the solid
        for (x0, y0), (x1, y1) in itertools.pairwise(pts):
            tris.append([[x0, y0, 0], [x1, y1, 0], [x1, y1, HEIGHT]])
            tris.append([[x0, y0, 0], [x1, y1, HEIGHT], [x0, y0, HEIGHT]])
    return np.array(tris)


def mesh(name):
    """Unwelded triangle soup, as STL gives it: every seam is two separate float edges."""
    tris = prism(SHAPES[name])
    return tris.reshape(-1, 3), np.arange(len(tris) * 3).reshape(-1, 3)


def test_ring_keeps_its_hole():
    shape = silhouette(*mesh("ring"), np.eye(4))
    assert shape.geom_type == "Polygon" and len(shape.interiors) == 1
    assert shape.area == pytest.approx(SHAPES["ring"].area, rel=1e-6)


def test_l_area():
    assert silhouette(*mesh("l"), np.eye(4)).area == pytest.approx(700, rel=1e-6)


def test_projected_triangles_do_not_require_implicit_closure(monkeypatch):
    polygons = shapely.polygons

    def require_closed(coords, *args, **kwargs):
        if isinstance(coords, np.ndarray) and coords.ndim == 3:
            np.testing.assert_array_equal(coords[:, 0], coords[:, -1])
        return polygons(coords, *args, **kwargs)

    monkeypatch.setattr(shapely, "polygons", require_closed)
    vertices = np.array([[0, 0, 0], [2, 0, 0], [0, 1, 0], [2, 1, 0]])
    shape = silhouette(vertices, np.array([[1, 3, 2], [0, 1, 2]]), np.eye(4))
    assert shape.equals(box(0, 0, 2, 1))


def test_tilted_mirrored_bar():
    a = math.radians(30)
    m = np.diag([-1.0, 1, 1, 1]) @ np.array(
        [[1, 0, 0, 0], [0, math.cos(a), -math.sin(a), 0], [0, math.sin(a), math.cos(a), 0], [0, 0, 0, 1]]
    )
    expected = box(-60, -HEIGHT * math.sin(a), 0, 8 * math.cos(a))
    assert silhouette(*mesh("bar"), m).symmetric_difference(expected).area < 1e-6


def test_volumes_union_fills_holes():
    ring, disc = mesh("ring"), mesh("disc")  # the disc fills the ring's hole
    v = np.concatenate([ring[0], disc[0]])
    f = np.concatenate([ring[1], disc[1] + len(ring[0])])
    shape = silhouette(v, f, np.eye(4))
    assert shape.geom_type == "Polygon" and not shape.interiors
    assert shape.area == pytest.approx(SHAPES["ring"].exterior.convex_hull.area, rel=1e-6)


def test_union_retries_with_snap_rounding(monkeypatch):
    real, grids = footprint._union, []

    def flaky(polys, grid):
        grids.append(grid)
        if grid is None:
            raise shapely.errors.GEOSException("TopologyException: found non-noded intersection")
        return real(polys, grid)

    monkeypatch.setattr(footprint, "_union", flaky)
    shape = silhouette(*mesh("ring"), np.eye(4))
    assert grids == [None, footprint.SNAP]
    assert len(shape.interiors) == 1 and shape.area == pytest.approx(SHAPES["ring"].area, rel=1e-6)
