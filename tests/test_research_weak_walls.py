"""#280 on synthetic data: the monthly's detection, the ratio buckets, the next wall beyond, the
touch outcomes (pass-through, X1/X2), the big wall reached, and the rule's split. No recorded
data."""

from datetime import UTC, date, datetime, timedelta

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import weak_walls as ww
from agentic_daytrade_lab.research.wall_magnet import WallAt

FIVE = timedelta(minutes=5)
T0 = datetime(2026, 11, 10, tzinfo=UTC)
EXPIRY = datetime(2026, 11, 11, 8, tzinfo=UTC)


# --------------------------------------------------------------------------- the monthly


@pytest.mark.parametrize(
    ("year", "month", "friday"),
    [
        (2026, 10, date(2026, 10, 30)),
        (2026, 11, date(2026, 11, 27)),
        (2026, 12, date(2026, 12, 25)),
        (2027, 1, date(2027, 1, 29)),
        (2027, 7, date(2027, 7, 30)),  # the month ends on a Saturday
        (2026, 7, date(2026, 7, 31)),  # the month ends on the Friday itself
    ],
)
def test_last_friday(year: int, month: int, friday: date) -> None:
    assert ww.last_friday(year, month) == friday
    assert friday.weekday() == 4


def test_the_monthly_is_the_last_friday_not_the_calendars_last_expiry() -> None:
    # 2026-12-24: the dailies 26-28/12 are listed after it, but the monthly is 25/12
    at = datetime(2026, 12, 24, 12, tzinfo=UTC)
    assert ww.monthly_after(at) == datetime(2026, 12, 25, 8, tzinfo=UTC)
    # after 25/12 08:00 the next monthly is 29/01/2027
    assert ww.monthly_after(datetime(2026, 12, 25, 8, tzinfo=UTC)) == datetime(
        2027, 1, 29, 8, tzinfo=UTC
    )
    assert ww.monthly_after(datetime(2026, 10, 30, 7, 59, tzinfo=UTC)).date() == date(2026, 10, 30)


def test_expiry_kinds_on_synthetic_expiries() -> None:
    at8 = lambda y, m, d: datetime(y, m, d, 8, tzinfo=UTC)  # noqa: E731
    assert ww.expiry_kind(at8(2026, 10, 30)) == "monthly"
    assert ww.expiry_kind(at8(2026, 11, 27)) == "monthly"
    assert ww.expiry_kind(at8(2026, 11, 20)) == "weekly"  # a Friday, not the last
    assert ww.expiry_kind(at8(2026, 12, 26)) == "daily"  # a daily listed after the monthly
    assert ww.expiry_kind(at8(2026, 12, 28)) == "daily"
    assert ww.days_to_monthly(at8(2026, 11, 27)) == 0
    assert ww.days_to_monthly(at8(2026, 11, 26)) == 1
    assert ww.days_to_monthly(at8(2026, 11, 28)) == 27  # the next one: 25/12
    assert [ww.dte_bucket(n) for n in (0, 1, 2, 3, 7, 8)] == [
        "0 (expiry day)",
        "1-2",
        "1-2",
        "3-7",
        "3-7",
        "8+",
    ]


def test_oi_multiple_uses_the_monthly_and_the_median_daily() -> None:
    at = datetime(2026, 11, 24, 12, tzinfo=UTC)
    oi = {
        datetime(2026, 11, 25, 8, tzinfo=UTC): 1_000.0,  # daily
        datetime(2026, 11, 26, 8, tzinfo=UTC): 3_000.0,  # daily
        datetime(2026, 11, 27, 8, tzinfo=UTC): 100_000.0,  # the monthly
        datetime(2026, 12, 4, 8, tzinfo=UTC): 50_000.0,  # a weekly: not a daily
    }
    row = wall_row(T0, [], [])
    out = ww.oi_multiple(ww.Monthly([at], [row], [oi]))
    assert out[0]["monthly"] == "2026-11-27"
    assert out[0]["multiple_all"] == pytest.approx(50.0)  # 100,000 / median(1,000, 3,000)
    assert out[0]["multiple_2-7"] == pytest.approx(50.0)


# --------------------------------------------------------------------------- the buckets


@pytest.mark.parametrize(
    ("ratio", "bucket"),
    [
        (None, "none"),
        (0.4, "< 1"),
        (1.0, "1-2"),
        (1.99, "1-2"),
        (2.0, "2-5"),
        (5.0, "2-5"),
        (5.01, "> 5"),
        (10.2, "> 5"),
    ],
)
def test_ratio_buckets(ratio: float | None, bucket: str) -> None:
    assert ww.ratio_bucket(ratio) == bucket


