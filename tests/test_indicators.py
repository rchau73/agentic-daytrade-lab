"""Story #25: EMA 9, SMA 20, session VWAP, RSI 14 and swings on 5 m, 15 m and 1 h.
Story #85: the VWAP sigma bands.
Story #108: ATR 14, the exits' measure of "close" levels and of an impulsive candle.

Offline: a recorded day of BTC-PERPETUAL 5-minute candles (Deribit's chart, 2026-12-15 22:00 to
2026-12-16 23:55 UTC) checked against pandas, and small hand-computed cases.
"""

import csv
import itertools
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest

from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.indicators import (
    Swing,
    SwingKind,
    atr,
    by_timeframe,
    ema,
    known_swings,
    rsi,
    sma,
    swings,
    typical_price,
    vwap,
    vwap_sd,
)

M5 = timedelta(minutes=5)
M15 = timedelta(minutes=15)
H1 = timedelta(hours=1)
DAY = Path(__file__).parent / "fixtures" / "btc_perpetual_5m_2026-12-16.csv"
TEN = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
TOLERANCE = 1e-6


def recorded_day() -> list[Candle]:
    with DAY.open() as f:
        return [
            Candle(
                datetime.fromisoformat(row["start"]),
                M5,
                float(row["open"]),
                float(row["high"]),
                float(row["low"]),
                float(row["close"]),
                float(row["volume"]),
                0.0,
                0,
            )
            for row in csv.DictReader(f)
        ]


def candle(start: datetime, high: float, low: float, close: float, volume: float = 1.0) -> Candle:
    return Candle(start, M5, close, high, low, close, volume, 0.0, 1)


def flat(minutes: int, price: float, volume: float = 1.0, start: datetime = TEN) -> Candle:
    return candle(start + timedelta(minutes=minutes), price, price, price, volume)


def assert_matches(ours: list[float | None], reference: pd.Series) -> None:
    assert len(ours) == len(reference)
    for i, (a, b) in enumerate(zip(ours, reference, strict=True)):
        if math.isnan(b):
            assert a is None, f"index {i}: {a} during the warm-up"
        else:
            assert a is not None and abs(a - b) < TOLERANCE, f"index {i}: {a} vs {b}"


# --- reference implementations (pandas) ---------------------------------------------------


def seeded_ewm(values: pd.Series, seed_at: int, alpha: float) -> pd.Series:
    """pandas `ewm` seeded with the mean of the first values (TA-Lib's convention)."""
    x = values.copy()
    x.iloc[seed_at] = values.iloc[: seed_at + 1].mean()
    x.iloc[:seed_at] = math.nan
    return x.ewm(alpha=alpha, adjust=False, ignore_na=True).mean()


def reference_rsi(closes: pd.Series, period: int) -> pd.Series:
    change = closes.diff()
    gain = seeded_ewm(change.clip(lower=0).iloc[1:], period - 1, 1 / period)
    loss = seeded_ewm((-change).clip(lower=0).iloc[1:], period - 1, 1 / period)
    out = 100 - 100 / (1 + gain / loss)
    return pd.concat([pd.Series([math.nan]), out]).reset_index(drop=True)


def reference_vwap(candles: list[Candle]) -> pd.Series:
    frame = pd.DataFrame(
        {
            "day": [c.start.date() for c in candles],
            "pv": [typical_price(c) * c.volume for c in candles],
            "v": [c.volume for c in candles],
        }
    )
    grouped = frame.groupby("day")
    return grouped["pv"].cumsum() / grouped["v"].cumsum()


def reference_vwap_sd(candles: list[Candle]) -> pd.Series:
    """Σ v (tp - vwap)² / Σ v per UTC day, written the slow, obvious way."""
    out = []
    for i, c in enumerate(candles):
        day = [d for d in candles[: i + 1] if d.start.date() == c.start.date()]
        volume = sum(d.volume for d in day)
        center = sum(typical_price(d) * d.volume for d in day) / volume
        out.append(
            math.sqrt(sum(d.volume * (typical_price(d) - center) ** 2 for d in day) / volume)
        )
    return pd.Series(out)


# --- values match a reference ----------------------------------------------------------------


