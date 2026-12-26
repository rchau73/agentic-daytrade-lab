"""Do the 15-minute and 1-hour swings and SMA 20 weigh a 5-minute wall signal? (#17, E5 M11).

PRD E4 §2, "Higher timeframes weigh the decision", is a hypothesis to prove:

- **stronger**: a sell at the call range near a 15-minute or 1-hour swing high or SMA 20
  (mirrored: a buy at the put range near a swing low or SMA 20);
- **weaker**: price inside the call range for a while, and on 15 minutes a pullback to the
  SMA 20 or the swing high on very low volume: a test, after which price tends to return to the
  main trend, so the 5-minute sell is less likely to work (mirrored for buys).

The event study, in four steps:

1. **Signals.** Every recorded 5-minute close is replayed through the real playbook
   (`trading.playbook.decide`, read-only use) with the walls row known at the close (the newest
   one stamped *before* it, as #157 and #145) and the higher-timeframe levels the bot journals
   (`trading.playbook.higher_timeframe_levels`). A look-to-sell or look-to-buy is a signal; one
   simulated trade at a time, so a signal while a trade is open is counted but not taken.
   Trend continuation (#143) is not applied: it needs the flow, which the candles do not carry.
2. **Outcome**, under a simplified exit model (not the bot's 30-second entries and 5 exits):
   - entry at the signal's 5-minute close; the stop is the playbook's §4 stop
     (`trading.entries.initial_stop`: the last confirmed 5-minute swing beyond the close, never
     beyond the range's edge); **R** = |entry - stop|;
   - targets fixed at the signal: **X1** (5-minute EMA 9), **X2** (5-minute SMA 20) and **the
     wall** (the opposite wall range's near border), those beyond the entry, nearest first; the
     position leaves in equal parts at each one;
   - after the first target, the rest's stop moves to break-even (E4 §4, simplified);
   - a candle that reaches both the stop and a target counts as stopped (the worse order);
   - the end of the UTC day closes what is left at the last close ("day end").
   The outcome is the furthest target reached ("X1", "X2", "wall"), "stopped" before any, or
   "day end"; the result is in R, and the **expectancy** is the mean R.
3. **Features, known at the signal only (no look-ahead):** for 15 m and 1 h, the latest
   confirmed swing high and swing low (a fractal of `--fractal` candles each side, 5 by default;
   known only once its right side has closed) and SMA 20, from candles closed by the signal;
   the signed distance from the close to each, in the 5-minute ATR 14; the bars spent inside
   the range (consecutive 5-minute candles up to the signal that reached the signal's range);
   the last closed 15-minute candle's volume ÷ the mean of the 20 before it; whether that candle
   touched the 15-minute SMA 20 or the swing on the signal's side (the "pullback"). The
   **low-volume test** is: at least `MIN_INSIDE_BARS` (3) bars inside the range, the pullback,
   and the volume ratio below `LOW_VOLUME` (0.7: "very low").
4. **Report.** Expectancy by bucket with its 95 % interval and n, "too few cases to conclude"
   below 30 signals; the two pre-registered tests (near vs not near; low-volume test vs not)
   with the 95 % interval of the difference; and the low-volume test **out of sample**: walk
   forward by day, each day's threshold chosen on the earlier days only.

Run it read-only against a data root (nothing is written there):

    python -m agentic_daytrade_lab.research.higher_tf --root /app/data \\
        --report docs/research/higher-timeframe-levels.md
"""

import argparse
import math
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, IndicatorSet, atr, indicator_set
from agentic_daytrade_lab.research.open_levels import (
    MIN_CASES,
    TOO_FEW,
    Z95,
    known_walls,
    replace_results,
)
from agentic_daytrade_lab.research.wall_magnet import DayData, load_days
from agentic_daytrade_lab.trading import playbook
from agentic_daytrade_lab.trading.entries import Direction, initial_stop
from agentic_daytrade_lab.trading.playbook import Action, TimeframeLevels

