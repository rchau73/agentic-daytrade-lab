"""#198: walls rebuilt from the copied hourly chains with the live recorder's code, checked by
hand; a row is never read before its snapshot; repricing reads no later chain."""

import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.chain_history import SCHEMA, parse_day
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.store import WallStore
from agentic_daytrade_lab.research import walls_history as wh

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "recorded_chain_sample.csv"
SNAP = datetime(2026, 12, 17, 0, 0, 12, tzinfo=UTC)
EXPIRY = datetime(2026, 12, 18, 8, tzinfo=UTC)
LATER = datetime(2026, 12, 25, 8, tzinfo=UTC)


def gamma_by_hand(spot: float, strike: float, hours: float, iv: float) -> float:
    """Black-Scholes gamma written out again, independently of `data.gex`."""
    t = hours / 24 / 365
    d1 = (math.log(spot / strike) + iv * iv * t / 2) / (iv * math.sqrt(t))
    return math.exp(-d1 * d1 / 2) / math.sqrt(2 * math.pi) / (spot * iv * math.sqrt(t))


def option(strike: float, kind: str, oi: float, iv: float, spot: float = 45_000.0,
           expiry: datetime = EXPIRY, at: datetime = SNAP) -> dict[str, Any]:  # fmt: skip
    day = expiry.strftime("%-d%b%y").upper()
    return {
        "time": at,
        "instrument": f"BTC-{day}-{strike:.0f}-{kind}",
        "underlying_price": spot,
        "expiry": expiry,
        "iv": iv,
        "open_interest": oi,
    }


HAND_CHAIN = [
    option(46_000, "C", 100, 0.50),
    option(47_000, "C", 400, 0.55),
    option(45_500, "C", 50, 0.50),
    option(44_000, "P", 300, 0.52),
    option(43_000, "P", 150, 0.60),
    option(44_500, "P", 20, 0.50),
    option(46_000, "C", 9_999, 0.50, expiry=LATER),  # a later expiry: not 0DTE, ignored
    option(44_000, "P", 1_000, None),  # type: ignore[arg-type]  # no IV: left out
]


def test_an_hour_rebuilt_matches_the_gex_worked_out_by_hand() -> None:
    row = wh.rebuild_snapshot("BTC", SNAP, HAND_CHAIN)
    hours = (EXPIRY - SNAP).total_seconds() / 3600
    spot = 45_000.0

    def gex(strike: float, oi: float, iv: float) -> float:
        return gamma_by_hand(spot, strike, hours, iv) * oi * spot * spot

    calls = {46_000: gex(46_000, 100, 0.50), 47_000: gex(47_000, 400, 0.55),
             45_500: gex(45_500, 50, 0.50)}  # fmt: skip
    puts = {44_000: gex(44_000, 300, 0.52), 43_000: gex(43_000, 150, 0.60),
            44_500: gex(44_500, 20, 0.50)}  # fmt: skip
    want_calls = sorted(calls, key=lambda k: -calls[k])
    want_puts = sorted(puts, key=lambda k: -puts[k])
    top_c, top_p = calls[want_calls[0]], puts[want_puts[0]]
    want_calls = [k for k in want_calls if calls[k] >= 0.25 * top_c]  # ranks 2-3: >= 25 %
    want_puts = [k for k in want_puts if puts[k] >= 0.25 * top_p]
    assert [w.strike for w in row.call_walls] == want_calls
    assert [w.strike for w in row.put_walls] == want_puts
    for w in row.call_walls:
        assert w.gex == pytest.approx(calls[int(w.strike)], rel=1e-9)
    for w in row.put_walls:
        assert w.gex == pytest.approx(puts[int(w.strike)], rel=1e-9)
    # 2026-12-17 is a Thursday: a normal day, ± 0.20 %
    assert (row.day_type, row.half_width_pct) == ("normal", 0.20)
    top = row.call_walls[0]
    assert (top.low, top.high) == pytest.approx((top.strike * 0.998, top.strike * 1.002))
    # the signed exposure is positive above 45,000 and negative below: the flip sits between
    # 44,500 and 45,500 and the spot is above it
    assert row.flip is not None and 44_500 < row.flip < 45_500
    assert row.regime == (POSITIVE if spot > row.flip else NEGATIVE)
    assert row.expiry == EXPIRY and row.time == SNAP and row.spot == spot


