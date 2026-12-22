import math

import pytest
from shapely.geometry import Point, box

from plateful import retarget
from plateful.beds import beds, get_bed


def test_named_beds_are_unique_and_pack_in_local_coordinates():
    rows = beds()
    ids = {row["id"] for row in rows}
    assert len(ids) == len(rows)
    assert not ids.intersection({"custom", "round"})
    assert {p["id"] for p in retarget.printers()} <= ids
    for row in rows:
        spec, height = get_bed(row["id"])
        assert [spec.width, spec.depth] == row["bed"]
        assert 0 < height == row["height"]
        assert spec.usable.is_valid and spec.usable.area > 0
        assert box(0, 0, spec.width, spec.depth).covers(spec.usable), row["name"]
        assert spec.usable.intersection(spec.exclusion).area == 0


def test_bambu_uses_shared_nozzle_reach_and_lower_height():
    bed, height = get_bed("h2d")
    assert height == 320
    assert bed.usable.equals(box(25, 0, 325, 320))
    assert get_bed("x1c")[0].exclusion.equals(box(0, 0, 18, 28))


def test_prusa_variants_have_distinct_printable_limits():
    # The CORE One L INDX profiles allow 275 mm of depth instead of 300 mm.
    for tools in ("4t", "8t"):
        bed, height = get_bed(f"prusa-core-one-l-indx-{tools}")
        assert bed.usable.equals(box(0, 0, 300, 275)) and height == 330
    # Same XY limits, different Z travel across the original i3 and its upgrades.
    for model, height in [("mk2-5s", 200), ("mk3", 210), ("mk3-9s", 220)]:
        bed, limit = get_bed(f"prusa-{model}")
        assert bed.usable.equals(box(0, 0, 250, 210)) and limit == height


def test_centered_bed_and_exclusions():
    # Adventurer 5M has corners (-110, -110) and (110, 110) in its slicer profile.
    assert get_bed("flashforge-adventurer-5m")[0].usable.equals(box(0, 0, 220, 220))
    assert get_bed("anycubic-kobra-3")[0].usable.equals(box(2, 2, 253, 253))
    qidi, _ = get_bed("qidi-q1-pro")
    assert not qidi.usable.covers(Point(30, 242))
    assert qidi.usable.covers(Point(150, 242))
    assert not qidi.usable.covers(Point(220, 242))


def test_nonrectangular_beds_keep_their_outline():
    assert get_bed("deltamaker-2")[0].usable.area == 0.75 * 276 * 240
    for spec in (get_bed("flsun-q5")[0], get_bed("round", width=200, height=250)[0]):
        assert spec.width == spec.depth == 200
        assert not spec.usable.covers(Point(5, 5))
        assert spec.usable.area == pytest.approx(math.pi * 100**2, rel=0.002)


def test_custom_dimensions_are_not_rounded():
    spec, height = get_bed("custom", 225.5, 175, 310.25)
    assert spec.usable.equals(box(0, 0, 225.5, 175))
    assert height == 310.25


@pytest.mark.parametrize(
    "args",
    [
        ("unknown", 200, 200, 200),
        ("custom", 250, 0, 100),
        ("custom", 200, math.nan, 200),
        ("custom", 501, 200, 200),
        ("round", 300),
        ("round", math.inf, 0, 300),
        ("round", 100, 0, 1001),
    ],
)
def test_unknown_or_invalid_bed(args):
    with pytest.raises(ValueError):
        get_bed(*args)