def test_the_recorded_day_is_whole_and_crosses_midnight() -> None:
    candles = recorded_day()
    assert len(candles) == 24 * 12 + 24
    assert all(b.start == a.end for a, b in itertools.pairwise(candles))
    assert all(c.volume > 0 for c in candles)


def test_sma_20_matches_pandas() -> None:
    closes = [c.close for c in recorded_day()]
    assert_matches(sma(closes, 20), pd.Series(closes).rolling(20).mean())


def test_ema_9_matches_pandas() -> None:
    closes = [c.close for c in recorded_day()]
    assert_matches(ema(closes, 9), seeded_ewm(pd.Series(closes), 8, 2 / 10))


def test_rsi_14_matches_pandas_with_wilder_smoothing() -> None:
    closes = [c.close for c in recorded_day()]
    assert_matches(rsi(closes, 14), reference_rsi(pd.Series(closes), 14))


def reference_atr(candles: list[Candle], period: int) -> pd.Series:
    """TA-Lib's ATR: true ranges from the 2nd candle, seeded with their mean, Wilder-smoothed."""
    frame = pd.DataFrame({"h": [c.high for c in candles], "l": [c.low for c in candles]})
    prev = pd.Series([c.close for c in candles]).shift()
    tr = pd.concat([frame.h - frame.l, (frame.h - prev).abs(), (frame.l - prev).abs()], axis=1)
    out = seeded_ewm(tr.max(axis=1).iloc[1:], period - 1, 1 / period)
    return pd.concat([pd.Series([math.nan]), out]).reset_index(drop=True)


def test_atr_14_matches_pandas_with_wilder_smoothing() -> None:
    candles = recorded_day()
    assert_matches(atr(candles, 14), reference_atr(candles, 14))


def test_atr_by_hand() -> None:
    # True ranges after the first candle: 4 (a gap from 100 up to a 104 high), then 2 → mean 3.
    # Next: range 6 → Wilder (3 * 1 + 6) / 2 = 4.5.
    candles = [
        candle(TEN, 101, 99, 100),
        candle(TEN + M5, 104, 102, 103),
        candle(TEN + 2 * M5, 104, 102, 103),
        candle(TEN + 3 * M5, 106, 100, 101),
    ]
    assert atr(candles, 2) == [None, None, 3, 4.5]
    assert atr(candles[:2], 2) == [None, None]


def test_vwap_matches_pandas_per_utc_day() -> None:
    candles = recorded_day()
    assert_matches(list(vwap(candles)), reference_vwap(candles))


def test_vwap_sd_matches_the_definition_per_utc_day() -> None:
    candles = recorded_day()
    assert_matches(list(vwap_sd(candles)), reference_vwap_sd(candles))


# --- hand-computed ----------------------------------------------------------------------------


def test_sma_by_hand() -> None:
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2, 3, 4]


def test_ema_is_seeded_with_the_sma() -> None:
    # Seed (1 + 2 + 3) / 3 = 2; weight 2 / 4 = 0.5: 2 + 0.5 * (6 - 2) = 4.
    assert ema([1, 2, 3, 6], 3) == [None, None, 2, 4]


def test_rsi_by_hand() -> None:
    # Changes +2, -1: first averages gain 1, loss 0.5 → RSI 100 - 100 / 3.
    # Next change +1: gain (1 + 1) / 2 = 1, loss (0.5 + 0) / 2 = 0.25 → RSI 80.
    out = rsi([10, 12, 11, 12], 2)
    assert out[:2] == [None, None]
    assert out[2] == pytest.approx(100 - 100 / 3)
    assert out[3] == pytest.approx(80)


def test_rsi_edges() -> None:
    assert rsi([1, 2, 3], 2)[2] == 100
    assert rsi([3, 2, 1], 2)[2] == 0
    assert rsi([5, 5, 5], 2)[2] == 50


def test_warm_up_returns_none_when_there_are_too_few_candles() -> None:
    assert ema([1, 2], 9) == [None, None]
    assert sma([], 20) == []
    assert rsi([1, 2, 3], 14) == [None, None, None]


def test_periods_must_be_positive() -> None:
    with pytest.raises(ValueError):
        sma([1], 0)


# --- VWAP resets at 00:00 UTC -----------------------------------------------------------------


