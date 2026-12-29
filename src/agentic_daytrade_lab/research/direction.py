"""Was the direction right? The look-to-buy and look-to-sell decisions measured (E5, tier none).

**The owner (2026-12-29):** "We need to focus on fixing the direction. We are taking wrong
decisions with the look to buy and look to sell... Can you run a study about the rules to Look
to sell and Look to buy, how many times they are right and wrong? What are the rules that are
making us guess wrong?"

**The decisions.** *Backtest*: the playbook replay's 5-minute decisions on the live rules
(`first_exit_target.LIVE`, C3-C5 out of the way), walls repriced at each 5-minute close from
the recorded open interest, candles used only after they close. Each look-to decision the replay
records (`Replay._record`: the close-inside and rejection rules, the trend continuation and its
pullback, whether a trade was open or not) is a row of kind `decision`. Two more kinds, for the
baselines: `blocked`, a close at the put range in negative gamma, where the playbook refused a
buy (PRD E4 §2); `none`, every other 5-minute close with a walls row and no decision. *Live*: the
bot's journaled signals on testnet (the monitor's read-only `/api/journal`, a GET on
localhost), measured on the monitor's 30 s candles. Never mixed with the backtest in one number.

**Outcome 1, the direction** (independent of the entries and the exits): from the decision
candle's close, does the price travel one range width (the decision's wall range, high - low)
in the decided direction before one range width against? Read on the 30 s bars after the close
within 30, 60 (primary) and 120 minutes: `right`, `wrong`, `neither` (no barrier by the
horizon), `both` (one 30 s bar reached both: unknown order, counted with neither). A window
with under 90 % of its 30 s bars (flat filler bars, #294, are missing, not quiet) has no outcome.
The hit rate is right / (right + wrong). On the same decisions the opposite direction's hit rate
is exactly 1 - it (the barriers are symmetric), so "the opposite beats it" is the same test as
"the hit rate's interval is under 50 %"; the playbook outcome below is where the opposite differs.

**Outcome 2, the playbook's**: a one-slice trade entered at the decision close, with the
playbook's initial stop (`entries.initial_stop`: the previous 5-minute swing, capped at the
range's edge, PRD §4) and the first exit the bot would rest (`exits.resting_exits` on that
slice, the replay's exit settings: the nearest EMA 9 or SMA 20 beyond the entry range paying its
fees, else the ladder), both fixed at the decision. Within 120 minutes: `x1` (traded one tick
through), `stop` (checked first in a bar, the worse order) or `neither` (closed at the 120-min
close). Net bp: the entry taker (0.05 %), X1 a resting limit (maker, 0 %, as the replay), the
stop and the time exit taker. The same for the opposite direction (its own stop and first exit).

**Excursions:** MFE and MAE in bp at 30/60/120 minutes, in the decided direction.

**Context per decision** (known at the close only): the rule, the wall's side and rank, the
gamma regime, the day type (the walls row's: quiet, normal, high), the session (UTC), the
15-minute and 1-hour swing high, swing low and SMA 20 (2-candle swings, as the bot journals;
the signed distance in bp), the 30 s and 5-minute SMA 200 (side, slope over 30 min in bp, the
close's crossings of it over the last 30 min: #417), EMA 9 vs SMA 20 and RSI 14 on 5 minutes,
the flow gate at the close in the decided direction (missing on bars with no aggressor side),
whether the replay opened a build and whether it filled (`entered`).

**Statistics:** Wilson 95 % intervals; consecutive decisions are not independent (a close
inside a range fires every 5 minutes), so each bucket also has a day-clustered bootstrap
interval, and the headline is also given on *episodes* (the first decision of a run of the same
direction on consecutive closes). Held out: the decisions from `playbook_study.OOS_FROM`
(2026-11-26, ~25 % of the days), never used to choose. Buckets under 30 are thin.

**The decision rule** (the owner's): a bucket is a **candidate to change** when it has n >= 30
and an interval under 50 % in sample, and the same in the held-out days (n >= 30, Wilson upper
bound < 50 %); or when the opposite direction's playbook expectancy beats it with the paired
interval above 0 in both. Anything else under 50 % is **watch**. A proposal, never a change:
the rules are tier 2 and the owner decides.

**The rows** (`ROWS_SCHEMA`, for the entry study that follows): one Parquet file per source in
the cache (`rows-backtest-<first>-<last>.parquet`, `rows-live.parquet`), one row per 5-minute
close studied; the columns are `COLUMNS`, documented in the report.
"""

import bisect
import json
import math
import re
import time
import types
import typing
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.candles import aggregate as aggregate_candles
from agentic_daytrade_lab.data.indicators import (
    HIGHER_SWING_FRACTAL,
    SWING_FRACTAL,
    IndicatorSet,
    SwingKind,
    indicator_set,
)
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import first_exit_target as fe
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook_replay import (
    DAY,
    Replay,
    ReplayConfig,
    RepricedWalls,
    candles,
    first_bar_at,
    location,
)
from agentic_daytrade_lab.research.stable_walls_study import check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, Bars, ResearchStore, aggregate
from agentic_daytrade_lab.research.wall_magnet import wilson
from agentic_daytrade_lab.trading import entries, exits, playbook
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule

KEY = "direction"
ROWS_SCHEMA = 1
"""The rows' format version: a column renamed or removed bumps it (the entry study reads it)."""
HORIZONS = (30, 60, 120)
PRIMARY = 60
PLAYBOOK_MINUTES = 120
COVERAGE = 0.9
"""A window needs this share of its 30 s bars (filler bars are missing) to have an outcome."""
MIN_N = 30
BOOT = 1000
SEED = 2026_12_29
LOAD = 6.0
"""Heavy runs stop above this 1-minute load average (`check_load`): the live bot runs here."""
TAKER_BP = 5.0
MAKER_BP = 0.0
TICK = 0.5
SLICE_USD = 10_000.0
FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
SMA_LONG = 200
SLOPE_MIN = 30
LIVE_URL = "http://127.0.0.1:8000"
LIVE_FIRST = date(2026, 12, 19)

DECISION, BLOCKED, NONE = "decision", "blocked", "none"
RIGHT, WRONG, NEITHER, BOTH = "right", "wrong", "neither", "both"
UP, DOWN = "up", "down"
X1_HIT, STOP_HIT = "x1", "stop"


# --------------------------------------------------------------------------- the rows


@dataclass
class DecisionRow:
    """One 5-minute close studied. Prices in USD, distances in bp of the close (signed: close -
    level), times ISO 8601 UTC. None: not known (never a zero for a missing value)."""

    source: str  # "backtest" or "live"
    kind: str  # "decision", "blocked" (no buy: negative gamma), "none" (no decision)
    time: str  # the 5-minute close (the decision candle's end)
    day: str
    oos: bool  # in the held-out days (from playbook_study.OOS_FROM)
    direction: str | None  # "buy" or "sell"; None for kind "none"
    rule: str | None  # "close inside", "rejection", "trend continuation", "continuation pullback"
    reason: str
    episode_start: bool  # the first decision of a run of the same direction on adjacent closes
    wall_side: str | None  # "put" or "call"
    rank: int | None
    regime: str  # "positive", "negative", "neutral", "unknown"
    day_type: str | None  # "quiet" (weekend/holiday), "normal", "high"
    session: str
    where: str | None  # in a range, between ranges, no walls row (the backtest's)
    close: float
    range_low: float | None
    range_high: float | None
    width: float | None  # the barrier: the range's high - low (kind none: the day's width)
    opened: bool | None  # the replay opened a build on it (no trade was open)
    entered: bool | None  # ... and it filled
    flow_go: bool | None  # the flow gate at the close, in `direction` (None: not recorded)
    ema9: float | None
    sma20: float | None
    rsi14: float | None
    d15_swing_high_bp: float | None
    d15_swing_low_bp: float | None
    d15_sma20_bp: float | None
    d1h_swing_high_bp: float | None
    d1h_swing_low_bp: float | None
    d1h_sma20_bp: float | None
    sma200_30s: float | None
    sma200_30s_slope_bp: float | None  # over the last 30 min, bp of the close
    sma200_30s_cross: int | None  # the 30 s closes' crossings of it over the last 30 min
    sma200_5m: float | None
    sma200_5m_slope_bp: float | None
    sma200_5m_cross: int | None  # the 5-minute closes' crossings over the last 30 min (6)
    # outcome 1, raw: which barrier came first ("up", "down", "both", "neither"; None: missing)
    first_30: str | None
    first_60: str | None
    first_120: str | None
    up_30_bp: float | None  # the highest high above the close (MFE of a buy, MAE of a sell)
    down_30_bp: float | None
    up_60_bp: float | None
    down_60_bp: float | None
    up_120_bp: float | None
    down_120_bp: float | None
    # outcome 1 in the decided direction ("right", "wrong", "neither", "both"; None)
    hit_30: str | None
    hit_60: str | None
    hit_120: str | None
    # outcome 2, the playbook's, decided and opposite
    stop: float | None
    x1: float | None
    pb: str | None  # "x1", "stop", "neither"; None: no stop or no first exit
    pb_bp: float | None  # net of fees
    stop_opp: float | None
    x1_opp: float | None
    pb_opp: str | None
    pb_opp_bp: float | None
    schema: int = ROWS_SCHEMA


