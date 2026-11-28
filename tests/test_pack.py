import sys

import pytest
from shapely.geometry import Point, Polygon, box

from plateful import algos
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


@pytest.mark.parametrize("algo", ["greedy", "rr", "overlap"])
def test_l_shapes_interlock(algo):
    ell = box(0, 0, 60, 60).difference(box(15, 15, 60, 60))
    parts = [part(0, ell), part(1, ell)]
    plate = square_plate(88)  # two 60 mm bounding boxes need >= 122 mm side by side
    assert check(parts, plate, pack(parts, plate, algo=algo, time_budget=0.5)) == {0}


def test_disc_goes_inside_ring():
    ring = Point(0, 0).buffer(40).difference(Point(0, 0).buffer(25))
    disc = Point(200, 200).buffer(15)  # too big for the corner pockets around the ring
    parts = [part(0, ring, "ring"), part(1, disc, "disc")]
    plate = square_plate(90)
    result = pack(parts, plate, time_budget=0.5)
    assert check(parts, plate, result) == {0}
    ring_placed, disc_placed = (placed(p, q) for p, q in zip(parts, sorted(result, key=lambda q: q.key)))
    assert Polygon(ring_placed.interiors[0]).contains(disc_placed)


def test_keepout_respected_and_overflow_spills():
    keepout = box(0, 0, 30, 30)
    plate = square_plate(100, keepout)
    parts = [part(i, box(0, 0, 45, 45)) for i in range(4)]  # 4 fit only if one covers the keep-out corner
    result = pack(parts, plate, time_budget=0.5)
    assert check(parts, plate, result) == {0, 1}
    for p, q in zip(parts, sorted(result, key=lambda q: q.key)):
        assert placed(p, q).distance(keepout) >= 1.0 - 1e-6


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
        pack([part(0, box(0, 0, 120, 30), "huge")], square_plate(100), time_budget=0)


def test_big_pair_shares_plate_at_exact_clearance():
    parts = [part(0, box(3.3, 7.1, 212.3, 216.1)), part(1, box(0, 0, 209, 41))]  # 209 + 2 + 41 + 2 x 1 = 254 mm
    plate = square_plate(256)
    assert check(parts, plate, pack(parts, plate, algo="greedy", time_budget=0)) == {0}


@pytest.mark.parametrize("width", [297.5, 298.0])  # half a cell to spare; flush at 1 mm from both edges
def test_wide_part_fits_usable_width(width):
    parts = [part(0, box(0.13, 0, 0.13 + width, 100))]
    plate = PlateSpec(300, 300, box(0, 0, 300, 300))
    assert check(parts, plate, pack(parts, plate, time_budget=0)) == {0}


def test_row_of_rectangles_ends_near_true_clearance():
    parts = [part(i, box(0, 0, 37.3, 120 + 7 * i)) for i in range(5)]
    plate = square_plate(256)
    result = pack(parts, plate, algo="greedy", time_budget=0)
    check(parts, plate, result)
    shapes = [placed(p, q) for p, q in zip(parts, sorted(result, key=lambda q: q.key))]
    assert min(a.distance(b) for k, a in enumerate(shapes) for b in shapes[k + 1 :]) < 2.2


def test_dropped_in_algorithm_is_found_and_an_invalid_layout_is_refused(tmp_path, monkeypatch):
    # a bad algorithm: lays out the parts properly, then moves the second onto the first
    (tmp_path / "stacker.py").write_text(
        '"""Stacks parts (test only)."""\n'
        "def run(engine, *, time_budget, rng):\n"
        "    layout = engine.greedy()\n"
        "    a, b = (it for p in layout for it in p.items)\n"
        "    b.dx, b.dy, b.angle = a.dx, a.dy, a.angle\n"
        "    return layout\n"
    )
    monkeypatch.setattr(algos, "__path__", [*algos.__path__, str(tmp_path)])
    monkeypatch.delitem(sys.modules, "plateful.algos.stacker", raising=False)
    assert "stacker" in algos.names()
    parts = [part(0, box(0, 0, 10, 10)), part(1, box(0, 0, 10, 10))]
    with pytest.raises(RuntimeError, match="stacker"):
        pack(parts, square_plate(100), algo="stacker", time_budget=0)
    sys.modules.pop("plateful.algos.stacker", None)