FIFTEEN_MIN = timedelta(minutes=15)
ONE_HOUR = timedelta(hours=1)
TIMEFRAMES = {"15m": FIFTEEN_MIN, "1h": ONE_HOUR}
HIGHER_FRACTAL = 5
"""The 15 m and 1 h swing: 5 candles on each side (#17). The bot journals the 2-candle one
(`indicators.HIGHER_SWING_FRACTAL`); `--fractal 2` reproduces it."""
VOLUME_PERIOD = 20
LOW_VOLUME = 0.7
"""The pullback's volume ÷ its 20-bar average below this is "very low" (PRD E4 §2)."""
MIN_INSIDE_BARS = 3
"""Inside the range "for a while": at least this many 5-minute bars (15 minutes)."""
NEAR_ATR = 1.0
"""The "stronger" test: a level within this many 5-minute ATRs of the close is near."""
THRESHOLDS = (0.5, 0.7, 1.0)
"""The walk-forward picks the low-volume threshold among these on the earlier days."""
MIN_TRAIN_GROUP = 10
"""Walk-forward: a threshold is eligible only with this many earlier signals on each side."""
MAX_TABLE_ROWS = 200

STOPPED = "stopped"
DAY_END = "day end"
X1, X2, WALL = "X1", "X2", "wall"
OUTCOMES = (STOPPED, X1, X2, WALL, DAY_END)
LEVEL_NAMES = {"swing_high": "swing high", "swing_low": "swing low", "sma20": "SMA 20"}


@dataclass(frozen=True)
class Signal:
    """One 5-minute playbook signal, what was known at it, and its simulated outcome."""

    day: date
    time: datetime  # the decision: the 5-minute candle's close, UTC
    direction: str  # "sell" (at the call range) or "buy" (at the put range)
    rule: str  # "close inside" or "rejection"
    reason: str
    regime: str | None
    range_low: float
    range_high: float
    entry: float
    stop: float
    stop_reason: str
    atr: float | None  # 5-minute ATR 14 at the close
    levels: tuple[TimeframeLevels, ...]  # 15 m and 1 h, as the playbook records them
    bars_inside: int
    volume_ratio: float | None  # the last closed 15 m candle's volume ÷ the 20 before it
    pullback: bool | None  # that candle touched the 15 m SMA 20 or the swing on our side
    targets: tuple[tuple[str, float], ...]
    outcome: str
    r: float
    exit_at: datetime | None  # the candle start that ended the trade; None at the day's end

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    def level(self, timeframe: str, name: str) -> float | None:
        for tf in self.levels:
            if tf.timeframe == timeframe:
                value: float | None = getattr(tf, name)
                return value
        return None

    def distance(self, timeframe: str, name: str) -> float | None:
        """(close - level) / ATR: positive when the close is above the level."""
        price = self.level(timeframe, name)
        if price is None or not self.atr:
            return None
        return (self.entry - price) / self.atr

    @property
    def side_swing(self) -> str:
        """The swing that would resist this signal: the high for a sell, the low for a buy."""
        return "swing_high" if self.direction == "sell" else "swing_low"

    def low_volume_test(
        self, threshold: float = LOW_VOLUME, min_bars: int = MIN_INSIDE_BARS
    ) -> bool | None:
        """Inside the range for `min_bars`, a 15 m pullback, its volume ratio under `threshold`;
        None when the volume or the 15 m levels are not known yet."""
        if self.volume_ratio is None or self.pullback is None:
            return None
        return self.bars_inside >= min_bars and self.pullback and self.volume_ratio < threshold

    def near(self, within: float = NEAR_ATR) -> bool | None:
        """A level of the signal's side (15 m / 1 h swing on its side, SMA 20) within `within`
        ATRs of the close; None when none of them is known."""
        ds = [
            d
            for tf in TIMEFRAMES
            for name in (self.side_swing, "sma20")
            if (d := self.distance(tf, name)) is not None
        ]
        return None if not ds else min(abs(d) for d in ds) <= within


# --- 1. the replay -------------------------------------------------------------------------------


def higher_sets(series: Sequence[Candle], fractal: int) -> dict[timedelta, IndicatorSet]:
    """The 15 m and 1 h indicator sets from the 5-minute candles (only complete buckets)."""
    return {
        interval: indicator_set(aggregate(series, interval), fractal)
        for interval in TIMEFRAMES.values()
    }


