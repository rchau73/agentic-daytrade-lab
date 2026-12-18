"""Levels must equal the golden fixture's flip, regime and score, and skip empty strikes.

The golden walls are the old open-interest rule's; the walls by gamma are tested in
`test_gex_walls.py` (#104).
"""

import json
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE, StrikeRow, levels

GOLDEN = json.loads((Path(__file__).parent / "fixtures" / "gex" / "gex_golden.json").read_text())


@pytest.mark.parametrize("name", ["example_a", "example_b_no_flip"])
def test_same_levels_as_the_golden_fixture(name: str) -> None:
    example = GOLDEN[name]
    rows = [
        StrikeRow(s["Strike"], s["CallOI"], s["PutOI"], s["GEXSigned"], s["GEXCall"], s["GEXPut"])
        for s in example["strikes"]
    ]
    snap = example["snapshot"]
    got = levels(rows, example["input"]["spot"])
    assert got.regime == snap["regime"]
    assert got.score == pytest.approx(snap["regime_score"], rel=1e-9)
    if snap["gamma_flip_found"]:
        assert got.flip == pytest.approx(snap["gamma_flip"], abs=1e-6)
    else:
        assert got.flip is None


def test_empty_strike_is_not_a_crossing() -> None:
    rows = [
        StrikeRow(90, 0, 0, 0),
        StrikeRow(100, 10, 10, -5),
        StrikeRow(110, 10, 10, 5),
    ]
    assert levels(rows, 100).flip == pytest.approx(105)


def test_strike_with_zero_gex_but_open_interest_is_a_crossing() -> None:
    rows = [StrikeRow(100, 5, 0, -5), StrikeRow(110, 5, 5, 0), StrikeRow(120, 5, 0, 5)]
    assert levels(rows, 111).flip == 110


def test_flip_nearest_spot_sets_regime() -> None:
    rows = [
        StrikeRow(100, 1, 1, 10),
        StrikeRow(110, 1, 1, -10),  # crossing at 105
        StrikeRow(120, 1, 1, 10),  # crossing at 115
    ]
    above = levels(rows, 116)
    assert above.flip == pytest.approx(115)
    assert above.regime == POSITIVE
    below = levels(rows, 114)
    assert below.flip == pytest.approx(115)
    assert below.regime == NEGATIVE


def test_no_flip_regime_from_sign_of_score() -> None:
    assert levels([StrikeRow(100, 1, 0, 3)], 100).regime == POSITIVE
    assert levels([StrikeRow(100, 1, 0, -3)], 100).regime == NEGATIVE
    zero = levels([StrikeRow(100, 1, 0, 0)], 100)
    assert zero.regime == NEUTRAL
    assert zero.flip is None


def test_golden_example_a_walls_by_gamma() -> None:
    """Spot 100,000: the put wall is the strike below with the most put gamma, the call wall the
    strike above with the most call gamma (#104)."""
    example = GOLDEN["example_a"]
    rows = [
        StrikeRow(s["Strike"], s["CallOI"], s["PutOI"], s["GEXSigned"], s["GEXCall"], s["GEXPut"])
        for s in example["strikes"]
    ]
    got = levels(rows, example["input"]["spot"])
    assert (got.put_wall, got.call_wall) == (99_000, 101_000)


def test_wall_tie_goes_to_lowest_strike() -> None:
    rows = [StrikeRow(110, 5, 0, 1, gex_call=1), StrikeRow(108, 5, 0, 1, gex_call=1)]
    assert levels(rows, 105).call_wall == 108


def test_a_side_with_no_gamma_has_no_wall() -> None:
    got = levels([StrikeRow(110, 5, 0, 1, gex_call=1)], 105)
    assert got.call_wall == 110
    assert got.put_wall is None
