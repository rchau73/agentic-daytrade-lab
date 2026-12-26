"""#280 on synthetic data: the monthly's detection, the ratio buckets, the next wall beyond, the
touch outcomes (pass-through, X1/X2), the big wall reached, and the rule's split. No recorded
data."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, POSITIVE
from agentic_daytrade_lab.data.store import CandleStore, WallStore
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


# --------------------------------------------------------------------------- #287: per-minute walls

DAY = datetime(2026, 12, 24, tzinfo=UTC)
SETTLE = datetime(2026, 12, 25, 8, tzinfo=UTC)


def minute_row(at: datetime, expiry: datetime = SETTLE) -> WallRow:
    calls = [wall(1, 50_000, 1_800e6, 2_500), wall(2, 49_000, 500e6, 600)]
    return wall_row(at, calls, [wall(1, 48_000, 300e6, 400)], expiry=expiry)


def test_minute_rows_take_the_last_minute_before_the_open_while_fresh() -> None:
    rows = [minute_row(DAY + timedelta(minutes=m)) for m in (0, 1, 2, 3, 4)]
    starts = [DAY, DAY + FIVE, DAY + 2 * FIVE, DAY + timedelta(hours=1)]
    got = ww.minute_rows(rows, starts, max_age=timedelta(minutes=30))
    assert got[0] is None  # no row before the first minute
    assert got[1] is rows[4]  # 00:04, not 00:05's (none) nor a later one
    assert got[2] is rows[4]  # 6 minutes old: still fresh
    assert got[3] is None  # 56 minutes old: the recorder skipped, stale


def test_minute_rows_drop_a_settled_expiry() -> None:
    # the recorder stalled at 07:35 with the monthly's walls; the 08:00 candle must not use them
    last = minute_row(SETTLE - timedelta(minutes=25))
    got = ww.minute_rows([last], [SETTLE - FIVE, SETTLE])
    assert got == [last, None]


def flat(at: datetime, price: float) -> Candle:
    return Candle(at, FIVE, price, price, price, price, 0.0, 0.0, 0)


def real(at: datetime, price: float) -> Candle:
    return Candle(at, FIVE, price, price + 20, price - 20, price + 5, 1.0, 1.0, 10)


def test_filler_candles_are_dropped_and_patched_from_the_exchange() -> None:
    t = [DAY + i * FIVE for i in range(5)]
    recorder = [real(t[0], 100), flat(t[1], 105), flat(t[2], 105), real(t[4], 120)]  # t[3] missing
    assert ww.is_filler(recorder[1]) and not ww.is_filler(recorder[0])
    # a real candle with no trades but a range is not a filler
    assert not ww.is_filler(Candle(t[0], FIVE, 1, 2, 1, 2, 0.0, 0.0, 0))
    exchange = [real(t[1], 110), real(t[3], 115), real(DAY + 10 * FIVE, 200), real(t[0], 999)]
    out, fillers, patched = ww.patch(recorder, exchange)
    assert (fillers, patched) == (2, 2)
    assert [c.start for c in out] == [t[0], t[1], t[3], t[4]]  # t[2]: neither, a gap
    assert out[0].open == 100  # the recorder's real candle wins over the exchange's
    assert out[1].open == 110
    assert ww.patch([], exchange) == ([], 0, 0)


def test_study_minute_reads_the_recorders_layout(tmp_path: Path) -> None:
    # a rise into the 49,000 call range (48,950-49,050) at 12:00, the 50,000 call beyond it
    start = DAY - timedelta(days=2)
    candles = []
    for i in range(int((timedelta(days=3, hours=6)) / FIVE)):
        at = start + i * FIVE
        p = 48_700.0 if at < DAY + timedelta(hours=12) else 49_200.0
        candles.append(Candle(at, FIVE, p, p + 10, p - 10, p, 1.0, 1.0, 5))
    # the recorder's outage at 11:55: a flat filler; the exchange has the real candle
    k = next(i for i, c in enumerate(candles) if c.start == DAY + timedelta(hours=11, minutes=55))
    candles[k] = flat(candles[k].start, 48_700.0)
    CandleStore(tmp_path).write(ww.PERP, candles)
    walls = WallStore(tmp_path)
    rows = [minute_row(DAY + timedelta(minutes=m)) for m in range(0, 24 * 60, 10)]
    walls.write_day("BTC", DAY.date(), rows)
    patched_candle = Candle(candles[k].start, FIVE, 48_700, 48_720, 48_690, 48_710, 1.0, 0.0, 0)

    def chart(a: datetime, b: datetime) -> list[Candle]:
        assert a <= patched_candle.start < b
        return [patched_candle]

    ms = ww.study_minute(tmp_path, DAY.date(), DAY.date(), chart)
    assert (ms.fillers, ms.patched) == (1, 1)
    assert ms.window == 288 and ms.covered == 288 - 1  # 00:00 has no row before it
    t49 = [t for t in ms.touches if t.wall.strike == 49_000]
    assert len(t49) == 1
    t = t49[0]
    assert t.time == DAY + timedelta(hours=12)
    assert t.expiry == SETTLE and t.days_to_monthly == 0
    assert t.big_side == "call" and t.big is not None and t.big.wall.strike == 50_000
    assert t.toward_big  # the 49,000 range lies between the price and the big wall
    assert t.outcome == ww.PASS  # the touch candle closes at 49,200, above 49,050
    assert ww.window_of(t, SETTLE) == ww.W_DAY


def test_the_rules_case_and_the_windows() -> None:
    row = minute_row(DAY)
    big = ww.big_wall(row)
    assert big is not None and big[0] == "call" and big[1].strike == 50_000
    base = touch(0, 2.0, ww.PASS)
    target = ww.Target(big[1], True, True)
    below = replace(base, big=target, big_side="call")  # the 48,000 call range under 50,000
    assert below.toward_big
    assert not replace(below, side="put").toward_big  # a put range: a reversal goes toward it
    at_big = replace(below, wall=big[1])
    assert not at_big.toward_big  # a reversal at the big wall itself is allowed
    for when, expiry, name in (
        (SETTLE - timedelta(hours=30), SETTLE - timedelta(days=1), ww.W_DAILY),
        (SETTLE - timedelta(hours=20), SETTLE, ww.W_DAY),
        (SETTLE - timedelta(hours=2), SETTLE, ww.W_LAST),
        (SETTLE + timedelta(hours=2), SETTLE + timedelta(days=1), ww.W_AFTER),
    ):
        assert ww.window_of(replace(base, time=when, expiry=expiry), SETTLE) == name
    old = replace(base, time=datetime(2026, 12, 21, 15, tzinfo=UTC))
    assert ww.window_of(old, SETTLE) == "ordinary: Mon 21/12 (UTC day)"


def test_render_monthly_and_its_own_block(tmp_path: Path) -> None:
    big = ww.big_wall(minute_row(DAY))
    assert big is not None
    t = replace(
        touch(0, 2.0, ww.PASS),
        time=SETTLE - timedelta(hours=20),
        expiry=SETTLE,
        big=ww.Target(big[1], True, True),
        big_side="call",
    )
    ms = ww.MinuteStudy([t], [], [], 288, 280, 3, 3)
    text, sidecar = ww.render_monthly(ms, SETTLE, DAY.date(), DAY.date(), [t])
    assert "The three monthly days pooled" in text and "Every touch" in text
    assert sidecar["monthly_24h"]["rule_case"]["n"] == 1
    report = tmp_path / "r.md"
    report.write_text("# r\n\n<!-- weak-walls:start -->\nold\n<!-- weak-walls:end -->\n")
    ww.write_block(report, "new", ww.MONTHLY_MARKS)
    doc = report.read_text()
    assert "old" in doc and "new" in doc and doc.index("old") < doc.index("new")