def wall(rank: int, strike: float, gex: float, oi: float, half: float = 50.0) -> RankedWall:
    return RankedWall(rank, strike, strike - half, strike + half, gex=gex, oi=oi)


def wall_row(
    at: datetime,
    calls: list[RankedWall],
    puts: list[RankedWall],
    regime: str = POSITIVE,
    expiry: datetime = EXPIRY,
) -> WallRow:
    return WallRow(
        time=at,
        asset="BTC",
        spot=47_000.0,
        expiry=expiry,
        call_wall=calls[0].strike if calls else None,
        put_wall=puts[0].strike if puts else None,
        call_low=None,
        call_high=None,
        put_low=None,
        put_high=None,
        flip=None,
        regime=regime,
        score=None,
        call_walls=calls,
        put_walls=puts,
    )


def test_the_next_wall_beyond_is_in_the_pass_through_direction_and_the_ratios() -> None:
    # the owner's 24/12: Call 1 at 48,000 (GEX 181M) and Call 2 at 50,000 (GEX 1,849M) above
    calls = [
        wall(1, 48_000, 181e6, 1_228),
        wall(2, 50_000, 1_849e6, 2_506),
        wall(3, 47_500, 90e6, 300),
    ]
    puts = [wall(1, 46_000, 500e6, 900), wall(2, 45_000, 1_000e6, 3_600)]
    rows = [wall_row(T0, calls, puts)] * 4
    # a candle touches the 48,000 range (47,950-48,050) from below, then closes above its top
    candles = [
        Candle(T0, FIVE, 47_800, 47_900, 47_790, 47_850, 1, 1, 1),
        Candle(T0 + FIVE, FIVE, 47_850, 48_000, 47_840, 47_990, 1, 1, 1),
        Candle(T0 + 2 * FIVE, FIVE, 47_990, 48_100, 47_980, 48_080, 1, 1, 1),
        Candle(T0 + 3 * FIVE, FIVE, 48_080, 48_120, 48_060, 48_100, 1, 1, 1),
    ]
    found = ww.touches(candles, rows, [None] * 4, [None] * 4)
    t48 = [t for t in found if t.wall.strike == 48_000]
    assert len(t48) == 1
    t = t48[0]
    assert t.next is not None and t.next.wall.strike == 50_000  # not 47,500, which is inside
    assert t.gex_ratio == pytest.approx(1_849 / 181)
    assert t.oi_ratio == pytest.approx(2_506 / 1_228)
    assert ww.ratio_bucket(t.gex_ratio) == "> 5"
    assert ww.ratio_bucket(t.oi_ratio) == "2-5"
    assert t.outcome == ww.PASS
    assert t.next.in_4h is None  # not reached, and the candles end before 4 h: unknown
    # a put range's next wall is below it
    put_walls = ww.side_walls(rows[0], "put")
    p46 = next(w for w in put_walls if w.strike == 46_000)
    nxt = ww.beyond(put_walls, p46, "put")
    assert nxt is not None and nxt.strike == 45_000
    assert ww.beyond(put_walls, nxt, "put") is None  # the last one: bucket "none"


# --------------------------------------------------------------------------- the outcomes


def at(strike: float) -> WallAt:
    return WallAt(1, strike, strike - 50, strike + 50, 100.0, None, 1e6)


def series(closes: list[tuple[float, float, float]]) -> list[Candle]:
    """(high, low, close) per 5-minute candle, from T0."""
    out = []
    prev = closes[0][2]
    for i, (h, low, c) in enumerate(closes):
        out.append(Candle(T0 + i * FIVE, FIVE, prev, h, low, c, 1, 1, 1))
        prev = c
    return out


def test_a_reversal_to_x1_and_x2_beyond_the_range_counts_before_a_pass_through() -> None:
    w = at(48_000)  # 47,950-48,050
    candles = series([
        (47_900, 47_800, 47_880),
        (47_960, 47_870, 47_940),  # the touch: high 47,960 ≥ 47,950
        (47_945, 47_890, 47_900),  # reaches X1 = 47,900 (below 47,950 and below the close)
        (47_905, 47_840, 47_850),  # reaches X2 = 47,850
        (48_200, 47_850, 48_150),  # a pass-through after: too late
    ])  # fmt: skip
    ema = [47_900.0] * 5
    sma = [47_850.0] * 5
    outcome, x1, x2, _ = ww.resolve(candles, 1, "call", w, ema, sma)
    assert (outcome, x1, x2) == (ww.REVERSAL, True, True)


