import random
from dataclasses import replace

import pytest
from shapely.geometry import Point, Polygon, box

from plateful import _quick
from plateful.model import Part, Placement, PlateSpec, placed
from plateful.pack import Engine, pack, validate


def part(key, footprint, name=None):
    return Part(key, name or f"p{key}", footprint, frozenset({1}), 0)


def square_plate(size, keepout=None):
    usable = box(0, 0, size, size)
    return PlateSpec(size, size, usable.difference(keepout) if keepout else usable)


def check(parts, plate, placements, clearance=2.0):
    assert validate(parts, placements, plate, clearance) == []
    return {p.plate for p in placements}


def test_l_shapes_interlock():
    ell = box(0, 0, 60, 60).difference(box(15, 15, 60, 60))
    parts = [part(0, ell), part(1, ell)]
    plate = square_plate(88)  # two 60 mm bounding boxes need >= 122 mm side by side
    assert check(parts, plate, pack(parts, plate)) == {0}


def test_disc_goes_inside_ring():
    ring = Point(0, 0).buffer(40).difference(Point(0, 0).buffer(25))
    disc = Point(200, 200).buffer(15)  # too big for the corner pockets around the ring
    parts = [part(0, ring, "ring"), part(1, disc, "disc")]
    plate = square_plate(90)
    result = pack(parts, plate)
    assert check(parts, plate, result) == {0}
    ring_placed, disc_placed = (placed(p, q) for p, q in zip(parts, sorted(result, key=lambda q: q.key)))
    assert Polygon(ring_placed.interiors[0]).contains(disc_placed)


def test_keepout_respected_and_overflow_spills():
    keepout = box(0, 0, 30, 30)
    plate = square_plate(100, keepout)
    parts = [part(i, box(0, 0, 45, 45)) for i in range(4)]  # 4 fit only if one covers the keep-out corner
    result = pack(parts, plate)
    assert check(parts, plate, result) == {0, 1}
    for p, q in zip(parts, sorted(result, key=lambda q: q.key)):
        assert placed(p, q).distance(keepout) >= 1.0 - 1e-6


def test_quick_combines_two_plates():
    sizes = [(17, 43), (31, 32), (25, 39), (36, 22), (44, 28)]
    parts = [part(i, box(0, 0, w, h)) for i, (w, h) in enumerate(sizes)]
    plate = square_plate(80)

    assert len(Engine(parts, plate, 2.0, 90.0).initial_layout()) == 2
    tight = pack(parts, plate, rotation_step=90)
    assert check(parts, plate, tight) == {0}


def test_quick_repeats_on_large_multi_plate_jobs():
    parts = [part(i, box(0, 0, 92, 92)) for i in range(20)]
    plate = square_plate(300)
    result = pack(parts, plate, rotation_step=90)
    assert check(parts, plate, result) == {0, 1, 2}
    assert result == pack(parts, plate, rotation_step=90)


@pytest.mark.parametrize(("offset", "height"), [(0.1, 61), (0, 56.1)])
def test_quick_keeps_layout_when_raster_or_expanded_mask_exceeds_bed(offset, height):
    parts = [part(0, box(offset, 0, 254 + offset, 40)), part(1, box(0, 0, 190, height))]
    plate = PlateSpec(256, 100, box(0, 0, 256, 100))
    assert check(parts, plate, pack(parts, plate)) == {0, 1}


def test_a_concave_part_does_not_reach_around_a_keep_out():
    # Bambu Studio tests a part's convex hull against the exclusion zone, so an arch may not stand over a keep-out,
    # though its outline is 5 mm clear of it
    keepout = box(40, 0, 60, 20)
    plate = replace(square_plate(100, keepout), exclusion=keepout)
    arch = part(0, Polygon([(0, 0), (20, 0), (20, 25), (70, 25), (70, 0), (90, 0), (90, 40), (0, 40)]))
    assert validate([arch], [Placement(0, 0, 0, 5, 1)], plate, 2.0)
    (q,) = pack([arch], plate)
    assert placed(arch, q).convex_hull.disjoint(keepout)


def test_validate_rejects_bad_layouts():
    plate = square_plate(100, box(80, 80, 100, 100))
    parts = [part(0, box(0, 0, 10, 10)), part(1, box(0, 0, 10, 10))]

    def errors(at0, at1):
        return validate(parts, [Placement(0, 0, 0, *at0), Placement(1, 0, 0, *at1)], plate, 2.0)

    assert errors((10, 10), (30, 10)) == []
    assert errors((10, 10), (15, 10))  # overlapping
    assert errors((10, 10), (21, 10))  # 1 mm apart, clearance 2
    assert errors((10, 10), (95, 10))  # over the plate edge
    assert errors((10, 10), (85, 85))  # in the keep-out zone