@dataclass(frozen=True)
class Replay:
    """One day's indicators, built once: the 5-minute set (5/5 swings for the §4 stop), its
    ATR, and the 15 m and 1 h sets. Every value is read only where it was known."""

    day: DayData
    five: IndicatorSet
    atrs: list[float | None]
    sets: dict[timedelta, IndicatorSet]
    walls_age: timedelta | None = None
    """None: the newest row known, however old (the recorder's minute rows). Set: a row older
    than this at the close counts as no row (#296: the rows repriced at each 5-minute close)."""

    @classmethod
    def of(
        cls, day: DayData, fractal: int = HIGHER_FRACTAL, walls_age: timedelta | None = None
    ) -> "Replay":
        series = [*day.warmup, *day.candles]
        return cls(
            day,
            indicator_set(series, SWING_FRACTAL),
            atr(series),
            higher_sets(series, fractal),
            walls_age,
        )

    def decide(self, i: int) -> playbook.Decision:
        """The real playbook's decision at the close of the day's candle i."""
        candle = self.day.candles[i]
        now = candle.end
        row = known_walls(self.day.walls, now)
        if row is not None and self.walls_age is not None and now - row.time > self.walls_age:
            row = None
        return playbook.decide(candle, row, playbook.higher_timeframe_levels(self.sets, now), now)

    def signal(self, i: int, decision: playbook.Decision | None = None) -> Signal | None:
        """The signal at candle i's close (and its simulated trade), or None for "nothing"."""
        decision = self.decide(i) if decision is None else decision
        if decision.action is Action.NOTHING:
            return None
        k = len(self.day.warmup) + i
        return _signal(self.day, i, k, decision, self.five, self.atrs, self.sets[FIFTEEN_MIN])


def signals_of_day(
    day: DayData, fractal: int = HIGHER_FRACTAL, walls_age: timedelta | None = None
) -> tuple[list[Signal], int]:
    """(the day's signals taken, the look-to decisions skipped while a trade was open)."""
    if not day.candles:
        return [], 0
    replay = Replay.of(day, fractal, walls_age)
    skipped = 0
    busy = -1  # the day's candle index the open trade ended on
    out: list[Signal] = []
    for i in range(len(day.candles)):
        decision = replay.decide(i)
        if decision.action is Action.NOTHING:
            continue
        if i <= busy:
            skipped += 1
            continue
        signal = replay.signal(i, decision)
        if signal is None:
            continue
        out.append(signal)
        busy = (
            len(day.candles)
            if signal.exit_at is None
            else next(j for j, c in enumerate(day.candles) if c.start == signal.exit_at)
        )
    return out, skipped


def _signal(
    day: DayData,
    i: int,
    k: int,
    decision: playbook.Decision,
    five: IndicatorSet,
    atrs: Sequence[float | None],
    fifteen: IndicatorSet,
) -> Signal | None:
    snap = decision.snapshot
    sell = decision.action is Action.LOOK_TO_SELL
    bounds = snap.call_range if sell else snap.put_range
    other = snap.put_range if sell else snap.call_range
    if bounds is None:
        return None
    direction: Direction = "sell" if sell else "buy"
    entry = snap.close
    stop, stop_reason = initial_stop(
        direction, five.swings, entry, decision.time, bounds[0], bounds[1]
    )
    if abs(entry - stop) <= 0:
        return None
    levels = tuple(snap.higher_timeframes)
    tf15 = next((tf for tf in levels if tf.timeframe == "15m"), None)
    candidates = [(X1, five.ema9[k]), (X2, five.sma20[k])]
    if other is not None:
        candidates.append((WALL, other[1] if sell else other[0]))
    sign = -1.0 if sell else 1.0
    targets = tuple(
        sorted(
            ((n, p) for n, p in candidates if p is not None and sign * (p - entry) > 0),
            key=lambda t: abs(t[1] - entry),
        )
    )
    outcome, r, j = simulate(day.candles, i, direction, entry, stop, targets)
    return Signal(
        day=day.day,
        time=decision.time,
        direction=direction,
        rule=decision.rule.value if decision.rule else "",
        reason=decision.reason,
        regime=snap.regime,
        range_low=bounds[0],
        range_high=bounds[1],
        entry=entry,
        stop=stop,
        stop_reason=stop_reason,
        atr=atrs[k],
        levels=levels,
        bars_inside=bars_inside(five.candles, k, bounds),
        volume_ratio=volume_ratio(fifteen, decision.time),
        pullback=pullback(fifteen, tf15, decision.time, sell),
        targets=targets,
        outcome=outcome,
        r=r,
        exit_at=None if j is None else day.candles[j].start,
    )