def test_an_x1_inside_the_range_is_no_target_and_the_pass_through_wins() -> None:
    w = at(48_000)
    candles = series([
        (47_900, 47_800, 47_880),
        (47_960, 47_870, 47_940),
        (47_990, 47_955, 47_980),  # inside the range
        (48_200, 47_970, 48_150),  # a close above 48,050: pass-through
    ])  # fmt: skip
    ema = [47_960.0] * 4  # inside the range (#246): never a target
    sma = [47_700.0] * 4  # never reached
    outcome, x1, x2, j = ww.resolve(candles, 1, "call", w, ema, sma)
    assert (outcome, x1, x2, j) == (ww.PASS, False, False, 3)


def test_a_close_beyond_on_the_touch_candle_is_a_pass_through_and_puts_mirror() -> None:
    w = at(46_000)  # 45,950-46,050
    candles = series([(46_200, 46_100, 46_150), (46_160, 45_900, 45_920)])
    outcome, *_ = ww.resolve(candles, 1, "put", w, [46_300.0] * 2, [46_400.0] * 2)
    assert outcome == ww.PASS


def test_neither_within_four_hours_is_unresolved() -> None:
    w = at(48_000)
    flat = [(47_960, 47_930, 47_945)] * 60  # 5 h, inside or below the range, never past
    candles = series([(47_900, 47_800, 47_880), *flat])
    outcome, x1, x2, j = ww.resolve(candles, 1, "call", w, [47_000.0] * 61, [46_900.0] * 61)
    assert (outcome, x1, x2) == (ww.UNRESOLVED, False, False)
    assert candles[j].start < candles[1].start + ww.HORIZON


def test_the_big_wall_reached_in_four_hours_and_by_expiry() -> None:
    big = at(50_000)  # near border 49,950
    rising = [(47_900 + 50 * i, 47_800 + 50 * i, 47_880 + 50 * i) for i in range(60)]
    candles = series(rising)
    # 49,950 is reached when 47,900 + 50 i ≥ 49,950: i = 41 (3 h 25 after the start)
    assert ww.reached(candles, 0, "call", big, T0 + ww.HORIZON) is True
    assert ww.reached(candles, 0, "call", big, T0 + timedelta(hours=3)) is False
    # past the data's end without reaching it: unknown, not "no"
    assert ww.reached(candles, 0, "call", at(60_000), T0 + timedelta(days=3)) is None


# --------------------------------------------------------------------------- the rule's split


def touch(day: int, ratio: float, outcome: str) -> ww.Touch:
    t = T0 + timedelta(days=day)
    first = WallAt(1, 48_000, 47_950, 48_050, 100.0, None, 1e6)
    nxt = WallAt(2, 50_000, 49_950, 50_050, 100.0 * ratio, None, 1e6 * ratio)
    return ww.Touch(
        time=t,
        side="call",
        wall=first,
        next=ww.Target(nxt, False, False),
        regime=NEGATIVE,
        expiry=t + timedelta(hours=8),
        outcome=outcome,
        x1=outcome == ww.REVERSAL,
        x2=False,
    )


def test_split_at_k_and_auc_on_a_planted_effect() -> None:
    # ratio ≥ 3: 80 % pass-throughs; below: 20 %; 10 days
    ts = []
    for d in range(10):
        ts += [touch(d, 4.0, ww.PASS)] * 4 + [touch(d, 4.0, ww.REVERSAL)]
        ts += [touch(d, 1.2, ww.PASS)] + [touch(d, 1.2, ww.REVERSAL)] * 4
    s = ww.split(ts, "GEX", 3.0)
    assert (s.hi.k, s.hi.n, s.lo.k, s.lo.n) == (40, 50, 10, 50)
    assert s.diff == pytest.approx(0.6)
    assert s.ci is not None and s.ci[0] > 0.3
    assert s.lost_x1 == 10  # the reversals the rule would have skipped
    a = ww.ratio_auc(ts, "OI")
    assert a.value == pytest.approx(0.8)  # (40 x 40 + ties (400 + 400) / 2) / 2,500
    assert ww.auc([1.0, 2.0, 3.0], [False, False, True]) == pytest.approx(1.0)
    assert ww.auc([1.0, 1.0], [False, True]) == pytest.approx(0.5)


def test_render_flags_small_samples_and_writes_both_ratios() -> None:
    ts = [touch(d, 4.0, ww.PASS) for d in range(5)]
    text, sidecar = ww.render(ts, ww.Monthly([], [], []), date(2026, 11, 10), date(2026, 11, 15), 0)
    assert "⚠ small" in text
    assert "By the GEX ratio" in text and "By the OI ratio" in text
    assert sidecar["touches"] == 5
