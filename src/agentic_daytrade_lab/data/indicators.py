"""The playbook's indicators over closed candles: EMA 9, SMA 20, session VWAP and its sigma bands,
RSI 14, ATR 14, swings.

One implementation for the chart, the backtest and the bot, so all three read the same numbers.
Everything here is pure: no clock, no I/O. Give it closed candles only (`build_candles` and
`aggregate` never return a candle still forming) and nothing can look ahead.

Series functions return one value per input, aligned by index, with `None` during the warm-up
(before there are enough candles for the value to mean what it says).
"""

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum

from agentic_daytrade_lab.data.candles import Candle, aggregate

EMA_PERIOD = 9
SMA_PERIOD = 20
SMA200_PERIOD = 200
"""#416: the SMA200 the charts and the DOM draw (display only: no rule reads it, and the bot's
`IndicatorSet` does not carry it). The monitor computes it with `sma` on each timeframe's closes."""
RSI_PERIOD = 14
ATR_PERIOD = 14
SWING_FRACTAL = 5
"""The 5-minute swing: a fractal of this many candles on each side (the owner's decision of
2026-12-18, `decisions/2026-12-18-dca-entries-and-swing-stop.md`; E5 M5 calibrates it). The
bot reads it from `EntrySettings.swing_fractal`."""
HIGHER_SWING_FRACTAL = 2
"""The 15-minute and 1-hour swings keep the 2-candle fractal: they share `swings`, not its n."""

TIMEFRAMES = (timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))


def sma(values: Sequence[float], period: int) -> list[float | None]:
    """Simple moving average: the mean of the last `period` values."""
    _require_period(period)
    out: list[float | None] = [None] * len(values)
    window_sum = 0.0
    for i, value in enumerate(values):
        window_sum += value
        if i >= period:
            window_sum -= values[i - period]
        if i >= period - 1:
            out[i] = window_sum / period
    return out


def ema(values: Sequence[float], period: int) -> list[float | None]:
    """Exponential moving average, weight 2 / (period + 1).

    Seeded with the SMA of the first `period` values (as TA-Lib does), so the first value
    does not lean on whichever candle happened to come first.
    """
    _require_period(period)
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    alpha = 2 / (period + 1)
    current = sum(values[:period]) / period
    out[period - 1] = current
    for i in range(period, len(values)):
        current += alpha * (values[i] - current)
        out[i] = current
    return out


def rsi(closes: Sequence[float], period: int) -> list[float | None]:
    """Relative strength index with Wilder's smoothing (weight 1 / period).

    The first value needs `period` price changes, so it appears at index `period`. Its average
    gain and loss are plain means; later ones are Wilder-smoothed. A window with no losses is
    100, no gains 0, and no change at all 50 (neither side has the strength).
    """
    _require_period(period)
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    changes = [b - a for a, b in itertools.pairwise(closes)]
    gain = sum(max(c, 0.0) for c in changes[:period]) / period
    loss = sum(max(-c, 0.0) for c in changes[:period]) / period
    out[period] = _rsi_value(gain, loss)
    for i in range(period, len(changes)):
        gain = (gain * (period - 1) + max(changes[i], 0.0)) / period
        loss = (loss * (period - 1) + max(-changes[i], 0.0)) / period
        out[i + 1] = _rsi_value(gain, loss)
    return out


def rsi_averages(closes: Sequence[float], period: int) -> tuple[float, float] | None:
    """The Wilder average gain and loss behind `rsi(closes, period)[-1]`, the same steps; None
    while it is not warm. A forming candle's RSI goes on from them in O(1) (#311,
    `trading/intra_candle.py`)."""
    _require_period(period)
    if len(closes) <= period:
        return None
    changes = [b - a for a, b in itertools.pairwise(closes)]
    gain = sum(max(c, 0.0) for c in changes[:period]) / period
    loss = sum(max(-c, 0.0) for c in changes[:period]) / period
    for change in changes[period:]:
        gain = (gain * (period - 1) + max(change, 0.0)) / period
        loss = (loss * (period - 1) + max(-change, 0.0)) / period
    return gain, loss


def rsi_value(gain: float, loss: float) -> float:
    """The RSI of a Wilder average gain and loss (`rsi`'s, including its 50 and 100 cases)."""
    return _rsi_value(gain, loss)