# --- 2. the outcome ------------------------------------------------------------------------------


def simulate(
    candles: Sequence[Candle],
    i: int,
    direction: str,
    entry: float,
    stop: float,
    targets: Sequence[tuple[str, float]],
) -> tuple[str, float, int | None]:
    """(outcome, result in R, the index of the candle that ended it) for an entry at candle i's
    close: equal parts at each target, the rest's stop at break-even after the first, the stop
    before a target inside one candle, the day's last close for what is left."""
    sign = -1.0 if direction == "sell" else 1.0
    risk = abs(entry - stop)
    share = 1 / len(targets) if targets else 0.0
    left = 1.0
    hit = 0
    r = 0.0

    def gain(price: float) -> float:
        return sign * (price - entry) / risk

    for j in range(i + 1, len(candles)):
        c = candles[j]
        current = stop if hit == 0 else entry
        against = c.high if sign < 0 else c.low
        if sign * (against - current) <= 0:  # at or beyond the stop
            r += left * gain(current)
            return (STOPPED if hit == 0 else targets[hit - 1][0]), r, j
        favour = c.low if sign < 0 else c.high
        while hit < len(targets) and sign * (favour - targets[hit][1]) >= 0:
            r += share * gain(targets[hit][1])
            left -= share
            hit += 1
        if targets and hit == len(targets):
            return targets[-1][0], r, j
    last = candles[-1].close if len(candles) > i + 1 else entry
    r += left * gain(last)
    return (DAY_END if hit == 0 else targets[hit - 1][0]), r, None


# --- 3. the features -----------------------------------------------------------------------------


def bars_inside(candles: Sequence[Candle], k: int, bounds: tuple[float, float]) -> int:
    """Consecutive 5-minute candles up to k (included) whose high-low reached the range."""
    n = 0
    for c in reversed(candles[: k + 1]):
        if c.high < bounds[0] or c.low > bounds[1]:
            break
        n += 1
    return n


def _last_closed(ind: IndicatorSet, now: datetime) -> int | None:
    closed = [n for n, c in enumerate(ind.candles) if c.end <= now]
    return closed[-1] if closed else None


def volume_ratio(ind: IndicatorSet, now: datetime, period: int = VOLUME_PERIOD) -> float | None:
    """The last 15 m candle closed by `now`: its volume ÷ the mean of the `period` before it."""
    last = _last_closed(ind, now)
    if last is None or last < period:
        return None
    mean = sum(c.volume for c in ind.candles[last - period : last]) / period
    return ind.candles[last].volume / mean if mean > 0 else None


def pullback(
    ind: IndicatorSet, levels: TimeframeLevels | None, now: datetime, sell: bool
) -> bool | None:
    """The last 15 m candle closed by `now` touched the 15 m SMA 20 or the latest confirmed swing
    on the signal's side (the high for a sell); None when neither level is known yet."""
    last = _last_closed(ind, now)
    if last is None or levels is None:
        return None
    c = ind.candles[last]
    swing = levels.swing_high if sell else levels.swing_low
    known = [p for p in (levels.sma20, swing) if p is not None]
    if not known:
        return None
    return any(c.low <= p <= c.high for p in known)


# --- 4. analysis ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Expectancy:
    n: int
    mean: float | None
    low: float | None  # the 95 % interval (normal approximation), None below 2 cases
    high: float | None


def expectancy(rs: Iterable[float]) -> Expectancy:
    xs = list(rs)
    n = len(xs)
    if n == 0:
        return Expectancy(0, None, None, None)
    mean = sum(xs) / n
    if n < 2:
        return Expectancy(n, mean, None, None)
    sd = math.sqrt(sum((x - mean) ** 2 for x in xs) / (n - 1))
    half = Z95 * sd / math.sqrt(n)
    return Expectancy(n, mean, mean - half, mean + half)


def difference(a: Sequence[float], b: Sequence[float]) -> tuple[float, float, float] | None:
    """(mean a - mean b, low, high): the 95 % interval of the difference (Welch, normal)."""
    if len(a) < 2 or len(b) < 2:
        return None
    ea, eb = expectancy(a), expectancy(b)
    assert ea.mean is not None and eb.mean is not None
    va = sum((x - ea.mean) ** 2 for x in a) / (len(a) - 1)
    vb = sum((x - eb.mean) ** 2 for x in b) / (len(b) - 1)
    se = math.sqrt(va / len(a) + vb / len(b))
    diff = ea.mean - eb.mean
    return diff, diff - Z95 * se, diff + Z95 * se