COLUMNS = tuple(f.name for f in fields(DecisionRow))


def hit_of(first: str | None, direction: str | None) -> str | None:
    """The raw barrier outcome in the decided direction."""
    if first is None or direction is None:
        return None
    if first in (UP, DOWN):
        return RIGHT if (first == UP) == (direction == "buy") else WRONG
    return first


def flipped(hit: str | None) -> str | None:
    return {RIGHT: WRONG, WRONG: RIGHT}.get(hit or "", hit)


# --------------------------------------------------------------------------- prices and outcomes


@dataclass(frozen=True)
class Prices:
    """30 s bars as arrays; `ok` False for a filler bar (no volume: missing)."""

    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    ok: np.ndarray

    @staticmethod
    def of(bars: Bars) -> "Prices":
        return Prices(bars.t, bars.o, bars.h, bars.low, bars.c, np.asarray(bars.v > 0))

    def window(self, start: int, minutes: int) -> tuple[int, int, bool]:
        """Bars starting in [start, start + minutes): (i0, i1, enough of them)."""
        i0 = int(np.searchsorted(self.t, start))
        i1 = int(np.searchsorted(self.t, start + minutes * 60))
        have = int(np.sum(self.ok[i0:i1]))
        return i0, i1, have >= COVERAGE * minutes * 2


def barrier(p: Prices, start: int, entry: float, width: float, minutes: int) -> str | None:
    """Which of entry ± width the 30 s bars from `start` reach first within `minutes`."""
    i0, i1, enough = p.window(start, minutes)
    if not enough or width <= 0:
        return None
    ok = p.ok[i0:i1]
    up = (p.h[i0:i1] >= entry + width) & ok
    dn = (p.low[i0:i1] <= entry - width) & ok
    iu = int(np.argmax(up)) if up.any() else None
    idn = int(np.argmax(dn)) if dn.any() else None
    if iu is None and idn is None:
        return NEITHER
    if iu is not None and idn is not None and iu == idn:
        return BOTH
    if idn is None or (iu is not None and iu < idn):
        return UP
    return DOWN


def excursions(p: Prices, start: int, entry: float, minutes: int) -> tuple[float, float] | None:
    """(the highest high above the entry, the lowest low below it), bp of the entry, >= 0."""
    i0, i1, enough = p.window(start, minutes)
    if not enough:
        return None
    ok = p.ok[i0:i1]
    hi = float(np.max(p.h[i0:i1][ok]))
    lo = float(np.min(p.low[i0:i1][ok]))
    return max(hi - entry, 0.0) / entry * 1e4, max(entry - lo, 0.0) / entry * 1e4


def playbook_outcome(
    p: Prices,
    start: int,
    direction: str,
    entry: float,
    stop: float | None,
    x1: float | None,
    minutes: int = PLAYBOOK_MINUTES,
    tick: float = TICK,
) -> tuple[str, float] | None:
    """One slice from `entry`: X1 (traded one tick through, maker) or the stop (checked first in
    a bar, taker, at the open on a gap), else closed at the horizon's last close (taker)."""
    if stop is None or x1 is None:
        return None
    s = 1.0 if direction == "buy" else -1.0
    if s * (entry - stop) <= 0 or s * (x1 - entry) <= 0:
        return None
    i0, i1, enough = p.window(start, minutes)
    if not enough:
        return None
    for j in range(i0, i1):
        if not p.ok[j]:
            continue
        lo, hi, op = p.low[j], p.h[j], p.o[j]
        if (lo <= stop) if s > 0 else (hi >= stop):
            fill = min(stop, op) if s > 0 else max(stop, op)
            return STOP_HIT, s * (fill - entry) / entry * 1e4 - 2 * TAKER_BP
        if (hi >= x1 + tick) if s > 0 else (lo <= x1 - tick):
            return X1_HIT, s * (x1 - entry) / entry * 1e4 - TAKER_BP - MAKER_BP
    last = int(np.flatnonzero(p.ok[i0:i1])[-1]) + i0
    return NEITHER, s * (float(p.c[last]) - entry) / entry * 1e4 - 2 * TAKER_BP


# --------------------------------------------------------------------------- context features


def rolling_mean(x: np.ndarray, n: int) -> np.ndarray:
    """The mean of the last n values at each index (NaN before n)."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.r_[0.0, x.astype(np.float64)])
        out[n - 1 :] = (cs[n:] - cs[:-n]) / n
    return out


def crossings(close: np.ndarray, avg: np.ndarray, k: int, bars: int) -> int | None:
    """How many times the close crossed `avg` over the `bars` bars ending at k."""
    a = k - bars
    if a < 0 or not np.all(np.isfinite(avg[a : k + 1])):
        return None
    side = np.sign(close[a : k + 1] - avg[a : k + 1])
    side = side[side != 0]
    return int(np.sum(side[1:] != side[:-1])) if len(side) > 1 else 0


@dataclass(frozen=True)
class Sma200:
    """One timeframe's SMA 200 over its closes, read at index k."""

    close: np.ndarray
    avg: np.ndarray
    slope_bars: int

    @staticmethod
    def of(close: np.ndarray, slope_bars: int) -> "Sma200":
        return Sma200(close, rolling_mean(close, SMA_LONG), slope_bars)

    def at(self, k: int) -> tuple[float | None, float | None, int | None]:
        if k < 0 or k >= len(self.avg) or not math.isfinite(self.avg[k]):
            return None, None, None
        j = k - self.slope_bars
        slope = None
        if j >= 0 and math.isfinite(self.avg[j]):
            slope = float((self.avg[k] - self.avg[j]) / self.close[k] * 1e4)
        return float(self.avg[k]), slope, crossings(self.close, self.avg, k, self.slope_bars)


@dataclass(frozen=True)
class HigherLevels:
    """The 15 m or 1 h swing high, swing low and SMA 20 known at a time (`bisect`, not a scan;
    the same values as `playbook.higher_timeframe_levels`)."""

    ends: list[int]
    sma20: list[float | None]
    high_known: list[int]
    high_price: list[float]
    low_known: list[int]
    low_price: list[float]

    @staticmethod
    def of(c5: Sequence[Candle], interval: timedelta) -> "HigherLevels":
        ind = indicator_set(aggregate_candles(list(c5), interval), HIGHER_SWING_FRACTAL)
        highs = [s for s in ind.swings if s.kind == SwingKind.HIGH]
        lows = [s for s in ind.swings if s.kind == SwingKind.LOW]
        highs.sort(key=lambda s: s.known_at)
        lows.sort(key=lambda s: s.known_at)
        return HigherLevels(
            [int(c.end.timestamp()) for c in ind.candles],
            ind.sma20,
            [int(s.known_at.timestamp()) for s in highs],
            [s.price for s in highs],
            [int(s.known_at.timestamp()) for s in lows],
            [s.price for s in lows],
        )

    def at(self, now: int) -> tuple[float | None, float | None, float | None]:
        i = bisect.bisect_right(self.ends, now) - 1
        sma = self.sma20[i] if i >= 0 else None
        h = bisect.bisect_right(self.high_known, now) - 1
        lo = bisect.bisect_right(self.low_known, now) - 1
        return (
            self.high_price[h] if h >= 0 else None,
            self.low_price[lo] if lo >= 0 else None,
            sma,
        )


def _bp(close: float, level: float | None) -> float | None:
    return None if level is None else (close - level) / close * 1e4