def test_vwap_resets_at_midnight_utc() -> None:
    before = datetime(2026, 12, 16, 23, 50, tzinfo=UTC)
    candles = [
        candle(before, 101, 99, 100, volume=5),  # 23:50
        candle(before + M5, 111, 105, 108, volume=1),  # 23:55
        candle(before + 2 * M5, 92, 86, 89, volume=3),  # 00:00
        candle(before + 3 * M5, 95, 89, 92, volume=1),  # 00:05
        candle(before + 4 * M5, 90, 87, 90, volume=2),  # 00:10
    ]
    out = vwap(candles)
    assert out[1] == pytest.approx((100 * 5 + 108 * 1) / 6)
    assert out[2] == pytest.approx(typical_price(candles[2])) == pytest.approx(89)
    assert out[3] == pytest.approx((89 * 3 + 92 * 1) / 4)
    assert out[4] == pytest.approx((89 * 3 + 92 * 1 + 89 * 2) / 6)


# --- VWAP sigma bands (#85) --------------------------------------------------------------------


def test_vwap_bands_reset_at_midnight() -> None:
    before = datetime(2026, 12, 16, 23, 50, tzinfo=UTC)
    candles = [
        candle(before, 101, 99, 100, volume=5),  # 23:50, typical 100
        candle(before + M5, 111, 105, 108, volume=1),  # 23:55, typical 108
        candle(before + 2 * M5, 92, 86, 89, volume=3),  # 00:00, typical 89
        candle(before + 3 * M5, 95, 89, 92, volume=1),  # 00:05, typical 92
    ]
    sets = by_timeframe(candles)[M5]
    # Before midnight: Σv = 6, VWAP 101.33…, Σ v (tp - vwap)² = 5 (4/3)² + (20/3)² = 160/3.
    assert vwap_sd(candles)[1] == pytest.approx(math.sqrt(160 / 3 / 6))
    # After midnight only 89 x 3 and 92 x 1 count: VWAP 89.75, Σ v (tp - vwap)² = 6.75.
    sd = math.sqrt(6.75 / 4)
    assert vwap_sd(candles)[2] == 0
    assert vwap_sd(candles)[3] == pytest.approx(sd)
    assert sets.vwap[3] == pytest.approx(89.75)
    assert sets.vwap_p1[3] == pytest.approx(89.75 + sd)
    assert sets.vwap_m1[3] == pytest.approx(89.75 - sd)
    assert sets.vwap_p2[3] == pytest.approx(89.75 + 2 * sd)
    assert sets.vwap_m2[3] == pytest.approx(89.75 - 2 * sd)


def test_one_candle() -> None:
    only = [candle(datetime(2026, 12, 17, 0, 0, tzinfo=UTC), 98_150.5, 97_900.25, 98_010.75, 12.3)]
    sets = by_timeframe(only)[M5]
    assert vwap_sd(only) == [0.0]
    assert sets.vwap_p1 == sets.vwap_m1 == sets.vwap_p2 == sets.vwap_m2 == sets.vwap


def test_vwap_sd_ignores_candles_without_volume() -> None:
    assert vwap_sd([flat(0, 100, volume=0), flat(5, 102, volume=2), flat(10, 90, volume=0)]) == [
        0,
        0,
        0,
    ]


def test_vwap_before_the_session_trades_is_the_typical_price() -> None:
    assert vwap([flat(0, 100, volume=0), flat(5, 102, volume=2)]) == [100, 102]


def test_an_hourly_candle_at_23_00_belongs_to_its_own_day() -> None:
    late = Candle(datetime(2026, 12, 16, 23, tzinfo=UTC), H1, 1, 1, 1, 1, 1, 0, 1)
    first = Candle(datetime(2026, 12, 17, 0, tzinfo=UTC), H1, 3, 3, 3, 3, 1, 0, 1)
    assert vwap([late, first]) == [1, 3]


# --- swings: no look-ahead --------------------------------------------------------------------


