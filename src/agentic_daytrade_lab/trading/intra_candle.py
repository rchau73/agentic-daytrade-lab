"""The touch of EMA 9 / SMA 20 inside the forming 5-minute candle (PRD v3.37 E4 §3 and §7, #311;
tier 2).

The owner's decision of 2026-12-27 (`docs/product/decisions/2026-12-27-touch-inside-the-forming-
candle.md`): "It could happen a candle has reached them but not closed yet. That should trigger
the order too. Don't need to wait until the 5 min candle stick is closed."

- A re-entry (§7) or a pullback slice (§3) at EMA 9 or SMA 20 is armed when the price touches the
  average **as of that moment**: the forming candle's EMA 9 and SMA 20 with the last price as its
  close (`forming`).
- The RSI is the forming candle's too, against the same table (`reentry.settings_filter`; since
  U1, PRD v3.38, EMA 9: 50-60 long, 40-50 short; SMA 20: 40-60). The strong-trend test (the
  re-entries') and the trend and lateral tests (the pullback slices') read the last closed
  candles (`Seed`). The flow gate is the caller's, read when the touch is seen.
- The order is the 30 s entry (`reentry.Watch`); the arming lapses at that 5-minute close, and a
  close across the average against the trade cancels an unfilled order (`closed_across`).
- VWAP retests stay at the close (`reentry.assess`).

**O(1) per price** (#289's lesson: nothing per tick grows with history). At each 5-minute close
the caller builds a `Seed` once from the closed candles' indicators: the last EMA 9, the sum of
the last 19 closes, the RSI's Wilder average gain and loss (`indicators.rsi_averages`), and the
closed-candle tests. Each price then costs a few multiplications:

    EMA 9'  = EMA 9 + 2/10 x (price - EMA 9)
    SMA 20' = (sum of the last 19 closes + price) / 20
    RSI 14' = from gain' = (13 gain + max(price - close, 0)) / 14 and loss' alike

the same numbers `indicator_set` gives with the price appended as one more closed candle.

**How a touch is read** (a short; a long mirrors it):

- *Reached:* the price is at or above the forming average. Because the forming EMA lies between
  the last EMA and the price, the price reaches it exactly when it reaches the last closed
  EMA 9; the forming SMA 20 exactly when it reaches the mean of the last 19 closes
  (`touch_level`). So a bar (a second, a 30 s candle) touched when its high reached that level,
  and the touch's price is that level (or the bar's open, when it opened beyond it:
  `touch_price`). The RSI is read at the touch's price: the moment the price met the average.
- *From the trend side:* the last closed close is below the closed average (the candle opened
  on the trend side; a price already across is not a pullback to it).
- *A re-entry:* the RSI table on the forming RSI, the strong trend at the last close, not beyond
  the trade's X5 (and the caller's checks: a slice open, C2's room, no exit at X5 yet).
- *A pullback slice (EMA 9 only):* the trend (EMA 9 - SMA 20 >= the mean body) and no lateral
  market at the last close, the RSI table (with `PullbackSettings.rsi_table`), the price not
  across the forming SMA 20, not beyond X5 (and the caller's: live mode, the setup not ended,
  fewer than 5 slices entered).
- The order: EMA 9 re-entry, SMA 20 re-entry, EMA 9 pullback slice: the first that passes.

Pure: no clock, no I/O.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from agentic_daytrade_lab.data.indicators import (
    EMA_PERIOD,
    RSI_PERIOD,
    SMA_PERIOD,
    IndicatorSet,
    rsi_averages,
    rsi_value,
)
from agentic_daytrade_lab.trading import pullback, reentry
from agentic_daytrade_lab.trading.continuation import trend_test
from agentic_daytrade_lab.trading.entries import EPSILON, Direction

FIVE_MINUTES = timedelta(minutes=5)
ARMED = "armed (intra-candle)"
"""The `reentry` journal line's status when a touch inside the forming candle arms."""
CANCELLED = "cancelled (close across)"
"""...and when the 5-minute close came back across the average: the touch repainted."""
LAPSED = "lapsed"
Kind = Literal["reentry", "pullback"]


