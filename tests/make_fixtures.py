"""Regenerate tests/fixtures: small prism STLs built by code, then Bambu Studio projects made from them.

    uv run python tests/make_fixtures.py

Needs Bambu Studio (see plateful.printer). Five parts, so a layout can put one on each of five plates
(Bambu refuses to slice a project with an empty plate).
"""

import itertools
import tempfile
from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Point, Polygon, box

from plateful.printer import project_from_stls

FIXTURES = Path(__file__).parent / "fixtures"
HEIGHT = 4.0

SHAPES = {
    "l": Polygon([(0, 0), (40, 0), (40, 10), (10, 10), (10, 40), (0, 40)]),
    "ring": Point(0, 0).buffer(20, quad_segs=8).difference(Point(0, 0).buffer(10, quad_segs=8)),
    "disc": Point(0, 0).buffer(15, quad_segs=8),
    "bar": box(0, 0, 60, 8),
    "block": box(0, 0, 12, 12),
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


def write_stl(path: Path, tris: np.ndarray) -> None:
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("attr", "<u2")])
    rec["v"] = tris
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    rec["n"] = n / np.linalg.norm(n, axis=1, keepdims=True)  # Bambu rejects some STLs with zero normals
    with path.open("wb") as f:
        f.write(b"plateful fixture".ljust(80, b" "))
        f.write(np.uint32(len(tris)).tobytes())
        f.write(rec.tobytes())


def main() -> None:
    with tempfile.TemporaryDirectory() as d:
        for name, poly in SHAPES.items():
            write_stl(Path(d) / f"{name}.stl", prism(poly))
        for printer in ("x1c", "h2d"):
            project_from_stls(d, printer, FIXTURES / f"{printer}.3mf")


if __name__ == "__main__":
    main()