def distance_bucket(d: float | None) -> str:
    if d is None:
        return "not known yet"
    a = abs(d)
    return "< 0.5 ATR" if a < 0.5 else "0.5-1 ATR" if a < 1 else "1-2 ATR" if a < 2 else "≥ 2 ATR"


def inside_bucket(s: Signal) -> str:
    n = s.bars_inside
    return "1 bar" if n == 1 else "2-3 bars" if n <= 3 else "4-6 bars" if n <= 6 else "≥ 7 bars"


def volume_bucket(s: Signal) -> str:
    v = s.volume_ratio
    if v is None:
        return "not known yet"
    return "< 0.7" if v < LOW_VOLUME else "0.7-1" if v < 1 else "≥ 1"


def _flag(value: bool | None, yes: str, no: str) -> str:
    return "not known yet" if value is None else yes if value else no


ORDER = [
    "< 0.5 ATR",
    "0.5-1 ATR",
    "1-2 ATR",
    "≥ 2 ATR",
    "1 bar",
    "2-3 bars",
    "4-6 bars",
    "≥ 7 bars",
    "< 0.7",
    "0.7-1",
    "≥ 1",
    "not known yet",
]


def _order(name: str) -> tuple[int, str]:
    return (ORDER.index(name) if name in ORDER else len(ORDER), name)


Key = Callable[[Signal], str]


def _distance_key(tf: str, name: str) -> Key:
    return lambda s: distance_bucket(s.distance(tf, name))


SIDES = (("sell", "Sells at the call range"), ("buy", "Buys at the put range"))


def side_buckets(direction: str) -> list[tuple[str, Key]]:
    """The distance tables of one side: its own swing (high for sells) and SMA 20, 15 m and 1 h."""
    swing = "swing_high" if direction == "sell" else "swing_low"
    return [
        (f"distance to the {tf.replace('m', ' m').replace('h', ' h')} {LEVEL_NAMES[name]}", key)
        for tf in TIMEFRAMES
        for name in (swing, "sma20")
        for key in [_distance_key(tf, name)]
    ]


BUCKETS: list[tuple[str, Key]] = [
    ("All signals", lambda s: "all"),
    (
        "Side",
        lambda s: "sell at the call range" if s.direction == "sell" else "buy at the put range",
    ),
    ("Rule", lambda s: s.rule),
    ("Regime", lambda s: s.regime or "unknown"),
    ("Time inside the range (5-minute bars)", inside_bucket),
    ("15 m pullback volume ÷ its 20-bar average", volume_bucket),
    (
        "Low-volume test (fixed thresholds)",
        lambda s: _flag(s.low_volume_test(), "a low-volume test", "no test"),
    ),
]


def _r(x: float | None) -> str:
    return "-" if x is None else f"{x:+.2f} R"


def bucket_table(signals: Sequence[Signal], key: Key) -> list[str]:
    lines = [
        "| Bucket | n | Stopped / X1 / X2 / wall / day end | Expectancy | 95 % CI | Verdict |",
        "|---|---|---|---|---|---|",
    ]
    for name in sorted({key(s) for s in signals}, key=_order):
        mine = [s for s in signals if key(s) == name]
        e = expectancy(s.r for s in mine)
        counts = " / ".join(str(sum(s.outcome == o for s in mine)) for o in OUTCOMES)
        ci = "-" if e.low is None or e.high is None else f"[{e.low:+.2f}, {e.high:+.2f}] R"
        verdict = TOO_FEW if e.n < MIN_CASES else "enough cases"
        lines.append(f"| {name} | {e.n} | {counts} | {_r(e.mean)} | {ci} | {verdict} |")
    return lines


def compare(
    a: Sequence[float], b: Sequence[float], names: tuple[str, str], words: tuple[str, str, str]
) -> str:
    """One pre-registered comparison: a vs b, with "too few" below 30 on either side.
    `words`: what a > b, a < b and no difference mean."""
    ea, eb = expectancy(a), expectancy(b)
    head = f"{names[0]}: {_r(ea.mean)} (n = {ea.n}); {names[1]}: {_r(eb.mean)} (n = {eb.n})"
    if ea.n < MIN_CASES or eb.n < MIN_CASES:
        return f"{head}. **{TOO_FEW}.**"
    ci = difference(a, b)
    assert ci is not None
    shown = f"difference {ci[0]:+.2f} R [{ci[1]:+.2f}, {ci[2]:+.2f}]"
    word = words[0] if ci[1] > 0 else words[1] if ci[2] < 0 else words[2]
    return f"{head}; {shown}. **{word}.**"


