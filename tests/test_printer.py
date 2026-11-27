from pathlib import Path

import pytest
from shapely.geometry import box

from plateful.printer import plate_from_settings, plate_from_toml
from plateful.threemf import load

FIXTURES = Path(__file__).parent / "fixtures"


def test_x1c_plate_minus_keep_out():
    expected = box(0, 0, 256, 256).difference(box(0, 0, 18, 28))
    for spec in (plate_from_settings(load(FIXTURES / "x1c.3mf").settings), plate_from_toml("x1c")):
        assert (spec.width, spec.depth) == (256, 256)
        assert spec.usable.symmetric_difference(expected).area == pytest.approx(0)


def test_h2d_nozzle_reach():
    settings = load(FIXTURES / "h2d.3mf").settings
    for nozzle, (x0, x1) in {"both": (25, 325), "left": (0, 325), "right": (25, 350)}.items():
        for spec in (plate_from_settings(settings, nozzle), plate_from_toml("h2d", nozzle)):
            assert (spec.width, spec.depth) == (350, 320)
            assert spec.usable.bounds == (x0, 0, x1, 320)
            assert spec.usable.area == (x1 - x0) * 320