def test_place_takes_exact_valid_positions_only():
    engine = Engine([part(0, box(0, 0, 10, 10)), part(1, box(0, 0, 10, 10))], square_plate(100), 2.0, 90.0)
    layout = []
    assert engine.place(layout, 0, 0, 0.0, 1.0, 1.0)  # flush at clearance / 2 from two edges
    assert not engine.place(layout, 0, 1, 0.0, 12.9, 1.0)  # 1.9 mm from part 0
    assert engine.place(layout, 0, 1, 90.0, 23.0, 1.0)  # rotated about the origin: spans x 13..23
    assert not engine.place(layout, 1, 1, 0.0, -1.0, 1.0)  # off a new plate's edge: no plate opened
    assert len(layout) == 1


def test_insert_on_tries_only_the_given_rotations():
    engine = Engine([part(0, box(0, 0, 90, 10))], PlateSpec(50, 100, box(0, 0, 50, 100)), 2.0, 15.0)
    layout = []
    assert not engine.insert_on(layout, 0, 0, angles=[0.0]) and layout == []
    assert engine.insert_on(layout, 0, 0, angles=[90.0]) and layout[0].items[0].angle == 90.0


def test_ga_seed_decodes_to_the_greedy_layout():
    from plateful.algos import ga
    from plateful.pack import Engine

    plate = square_plate(100, box(0, 0, 30, 30))
    parts = [part(i, box(0, 0, 45 - 4 * i, 20 + 5 * i).union(box(0, 0, 10, 40))) for i in range(6)]
    engine = Engine(parts, plate, 2.0, 15.0)
    greedy = engine.greedy()
    assert len(greedy) == 2
    seed, shortlist = ga._seed(engine, greedy)
    assert engine.score(ga._decode(engine, seed, shortlist)) == engine.score(greedy)


def test_nest_composite_keeps_clearance_when_rotated():
    from plateful.algos import nest
    from plateful.pack import Engine

    frame = box(0, 0, 80, 80).difference(box(10, 10, 70, 70))
    parts = [part(0, frame), part(1, box(0, 0, 50, 20)), part(2, box(0, 0, 120, 30))]  # the bar fits no hole
    plate = square_plate(256)
    engine = Engine(parts, plate, 2.0, 15)
    units = nest.nest(engine, deadline=float("inf"))
    host = next(u for u in units if len(u) > 1)
    assert [m[0] for m in host] == [0, 1] and len(units) == 2
    layout = []
    for i, a, x, y in nest.compose(host, 105.0, 140.0, 40.0):  # an off-grid rotation of the whole composite
        assert engine.place(layout, 0, i, a, x, y)
    ps = [Placement(it.part, 0, it.angle, it.dx, it.dy) for it in layout[0].items]
    assert validate(parts[:2], ps, plate, 2.0) == []
    gap = lambda a, b: placed(parts[a.key], a).distance(placed(parts[b.key], b))  # noqa: E731
    in_frame = [Placement(i, 0, a, x, y) for i, a, x, y in host]
    assert abs(gap(*ps) - gap(*in_frame)) < 1e-9 and gap(*ps) >= 2.0 - 1e-6
    assert not engine.place(layout, 0, 2, 0.0, 140.0, 40.0)  # place refuses an overlap and leaves the plate alone
    assert len(layout[0].items) == 2


def test_nest_packs_a_guest_into_its_frame():
    frame = box(0, 0, 80, 80).difference(box(10, 10, 70, 70))
    parts = [part(0, frame), part(1, box(0, 0, 55, 55))]
    plate = square_plate(90)  # no room beside the frame: the guest must go inside
    assert check(parts, plate, pack(parts, plate, algo="nest", time_budget=1)) == {0}


def test_overlap_search_empties_a_plate():
    import random
    import time

    from plateful.algos import overlap
    from plateful.pack import Engine

    parts = [part(i, box(0, 0, 45, 45)) for i in range(4)]
    plate = square_plate(100)
    engine = Engine(parts, plate, 2.0, 90.0)
    layout = []  # a centred column of two leaves no room on plate 0, so the search has to move them to fit 2 x 2
    for i, (k, dx, dy) in enumerate([(0, 27, 1), (0, 27, 48), (1, 1, 1), (1, 48, 1)]):
        assert engine.place(layout, k, i, 0.0, dx, dy)
    fewer = overlap._attempt(engine, layout, time.monotonic() + 10, random.Random(0))
    assert len(fewer) == 1
    result = [Placement(it.part, 0, it.angle, it.dx, it.dy) for it in fewer[0].items]
    assert check(parts, plate, result) == {0}