def stronger_test(signals: Sequence[Signal]) -> str:
    near = [s.r for s in signals if s.near() is True]
    far = [s.r for s in signals if s.near() is False]
    return compare(
        near,
        far,
        (f"a level of its side within {NEAR_ATR:g} ATR", "none within it"),
        (
            "Near a level, the signal does better (supports 'stronger')",
            "Near a level, the signal does worse (against 'stronger')",
            "No difference shown",
        ),
    )


def weaker_test(
    signals: Sequence[Signal], threshold: float = LOW_VOLUME, min_bars: int = MIN_INSIDE_BARS
) -> str:
    flagged = [s.r for s in signals if s.low_volume_test(threshold, min_bars) is True]
    rest = [s.r for s in signals if s.low_volume_test(threshold, min_bars) is False]
    return compare(
        flagged,
        rest,
        ("a low-volume test", "no test"),
        (
            "After a low-volume test the signal does better (against 'weaker')",
            "After a low-volume test the signal does worse (supports 'weaker')",
            "No difference shown",
        ),
    )


@dataclass(frozen=True)
class WalkForward:
    days: int  # days predicted
    flagged: list[float]  # out-of-sample results of the signals the day's threshold flagged
    rest: list[float]
    thresholds: dict[float, int]  # how many days used each threshold


def walk_forward(signals: Sequence[Signal], min_bars: int = MIN_INSIDE_BARS) -> WalkForward:
    """The low-volume test out of sample: each day, the threshold (of `THRESHOLDS`) whose flagged
    signals did worst against the rest on the earlier days only (at least `MIN_TRAIN_GROUP` on
    each side), applied to that day's signals. A day with no eligible threshold is skipped."""
    known = [s for s in signals if s.low_volume_test(1.0, min_bars) is not None]
    flagged: list[float] = []
    rest: list[float] = []
    used: dict[float, int] = {}
    days = 0
    for d in sorted({s.day for s in known}):
        train = [s for s in known if s.day < d]
        best: tuple[float, float] | None = None
        for t in THRESHOLDS:
            yes = [s.r for s in train if s.low_volume_test(t, min_bars)]
            no = [s.r for s in train if not s.low_volume_test(t, min_bars)]
            if len(yes) < MIN_TRAIN_GROUP or len(no) < MIN_TRAIN_GROUP:
                continue
            drop = sum(yes) / len(yes) - sum(no) / len(no)
            if best is None or drop < best[1]:
                best = (t, drop)
        if best is None:
            continue
        days += 1
        used[best[0]] = used.get(best[0], 0) + 1
        for s in known:
            if s.day == d:
                (flagged if s.low_volume_test(best[0], min_bars) else rest).append(s.r)
    return WalkForward(days, flagged, rest, used)


def walk_forward_text(wf: WalkForward) -> str:
    if wf.days == 0:
        return (
            "**Not run: no day had enough earlier signals** "
            f"(at least {MIN_TRAIN_GROUP} flagged and {MIN_TRAIN_GROUP} not, for a threshold)."
        )
    used = ", ".join(f"{t:g} on {n} day(s)" for t, n in sorted(wf.thresholds.items()))
    return f"{wf.days} day(s) predicted; thresholds chosen: {used}. " + compare(
        wf.flagged,
        wf.rest,
        ("flagged out of sample", "not flagged"),
        (
            "Out of sample, the flagged signals do better (against 'weaker')",
            "Out of sample, the flagged signals' expectancy drops (supports 'weaker')",
            "No drop shown out of sample",
        ),
    )


# --- 5. the report -------------------------------------------------------------------------------


def _atr(x: float | None) -> str:
    return "-" if x is None else f"{x:+.1f}"