def test_part_larger_than_plate_raises():
    with pytest.raises(ValueError, match="huge"):
        pack([part(0, box(0, 0, 120, 30), "huge")], square_plate(100))


def test_big_pair_shares_plate_at_exact_clearance():
    parts = [part(0, box(3.3, 7.1, 212.3, 216.1)), part(1, box(0, 0, 209, 41))]  # 209 + 2 + 41 + 2 x 1 = 254 mm
    plate = square_plate(256)
    assert check(parts, plate, pack(parts, plate)) == {0}


@pytest.mark.parametrize("width", [297.5, 298.0])  # half a cell to spare; flush at 1 mm from both edges
def test_wide_part_fits_usable_width(width):
    parts = [part(0, box(0.13, 0, 0.13 + width, 100))]
    plate = PlateSpec(300, 300, box(0, 0, 300, 300))
    assert check(parts, plate, pack(parts, plate)) == {0}


def test_row_of_rectangles_ends_near_true_clearance():
    parts = [part(i, box(0, 0, 37.3, 120 + 7 * i)) for i in range(5)]
    plate = square_plate(256)
    result = pack(parts, plate)
    check(parts, plate, result)
    shapes = [placed(p, q) for p, q in zip(parts, sorted(result, key=lambda q: q.key))]
    assert min(a.distance(b) for k, a in enumerate(shapes) for b in shapes[k + 1 :]) < 2.2


def test_refuses_invalid_layout(monkeypatch):
    def stack(engine, *, rng):
        layout = engine.initial_layout()
        a, b = layout[0].items
        b.dx, b.dy, b.angle = a.dx, a.dy, a.angle
        return layout

    monkeypatch.setattr("plateful.pack.run", stack)
    parts = [part(0, box(0, 0, 10, 10)), part(1, box(0, 0, 10, 10))]
    with pytest.raises(RuntimeError, match="invalid layout"):
        pack(parts, square_plate(100))


def test_place_takes_exact_valid_positions_only():
    engine = Engine([part(0, box(0, 0, 10, 10)), part(1, box(0, 0, 10, 10))], square_plate(100), 2.0, 90.0)
    layout = []
    assert engine.place(layout, 0, 0, 0.0, 1.0, 1.0)  # flush at clearance / 2 from two edges
    assert not engine.place(layout, 0, 1, 0.0, 12.9, 1.0)  # 1.9 mm from part 0
    assert engine.place(layout, 0, 1, 90.0, 23.0, 1.0)  # rotated about the origin: spans x 13..23
    assert not engine.place(layout, 1, 1, 0.0, -1.0, 1.0)  # off a new plate's edge: no plate opened
    assert len(layout) == 1


def test_rotation_step_controls_which_orientations_can_fit():
    parts = [part(0, box(0, 0, 90, 10))]
    plate = PlateSpec(50, 100, box(0, 0, 50, 100))
    with pytest.raises(ValueError, match="does not fit"):
        pack(parts, plate, rotation_step=180)
    (placement,) = pack(parts, plate, rotation_step=90)
    assert placement.angle % 180 == 90


@pytest.mark.parametrize("options", [{"rotation_step": 0}, {"clearance": -1}, {"clearance": float("nan")}])
def test_invalid_packing_settings_are_rejected(options):
    with pytest.raises(ValueError, match="must be"):
        pack([part(0, box(0, 0, 10, 10))], square_plate(100), **options)


def test_quick_moves_existing_parts_to_empty_a_plate():
    parts = [part(i, box(0, 0, 45, 45)) for i in range(4)]
    plate = square_plate(100)
    engine = Engine(parts, plate, 2.0, 90.0)
    layout = []  # a centred column of two leaves no room on plate 0, so the search has to move them to fit 2 x 2
    for i, (k, dx, dy) in enumerate([(0, 27, 1), (0, 27, 48), (1, 1, 1), (1, 48, 1)]):
        assert engine.place(layout, k, i, 0.0, dx, dy)
    fewer = _quick._attempt(engine, layout, random.Random(0), max_moves=33)
    assert len(fewer) == 1
    result = [Placement(it.part, 0, it.angle, it.dx, it.dy) for it in fewer[0].items]
    assert check(parts, plate, result) == {0}
