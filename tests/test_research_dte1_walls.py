"""The 1DTE walls study (the owner, 2026-12-31): the chain cut to the live 0DTE expiry + 1 day,
the walls compared snapshot by snapshot, and the pre-registered decision rule."""

from datetime import UTC, datetime
from typing import Any

import pytest

from agentic_daytrade_lab.research import dte1_walls as d1
from agentic_daytrade_lab.research import walls_history as wh
from agentic_daytrade_lab.research.range_width import Paired

E18 = datetime(2026, 12, 18, 8, tzinfo=UTC)
E19 = datetime(2026, 12, 19, 8, tzinfo=UTC)
E20 = datetime(2026, 12, 20, 8, tzinfo=UTC)


def option(strike: float, kind: str, oi: float, expiry: datetime, at: datetime) -> dict[str, Any]:
    day = expiry.strftime("%-d%b%y").upper()
    return {
        "time": at,
        "instrument": f"BTC-{day}-{strike:.0f}-{kind}",
        "underlying_price": 45_000.0,
        "expiry": expiry,
        "iv": 0.5,
        "open_interest": oi,
    }


def chain_rows(at: datetime, expiries: list[datetime]) -> list[dict[str, Any]]:
    rows = []
    for i, e in enumerate(expiries):
        rows += [
            option(46_000 + 500 * i, "C", 100, e, at),
            option(44_000 - 500 * i, "P", 100, e, at),
        ]
    return rows


@pytest.mark.parametrize(
    ("at", "want"),
    [
        (datetime(2026, 12, 17, 3, tzinfo=UTC), datetime(2026, 12, 17, 8, tzinfo=UTC)),
        (datetime(2026, 12, 17, 8, tzinfo=UTC), E18),  # at 08:00 that expiry has passed
        (datetime(2026, 12, 17, 15, tzinfo=UTC), E18),
    ],
)
def test_next_expiry_is_the_live_0dte(at: datetime, want: datetime) -> None:
    assert wh.next_expiry(at) == want


def test_dte1_takes_the_live_0dte_plus_one_day_after_08_utc() -> None:
    at = datetime(2026, 12, 17, 15, tzinfo=UTC)  # live 0DTE: 18 Dec; 1DTE: 19 Dec
    rows = chain_rows(at, [E18, E19, E20])
    [c0] = wh.chains(rows)
    [c1] = wh.chains(rows, dte=1)
    assert (c0.expiry, c1.expiry) == (E18, E19)
    assert {r["instrument_name"].split("-")[1] for r in c1.rows} == {"19DEC26"}


def test_before_08_utc_dte1_is_the_chain_base_already_reads() -> None:
    """No same-day expiry in the copied data: at 03:00 BASE's nearest is already tomorrow's."""
    at = datetime(2026, 12, 17, 3, tzinfo=UTC)
    rows = chain_rows(at, [E18, E19])
    [c0] = wh.chains(rows)
    [c1] = wh.chains(rows, dte=1)
    assert c0.expiry == c1.expiry == E18


def test_a_snapshot_without_the_1dte_expiry_is_skipped() -> None:
    at = datetime(2026, 12, 17, 15, tzinfo=UTC)
    assert wh.chains(chain_rows(at, [E18, E20]), dte=1) == []  # no 19 Dec: missing, not filled


def test_only_0_and_1_dte() -> None:
    with pytest.raises(ValueError, match="dte"):
        wh.chains([], dte=2)


def test_wall_pairs_compare_the_same_snapshots() -> None:
    at = datetime(2026, 12, 17, 15, tzinfo=UTC)
    rows = chain_rows(at, [E18, E19])
    pairs = d1.wall_pairs(wh.chains(rows), wh.chains(rows, dte=1))
    [p] = pairs
    assert (p.call0, p.call1, p.put0, p.put1) == (46_000, 46_500, 44_000, 43_500)
    assert (p.hours0, p.hours1) == (17, 41)
    w = d1.wall_figures(pairs)
    assert w["same_call"] == 0 and w["same_put"] == 0
    assert w["call_gap_pct"] == pytest.approx(500 / 45_000 * 100)
    split = d1.wall_split(pairs)
    assert (
        split["before 08:00 UTC"]["snapshots"] == 0 and split["08:00-24:00 UTC"]["snapshots"] == 1
    )


def paired(bp: float | None, ci: tuple[float, float] | None, n: int = 40) -> Paired:
    return Paired(bp, ci, None, None, n)


def test_the_decision_rule() -> None:
    win, also = paired(2.0, (0.5, 3.5)), paired(1.0, (-1.0, 3.0))
    assert d1.verdict(win, also) == "CHALLENGER IN PAPER"
    assert d1.verdict(win, paired(-1.0, (-3.0, 1.0))).startswith("ITERATE: in sample")
    assert d1.verdict(paired(2.0, (-0.5, 3.5)), also).startswith("ITERATE: better")
    assert d1.verdict(paired(2.0, (0.5, 3.5), n=12), also).startswith("ITERATE: 12 trades")
    assert d1.verdict(paired(-2.0, (-3.0, -1.0)), also) == "REJECT"
