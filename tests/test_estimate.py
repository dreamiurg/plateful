from dataclasses import replace
from pathlib import Path

from plateful.estimate import model_seconds
from plateful.threemf import load

X1C = Path(__file__).parent / "fixtures" / "x1c.3mf"
BAMBU_S = 926  # Bambu Studio 02.09.01.70's "model printing time" for the fixture's parts, packed on one plate


def test_estimate_is_near_bambu_and_none_with_supports():
    project = load(X1C)
    assert abs(model_seconds(project) - BAMBU_S) < 0.3 * BAMBU_S
    assert model_seconds(replace(project, settings={**project.settings, "enable_support": "1"})) is None