@dataclass(frozen=True)
class Seed:
    """What the forming candle starts from: the last closed 5-minute candle's values and the
    closed-candle tests, built once per 5-minute close (`seed_at`)."""

    start: datetime  # the forming candle's open: the last 5-minute close
    direction: Direction
    close: float  # the last closed close
    ema9: float
    sma20: float
    sma_tail: float  # the sum of the last SMA_PERIOD - 1 closes
    gain: float  # the RSI's Wilder averages at the last close
    loss: float
    strong: bool  # the re-entries' strong trend at the last close
    strong_note: str
    pb_trend: bool  # the pullback slices' trend at the last close
    lateral: bool  # ... and their lateral test (inside a wall range: never lateral)
    pb_note: str

    @property
    def end(self) -> datetime:
        """The forming candle's close: the arming lapses there."""
        return self.start + FIVE_MINUTES


@dataclass(frozen=True)
class Forming:
    """The forming candle's EMA 9, SMA 20 and RSI 14 with a price as its close."""

    ema9: float
    sma20: float
    rsi14: float

    def average(self, level: str) -> float:
        return self.ema9 if level == reentry.EMA9 else self.sma20


@dataclass(frozen=True)
class Touch:
    """A touch inside the forming candle that passed every test: what arms."""

    kind: Kind
    level: str  # EMA 9 or SMA 20
    price: float  # the touch's price: where the forming values are read
    values: Forming
    reason: str

    @property
    def average(self) -> float:
        return self.values.average(self.level)

    def data(self) -> dict[str, float | str]:
        """The journal's forming values."""
        return {
            "kind": self.kind,
            "level": self.level,
            "touch_price": self.price,
            "forming_ema9": round(self.values.ema9, 2),
            "forming_sma20": round(self.values.sma20, 2),
            "forming_rsi": round(self.values.rsi14, 2),
        }


@dataclass(frozen=True)
class Check:
    """The test at one price (or bar): a touch that arms, or the touches refused and why."""

    touch: Touch | None
    notes: tuple[str, ...] = ()


def seed_at(
    ind: IndicatorSet,
    direction: Direction,
    *,
    in_range: bool,
    settings: reentry.ReentrySettings = reentry.DEFAULT_REENTRY,
    pullback_settings: pullback.PullbackSettings = pullback.DEFAULT_PULLBACK,
) -> Seed | None:
    """The seed of the candle forming after `ind`'s last (closed) candle, for a trade in
    `direction`; `in_range`: that close inside a ranked wall range (no lateral test). None while
    the indicators are not warm. O(len(ind.candles)): once per 5-minute close, never per price."""
    if not ind.candles:
        return None
    i = len(ind.candles) - 1
    ema9, sma20 = ind.ema9[i], ind.sma20[i]
    closes = [c.close for c in ind.candles]
    averages = rsi_averages(closes, RSI_PERIOD)
    if ema9 is None or sma20 is None or averages is None or len(closes) < SMA_PERIOD:
        return None
    strong, strong_note = reentry.strong_trend(ind, i, direction, settings.body_candles)
    p = pullback_settings
    gap, body, pb_trend = trend_test(ind, i, direction, p.body_candles, p.min_gap_bodies)
    crosses = pullback.crossings(ind, i, p.lateral_window)
    lateral = not in_range and (crosses is None or crosses >= p.lateral_crosses)
    shown = "unknown" if crosses is None else str(crosses)
    pb_note = (
        f"pullback trend {'yes' if pb_trend else 'no'} (gap "
        f"{'none' if gap is None else f'{gap:,.1f}'} vs body "
        f"{'none' if body is None else f'{body:,.1f}'}), {shown} crossings, "
        f"{'inside a wall range' if in_range else 'between the walls'}"
    )
    return Seed(
        start=ind.candles[i].end,
        direction=direction,
        close=closes[-1],
        ema9=ema9,
        sma20=sma20,
        sma_tail=sum(closes[-(SMA_PERIOD - 1) :]),
        gain=averages[0],
        loss=averages[1],
        strong=strong,
        strong_note=strong_note,
        pb_trend=pb_trend,
        lateral=lateral,
        pb_note=pb_note,
    )