def _rsi_value(gain: float, loss: float) -> float:
    if loss == 0:
        return 50.0 if gain == 0 else 100.0
    return 100 - 100 / (1 + gain / loss)


def true_range(candle: Candle, previous_close: float | None) -> float:
    """The candle's range, stretched to the previous close when price gapped past it."""
    if previous_close is None:
        return candle.high - candle.low
    return max(
        candle.high - candle.low,
        abs(candle.high - previous_close),
        abs(candle.low - previous_close),
    )


def atr(candles: Sequence[Candle], period: int = ATR_PERIOD) -> list[float | None]:
    """Average true range with Wilder's smoothing (weight 1 / period), as TA-Lib computes it.

    The first true range has no previous close, so (like TA-Lib) it is left out: the first ATR
    is the mean of true ranges 1..period, at index `period`; later ones are Wilder-smoothed.
    """
    _require_period(period)
    out: list[float | None] = [None] * len(candles)
    if len(candles) <= period:
        return out
    ranges = [true_range(c, p.close) for p, c in itertools.pairwise(candles)]
    current = sum(ranges[:period]) / period
    out[period] = current
    for i in range(period, len(ranges)):
        current = (current * (period - 1) + ranges[i]) / period
        out[i + 1] = current
    return out


def typical_price(candle: Candle) -> float:
    return (candle.high + candle.low + candle.close) / 3


def vwap(candles: Sequence[Candle]) -> list[float]:
    """Session VWAP: Σ(typical price * volume) / Σ volume since 00:00 UTC.

    The session is the UTC day of the candle's start, so the first candle of a day (00:00)
    starts a new sum and its VWAP is its own typical price. Until the session has traded,
    the VWAP is the typical price of the latest candle (a no-trade candle is flat at the
    last price), so the line has no gaps.
    """
    out: list[float] = []
    session: date | None = None
    pv = volume = 0.0
    for candle in candles:
        day = _utc_day(candle.start)
        if day != session:
            session, pv, volume = day, 0.0, 0.0
        price = typical_price(candle)
        pv += price * candle.volume
        volume += candle.volume
        out.append(pv / volume if volume > 0 else price)
    return out


def vwap_sd(candles: Sequence[Candle]) -> list[float]:
    """The session's volume-weighted standard deviation of the typical price around its VWAP.

    Same session as `vwap` (the UTC day, reset at 00:00), same weights (each candle's volume),
    so `vwap ± k * vwap_sd` are the VWAP sigma bands. It is 0 until the session has two prices
    with volume, so the first candle's bands sit on the VWAP.

    Computed with West's weighted update of the mean and the sum of squares, not as
    E[x²] - E[x]²: at prices near 100,000 that subtraction loses the small variances.
    """
    out: list[float] = []
    session: date | None = None
    weight = mean = squares = 0.0
    for candle in candles:
        day = _utc_day(candle.start)
        if day != session:
            session, weight, mean, squares = day, 0.0, 0.0, 0.0
        if candle.volume > 0:
            price = typical_price(candle)
            if weight == 0:  # the session's first traded price is its mean, exactly
                weight, mean = candle.volume, price
            else:
                weight += candle.volume
                delta = price - mean
                mean += delta * (candle.volume / weight)
                squares += candle.volume * delta * (price - mean)
        out.append(math.sqrt(max(squares, 0.0) / weight) if weight > 0 else 0.0)
    return out


def vwap_band(center: Sequence[float], sd: Sequence[float], k: float) -> list[float]:
    """`center + k * sd`, index by index: k = 1, -1, 2, -2 give the ±1 sigma and ±2 sigma bands."""
    return [c + k * s for c, s in zip(center, sd, strict=True)]


class SwingKind(StrEnum):
    HIGH = "high"
    LOW = "low"


@dataclass(frozen=True)
class Swing:
    kind: SwingKind
    time: datetime
    """The start of the pivot candle: where the chart draws the swing."""
    price: float
    known_at: datetime
    """When the last right-side candle closed: before this, nobody could know it was a swing."""