def test_a_swing_high_is_known_after_its_second_right_candle_closes() -> None:
    start = TEN - 2 * M5
    highs = [100, 101, 105, 103, 102]  # 09:50 … 10:10, pivot at 10:00
    candles = [candle(start + i * M5, h, h - 10, h - 5) for i, h in enumerate(highs)]
    (high,) = [s for s in swings(candles, left=2, right=2) if s.kind is SwingKind.HIGH]
    assert high == Swing(SwingKind.HIGH, TEN, 105, TEN + timedelta(minutes=15))
    assert known_swings([high], TEN + timedelta(minutes=14, seconds=59)) == []
    assert known_swings([high], TEN + timedelta(minutes=15)) == [high]


def test_a_swing_is_not_reported_before_its_right_side_exists() -> None:
    start = TEN - 2 * M5
    candles = [candle(start + i * M5, h, h - 10, h - 5) for i, h in enumerate([100, 101, 105, 103])]
    assert swings(candles) == []


def test_swing_lows_mirror_highs() -> None:
    """The 5-minute swing (#149): 5 candles on each side; known when the 5th right one closes."""
    lows = [100, 101, 99, 100, 98, 95, 97, 98, 96, 99, 97]
    candles = [candle(TEN + i * M5, low + 10, low, low + 5) for i, low in enumerate(lows)]
    assert swings(candles) == [Swing(SwingKind.LOW, TEN + 5 * M5, 95, TEN + 11 * M5)]
    assert swings(candles, left=2, right=2) == [  # the 2-candle fractal also takes 96
        Swing(SwingKind.LOW, TEN + 5 * M5, 95, TEN + 8 * M5),
        Swing(SwingKind.LOW, TEN + 8 * M5, 96, TEN + 11 * M5),
    ]


def test_of_two_equal_highs_the_first_is_the_swing() -> None:
    """Strictly above the candles before it, not below the ones after it (#149): a tie on the
    right keeps the swing, a tie on the left is none."""
    candles = [flat(i * 5, p) for i, p in enumerate([100, 101, 105, 105, 102, 101])]
    highs = [s for s in swings(candles, left=2, right=2) if s.kind is SwingKind.HIGH]
    assert highs == [Swing(SwingKind.HIGH, TEN + 2 * M5, 105, TEN + 5 * M5)]


def test_a_gap_inside_the_window_skips_the_pivot() -> None:
    candles = [flat(m, p) for m, p in [(0, 100), (5, 101), (10, 105), (20, 103), (25, 102)]]
    assert swings(candles) == []


def test_no_swing_on_the_recorded_day_is_known_before_its_right_side_closes() -> None:
    candles = recorded_day()
    found = swings(candles)
    assert found
    for s in found:
        assert s.known_at == s.time + 6 * M5  # the pivot and its 5 right-side candles
        # Computed on only the candles closed by then, the swing is already there.
        closed = [c for c in candles if c.end <= s.known_at]
        assert s in swings(closed)


# --- 5 m, 15 m and 1 h ------------------------------------------------------------------------


def test_every_timeframe_comes_from_the_same_5_minute_candles() -> None:
    candles = recorded_day()
    sets = by_timeframe(candles)
    assert set(sets) == {M5, M15, H1}
    assert sets[M15].candles == aggregate(candles, M15)
    assert len(sets[H1].candles) == 26
    hourly = sets[H1]
    closes = [c.close for c in hourly.candles]
    assert hourly.sma20 == sma(closes, 20) and hourly.sma20[18] is None
    assert hourly.ema9 == ema(closes, 9) and hourly.rsi14 == rsi(closes, 14)
    assert hourly.vwap == vwap(hourly.candles)
    sd = vwap_sd(hourly.candles)
    assert hourly.vwap_p2 == [v + 2 * s for v, s in zip(hourly.vwap, sd, strict=True)]
    assert all(s.known_at == s.time + 3 * H1 for s in hourly.swings)  # still 2 on each side
    assert all(s.known_at == s.time + 3 * M15 for s in sets[M15].swings)
    assert sets[M5].swings == swings(candles, 5, 5) != swings(candles, 2, 2)
    assert by_timeframe(candles, 3)[M5].swings == swings(candles, 3, 3)
    assert by_timeframe(candles, 3)[M15].swings == sets[M15].swings


def test_by_timeframe_wants_5_minute_candles() -> None:
    one_hour = Candle(TEN, H1, 1, 1, 1, 1, 1, 0, 1)
    with pytest.raises(ValueError):
        by_timeframe([one_hour])