def forming(seed: Seed, price: float) -> Forming:
    """The forming candle's EMA 9, SMA 20 and RSI 14 with `price` as its close: O(1), equal to
    the full recompute with that price appended as a closed candle."""
    alpha = 2 / (EMA_PERIOD + 1)
    ema9 = seed.ema9 + alpha * (price - seed.ema9)
    sma20 = (seed.sma_tail + price) / SMA_PERIOD
    change = price - seed.close
    n = RSI_PERIOD
    gain = (seed.gain * (n - 1) + max(change, 0.0)) / n
    loss = (seed.loss * (n - 1) + max(-change, 0.0)) / n
    return Forming(ema9, sma20, rsi_value(gain, loss))


def touch_level(seed: Seed, level: str) -> float:
    """The price at which the price meets the forming `level`: the last EMA 9 for EMA 9, the mean
    of the last 19 closes for SMA 20 (a price p meets the forming average exactly when p reaches
    it: see the module's docstring)."""
    if level == reentry.EMA9:
        return seed.ema9
    return seed.sma_tail / (SMA_PERIOD - 1)


def touch_price(direction: Direction, level: float, open_: float, extreme: float) -> float | None:
    """A bar's touch of `level` from the trend side: its high reached it (a short; a long: its
    low), at the level, or at the bar's open when it opened beyond it. None: no touch. One price
    (a one-second row) is `open_` = `extreme`."""
    if direction == "buy":
        return None if extreme > level + EPSILON else min(open_, level)
    return None if extreme < level - EPSILON else max(open_, level)


def closed_across(direction: Direction, close: float, average: float) -> bool:
    """A 5-minute close across the average against the trade (above it for a short): the touch
    repainted; an unfilled order is cancelled and the arming ends."""
    return close < average - EPSILON if direction == "buy" else close > average + EPSILON


Confirm = Literal["none", "close_back", "close_beyond_touch"]
"""#319, research: what a touch inside the forming candle waits for before it arms ("none": it
arms at once, v3.37's rule)."""


def confirmed(seed: Seed, level: str, close: float, touch_close: float, mode: Confirm) -> bool:
    """#319 (the owner: "test the touch with the 30 s candle closing in favour"):
    whether a 30 s close after the touch, inside the same forming candle, confirms it.
    "close_back": the close is on the trade's side of the touched average's forming value at that
    close (`forming(seed, close)`): above it for a long, below it for a short.
    "close_beyond_touch": that, and the close beyond the touch 30 s candle's close
    (`touch_close`) in the trade's favour. "none": always."""
    if mode == "none":
        return True
    average = forming(seed, close).average(level)
    if not _trend_side(seed.direction, close, average):
        return False
    return mode == "close_back" or _trend_side(seed.direction, close, touch_close)


def _trend_side(direction: Direction, close: float, average: float) -> bool:
    return close > average + EPSILON if direction == "buy" else close < average - EPSILON


