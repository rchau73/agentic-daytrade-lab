"""Levels must equal optionsBot's snapshot (golden fixture) and skip empty strikes."""

import json
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE, StrikeRow, levels

GOLDEN = json.loads(
    (Path(__file__).parent / "fixtures" / "gex" / "optionsbot_golden.json").read_text()
)


@pytest.mark.parametrize("name", ["example_a", "example_b_no_flip"])
def test_same_levels_as_optionsbot(name: str) -> None:
    example = GOLDEN[name]
    rows = [
        StrikeRow(s["Strike"], s["CallOI"], s["PutOI"], s["GEXSigned"]) for s in example["strikes"]
    ]
    snap = example["snapshot"]
    got = levels(rows, example["input"]["spot"])
    assert got.call_wall == snap["call_wall"]
    assert got.put_wall == snap["put_wall"]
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


def test_wall_tie_goes_to_lowest_strike() -> None:
    rows = [StrikeRow(110, 5, 0, 1), StrikeRow(100, 5, 0, 1)]
    got = levels(rows, 105)
    assert got.call_wall == 100
    assert got.put_wall == 100