def swings(
    candles: Sequence[Candle], left: int = SWING_FRACTAL, right: int = SWING_FRACTAL
) -> list[Swing]:
    """Fractal swings: a low strictly below the `left` candles before it and not above the
    `right` after it (2026-12-18); a high mirrors it. Of two equal lows, the first is the swing.

    A candle can be both. A pivot whose window has a missing candle (a gap in time) is skipped,
    because its neighbours would not be the candles next to it. A swing is known only once its
    `right` candles have closed: every swing carries `known_at`; use `known_swings` to see only
    those known at a time.
    """
    if left < 1 or right < 1:
        raise ValueError("left and right must be at least 1")
    out: list[Swing] = []
    for i in range(left, len(candles) - right):
        window = candles[i - left : i + right + 1]
        if not _contiguous(window):
            continue
        pivot = candles[i]
        before, after = window[:left], window[left + 1 :]
        known_at = candles[i + right].end
        if all(pivot.high > c.high for c in before) and all(pivot.high >= c.high for c in after):
            out.append(Swing(SwingKind.HIGH, pivot.start, pivot.high, known_at))
        if all(pivot.low < c.low for c in before) and all(pivot.low <= c.low for c in after):
            out.append(Swing(SwingKind.LOW, pivot.start, pivot.low, known_at))
    return out


def known_swings(all_swings: Sequence[Swing], now: datetime) -> list[Swing]:
    """The swings a decision at `now` may use: those whose right side had closed by then."""
    return [s for s in all_swings if s.known_at <= now]


@dataclass(frozen=True)
class IndicatorSet:
    """Every indicator for one timeframe, aligned with `candles` by index."""

    candles: list[Candle]
    ema9: list[float | None]
    sma20: list[float | None]
    vwap: list[float]
    vwap_p1: list[float]
    """VWAP + 1 sigma (the `indicator` message's names, ADR 0008)."""
    vwap_m1: list[float]
    vwap_p2: list[float]
    vwap_m2: list[float]
    rsi14: list[float | None]
    swings: list[Swing]


def indicator_set(candles: Sequence[Candle], swing_fractal: int = SWING_FRACTAL) -> IndicatorSet:
    """The playbook's indicators on one series of closed candles; swings of `swing_fractal`
    candles on each side."""
    closes = [c.close for c in candles]
    center = vwap(candles)
    sd = vwap_sd(candles)
    return IndicatorSet(
        candles=list(candles),
        ema9=ema(closes, EMA_PERIOD),
        sma20=sma(closes, SMA_PERIOD),
        vwap=center,
        vwap_p1=vwap_band(center, sd, 1),
        vwap_m1=vwap_band(center, sd, -1),
        vwap_p2=vwap_band(center, sd, 2),
        vwap_m2=vwap_band(center, sd, -2),
        rsi14=rsi(closes, RSI_PERIOD),
        swings=swings(candles, swing_fractal, swing_fractal),
    )


def by_timeframe(
    candles_5m: Sequence[Candle], swing_fractal: int = SWING_FRACTAL
) -> dict[timedelta, IndicatorSet]:
    """Indicators on 5 minutes, 15 minutes and 1 hour, the bigger candles built by `aggregate`.

    Built from the same 5-minute candles, so every timeframe comes from the same trades. The
    5-minute swings are `swing_fractal` candles on each side; the 15-minute and 1-hour ones
    `HIGHER_SWING_FRACTAL`.
    """
    if candles_5m and candles_5m[0].interval != TIMEFRAMES[0]:
        raise ValueError(f"expected 5-minute candles, got {candles_5m[0].interval}")
    return {
        interval: (
            indicator_set(candles_5m, swing_fractal)
            if interval == TIMEFRAMES[0]
            else indicator_set(aggregate(candles_5m, interval), HIGHER_SWING_FRACTAL)
        )
        for interval in TIMEFRAMES
    }


def _contiguous(window: Sequence[Candle]) -> bool:
    return all(b.start == a.end for a, b in itertools.pairwise(window))


def _utc_day(time: datetime) -> date:
    if time.tzinfo is None:
        raise ValueError("times must be timezone-aware (UTC)")
    return time.astimezone(UTC).date()


def _require_period(period: int) -> None:
    if period < 1:
        raise ValueError("period must be at least 1")