def check(
    seed: Seed,
    open_: float,
    extreme: float,
    *,
    reentry_room: str | None,
    pullback_room: str | None,
    x5: tuple[float, float] | None = None,
    settings: reentry.ReentrySettings = reentry.DEFAULT_REENTRY,
    pullback_settings: pullback.PullbackSettings = pullback.DEFAULT_PULLBACK,
) -> Check:
    """The touch test on one bar (`open_`, and its high for a short, its low for a long) or one
    price (`open_` = `extreme`) inside the forming candle. `reentry_room` / `pullback_room`: None
    when the caller allows a re-entry / a pullback slice now, else why not (a slice open, C2,
    X5, the mode, the setup ended). The flow gate is the caller's."""
    direction = seed.direction
    buy = direction == "buy"
    notes: list[str] = []
    seen: dict[str, tuple[float, Forming, bool, str]] = {}
    for level in (reentry.EMA9, reentry.SMA20):
        price = touch_price(direction, touch_level(seed, level), open_, extreme)
        if price is None:
            continue
        closed = seed.ema9 if level == reentry.EMA9 else seed.sma20
        if not _trend_side(direction, seed.close, closed):
            notes.append(
                f"{level}: the last close {seed.close:,.1f} is not on the trend side of "
                f"{level} {closed:,.1f}: not a pullback to it"
            )
            continue
        values = forming(seed, price)
        ok, rule = reentry.settings_filter(level, buy, values.rsi14, settings)
        seen[level] = (price, values, ok, rule)
    for level, (price, values, ok, rule) in seen.items():
        failed = [] if reentry_room is None else [reentry_room]
        if not seed.strong:
            failed.append("trend")
        if not ok:
            failed.append("RSI")
        if reentry.beyond_x5(direction, price, x5):
            failed.append("beyond X5")
        figures = _figures(seed, level, price, values, rule)
        if failed:
            notes.append(f"re-entry at {level} ({', '.join(failed)}): {figures}")
            continue
        reason = (
            f"re-entry at {level} inside the forming 5-minute candle: {figures}; "
            f"{seed.strong_note}; {_armed_until(seed)}"
        )
        return Check(Touch("reentry", level, price, values, reason), tuple(notes))
    if reentry.EMA9 in seen:
        price, values, ok, rule = seen[reentry.EMA9]
        failed = [] if pullback_room is None else [pullback_room]
        if not seed.pb_trend:
            failed.append("trend")
        if seed.lateral:
            failed.append("lateral")
        if pullback_settings.rsi_table and not ok:
            failed.append("RSI")
        if closed_across(direction, price, values.sma20):  # a short's price above SMA 20
            failed.append("across SMA 20")
        if not pullback.within_bounds(direction, price, x5):
            failed.append("beyond X5")
        figures = _figures(seed, reentry.EMA9, price, values, rule)
        if failed:
            notes.append(f"pullback slice ({', '.join(failed)}): {figures}")
        else:
            reason = (
                f"pullback slice at EMA 9 inside the forming 5-minute candle: {figures}; "
                f"{seed.pb_note}; {_armed_until(seed)}"
            )
            return Check(Touch("pullback", reentry.EMA9, price, values, reason), tuple(notes))
    return Check(None, tuple(notes))


def _figures(seed: Seed, level: str, price: float, values: Forming, rule: str) -> str:
    word = "≤" if seed.direction == "buy" else "≥"
    return (
        f"the price {price:,.1f} {word} the forming {level} {values.average(level):,.1f} "
        f"(EMA 9 {values.ema9:,.1f}, SMA 20 {values.sma20:,.1f}), forming {rule}"
    )


def _armed_until(seed: Seed) -> str:
    return (
        f"armed until the 5-minute close at {seed.end:%H:%M} UTC, entered on the 30 s entry; a "
        "close across the average cancels it"
    )


def to_signal(touch: Touch, seed: Seed, armed_at: datetime, tick: float) -> reentry.Signal:
    """The arming as the 30 s entry reads it: a `reentry.Signal` with `intra` set, `time` the
    forming candle's open (it lapses at its close), `armed_at` when the touch was seen. Its
    `open` is the last close (the forming candle opened there); high, low and close the touch's
    price."""
    p = touch.price
    return reentry.Signal(
        seed.direction,
        touch.level,
        touch.average,
        seed.start,
        seed.close,
        p,
        p,
        p,
        touch.values.rsi14,
        reentry.reentry_stop(seed.direction, p, p, tick),
        touch.reason,
        on_30s=True,
        kind=touch.kind,
        intra=True,
        armed_at=armed_at,
    )


def watch_stop(
    signal: reentry.Signal,
    watch: reentry.Watch,
    tick: float,
    pullback_settings: pullback.PullbackSettings = pullback.DEFAULT_PULLBACK,
    *,
    reentry_min_stop_bp: float,
) -> float:
    """The armed slice's own stop from the running 30 s candle (`reentry.Watch`, its trigger
    counted in): a re-entry's one tick beyond its extreme, at least `reentry_min_stop_bp` from
    its trigger (`reentry.fill_stop`; U1, PRD v3.38: `ReentrySettings.min_stop_bp`); a pullback
    slice armed inside the candle the same, at least `min_stop_bp` from its trigger (its own
    rule, `pullback.pullback_stop`)."""
    if signal.is_reentry:
        return reentry.fill_stop(watch, tick, reentry_min_stop_bp)
    if signal.direction == "buy":
        extreme = watch.close if watch.low is None else min(watch.low, watch.close)
    else:
        extreme = watch.close if watch.high is None else max(watch.high, watch.close)
    return pullback.pullback_stop(signal.direction, extreme, watch.close, pullback_settings)