@dataclass(frozen=True)
class Context:
    """Everything a row's context needs, built once from the 30 s bars."""

    prices: Prices
    c5: list[Candle]
    c5_end: list[int]
    s30: Sma200
    s5: Sma200
    tf15: HigherLevels
    tf1h: HigherLevels

    @staticmethod
    def of(bars: Bars, c5: list[Candle] | None = None) -> "Context":
        if c5 is None:
            five, last = aggregate(bars, FIVE)
            agg = np.isfinite(bars.buy)[np.asarray(last, dtype=np.int64)]
            c5 = candles(five, FIVE, agg.astype(bool))
        return Context(
            Prices.of(bars),
            c5,
            [int(c.end.timestamp()) for c in c5],
            Sma200.of(bars.c, SLOPE_MIN * 2),
            Sma200.of(np.array([c.close for c in c5]), SLOPE_MIN // 5),
            HigherLevels.of(c5, timedelta(minutes=15)),
            HigherLevels.of(c5, timedelta(hours=1)),
        )

    def bar_closing(self, now: int) -> int:
        """The 30 s bar whose close is `now` (or the last before it)."""
        return int(np.searchsorted(self.prices.t, now - 30, side="right")) - 1

    def five_closing(self, now: int) -> int:
        return bisect.bisect_right(self.c5_end, now) - 1

    def indicators(self, five: int) -> IndicatorSet:
        """The 5-minute set the replay reads at that close (the last 2 days, `_indicators`)."""
        end = self.c5_end[five]
        first = bisect.bisect_left(self.c5_end, end - 2 * DAY)
        return indicator_set(self.c5[first : five + 1], SWING_FRACTAL)

    def features(self, now: int, close: float) -> dict[str, Any]:
        k = self.bar_closing(now)
        f = self.five_closing(now)
        a30, sl30, x30 = self.s30.at(k)
        a5, sl5, x5 = self.s5.at(f)
        h15, l15, m15 = self.tf15.at(now)
        h1, l1, m1 = self.tf1h.at(now)
        return {
            "d15_swing_high_bp": _bp(close, h15),
            "d15_swing_low_bp": _bp(close, l15),
            "d15_sma20_bp": _bp(close, m15),
            "d1h_swing_high_bp": _bp(close, h1),
            "d1h_swing_low_bp": _bp(close, l1),
            "d1h_sma20_bp": _bp(close, m1),
            "sma200_30s": a30,
            "sma200_30s_slope_bp": sl30,
            "sma200_30s_cross": x30,
            "sma200_5m": a5,
            "sma200_5m_slope_bp": sl5,
            "sma200_5m_cross": x5,
        }

    def outcomes(self, now: int, close: float, width: float | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for m in HORIZONS:
            out[f"first_{m}"] = (
                None if width is None else barrier(self.prices, now, close, width, m)
            )
            ex = excursions(self.prices, now, close, m)
            out[f"up_{m}_bp"], out[f"down_{m}_bp"] = (None, None) if ex is None else ex
        return out


# --------------------------------------------------------------------------- the plan


def plan(
    direction: Direction,
    close: float,
    now: datetime,
    bounds: tuple[float, float],
    ind: IndicatorSet,
    market: exits.Market5m | None,
    row: WallRow | None,
    settings: exits.ExitSettings,
) -> tuple[float | None, float | None]:
    """(the playbook's initial stop, the first exit it would rest) for one slice at `close`."""
    stop, _ = entries.initial_stop(direction, ind.swings, close, now, bounds[0], bounds[1])
    if market is None:
        return stop, None
    side: exits.Side = "long" if direction == "buy" else "short"
    pos = exits.Position(
        side=side,
        slices=(exits.Slice("d-1", close, SLICE_USD, SLICE_USD, stop),),
        entry_range=bounds,
    )
    if row is not None:
        pos = exits.aim(pos, exits.wall_ranges(row, side), bounds, close)
    rest = exits.resting_exits(pos, market, settings)
    return stop, (rest[0].level if rest else None)


Levels = tuple[float | None, float | None, float | None, float | None]
"""(stop, first exit, the opposite's stop, the opposite's first exit)."""


def opposite(direction: str) -> Direction:
    return "sell" if direction == "buy" else "buy"


def regime_name(regime: str | None) -> str:
    r = (regime or "").upper()
    if r.startswith("POS"):
        return "positive"
    if r.startswith("NEG"):
        return "negative"
    if r.startswith("NEUTRAL"):
        return "neutral"
    return "unknown"


# --------------------------------------------------------------------------- the backtest


@dataclass
class Captured:
    """What the replay knew at a decision (or a refusal, or a quiet close), kept small."""

    kind: str
    time: datetime
    k: int
    direction: Direction | None
    rule: str | None
    reason: str
    regime: str | None
    wall_side: str | None
    rank: int | None
    bounds: tuple[float, float] | None
    close: float
    day_type: str | None
    half_width_pct: float | None
    where: str
    opened: bool | None
    flow_go: bool | None
    ema9: float | None
    sma20: float | None
    rsi14: float | None
    stop: float | None = None
    x1: float | None = None
    stop_opp: float | None = None
    x1_opp: float | None = None


class DecisionReplay(Replay):
    """The replay, unchanged, with what each 5-minute close decided captured (`captured`)."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.captured: list[Captured] = []
        self._new: list[tuple[Decision, bool]] = []
        self._ind: tuple[int, IndicatorSet] | None = None

    def _indicators(self, five: int) -> IndicatorSet:
        ind = super()._indicators(five)
        self._ind = (five, ind)
        return ind

    def _record(self, d: Decision, opened: bool) -> None:
        super()._record(d, opened)
        self._new.append((d, opened))

    def _on_5m(self, five: int, k: int, now: datetime, row: WallRow | None) -> None:
        self._new = []
        super()._on_5m(five, k, now, row)
        ind = self._ind[1] if self._ind is not None and self._ind[0] == five else None
        market = self.market if self.market is not None and self.market.time == now else None
        seen = False
        for d, opened in self._new:
            seen = True
            direction: Direction = "buy" if d.action is Action.LOOK_TO_BUY else "sell"
            self._capture(DECISION, d, direction, k, now, row, ind, market, opened)
        if seen or row is None:
            return
        raw = _raw_decision(self.s.c5[five], row, now)
        if raw.reason.startswith("negative gamma: no buys"):
            self._capture(BLOCKED, raw, "buy", k, now, row, ind, market, None)
            return
        close = self.s.c5[five].close
        self.captured.append(
            Captured(
                NONE,
                now,
                k,
                None,
                None,
                raw.reason,
                row.regime,
                None,
                None,
                None,
                close,
                row.day_type,
                row.half_width_pct,
                location(close, row),
                None,
                None,
                None,
                None,
                None,
            )
        )

    def _capture(
        self,
        kind: str,
        d: Decision,
        direction: Direction,
        k: int,
        now: datetime,
        row: WallRow | None,
        ind: IndicatorSet | None,
        market: exits.Market5m | None,
        opened: bool | None,
    ) -> None:
        snap = d.snapshot
        wall = snap.wall
        bounds = (
            wall.bounds
            if wall is not None
            else (snap.put_range if direction == "buy" else snap.call_range)
        )
        go = None
        if self.agg[k]:
            go = entries.flow_gate(self.real_flow(k), direction, now, self.entry_settings).go
        c = Captured(
            kind,
            now,
            k,
            direction,
            d.rule.value if d.rule else None,
            d.reason,
            snap.regime,
            wall.side if wall else None,
            wall.rank if wall else None,
            bounds,
            snap.close,
            row.day_type if row else None,
            row.half_width_pct if row else None,
            location(snap.close, row),
            opened,
            go,
            market.ema9 if market else None,
            market.sma20 if market else None,
            market.rsi if market else None,
        )
        if bounds is not None and ind is not None:
            c.stop, c.x1 = plan(
                direction, snap.close, now, bounds, ind, market, row, self.exit_settings
            )
            c.stop_opp, c.x1_opp = plan(
                opposite(direction), snap.close, now, bounds, ind, market, row, self.exit_settings
            )
        self.captured.append(c)


def _raw_decision(candle: Candle, row: WallRow, now: datetime) -> Decision:
    """The playbook's own decision at the close, before the continuation (the same call as
    `Replay._on_5m`): it names the negative-gamma refusals."""
    return playbook.decide(candle, row, [], now)


def backtest_config() -> ReplayConfig:
    """The live rules as the replay models them (`first_exit_target.LIVE`)."""
    return fe.LIVE


def run_backtest(
    store: ResearchStore, first: date, last: date, say: Callable[[str], None] = print
) -> list[DecisionRow]:
    """The replay over [first, last] with the decisions captured, then the rows."""
    check_load(LOAD)
    t0 = time.monotonic()
    inputs = ps.load(store, first, last)
    if not inputs.chains:
        raise ValueError("no option chains: run `adl-history import` first")
    series, used = inputs.series(True)
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    walls = RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE)
    rep = DecisionReplay(series, walls, inputs.dvol_t, inputs.dvol, backtest_config(), ps.NO_LIMITS)
    say(f"loaded in {time.monotonic() - t0:.0f} s; replaying {first} → {last}")
    check_load(LOAD)
    t1 = time.monotonic()
    start = first_bar_at(series, ps._midnight(first))
    end = first_bar_at(series, ps._midnight(last) + timedelta(days=1))
    run = rep.run(start, end)
    say(f"replayed in {time.monotonic() - t1:.0f} s: {len(rep.captured)} closes captured")
    filled = {t.number for t in run.trades if t.entries}
    ctx = Context.of(series.bars, series.c5)
    return backtest_rows(rep.captured, ctx, filled)


def backtest_rows(
    captured: Sequence[Captured], ctx: Context, filled: set[int]
) -> list[DecisionRow]:
    rows = []
    for c in captured:
        now = int(c.time.timestamp())
        if c.kind == NONE:
            hw = c.half_width_pct if c.half_width_pct is not None else None
            width = None if hw is None else 2 * hw / 100 * c.close
        else:
            width = None if c.bounds is None else c.bounds[1] - c.bounds[0]
        entered = None
        if c.opened is not None:
            entered = bool(c.opened) and (now // 300 in filled)
        rows.append(
            make_row(
                "backtest",
                c.kind,
                c.time,
                c.direction,
                c.rule,
                c.reason,
                c.wall_side,
                c.rank,
                c.regime,
                c.day_type,
                c.where,
                c.close,
                c.bounds,
                width,
                c.opened,
                entered,
                c.flow_go,
                c.ema9,
                c.sma20,
                c.rsi14,
                (c.stop, c.x1, c.stop_opp, c.x1_opp),
                ctx,
            )
        )
    mark_episodes(rows)
    return rows


def make_row(
    source: str,
    kind: str,
    when: datetime,
    direction: str | None,
    rule: str | None,
    reason: str,
    wall_side: str | None,
    rank: int | None,
    regime: str | None,
    day_type: str | None,
    where: str | None,
    close: float,
    bounds: tuple[float, float] | None,
    width: float | None,
    opened: bool | None,
    entered: bool | None,
    flow_go: bool | None,
    ema9: float | None,
    sma20: float | None,
    rsi14: float | None,
    levels: tuple[float | None, float | None, float | None, float | None],
    ctx: Context,
) -> DecisionRow:
    now = int(when.timestamp())
    out = ctx.outcomes(now, close, width)
    stop, x1, stop_o, x1_o = levels
    pb = pbo = None
    if direction is not None:
        pb = playbook_outcome(ctx.prices, now, direction, close, stop, x1)
        pbo = playbook_outcome(ctx.prices, now, opposite(direction), close, stop_o, x1_o)
    return DecisionRow(
        source=source,
        kind=kind,
        time=when.isoformat(),
        day=when.date().isoformat(),
        oos=(when - timedelta(seconds=1)).date() >= ps.OOS_FROM,
        direction=direction,
        rule=rule,
        reason=reason,
        episode_start=False,
        wall_side=wall_side,
        rank=rank,
        regime=regime_name(regime),
        day_type=day_type,
        session=session(when - timedelta(seconds=1)),
        where=where,
        close=close,
        range_low=bounds[0] if bounds else None,
        range_high=bounds[1] if bounds else None,
        width=width,
        opened=opened,
        entered=entered,
        flow_go=flow_go,
        ema9=ema9,
        sma20=sma20,
        rsi14=rsi14,
        **ctx.features(now, close),
        **out,
        hit_30=hit_of(out["first_30"], direction),
        hit_60=hit_of(out["first_60"], direction),
        hit_120=hit_of(out["first_120"], direction),
        stop=stop,
        x1=x1,
        pb=pb[0] if pb else None,
        pb_bp=pb[1] if pb else None,
        stop_opp=stop_o,
        x1_opp=x1_o,
        pb_opp=pbo[0] if pbo else None,
        pb_opp_bp=pbo[1] if pbo else None,
    )


def mark_episodes(rows: Sequence[DecisionRow]) -> None:
    """A decision starts an episode unless the close 5 minutes before decided the same side."""
    seen: dict[str, str] = {}
    for r in rows:
        if r.kind == DECISION and r.direction:
            seen[r.time] = r.direction
    for r in rows:
        if r.kind != DECISION:
            continue
        before = (datetime.fromisoformat(r.time) - FIVE).isoformat()
        r.episode_start = seen.get(before) != r.direction


# --------------------------------------------------------------------------- live


RANK = re.compile(r"\b(?:Call|Put) (\d) \(")


def live_rule(reason: str) -> str | None:
    """The rule a journaled signal's reason names (the marks carry no `rule`)."""
    if reason.startswith("trend continuation pullback"):
        return Rule.PULLBACK.value
    if reason.startswith(("continuation:", "trend continuation")):
        return Rule.CONTINUATION.value
    if reason.startswith("close inside"):
        return Rule.CLOSE_INSIDE.value
    if reason.startswith("rejected at"):
        return Rule.REJECTION.value
    return None


def live_rank(reason: str) -> int | None:
    m = RANK.search(reason)
    if m:
        return int(m.group(1))
    if "the call range" in reason or "the put range" in reason:
        return 1  # rows written before #84: the main wall
    return None


def day_type_of_width(low: float, high: float) -> str | None:
    """The day type from the range's half-width (0.10 / 0.20 / 0.30 %, PRD E4 §1)."""
    mid = (low + high) / 2
    if mid <= 0:
        return None
    hw = (high - low) / 2 / mid * 100
    return min((("quiet", 0.10), ("normal", 0.20), ("high", 0.30)), key=lambda x: abs(x[1] - hw))[0]


def _iso(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def live_bars(candles_json: Iterable[dict[str, Any]]) -> Bars:
    """The monitor's closed 30 s candles as bars, oldest first, one per start."""
    by: dict[int, dict[str, Any]] = {}
    for c in candles_json:
        if c.get("closed") and c.get("tf", "30s") == "30s":
            by[int(_iso(c["start"]).timestamp())] = c
    ts = sorted(by)
    names = ("open", "high", "low", "close", "volume", "buy_volume", "sell_volume")
    col = {k: np.array([float(by[t][k]) for t in ts], dtype=np.float64) for k in names}
    return Bars(
        THIRTY,
        np.array(ts, dtype=np.int64),
        col["open"],
        col["high"],
        col["low"],
        col["close"],
        col["volume"],
        col["buy_volume"],
        col["sell_volume"],
    )


def live_rows(
    journals: Sequence[dict[str, Any]], bars: Bars, settings: exits.ExitSettings | None = None
) -> list[DecisionRow]:
    """The journaled signals as rows (kind decision), measured on `bars`."""
    settings = settings or exits.DEFAULT_EXIT_SETTINGS
    ctx = Context.of(bars)
    trades: dict[str, dict[str, Any]] = {}
    signals: dict[str, dict[str, Any]] = {}
    for j in journals:
        for t in j.get("trades") or []:
            trades[str(t["trade_id"])] = t
        for e in j.get("events") or []:
            if e.get("kind") == "signal" and e.get("side") in ("buy", "sell"):
                signals[e["time"]] = e
    filled = {
        _iso(t["decided_at"]).replace(microsecond=0)
        for t in trades.values()
        if t.get("decided_at") and (t.get("slices") or 0) > 0
    }
    decided = {
        _iso(t["decided_at"]).replace(microsecond=0) for t in trades.values() if t.get("decided_at")
    }
    rows = []
    for key in sorted(signals):
        e = signals[key]
        when = _iso(e["time"]).replace(microsecond=0)
        ev = e.get("evidence") or {}
        direction: Direction = e["side"]
        reason = e.get("reason") or ""
        close = ev.get("close", e.get("price"))
        if close is None:
            continue
        close = float(close)
        lo, hi = ev.get("range_low"), ev.get("range_high")
        bounds = (float(lo), float(hi)) if lo is not None and hi is not None else None
        levels: Levels = (None, None, None, None)
        five = ctx.five_closing(int(when.timestamp()))
        if bounds is not None and five >= 0 and ctx.c5_end[five] == int(when.timestamp()):
            ind = ctx.indicators(five)
            try:
                market: exits.Market5m | None = exits.market_5m(ind, when)
            except ValueError:
                market = None
            stop, x1 = plan(direction, close, when, bounds, ind, market, None, settings)
            so, xo = plan(opposite(direction), close, when, bounds, ind, market, None, settings)
            levels = (stop, x1, so, xo)
        rows.append(
            make_row(
                "live",
                DECISION,
                when,
                direction,
                live_rule(reason),
                reason,
                ev.get("range_side"),
                live_rank(reason),
                ev.get("regime"),
                day_type_of_width(*bounds) if bounds else None,
                None,
                close,
                bounds,
                None if bounds is None else bounds[1] - bounds[0],
                when in decided,
                when in filled,
                ev.get("gate"),
                ev.get("ema9"),
                ev.get("sma20"),
                ev.get("rsi14"),
                levels,
                ctx,
            )
        )
    mark_episodes(rows)
    return rows


def fetch_live(
    cache: Path, first: date, last: date, url: str = LIVE_URL, say: Callable[[str], None] = print
) -> tuple[list[dict[str, Any]], Bars] | None:
    """The journal days and the 30 s candles from the monitor (GET only, localhost), cached a
    day at a time; today and yesterday are fetched again (still being written)."""
    import httpx

    folder = cache / "live"
    folder.mkdir(parents=True, exist_ok=True)
    fresh = date.today() - timedelta(days=1)
    journals: list[dict[str, Any]] = []
    candles_json: list[dict[str, Any]] = []
    day = first - timedelta(days=1)
    try:
        while day <= last:
            jp, cp = folder / f"journal-{day}.json", folder / f"candles-{day}.json"
            if day >= first and (not jp.exists() or day >= fresh):
                body = httpx.get(
                    f"{url}/api/journal", params={"date": day.isoformat()}, timeout=30
                ).json()
                write_text(jp, json.dumps(body))
            if not cp.exists() or day >= fresh:
                a = ps._midnight(day)
                body = httpx.get(
                    f"{url}/api/candles",
                    params={
                        "tf": "30s",
                        "from": a.isoformat(),
                        "to": (a + timedelta(days=1)).isoformat(),
                    },
                    timeout=60,
                ).json()
                write_text(cp, json.dumps(body.get("candles") or []))
                time.sleep(0.5)  # gentle on the monitor
            if jp.exists():
                journals.append(json.loads(jp.read_text()))
            candles_json += json.loads(cp.read_text())
            day += timedelta(days=1)
    except (httpx.HTTPError, ValueError) as e:
        say(f"the monitor's journal is not reachable ({e}): no live rows")
        return None
    return journals, live_bars(candles_json)


# --------------------------------------------------------------------------- rows on disk


def rows_path(
    cache: Path, source: str, first: date | None = None, last: date | None = None
) -> Path:
    if source == "live":
        return cache / "rows-live.parquet"
    return cache / f"rows-backtest-{first}-{last}.parquet"


def save_rows(rows: Sequence[DecisionRow], path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    path.parent.mkdir(parents=True, exist_ok=True)
    table = pa.Table.from_pylist([asdict(r) for r in rows], schema=_schema())
    tmp = path.with_suffix(".tmp")
    pq.write_table(table, tmp)
    tmp.replace(path)


def load_rows(path: Path) -> list[DecisionRow]:
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    if "schema" in table.column_names and len(table):
        got = table.column("schema")[0].as_py()
        if got != ROWS_SCHEMA:
            raise ValueError(f"{path}: rows schema {got}, expected {ROWS_SCHEMA}: run again")
    return [DecisionRow(**r) for r in table.to_pylist()]


def _schema() -> Any:
    import pyarrow as pa

    kinds = {"str": pa.string(), "bool": pa.bool_(), "int": pa.int64(), "float": pa.float64()}
    out = []
    for f in fields(DecisionRow):
        kind = f.type
        if isinstance(kind, types.UnionType):  # `x | None`: the type of x
            kind = next(a for a in typing.get_args(kind) if a is not type(None))
        out.append(pa.field(f.name, kinds[getattr(kind, "__name__", str(kind))]))
    return pa.schema(out)


# --------------------------------------------------------------------------- statistics


@dataclass
class Bucket:
    name: str
    n: int  # decisions with an outcome (any of the four)
    right: int
    wrong: int
    neither: int
    p: float | None  # right / (right + wrong)
    ci: tuple[float, float] | None
    day_ci: tuple[float, float] | None  # day-clustered bootstrap
    random_p: float | None
    pb_n: int
    pb_bp: float | None  # the playbook outcome's mean net bp
    pb_opp_bp: float | None
    pb_diff_ci: tuple[float, float] | None  # opposite - decided, paired, 95 %
    x1_rate: float | None

    @property
    def resolved(self) -> int:
        return self.right + self.wrong

    @property
    def thin(self) -> bool:
        return self.resolved < MIN_N


def _mean_ci(xs: Sequence[float]) -> tuple[float, float] | None:
    if len(xs) < 2:
        return None
    m = float(np.mean(xs))
    h = 1.959964 * float(np.std(xs, ddof=1)) / math.sqrt(len(xs))
    return m - h, m + h


def day_boot(
    rows: Sequence[DecisionRow], horizon: int, seed: int = SEED
) -> tuple[float, float] | None:
    """The hit rate's 95 % interval, resampling whole days (decisions on a day move together)."""
    by: dict[str, list[int]] = {}
    for r in rows:
        h = getattr(r, f"hit_{horizon}")
        if h in (RIGHT, WRONG):
            by.setdefault(r.day, [0, 0])[0 if h == RIGHT else 1] += 1
    if len(by) < 2:
        return None
    arr = np.array(list(by.values()), dtype=np.float64)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(arr), size=(BOOT, len(arr)))
    right = arr[idx, 0].sum(axis=1)
    total = right + arr[idx, 1].sum(axis=1)
    ps_ = right[total > 0] / total[total > 0]
    return float(np.percentile(ps_, 2.5)), float(np.percentile(ps_, 97.5))


def bucket(name: str, rows: Sequence[DecisionRow], horizon: int = PRIMARY) -> Bucket:
    hits = [getattr(r, f"hit_{horizon}") for r in rows]
    c = Counter(h for h in hits if h is not None)
    right, wrong = c[RIGHT], c[WRONG]
    neither = c[NEITHER] + c[BOTH]
    res = right + wrong
    rng = np.random.default_rng(SEED + len(rows))
    flips = rng.random(len(rows)) < 0.5
    rand = [
        (h == RIGHT) != bool(f) for h, f in zip(hits, flips, strict=True) if h in (RIGHT, WRONG)
    ]
    pairs = [
        (r.pb_bp, r.pb_opp_bp) for r in rows if r.pb_bp is not None and r.pb_opp_bp is not None
    ]
    diffs = [b - a for a, b in pairs]
    with_pb = [r for r in rows if r.pb is not None]
    return Bucket(
        name=name,
        n=right + wrong + neither,
        right=right,
        wrong=wrong,
        neither=neither,
        p=right / res if res else None,
        ci=wilson(right, res),
        day_ci=day_boot(rows, horizon),
        random_p=sum(rand) / len(rand) if rand else None,
        pb_n=len(pairs),
        pb_bp=float(np.mean([a for a, _ in pairs])) if pairs else None,
        pb_opp_bp=float(np.mean([b for _, b in pairs])) if pairs else None,
        pb_diff_ci=_mean_ci(diffs),
        x1_rate=(sum(r.pb == X1_HIT for r in with_pb) / len(with_pb)) if with_pb else None,
    )


def base_rate(
    rows: Sequence[DecisionRow], horizon: int = PRIMARY
) -> tuple[int, float | None, tuple[float, float] | None]:
    """Kind-none closes: the share whose up barrier came first (n resolved, p, CI)."""
    c = Counter(getattr(r, f"first_{horizon}") for r in rows)
    res = c[UP] + c[DOWN]
    return res, (c[UP] / res if res else None), wilson(c[UP], res)


def _band(x: float | None, edges: Sequence[float], names: Sequence[str]) -> str | None:
    if x is None or not math.isfinite(x):
        return None
    for e, n in zip(edges, names, strict=False):
        if x < e:
            return n
    return names[-1]


def _with(r: DecisionRow, above: bool | None) -> str | None:
    """'with' when the level sits on the decided direction's trend side (a buy above it)."""
    if above is None or r.direction is None:
        return None
    return "with" if above == (r.direction == "buy") else "against"


def _side_of(close: float, level: float | None) -> bool | None:
    return None if level is None else close > level


def _near_level(r: DecisionRow, d: float | None) -> str | None:
    """Within one range width of the level, in bp of the close."""
    if d is None or r.width is None:
        return None
    w = r.width / r.close * 1e4
    return "within 1 width" if abs(d) <= w else "1-3 widths" if abs(d) <= 3 * w else "> 3 widths"


def _swing_ours(r: DecisionRow, tf: str) -> str | None:
    """The swing a decision leans on: a sell's swing high, a buy's swing low."""
    d = getattr(r, f"d{tf}_swing_high_bp" if r.direction == "sell" else f"d{tf}_swing_low_bp")
    return _near_level(r, d)


def _slope(r: DecisionRow, tf: str) -> str | None:
    s = getattr(r, f"sma200_{tf}_slope_bp")
    if s is None:
        return None
    if abs(s) < 2:
        return "flat (< 2 bp)"
    return _with(r, s > 0)


def _cross(x: int | None) -> str | None:
    return None if x is None else "0" if x == 0 else "1-2" if x <= 2 else "3+"


SPLITS: list[tuple[str, Callable[[DecisionRow], str | None]]] = [
    ("rule", lambda r: r.rule),
    ("wall", lambda r: None if r.wall_side is None else f"{r.wall_side} {r.rank}"),
    ("gamma", lambda r: r.regime),
    ("day type", lambda r: r.day_type),
    ("session", lambda r: r.session),
    ("15m swing (ours)", lambda r: _swing_ours(r, "15")),
    ("15m SMA 20", lambda r: _with(r, None if r.d15_sma20_bp is None else r.d15_sma20_bp > 0)),
    ("1h swing (ours)", lambda r: _swing_ours(r, "1h")),
    ("1h SMA 20", lambda r: _with(r, None if r.d1h_sma20_bp is None else r.d1h_sma20_bp > 0)),
    ("30s SMA 200 side", lambda r: _with(r, _side_of(r.close, r.sma200_30s))),
    ("30s SMA 200 slope", lambda r: _slope(r, "30s")),
    ("30s SMA 200 crossings (30 min)", lambda r: _cross(r.sma200_30s_cross)),
    ("5m SMA 200 side", lambda r: _with(r, _side_of(r.close, r.sma200_5m))),
    ("5m SMA 200 slope", lambda r: _slope(r, "5m")),
    ("5m SMA 200 crossings (30 min)", lambda r: _cross(r.sma200_5m_cross)),
    (
        "EMA 9 vs SMA 20",
        lambda r: _with(r, None if r.ema9 is None or r.sma20 is None else r.ema9 > r.sma20),
    ),
    ("RSI 14 (5m)", lambda r: _band(r.rsi14, (30, 50, 70), ("< 30", "30-50", "50-70", "≥ 70"))),
    ("flow gate", lambda r: None if r.flow_go is None else "go" if r.flow_go else "no-go"),
    ("entered", lambda r: None if r.entered is None else "entered" if r.entered else "not"),
]
INTERACTIONS: list[tuple[str, str]] = [
    ("rule", "gamma"),
    ("rule", "30s SMA 200 side"),
    ("rule", "session"),
]
SPLIT_FN = dict(SPLITS)


def keyed(rows: Sequence[DecisionRow], names: Sequence[str]) -> dict[str, list[DecisionRow]]:
    """Rows grouped by direction and the named splits' values (rows with a None left out)."""
    out: dict[str, list[DecisionRow]] = {}
    for r in rows:
        vals = [SPLIT_FN[n](r) for n in names]
        if any(v is None for v in vals) or r.direction is None:
            continue
        label = f"{r.direction}: " + ", ".join(
            f"{n} = {v}" for n, v in zip(names, vals, strict=True)
        )
        out.setdefault(label, []).append(r)
    return out


@dataclass
class Verdict:
    name: str
    split: str
    ins: Bucket
    oos: Bucket
    live: Bucket | None
    verdict: str  # "candidate", "watch", "-"


def judge(ins: Bucket, oos: Bucket) -> str:
    """The owner's decision rule (module docstring)."""
    wrong_in = ins.resolved >= MIN_N and ins.ci is not None and ins.ci[1] < 0.5
    wrong_out = oos.resolved >= MIN_N and oos.ci is not None and oos.ci[1] < 0.5
    flip_in = ins.pb_n >= MIN_N and ins.pb_diff_ci is not None and ins.pb_diff_ci[0] > 0
    flip_out = oos.pb_n >= MIN_N and oos.pb_diff_ci is not None and oos.pb_diff_ci[0] > 0
    if (wrong_in and wrong_out) or (flip_in and flip_out):
        return "candidate"
    under = ins.p is not None and ins.p < 0.5
    if under or (ins.pb_diff_ci is not None and ins.pb_diff_ci[0] > 0):
        return "watch"
    return "-"


def verdicts(back: Sequence[DecisionRow], live: Sequence[DecisionRow]) -> tuple[list[Verdict], int]:
    """Every split (one at a time, then the interactions), in and out of sample; and how many
    buckets were looked at (the multiple-comparisons count)."""
    ins = [r for r in back if not r.oos]
    out = [r for r in back if r.oos]
    result: list[Verdict] = []
    looked = 0
    for names in [*([n] for n, _ in SPLITS), *(list(x) for x in INTERACTIONS)]:
        label = " x ".join(names)
        gi, go, gl = keyed(ins, names), keyed(out, names), keyed(live, names)
        for key in sorted(set(gi) | set(go)):
            looked += 1
            bi, bo = bucket(key, gi.get(key, [])), bucket(key, go.get(key, []))
            bl = bucket(key, gl[key]) if key in gl else None
            result.append(Verdict(key, label, bi, bo, bl, judge(bi, bo)))
    return result, looked


def guess_wrong(vs: Sequence[Verdict]) -> list[Verdict]:
    """The buckets under 50 % in sample with n >= 30, most confidently wrong first."""
    keep = [v for v in vs if v.ins.resolved >= MIN_N and v.ins.p is not None and v.ins.p < 0.5]
    order = {"candidate": 0, "watch": 1, "-": 2}
    return sorted(keep, key=lambda v: (order[v.verdict], v.ins.ci[1] if v.ins.ci else 1.0))


# --------------------------------------------------------------------------- the report


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f} %"


def _ci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{ci[0] * 100:.0f}-{ci[1] * 100:.0f} %"


def _bpf(x: float | None) -> str:
    return "-" if x is None or not math.isfinite(x) else f"{x:+.1f}"


def _bci(ci: tuple[float, float] | None) -> str:
    return "-" if ci is None else f"{ci[0]:+.1f}, {ci[1]:+.1f}"


def _hit(b: Bucket) -> str:
    thin = " (thin)" if b.thin else ""
    return f"{_pct(b.p)} ({_ci(b.ci)}), n {b.resolved}{thin}"


def headline_rows(rows: Sequence[DecisionRow], label: str) -> list[str]:
    out = []
    for d in ("buy", "sell"):
        mine = [r for r in rows if r.direction == d]
        b = bucket(label, mine)
        ep = bucket(label, [r for r in mine if r.episode_start])
        out.append(
            f"| {label} | look to {d} | {b.right} | {b.wrong} | {b.neither} | {_pct(b.p)} | "
            f"{_ci(b.ci)} | {_ci(b.day_ci)} | {_pct(ep.p)} ({_ci(ep.ci)}, n {ep.resolved}) | "
            f"{_bpf(b.pb_bp)} | {_bpf(b.pb_opp_bp)} |"
        )
    return out


HEAD = [
    "| set | decision | right | wrong | neither | hit rate | Wilson 95 % | by-day 95 % | "
    "episodes only | playbook bp | opposite's bp |",
    "|---|---|---:|---:|---:|---:|---|---|---|---:|---:|",
]


def verdict_row(v: Verdict) -> str:
    live = "-" if v.live is None else _hit(v.live)
    return (
        f"| {v.name} | {_hit(v.ins)} | {_ci(v.ins.day_ci)} | {_hit(v.oos)} | "
        f"{_bpf(v.ins.pb_bp)} vs {_bpf(v.ins.pb_opp_bp)} ({_bci(v.ins.pb_diff_ci)}) | {live} | "
        f"**{v.verdict}** |"
    )


V_HEAD = [
    "| bucket | in sample: hit (Wilson), n | by-day 95 % | held out: hit (Wilson), n | "
    "playbook bp vs opposite (Δ 95 %) | live: hit, n | verdict |",
    "|---|---|---|---|---|---|---|",
]


def horizon_table(rows: Sequence[DecisionRow]) -> list[str]:
    out = [
        "| decision | horizon | right | wrong | neither | hit rate (Wilson) | MFE bp (median) | "
        "MAE bp (median) |",
        "|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for d in ("buy", "sell"):
        mine = [r for r in rows if r.direction == d]
        for m in HORIZONS:
            b = bucket(d, mine, m)
            fav = "up" if d == "buy" else "down"
            adv = "down" if d == "buy" else "up"
            mfe = [
                getattr(r, f"{fav}_{m}_bp") for r in mine if getattr(r, f"{fav}_{m}_bp") is not None
            ]
            mae = [
                getattr(r, f"{adv}_{m}_bp") for r in mine if getattr(r, f"{adv}_{m}_bp") is not None
            ]
            out.append(
                f"| look to {d} | {m} min | {b.right} | {b.wrong} | {b.neither} | "
                f"{_pct(b.p)} ({_ci(b.ci)}) | {np.median(mfe) if mfe else math.nan:.1f} | "
                f"{np.median(mae) if mae else math.nan:.1f} |"
            )
    return out


def month_table(rows: Sequence[DecisionRow]) -> list[str]:
    """The hit rate by calendar month: does the direction follow the market's trend?"""
    out = [
        "| month | decision | right | wrong | neither | hit rate (Wilson) | by-day 95 % | "
        "median 60-min move bp | barrier bp |",
        "|---|---|---:|---:|---:|---|---|---:|---:|",
    ]
    for month in sorted({r.day[:7] for r in rows}):
        for d in ("buy", "sell"):
            mine = [r for r in rows if r.day[:7] == month and r.direction == d]
            if not mine:
                continue
            b = bucket(month, mine)
            moves = [max(r.up_60_bp, r.down_60_bp) for r in mine
                     if r.up_60_bp is not None and r.down_60_bp is not None]  # fmt: skip
            widths = [r.width / r.close * 1e4 for r in mine if r.width]
            out.append(
                f"| {month} | look to {d} | {b.right} | {b.wrong} | {b.neither} | "
                f"{_pct(b.p)} ({_ci(b.ci)}) | {_ci(b.day_ci)} | "
                f"{np.median(moves) if moves else math.nan:.0f} | "
                f"{np.median(widths) if widths else math.nan:.0f} |"
            )
    return out


def wrong_lately(vs: Sequence[Verdict]) -> list[Verdict]:
    """Buckets wrong in the held-out days (n >= 30, upper bound < 50 %) that were not wrong in
    sample: chosen on the held-out days, so a lead to test again on new days, never a candidate."""
    keep = [
        v
        for v in vs
        if v.verdict != "candidate"
        and v.oos.resolved >= MIN_N
        and v.oos.ci is not None
        and v.oos.ci[1] < 0.5
    ]
    return sorted(keep, key=lambda v: v.oos.ci[1] if v.oos.ci else 1.0)


def baseline_lines(back: Sequence[DecisionRow]) -> list[str]:
    none = [r for r in back if r.kind == NONE]
    lines = [
        "| closes with no decision | n resolved | up first (Wilson 95 %) |",
        "|---|---:|---|",
    ]
    for where in sorted({r.where or "-" for r in none}):
        n, p, ci = base_rate([r for r in none if (r.where or "-") == where])
        lines.append(f"| {where} | {n} | {_pct(p)} ({_ci(ci)}) |")
    n, p, ci = base_rate(none)
    lines.append(f"| all | {n} | {_pct(p)} ({_ci(ci)}) |")
    blocked = [r for r in back if r.kind == BLOCKED]
    b = bucket("blocked", blocked)
    lines += [
        "",
        f"**The negative-gamma block** (closes at a put range in negative gamma, where the "
        f"playbook refuses to buy): a buy there would have been right **{_pct(b.p)}** "
        f"({_ci(b.ci)}, by day {_ci(b.day_ci)}, n {b.resolved}); the block is right when this "
        f"is under 50 %. Playbook outcome of that buy: {_bpf(b.pb_bp)} bp a slice, the sell "
        f"{_bpf(b.pb_opp_bp)} bp.",
    ]
    return lines


def playbook_table(rows: Sequence[DecisionRow]) -> list[str]:
    out = [
        "| decision, rule | n | X1 first | stop first | neither | net bp/slice (95 %) | "
        "opposite net bp | opposite - decided (95 %) |",
        "|---|---:|---:|---:|---:|---|---:|---|",
    ]
    for d in ("buy", "sell"):
        for rule in sorted({r.rule or "-" for r in rows if r.direction == d}):
            mine = [r for r in rows if r.direction == d and (r.rule or "-") == rule and r.pb]
            if not mine:
                continue
            c = Counter(r.pb for r in mine)
            bps = [r.pb_bp for r in mine if r.pb_bp is not None]
            b = bucket("", mine)
            out.append(
                f"| {d}, {rule} | {len(mine)} | {c[X1_HIT]} | {c[STOP_HIT]} | {c[NEITHER]} | "
                f"{_bpf(float(np.mean(bps)) if bps else None)} ({_bci(_mean_ci(bps))}) | "
                f"{_bpf(b.pb_opp_bp)} | {_bci(b.pb_diff_ci)} |"
            )
    return out


COLUMN_DOCS = {
    "source": "backtest or live",
    "kind": "decision, blocked (no buy, negative gamma), none (no decision)",
    "time": "the 5-minute close, ISO UTC (join key with `direction`)",
    "direction": "buy / sell (None for kind none)",
    "rule": "close inside, rejection, trend continuation, continuation pullback",
    "hit_60": "the primary outcome in the decided direction: right, wrong, neither, both",
    "first_60": "the raw barrier: up, down, both, neither (None: missing data)",
    "width": "the barrier, USD (the range's high - low)",
    "stop / x1": "the playbook's initial stop and first exit at the decision",
    "pb / pb_bp": "the playbook outcome (x1, stop, neither) and its net bp",
}


def render(
    back: Sequence[DecisionRow],
    live: Sequence[DecisionRow],
    first: date,
    last: date,
    side: dict[str, Any],
) -> str:
    dec = [r for r in back if r.kind == DECISION]
    ins = [r for r in dec if not r.oos]
    oos = [r for r in dec if r.oos]
    vs, looked = verdicts(dec, live)
    wrong = guess_wrong(vs)
    cands = [v for v in wrong if v.verdict == "candidate"]
    b_buy, b_sell = (
        bucket("", [r for r in dec if r.direction == "buy"]),
        bucket("", [r for r in dec if r.direction == "sell"]),
    )
    l_buy, l_sell = (
        bucket("", [r for r in live if r.direction == "buy"]),
        bucket("", [r for r in live if r.direction == "sell"]),
    )
    live_span = (min(r.day for r in live), max(r.day for r in live)) if live else None

    def says(b: Bucket, what: str) -> str:
        if b.p is None:
            return f"{what}: no decision with an outcome"
        return (
            f"{what} was right **{b.right}** times and wrong **{b.wrong}** "
            f"(**{_pct(b.p)}** right, {_ci(b.ci)}; {b.neither} reached neither barrier in 60 min)"
        )

    lines = [
        f"## Was the direction right? ({first} → {last}, and live)",
        "",
        "### The verdict, in plain words",
        "",
        "The question: after a look-to decision, does the price move one range width our way "
        "before one range width against, within 60 minutes? A coin would be right half the time.",
        "",
        f"- **Backtest** ({len(dec)} decisions): {says(b_buy, 'look to buy')}; "
        f"{says(b_sell, 'look to sell')}.",
        (
            f"- **Live testnet** ({live_span[0]} → {live_span[1]}, {len(live)} signals): "
            f"{says(l_buy, 'look to buy')}; {says(l_sell, 'look to sell')}."
            if live_span
            else "- **Live testnet:** no journal was read."
        ),
        f"- **Candidates to change** (wrong in sample *and* in the held-out days, n ≥ 30): "
        f"**{len(cands)}**"
        + (
            ": "
            + "; ".join(f"{v.name} ({_pct(v.ins.p)} / held out {_pct(v.oos.p)})" for v in cands[:5])
            if cands
            else ""
        )
        + ".",
        f"- {looked} buckets were looked at: at a 95 % level about {looked // 20} would look "
        '"significant" by chance alone. Trust a bucket that holds in the held-out days and by '
        "day, not one that only clears the Wilson interval.",
        "",
        "Decisions on consecutive closes are not independent (a close inside a range fires again "
        "5 minutes later), so the by-day interval is the honest one; the episodes column keeps "
        "only the first decision of each run.",
        "",
        *HEAD,
        *headline_rows(ins, "backtest, in sample"),
        *headline_rows(oos, "backtest, held out"),
        *headline_rows(live, "live"),
        "",
        "### The rules that make us guess wrong",
        "",
        f"Buckets under 50 % in sample with n ≥ {MIN_N}, candidates first, then by the interval's "
        "upper bound. On these same decisions the opposite direction's hit rate is 1 - the hit "
        "rate (symmetric barriers); the playbook column compares the two trades' net bp, where "
        "they differ.",
        "",
        *V_HEAD,
        *(verdict_row(v) for v in wrong[:25]),
        "",
        "### Wrong lately: held out only, not confirmed",
        "",
        f"Buckets wrong in the held-out days (n ≥ {MIN_N}, interval under 50 %) that were not "
        "wrong in sample. They were found by looking at the held-out days, so they are leads to "
        "test on the next live weeks, never candidates.",
        "",
        *V_HEAD,
        *(verdict_row(v) for v in wrong_lately(vs)[:15]),
        "",
        "### Month by month",
        "",
        "The barrier is the range's width (20, 40 and 60 bp on quiet, normal and high days; "
        "the median is in the last column), while the market's 60-minute move grew from "
        'October to December: the share of "neither" falls as the volatility rises.',
        "",
        *month_table(dec),
        "",
        "### Baselines",
        "",
        "Random direction at the same times: "
        + ", ".join(
            f"{d} {_pct(bucket('', [r for r in dec if r.direction == d]).random_p)}"
            for d in ("buy", "sell")
        )
        + " right (seeded coin). The closes with no decision, the base rate of an up move first:",
        "",
        *baseline_lines(back),
        "",
        "### The three horizons and the excursions",
        "",
        *horizon_table(dec),
        "",
        "### The playbook outcome (one slice, the playbook's stop and first exit, net of fees)",
        "",
        "Entered at the decision close (the bot enters later, on a 30 s stop), the levels fixed "
        f"at the decision, {PLAYBOOK_MINUTES} min at most; the taker fee on the entry, the stop "
        "and the time exit, X1 a resting limit (maker 0 %).",
        "",
        *playbook_table(dec),
        "",
        "### Every split, in sample and held out",
        "",
        "One field at a time, each by direction, then rule x gamma, rule x 30 s SMA 200 side and "
        'rule x session. "with" means the level is on the decided side\'s trend side (a buy above '
        "it). The full list, with the live column, is in the JSON.",
        "",
        *V_HEAD,
        *(verdict_row(v) for v in vs if v.ins.resolved >= MIN_N or v.oos.resolved >= MIN_N),
        "",
        "### What would make this wrong",
        "",
        "- **The barrier is not the trade.** One range width either way, from the close, is a "
        "pure direction test; the bot enters later on a 30 s stop and exits on its ladder. A rule "
        "can be right on direction and still lose on its stop (see the playbook outcome).",
        "- **Clustered decisions.** A close inside a range repeats every 5 minutes; Wilson "
        "assumes independence and is too narrow. The by-day interval and the episodes are the "
        "check.",
        "- **The walls are rebuilt**, repriced at each 5-minute close from hourly chains; the "
        "live walls are per minute. The live rows are the check, but they are few days, one "
        "market regime (a bear market, the owner's view of 2026).",
        "- **Many buckets.** See the count above; a candidate must hold in the held-out days.",
        "- **One-slice playbook model:** the stop and the first exit are fixed at the decision, "
        "the bot re-reads them every 5 minutes.",
        "",
        "### The rows (for the entry study)",
        "",
        f"Parquet, schema version {ROWS_SCHEMA}, one row per 5-minute close studied, in the "
        f"study's cache (`rows-backtest-{first}-{last}.parquet`, `rows-live.parquet`). Join on "
        "`time` and `direction`. Key columns:",
        "",
        *(f"- `{k}`: {v}" for k, v in COLUMN_DOCS.items()),
        f"- every column: {', '.join(f'`{c}`' for c in COLUMNS)}",
    ]
    side.update(
        {
            "first": str(first),
            "last": str(last),
            "oos_from": str(ps.OOS_FROM),
            "horizon_min": PRIMARY,
            "buckets_looked_at": looked,
            "backtest": {"decisions": len(dec), "buy": asdict(b_buy), "sell": asdict(b_sell)},
            "live": {
                "signals": len(live),
                "span": live_span,
                "buy": asdict(l_buy),
                "sell": asdict(l_sell),
            },
            "guess_wrong": [v.name for v in wrong],
            "wrong_lately": [v.name for v in wrong_lately(vs)],
            "splits": [_verdict_json(v) for v in vs],
            "rows_schema": ROWS_SCHEMA,
            "columns": list(COLUMNS),
        }
    )
    return "\n".join(lines)


def _bucket_json(b: Bucket) -> dict[str, Any]:
    """A bucket's figures for the JSON, rounded (the name is the verdict's)."""

    def r(x: Any) -> Any:
        if isinstance(x, float):
            return round(x, 4)
        if isinstance(x, tuple):
            return [r(v) for v in x]
        return x

    keep = ("right", "wrong", "neither", "p", "ci", "day_ci", "pb_n", "pb_bp", "pb_opp_bp",
            "pb_diff_ci")  # fmt: skip
    return {k: r(getattr(b, k)) for k in keep}


def _verdict_json(v: Verdict) -> dict[str, Any]:
    return {
        "bucket": v.name,
        "split": v.split,
        "verdict": v.verdict,
        "in_sample": _bucket_json(v.ins),
        "held_out": _bucket_json(v.oos),
        "live": None if v.live is None else _bucket_json(v.live),
    }


def _jsonable(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_jsonable(v) for v in x]
    return x


# --------------------------------------------------------------------------- the study


def study(
    store: ResearchStore,
    report: Path | None,
    cache: Path,
    first: date = ps.FIRST,
    last: date = ps.LAST,
    live: bool = True,
    report_only: bool = False,
    url: str = LIVE_URL,
    say: Callable[[str], None] = print,
) -> int:
    """The backtest rows (cached), the live rows, then the report and its JSON."""
    path = rows_path(cache, "backtest", first, last)
    if not path.exists():
        if report_only:
            say(f"the backtest rows for {first} → {last} are not cached: run without --report-only")
            return 1
        try:
            back = run_backtest(store, first, last, say)
        except ValueError as e:
            say(str(e))
            return 1
        save_rows(back, path)
        say(f"{len(back)} rows saved to {path}")
    back = load_rows(path)
    live_rows_: list[DecisionRow] = []
    lp = rows_path(cache, "live")
    if live and not report_only:
        got = fetch_live(cache, LIVE_FIRST, date.today(), url, say)
        if got is not None:
            journals, bars = got
            live_rows_ = live_rows(journals, bars)
            save_rows(live_rows_, lp)
            say(f"{len(live_rows_)} live rows saved to {lp}")
    elif live and lp.exists():
        live_rows_ = load_rows(lp)
    side: dict[str, Any] = {}
    text = render(back, live_rows_, first, last, side)
    say(text)
    if report is not None:
        ps.write_single(report, text, KEY)
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        write_text(
            report.with_suffix(".json"),
            json.dumps(_jsonable(body), indent=2, ensure_ascii=False) + "\n",
        )
    return 0
