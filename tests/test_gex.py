"""GEX per strike must equal optionsBot's Go output (golden fixture), and use the real time left."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.gex import OptionRow, bs_gamma, strike_gex

GOLDEN = json.loads(
    (Path(__file__).parent / "fixtures" / "gex" / "optionsbot_golden.json").read_text()
)
EXAMPLES = ["example_a", "example_b_no_flip"]


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)


def _rows(example: dict) -> tuple[list[OptionRow], datetime]:
    inp = example["input"]
    expiry = _utc(inp["expiry"])
    rows = [
        OptionRow(
            strike=c["strike"],
            expiry=expiry,
            is_call=c["type"] == "call",
            open_interest=c["open_interest"],
            mark_iv=c["mark_iv"],
            spot=inp["spot"],
        )
        for c in inp["chain"]
    ]
    return rows, _utc(inp["now"])


@pytest.mark.parametrize("name", EXAMPLES)
def test_same_numbers_as_optionsbot(name: str) -> None:
    rows, now = _rows(GOLDEN[name])
    got = strike_gex(rows, now)
    want = GOLDEN[name]["strikes"]
    assert [g.strike for g in got] == [w["Strike"] for w in want]
    for g, w in zip(got, want, strict=True):
        assert g.call_oi == pytest.approx(w["CallOI"], rel=1e-9)
        assert g.put_oi == pytest.approx(w["PutOI"], rel=1e-9)
        assert g.gex_call == pytest.approx(w["GEXCall"], rel=1e-9)
        assert g.gex_put == pytest.approx(w["GEXPut"], rel=1e-9)
        assert g.gex_signed == pytest.approx(w["GEXSigned"], rel=1e-9)


def test_story_example_strike_101000() -> None:
    rows, now = _rows(GOLDEN["example_a"])
    row = next(s for s in strike_gex(rows, now) if s.strike == 101_000)
    assert (row.call_oi, row.put_oi) == (600, 40)
    assert row.gex_call == pytest.approx(1_399_297_835.6, rel=1e-6)
    assert row.gex_put == pytest.approx(93_286_522.4, rel=1e-6)
    assert row.gex_signed == pytest.approx(1_306_011_313.2, rel=1e-6)


def test_time_to_expiry_is_real() -> None:
    expiry = datetime(2026, 12, 16, 8, tzinfo=UTC)

    def row() -> list[OptionRow]:
        return [OptionRow(100_000, expiry, True, 100, 0.5, 100_000)]

    six_hours = strike_gex(row(), expiry - timedelta(hours=6))[0].gex_call
    one_hour = strike_gex(row(), expiry - timedelta(hours=1))[0].gex_call
    assert six_hours != one_hour
    assert one_hour > six_hours  # at the money, gamma grows as expiry nears


def test_row_at_or_past_expiry_does_not_fail() -> None:
    expiry = datetime(2026, 12, 16, 8, tzinfo=UTC)
    rows = [OptionRow(100_000, expiry, False, 10, 0.5, 100_000)]
    at = strike_gex(rows, expiry)[0]
    past = strike_gex(rows, expiry + timedelta(hours=1))[0]
    assert at.gex_put == pytest.approx(past.gex_put)  # both use t = 1e-9
    assert at.gex_put > 0


@pytest.mark.parametrize(
    ("spot", "strike", "t", "vol"), [(0, 1, 1, 1), (1, 0, 1, 1), (1, 1, 0, 1), (1, 1, 1, 0)]
)
def test_bs_gamma_degenerate_is_zero(spot: float, strike: float, t: float, vol: float) -> None:
    assert bs_gamma(spot, strike, t, vol) == 0.0
