import math

import numpy as np
import pytest
import shapely
from make_fixtures import HEIGHT, SHAPES, prism
from shapely.geometry import box

from plateful import footprint
from plateful.footprint import silhouette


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
    # iOS Safari can reject an open triangle when Pyodide constructs a batch of rings.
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