def case_row(s: Signal) -> str:
    ds = " | ".join(
        _atr(s.distance(tf, n)) for tf in TIMEFRAMES for n in ("swing_high", "swing_low", "sma20")
    )
    vol = "-" if s.volume_ratio is None else f"{s.volume_ratio:.2f}"
    test = _flag(s.low_volume_test(), "yes", "no").replace("not known yet", "-")
    return (
        f"| {s.time:%Y-%m-%d %H:%M} | {s.direction} | {s.rule} | {s.regime or '-'} "
        f"| {s.entry:,.1f} | {s.stop:,.1f} | {s.risk:,.1f} | {_num(s.atr)} | {ds} "
        f"| {s.bars_inside} | {vol} | {test} | {s.outcome} | {s.r:+.2f} |"
    )


def _num(x: float | None) -> str:
    return "-" if x is None else f"{x:,.1f}"


CASE_HEADER = [
    "| Signal (UTC) | Side | Rule | Regime | Entry | Stop | R (USD) | ATR | 15 m high | 15 m low "
    "| 15 m SMA | 1 h high | 1 h low | 1 h SMA | Bars inside | 15 m vol ratio | Test "
    "| Outcome | Result |",
    "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
]


def report(
    signals: Sequence[Signal],
    days: Sequence[date],
    skipped: int = 0,
    fractal: int = HIGHER_FRACTAL,
    max_rows: int = MAX_TABLE_ROWS,
) -> str:
    """The results section of `docs/research/higher-timeframe-levels.md`, as Markdown."""
    span = f"{min(days)} to {max(days)}" if days else "none"
    e = expectancy(s.r for s in signals)
    lines = [
        f"Days studied: **{len(days)}** ({span}). "
        f"Swing fractal on 15 m and 1 h: {fractal}/{fractal}.",
        f"Signals: **{len(signals)}** taken ({skipped} more look-to decisions came while a "
        f"simulated trade was open). Expectancy of all: {_r(e.mean)}.",
        "",
        f"**'Stronger' (pre-registered):** {stronger_test(signals)}",
        "",
        f"**'Weaker', fixed thresholds (volume < {LOW_VOLUME:g}, ≥ {MIN_INSIDE_BARS} bars "
        f"inside):** {weaker_test(signals)}",
        "",
        f"**'Weaker', out of sample (walk-forward by day):** "
        f"{walk_forward_text(walk_forward(signals))}",
        "",
        "**'Weaker' for sells at the call range only, out of sample:** "
        f"{walk_forward_text(walk_forward([s for s in signals if s.direction == 'sell']))}",
        "",
    ]
    for title, key in BUCKETS:
        lines += [f"**{title}**", "", *bucket_table(signals, key), ""]
    for direction, side in SIDES:
        mine = [s for s in signals if s.direction == direction]
        for title, key in side_buckets(direction):
            lines += [f"**{side}: {title}**", "", *bucket_table(mine, key), ""]
    shown = list(signals)[-max_rows:]
    more = len(signals) - len(shown)
    lines += [
        "**The signals** (distances signed, (close - level) ÷ ATR)"
        + (f" (the latest {len(shown)}; {more} older ones not shown)" if more else ""),
        "",
        *CASE_HEADER,
        *(case_row(s) for s in shown),
    ]
    return "\n".join(lines)


# --- reading the stores (read-only) ------------------------------------------------------------


def study(
    days: Sequence[DayData], fractal: int = HIGHER_FRACTAL, walls_age: timedelta | None = None
) -> tuple[list[Signal], int]:
    signals: list[Signal] = []
    skipped = 0
    for d in days:
        found, n = signals_of_day(d, fractal, walls_age)
        signals += found
        skipped += n
    return signals, skipped


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--root", type=Path, required=True, help="the data root (read only)")
    parser.add_argument("--asset", default="BTC")
    parser.add_argument("--instrument", default="BTC-PERPETUAL")
    parser.add_argument("--fractal", type=int, default=HIGHER_FRACTAL, help="15 m / 1 h swing n")
    parser.add_argument("--rows", type=int, default=MAX_TABLE_ROWS, help="signals in the table")
    parser.add_argument("--report", type=Path, help="write the results into this Markdown file")
    args = parser.parse_args(argv)
    days = load_days(args.root, args.asset, args.instrument)
    signals, skipped = study(days, args.fractal)
    results = report(signals, [d.day for d in days], skipped, args.fractal, args.rows)
    if args.report:
        args.report.write_text(replace_results(args.report.read_text(), results))
    else:
        print(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
