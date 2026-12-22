"""Shared data types. All geometry is in millimetres, in plate-local coordinates
(origin at the plate's front-left corner, the same frame Bambu Studio shows)."""

from dataclasses import dataclass
from typing import NamedTuple

from shapely import affinity
from shapely.geometry import MultiPolygon, Polygon


class Solid(NamedTuple):
    """Sizes of a part's printable volumes as placed, for the print-time estimate (plateful.estimate)."""

    volume: float = 0.0  # mm³
    side: float = 0.0  # mm²: each facet's area times the horizontal part of its normal (what walls cover)
    height: float = 0.0  # mm


@dataclass(frozen=True)
class Part:
    key: int  # position of the part's <item> inside <build> of 3D/3dmodel.model
    name: str
    footprint: Polygon | MultiPolygon  # full XY silhouette at the current placement; holes are real holes
    filaments: frozenset[int]  # 1-based filament numbers the part prints with
    plate: int  # 0-based index of the plate the part sits on now
    solid: Solid = Solid()  # noqa: RUF009 - a NamedTuple is immutable, so one shared default is safe


@dataclass(frozen=True)
class PlateSpec:
    width: float
    depth: float
    usable: Polygon | MultiPolygon  # plate rectangle minus keep-out zones
    # The printer's bed exclusion zones. Bambu Studio tests a part's convex hull against them, not its outline ("too
    # close to exclusion area"), so a concave part may not reach around one.
    exclusion: Polygon | MultiPolygon = Polygon()  # noqa: RUF009 - a geometry is immutable, one shared default is safe


@dataclass(frozen=True)
class Placement:
    key: int  # Part.key
    plate: int  # 0-based index of the destination plate
    angle: float  # degrees, counter-clockwise, about the plate-local origin (0, 0)
    dx: float  # translation applied after the rotation
    dy: float


def boxes_meet(a, b) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def placed(part: Part, p: Placement) -> Polygon | MultiPolygon:
    """The part's footprint after a placement, in the destination plate's frame."""
    return affinity.translate(affinity.rotate(part.footprint, p.angle, origin=(0, 0)), p.dx, p.dy)