def test_the_recorded_fixture_day_file_rebuilds() -> None:
    rows = parse_day(FIXTURE.read_text())
    walls = wh.rebuild_day(rows, "BTC")
    assert len(walls) == 1
    row = walls[0]
    assert row.time == SNAP and row.expiry == EXPIRY
    # spot = the last kept row's underlying (as the live chain); one put strike below it
    assert row.spot == pytest.approx(43_963.7)
    assert [w.strike for w in row.put_walls] == [43_500.0]
    hours = (EXPIRY - SNAP).total_seconds() / 3600
    want = gamma_by_hand(43_963.7, 43_500, hours, 0.7529) * 139.9 * 43_963.7**2
    assert row.put_walls[0].gex == pytest.approx(want, rel=1e-9)
    assert row.call_walls == []  # the only call is below the spot, with no open interest


def test_the_payload_is_deribits_shape() -> None:
    payload = wh.book_summary(HAND_CHAIN[:1])
    assert payload == {
        "result": [
            {
                "instrument_name": "BTC-18DEC26-46000-C",
                "open_interest": 100.0,
                "mark_iv": 50.0,  # percent, as Deribit sends it
                "underlying_price": 45_000.0,
            }
        ]
    }
    assert len(wh.book_summary(HAND_CHAIN)["result"]) == len(HAND_CHAIN) - 1  # no IV: left out


def test_no_row_is_read_before_its_snapshot() -> None:
    first = wh.rebuild_snapshot("BTC", SNAP, HAND_CHAIN)
    second_at = SNAP + timedelta(hours=1)
    second = wh.rebuild_snapshot("BTC", second_at, [{**r, "time": second_at} for r in HAND_CHAIN])
    at = wh.WallsAt([second, first])
    assert at.at(SNAP - timedelta(seconds=1)) is None
    assert at.at(SNAP) is first
    assert at.at(second_at - timedelta(seconds=1)) is first
    assert at.at(second_at) is second
    for minute in range(0, 180, 5):
        now = SNAP + timedelta(minutes=minute)
        got = at.at(now)
        assert got is None or got.time <= now
    assert at.fresh(first, SNAP + timedelta(minutes=90))
    assert not at.fresh(first, SNAP + timedelta(minutes=91))


def test_repricing_reads_the_chain_at_the_price_given_and_never_before_it() -> None:
    chain = wh.chains(HAND_CHAIN)[0]
    assert chain.expiry == EXPIRY and len(chain.rows) == 6  # the 0DTE expiry only
    same = wh.reprice(chain, SNAP, chain.underlying)
    assert same == wh.rebuild_snapshot("BTC", SNAP, HAND_CHAIN)
    later = SNAP + timedelta(minutes=35)
    up = wh.reprice(chain, later, 46_600.0)
    assert up.time == later and up.spot == 46_600.0
    # 46,000 is below the new price: no longer a call wall, and 47,000 still is
    assert 46_000 not in [w.strike for w in up.call_walls]
    assert [w.strike for w in up.call_walls] == [47_000]
    with pytest.raises(ValueError):
        wh.reprice(chain, SNAP - timedelta(seconds=1), 45_000.0)


def test_shifted_moves_every_price() -> None:
    row = wh.rebuild_snapshot("BTC", SNAP, HAND_CHAIN)
    moved = wh.shifted(row, 60.0)
    assert moved.spot == pytest.approx(row.spot + 60)  # type: ignore[operator]
    assert moved.flip == pytest.approx(row.flip + 60)  # type: ignore[operator]
    for a, b in zip(row.call_walls + row.put_walls, moved.call_walls + moved.put_walls,
                    strict=True):  # fmt: skip
        assert (b.strike, b.low, b.high) == pytest.approx((a.strike + 60, a.low + 60, a.high + 60))
        assert b.gex == a.gex and b.rank == a.rank


def test_rebuild_writes_the_live_schema(tmp_path: Path) -> None:
    rows = parse_day(FIXTURE.read_text())
    path = wh.chain_path(tmp_path, "BTC", SNAP.date())
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), path)
    summary = wh.rebuild(tmp_path, "BTC")
    assert (summary.days, summary.rows, summary.no_chain) == (1, 1, 0)
    back = WallStore(tmp_path).read("BTC", SNAP.date(), wh.HOURLY)
    assert back == wh.load(tmp_path, "BTC")
    assert back[0].time == SNAP and [w.strike for w in back[0].put_walls] == [43_500.0]
