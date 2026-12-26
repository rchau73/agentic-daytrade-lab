"""#296: M11 on history. 15 m / 1 h confluence at the wall, with the flow as the override.

**The owner, 26/12:** near a 15-minute or 1-hour swing on the trade's side (a swing high for a
sell, a swing low for a buy) a reversal is more likely; so too when the move is about to touch
the 15 m or 1 h SMA 20 with that timeframe's RSI on the 5-minute rules; "but the flow is the
king": strong enough, it passes through whatever the confluence.

**Two kinds of event**, over the research store's history (07/10-19/12 by default):

- *touches* (#280): a 5-minute candle reaches a ranked wall range's near border from outside,
  with the walls repriced at each 5-minute close (`weak_walls.touches`, the same rows and the
  same outcome: a reversal to X1 before a 5-minute close beyond the far border, a pass-through,
  or unresolved in 4 h). The reversal share is reversals / (reversals + pass-throughs);
- *playbook signals* (M11, `higher_tf`): the real playbook replayed at each 5-minute close on
  the row repriced at the previous close (no older row: `walls_age` = 5 minutes), each signal
  simulated by M11's exit model; the result in R and the expectancy (mean R).

**The trade's side.** A touch of a call range (the move up) is a sell's case; a put range's a
buy's. A signal has its own side. "The move" is the other way: up for a sell.

**Features, all known at the event (no look-ahead):**

- the reference price: a touch's range near border (the price the touch reached); a signal's
  5-minute close (its entry);
- the 5-minute ATR 14 of the last closed 5-minute candle (a touch: the one before the touch
  candle);
- per timeframe (15 m, 1 h), from candles rolled up from the 5-minute ones (complete buckets
  only) and closed by the event: the latest confirmed swing on the trade's side (a fractal of 5
  each side, known only once its right side has closed), the SMA 20 and the **RSI 14** (Wilder)
  of the last closed candle;
- **swing near:** |swing - reference| <= 1 ATR;
- **SMA 20 about to be touched:** the SMA lies ahead of the reference in the move's direction
  within k ATR (k = 0.5, 1): 0 <= (SMA - reference) x move sign / ATR <= k;
- **the RSI with the move:** the RSI when the move is up, 100 - RSI when it is down, so one
  rule reads both sides. The rules (`RULES`): the PRD E4 §7 bands, 40-60 at the SMA 20 and >= 65
  (and its mirror, <= 35) at the EMA 9, and the simple >= 70 / <= 30 buckets;
- **the confluence count:** per timeframe, 1 for the swing near and 1 for the SMA about to be
  touched with the RSI meeting the rule (0 to 4); the buckets 0, 1, 2+. The main definition
  (pre-registered): k = 1, the RSI 40-60 (E4 §7 at the SMA 20), both timeframes;
- **the flow** in the move's direction: the flow gate's decayed net (`entries.flow_gate` on the
  30 s bars as rows, as the replay reads it) in the bot's meter scale (`live_net`), read at a
  touch at the close of the first 30 s bar that reached the border, at a signal at its 5-minute
  close. Known only where the bars have the aggressor side (Deribit's perpetual days); its
  correlation with the live meter is only 0.57 (`docs/research/entry-filter.md`). Buckets:
  net < 0, 0-100K, 100-150K, 150-250K, >= 250K USD.

**Report:** the main table, flow bucket x confluence count (the reversal share for touches, the
expectancy in R for signals), all and split in / out of sample at 2026-11-26; the confluence
tests with 95 % intervals (normal, and by day bootstrap for the touches); the components, the
RSI rules, 15 m vs 1 h, the distance in ATR; the flow override; the walk-forward by day (the
confluence definition, the flow threshold, and M11's low-volume test). Below 30 cases: "too
few cases to conclude".

**Load:** the live bot runs on this machine; one process, and the study stops (exit 3) when the
1-minute load average passes 8 (checked each day).
"""

import bisect
import json
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.indicators import SwingKind, atr, indicator_set
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import higher_tf as ht
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import weak_walls as ww
from agentic_daytrade_lab.research.open_levels import TOO_FEW
from agentic_daytrade_lab.research.playbook_replay import RepricedWalls, Series, flow_row
from agentic_daytrade_lab.research.stable_walls_study import TooBusy, check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, ResearchStore
from agentic_daytrade_lab.research.wall_magnet import DayData, wilson
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.entry_filter import live_net

FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
TIMEFRAMES: dict[str, timedelta] = {"15m": timedelta(minutes=15), "1h": timedelta(hours=1)}
TF_NAMES = {"15m": "15 m", "1h": "1 h"}
FRACTAL = ht.HIGHER_FRACTAL
SWING_NEAR = 1.0
KS = (0.5, 1.0)
MAIN_K = 1.0
MIN_CASES = 30
MIN_TRAIN = 10
LOAD = ww.MINUTE_LOAD  # 8: the run rule of #287 and #296
BOOT = 2000
SEED = 296
OOS_FROM = ps.OOS_FROM
SIDECAR = "higher-timeframe-levels-m11.json"
MARKS = ("<!-- m11-confluence:start -->", "<!-- m11-confluence:end -->")

Rule = Callable[[float], bool]
RULES: dict[str, Rule] = {
    "40-60 (E4 §7 at the SMA 20)": lambda r: 40.0 <= r <= 60.0,
    "≥ 65 with the move (E4 §7 at the EMA 9)": lambda r: r >= 65.0,
    "≤ 35 with the move (its mirror)": lambda r: r <= 35.0,
    "≥ 70 with the move (overbought into the level)": lambda r: r >= 70.0,
    "≤ 30 with the move": lambda r: r <= 30.0,
    "any RSI (no rule)": lambda r: True,
}
MAIN_RULE = "40-60 (E4 §7 at the SMA 20)"

FLOW_UNKNOWN = "flow unknown"
FLOW_BUCKETS = ("net < 0", "0-100K", "100-150K", "150-250K", "≥ 250K")
THRESHOLDS = (100_000.0, 150_000.0, 250_000.0)
CONF_BUCKETS = ("0", "1", "2+")
RSI_BUCKETS = ("≤ 30", "30-35", "35-40", "40-60", "60-65", "65-70", "≥ 70")


def flow_bucket(net: float | None) -> str:
    if net is None or not math.isfinite(net):
        return FLOW_UNKNOWN
    if net < 0:
        return FLOW_BUCKETS[0]
    if net < 100_000:
        return FLOW_BUCKETS[1]
    if net < 150_000:
        return FLOW_BUCKETS[2]
    if net < 250_000:
        return FLOW_BUCKETS[3]
    return FLOW_BUCKETS[4]


def conf_bucket(n: int) -> str:
    return "0" if n == 0 else "1" if n == 1 else "2+"


def rsi_bucket(r: float) -> str:
    if r <= 30:
        return RSI_BUCKETS[0]
    if r <= 35:
        return RSI_BUCKETS[1]
    if r < 40:
        return RSI_BUCKETS[2]
    if r <= 60:
        return RSI_BUCKETS[3]
    if r < 65:
        return RSI_BUCKETS[4]
    if r < 70:
        return RSI_BUCKETS[5]
    return RSI_BUCKETS[6]


# --------------------------------------------------------------------------- the features


@dataclass(frozen=True)
class Level:
    """One timeframe at an event: the swing on the trade's side, the SMA 20 and the RSI 14 of
    the last closed candle (None: not known yet)."""

    timeframe: str
    swing: float | None
    sma20: float | None
    rsi: float | None


@dataclass(frozen=True)
class Context:
    """What was known at an event, for the trade's side `direction`."""

    direction: Direction  # the reversal trade: "sell" at a call range
    ref: float
    atr: float | None
    levels: tuple[Level, ...]
    net: float | None  # the flow in the move's direction, meter's scale (USD)

    @property
    def move_sign(self) -> float:
        """+1 when the move is up (a sell's case), -1 when down."""
        return 1.0 if self.direction == "sell" else -1.0

    def level(self, tf: str) -> Level | None:
        return next((lv for lv in self.levels if lv.timeframe == tf), None)

    def swing_distance(self, tf: str) -> float | None:
        """|swing - reference| / ATR."""
        lv = self.level(tf)
        if lv is None or lv.swing is None or not self.atr:
            return None
        return abs(lv.swing - self.ref) / self.atr

    def sma_ahead(self, tf: str) -> float | None:
        """(SMA 20 - reference) x the move's sign / ATR: positive when the SMA is ahead."""
        lv = self.level(tf)
        if lv is None or lv.sma20 is None or not self.atr:
            return None
        return (lv.sma20 - self.ref) * self.move_sign / self.atr

    def move_rsi(self, tf: str) -> float | None:
        """The RSI with the move: RSI when the move is up, 100 - RSI when down."""
        lv = self.level(tf)
        if lv is None or lv.rsi is None:
            return None
        return lv.rsi if self.move_sign > 0 else 100.0 - lv.rsi

    def swing_near(self, tf: str, within: float = SWING_NEAR) -> bool:
        d = self.swing_distance(tf)
        return d is not None and d <= within

    def sma_touch(self, tf: str, k: float = MAIN_K) -> bool:
        d = self.sma_ahead(tf)
        return d is not None and 0.0 <= d <= k

    def sma_rule(self, tf: str, k: float = MAIN_K, rule: str = MAIN_RULE) -> bool:
        r = self.move_rsi(tf)
        return self.sma_touch(tf, k) and r is not None and RULES[rule](r)

    def confluence(
        self, k: float = MAIN_K, rule: str = MAIN_RULE, tfs: Iterable[str] = TIMEFRAMES
    ) -> int | None:
        """The swing near plus the SMA about to be touched with the RSI rule, per timeframe;
        None when the ATR is not known (nothing can be measured)."""
        if not self.atr:
            return None
        return sum(int(self.swing_near(tf)) + int(self.sma_rule(tf, k, rule)) for tf in tfs)


@dataclass(frozen=True)
class Frame:
    """One higher timeframe, built once from the 5-minute candles (complete buckets only)."""

    ends: list[datetime]
    sma20: list[float | None]
    rsi14: list[float | None]
    highs: tuple[list[datetime], list[float]]  # (known_at, price) of the confirmed swing highs
    lows: tuple[list[datetime], list[float]]

    @staticmethod
    def of(c5: Sequence[Candle], interval: timedelta, fractal: int = FRACTAL) -> "Frame":
        ind = indicator_set(aggregate(c5, interval), fractal)
        hs = sorted((s.known_at, s.price) for s in ind.swings if s.kind == SwingKind.HIGH)
        ls = sorted((s.known_at, s.price) for s in ind.swings if s.kind == SwingKind.LOW)
        return Frame(
            ends=[c.end for c in ind.candles],
            sma20=ind.sma20,
            rsi14=ind.rsi14,
            highs=([t for t, _ in hs], [p for _, p in hs]),
            lows=([t for t, _ in ls], [p for _, p in ls]),
        )

    def at(self, tf: str, now: datetime, direction: Direction) -> Level:
        """The level a decision at `now` may know: the last candle closed by `now`, the latest
        swing confirmed by `now` (a high for a sell)."""
        i = bisect.bisect_right(self.ends, now) - 1
        times, prices = self.highs if direction == "sell" else self.lows
        j = bisect.bisect_right(times, now) - 1
        return Level(
            tf,
            prices[j] if j >= 0 else None,
            self.sma20[i] if i >= 0 else None,
            self.rsi14[i] if i >= 0 else None,
        )


@dataclass(frozen=True)
class Frames:
    frames: dict[str, Frame]

    @staticmethod
    def of(c5: Sequence[Candle], fractal: int = FRACTAL) -> "Frames":
        return Frames({tf: Frame.of(c5, iv, fractal) for tf, iv in TIMEFRAMES.items()})

    def at(self, now: datetime, direction: Direction) -> tuple[Level, ...]:
        return tuple(f.at(tf, now, direction) for tf, f in self.frames.items())


def gate_net(
    t: np.ndarray, buy: np.ndarray, sell: np.ndarray, agg: np.ndarray, k: int, move: Direction
) -> float | None:
    """The flow gate's net in `move` at the close of 30 s bar k, in the meter's scale (the
    replay's rows: one per bar, the last 6 bars); None where the bar has no aggressor side."""
    if k < 0 or not agg[k]:
        return None
    end = datetime.fromtimestamp(int(t[k]) + 30, tz=UTC)
    rows = [
        flow_row(
            datetime.fromtimestamp(int(t[j]) + 30, tz=UTC),
            float(np.nan_to_num(buy[j])),
            float(np.nan_to_num(sell[j])),
        )
        for j in range(max(0, k - 5), k + 1)
        if agg[j]
    ]
    return live_net(entries.flow_gate(rows, move, end).net)


def touch_bar(
    t: np.ndarray, h: np.ndarray, low: np.ndarray, candle: Candle, side: str, border: float
) -> int:
    """The first 30 s bar of the 5-minute `candle` that reached `border` (a call range's low
    from below); the candle's last bar when none did (a gap in the bars)."""
    a = int(candle.start.timestamp())
    lo = int(np.searchsorted(t, a))
    hi = int(np.searchsorted(t, a + int(FIVE.total_seconds())))
    for j in range(lo, hi):
        if (h[j] >= border) if side == "call" else (low[j] <= border):
            return j
    return hi - 1


# --------------------------------------------------------------------------- the events


@dataclass(frozen=True)
class Event:
    kind: str  # "touch" or "signal"
    time: datetime  # a touch's candle start; a signal's 5-minute close
    ctx: Context
    outcome: str
    reversal: bool | None = None  # touches: True reversal, False pass-through, None unresolved
    r: float | None = None  # signals: the result in R
    signal: ht.Signal | None = field(default=None, compare=False)

    @property
    def day(self) -> date:
        return self.time.date()

    @property
    def oos(self) -> bool:
        return self.day >= OOS_FROM

    def value(self) -> float | None:
        """What a test compares: 1/0 for a touch's reversal, the R of a signal."""
        if self.kind == "touch":
            return None if self.reversal is None else float(self.reversal)
        return self.r


def touch_events(
    c5: Sequence[Candle],
    touches: Sequence[ww.Touch],
    atrs: Sequence[float | None],
    frames: Frames,
    series: Series,
) -> list[Event]:
    """The touches with their context. `atrs[i]`: the 5-minute ATR at candle i's close."""
    index = {c.start: i for i, c in enumerate(c5)}
    b = series.bars
    out = []
    for t in touches:
        i = index[t.time]
        direction: Direction = "sell" if t.side == "call" else "buy"
        border = t.wall.low if t.side == "call" else t.wall.high
        k = touch_bar(b.t, b.h, b.low, c5[i], t.side, border)
        move: Direction = "buy" if direction == "sell" else "sell"
        ctx = Context(
            direction=direction,
            ref=border,
            atr=atrs[i - 1] if i > 0 else None,
            levels=frames.at(t.time, direction),
            net=gate_net(b.t, b.buy, b.sell, series.aggressor, k, move),
        )
        rev = None if t.outcome == ww.UNRESOLVED else t.outcome == ww.REVERSAL
        out.append(Event("touch", t.time, ctx, t.outcome, reversal=rev))
    return out


def signal_events(signals: Sequence[ht.Signal], frames: Frames, series: Series) -> list[Event]:
    ends = {c.end: j for j, c in enumerate(series.c5)}
    b = series.bars
    out = []
    for s in signals:
        direction: Direction = "sell" if s.direction == "sell" else "buy"
        move: Direction = "buy" if direction == "sell" else "sell"
        j = ends.get(s.time)
        k = series.five_last[j] if j is not None else -1
        ctx = Context(
            direction=direction,
            ref=s.entry,
            atr=s.atr,
            levels=frames.at(s.time, direction),
            net=gate_net(b.t, b.buy, b.sell, series.aggressor, k, move),
        )
        out.append(Event("signal", s.time, ctx, s.outcome, r=s.r, signal=s))
    return out


# --------------------------------------------------------------------------- the numbers


def values(events: Iterable[Event]) -> list[float]:
    return [v for e in events if (v := e.value()) is not None]


def too_few(n: int) -> str:
    return f", {TOO_FEW.lower()}" if n < MIN_CASES else ""


def share_text(xs: Sequence[float]) -> str:
    """A reversal share with its Wilson 95 % interval and n."""
    n = len(xs)
    if not n:
        return "-"
    k = round(sum(xs))
    ci = wilson(k, n)
    assert ci is not None
    return f"{k / n * 100:.0f} % [{ci[0] * 100:.0f}, {ci[1] * 100:.0f}] (n = {n}{too_few(n)})"


def r_text(xs: Sequence[float]) -> str:
    e = ht.expectancy(xs)
    if e.mean is None:
        return "-"
    ci = "" if e.low is None or e.high is None else f" [{e.low:+.2f}, {e.high:+.2f}]"
    return f"{e.mean:+.2f} R{ci} (n = {e.n}{too_few(e.n)})"


def cell(kind: str, xs: Sequence[float]) -> str:
    return share_text(xs) if kind == "touch" else r_text(xs)


def summary(kind: str, xs: Sequence[float]) -> dict[str, Any]:
    n = len(xs)
    if kind == "touch":
        k = round(sum(xs))
        ci = wilson(k, n)
        return {"n": n, "k": k, "share": k / n if n else None, "ci95": list(ci) if ci else None}
    e = ht.expectancy(xs)
    ci95 = None if e.low is None else [e.low, e.high]
    return {"n": n, "expectancy_r": e.mean, "ci95": ci95}


@dataclass(frozen=True)
class Diff:
    n_a: int
    n_b: int
    mean_a: float | None
    mean_b: float | None
    diff: float | None
    low: float | None  # 95 % (normal, Welch); None with fewer than 2 on a side
    high: float | None
    boot: tuple[float, float] | None = None  # 95 % by day bootstrap

    @property
    def enough(self) -> bool:
        return self.n_a >= MIN_CASES and self.n_b >= MIN_CASES

    def word(self, up: str, down: str, none: str = "no difference shown") -> str:
        if not self.enough:
            return TOO_FEW.lower()
        if self.low is None or self.high is None:
            return none
        return up if self.low > 0 else down if self.high < 0 else none

    def text(self, kind: str) -> str:
        if self.diff is None or self.low is None or self.high is None:
            return f"n = {self.n_a} vs {self.n_b}: -"
        scale, unit, p = (100.0, " pp", 1) if kind == "touch" else (1.0, " R", 2)
        boot = ""
        if self.boot is not None:
            boot = f"; by day {self.boot[0] * scale:+.{p}f}, {self.boot[1] * scale:+.{p}f}"
        return (
            f"{self.diff * scale:+.{p}f}{unit} [{self.low * scale:+.{p}f}, "
            f"{self.high * scale:+.{p}f}{boot}] (n = {self.n_a} vs {self.n_b}"
            f"{too_few(min(self.n_a, self.n_b))})"
        )

    def json(self) -> dict[str, Any]:
        return {
            "n_a": self.n_a,
            "n_b": self.n_b,
            "mean_a": self.mean_a,
            "mean_b": self.mean_b,
            "diff": self.diff,
            "ci95": None if self.low is None else [self.low, self.high],
            "ci95_by_day": list(self.boot) if self.boot else None,
        }


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def diff(a: Sequence[Event], b: Sequence[Event], boot: bool = False, seed: int = SEED) -> Diff:
    """The mean of a's values - b's, its 95 % interval (normal, Welch) and, with `boot`, the
    95 % interval of a day-clustered bootstrap (the days resampled, both groups together)."""
    va, vb = values(a), values(b)
    d = ht.difference(va, vb)
    bi = boot_diff(a, b, seed) if boot and d is not None else None
    return Diff(
        len(va),
        len(vb),
        _mean(va),
        _mean(vb),
        None if d is None else d[0],
        None if d is None else d[1],
        None if d is None else d[2],
        bi,
    )


def boot_diff(
    a: Sequence[Event], b: Sequence[Event], seed: int = SEED, reps: int = BOOT
) -> tuple[float, float] | None:
    days = sorted({e.day for e in [*a, *b]})
    at = {d: n for n, d in enumerate(days)}
    sums = np.zeros((len(days), 4))  # sum a, n a, sum b, n b
    for col, group in ((0, a), (2, b)):
        for e in group:
            v = e.value()
            if v is not None:
                sums[at[e.day], col] += v
                sums[at[e.day], col + 1] += 1
    rng = np.random.default_rng(seed)
    picks = rng.integers(0, len(days), size=(reps, len(days)))
    tot = sums[picks].sum(axis=1)  # reps x 4
    ok = (tot[:, 1] > 0) & (tot[:, 3] > 0)
    if not ok.any():
        return None
    d = tot[ok, 0] / tot[ok, 1] - tot[ok, 2] / tot[ok, 3]
    lo, hi = np.percentile(d, [2.5, 97.5])
    return float(lo), float(hi)


# --------------------------------------------------------------------------- the walk-forward


@dataclass(frozen=True)
class WalkForward:
    days: int
    picks: dict[str, int]
    flagged: list[Event]
    rest: list[Event]

    def diff(self) -> Diff:
        return diff(self.flagged, self.rest)


Flag = Callable[[Event], bool | None]


def walk_forward(
    events: Sequence[Event], candidates: Mapping[str, Flag], higher: bool = True
) -> WalkForward:
    """For each day, the candidate whose flagged events did best (`higher`; else worst) against
    the rest on the earlier days only (at least `MIN_TRAIN` on each side), applied to that day.
    An event whose flag is None (not known) is left out."""
    known = [e for e in events if e.value() is not None]
    flags = {name: [f(e) for e in known] for name, f in candidates.items()}
    picks: dict[str, int] = {}
    flagged: list[Event] = []
    rest: list[Event] = []
    n_days = 0
    for d in sorted({e.day for e in known}):
        best: tuple[str, float] | None = None
        for name, fs in flags.items():
            yes = [
                v
                for e, f in zip(known, fs, strict=True)
                if e.day < d and f is True
                for v in [e.value()]
                if v is not None
            ]
            no = [
                v
                for e, f in zip(known, fs, strict=True)
                if e.day < d and f is False
                for v in [e.value()]
                if v is not None
            ]
            if len(yes) < MIN_TRAIN or len(no) < MIN_TRAIN:
                continue
            score = sum(yes) / len(yes) - sum(no) / len(no)
            score = score if higher else -score
            if best is None or score > best[1]:
                best = (name, score)
        if best is None:
            continue
        n_days += 1
        picks[best[0]] = picks.get(best[0], 0) + 1
        for e, f in zip(known, flags[best[0]], strict=True):
            if e.day == d and f is not None:
                (flagged if f else rest).append(e)
    return WalkForward(n_days, picks, flagged, rest)


def confluence_candidates() -> dict[str, Flag]:
    out: dict[str, Flag] = {}
    for k in KS:
        for rule in RULES:
            out[f"k {k:g}, RSI {rule}"] = _conf_flag(k, rule)
    return out


def _conf_flag(k: float, rule: str) -> Flag:
    def f(e: Event) -> bool | None:
        c = e.ctx.confluence(k, rule)
        return None if c is None else c >= 1

    return f


def override_candidates() -> dict[str, Flag]:
    return {f"net ≥ {t / 1000:g}K": _net_flag(t) for t in THRESHOLDS}


def _net_flag(t: float) -> Flag:
    def f(e: Event) -> bool | None:
        return None if e.ctx.net is None else e.ctx.net >= t

    return f


# --------------------------------------------------------------------------- the report


def conf(e: Event, k: float = MAIN_K, rule: str = MAIN_RULE) -> str | None:
    c = e.ctx.confluence(k, rule)
    return None if c is None else conf_bucket(c)


def main_table(events: Sequence[Event], kind: str) -> tuple[list[str], dict[str, Any]]:
    """Flow bucket x confluence count (the main definition)."""
    rows = [*FLOW_BUCKETS, FLOW_UNKNOWN, "all"]
    cols = [*CONF_BUCKETS, "all"]
    lines = [
        "| flow in the move's direction | " + " | ".join(f"confluence {c}" for c in cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    data: dict[str, Any] = {}
    for r in rows:
        cells = []
        data[r] = {}
        for c in cols:
            mine = [
                e
                for e in events
                if (r == "all" or flow_bucket(e.ctx.net) == r)
                and (c == "all" or conf(e) == c)
                and conf(e) is not None
            ]
            xs = values(mine)
            cells.append(cell(kind, xs))
            data[r][c] = summary(kind, xs)
        lines.append(f"| {r} | " + " | ".join(cells) + " |")
    return lines, data


def grouped(
    events: Sequence[Event], key: Callable[[Event], str | None], order: Sequence[str], kind: str
) -> tuple[list[str], dict[str, Any]]:
    unit = "reversal share" if kind == "touch" else "expectancy"
    lines = [f"| bucket | {unit} [95 % CI] (n) |", "|---|---|"]
    data = {}
    names = [*order, *sorted({k for e in events if (k := key(e)) is not None} - set(order))]
    for name in names:
        xs = values(e for e in events if key(e) == name)
        if not xs:
            continue
        lines.append(f"| {name} | {cell(kind, xs)} |")
        data[name] = summary(kind, xs)
    return lines, data


def samples(events: Sequence[Event]) -> list[tuple[str, list[Event]]]:
    return [
        ("all", list(events)),
        (f"in sample (to {OOS_FROM - timedelta(days=1):%m-%d})", [e for e in events if not e.oos]),
        (f"out of sample (from {OOS_FROM:%m-%d})", [e for e in events if e.oos]),
    ]


def tests_lines(events: Sequence[Event], kind: str) -> tuple[list[str], dict[str, Any]]:
    """H1 + H2 (confluence >= 1 vs 0, 2+ vs 0) and the flow override, per sample."""
    up, down = (
        ("confluence raises it", "confluence lowers it")
        if kind == "touch"
        else ("confluence does better", "confluence does worse")
    )
    lines = [
        "| sample | confluence ≥ 1 vs 0 | 2+ vs 0 | verdict (≥ 1 vs 0) |",
        "|---|---|---|---|",
    ]
    data: dict[str, Any] = {}
    boot = kind == "touch"
    for name, evs in samples(events):
        c0 = [e for e in evs if conf(e) == "0"]
        c1 = [e for e in evs if conf(e) in ("1", "2+")]
        c2 = [e for e in evs if conf(e) == "2+"]
        d1, d2 = diff(c1, c0, boot), diff(c2, c0, boot)
        lines.append(f"| {name} | {d1.text(kind)} | {d2.text(kind)} | {d1.word(up, down)} |")
        data[name] = {"conf1_vs_0": d1.json(), "conf2_vs_0": d2.json()}
    return lines, data


def component_lines(events: Sequence[Event], kind: str) -> tuple[list[str], dict[str, Any]]:
    """Each piece of the confluence alone: with it vs without it."""
    comps: list[tuple[str, Flag]] = []
    for tf in TIMEFRAMES:
        comps.append((f"{TF_NAMES[tf]} swing within 1 ATR", _swing_flag(tf)))
    for tf in TIMEFRAMES:
        for k in KS:
            comps.append(
                (
                    f"{TF_NAMES[tf]} SMA 20 ahead within {k:g} ATR (any RSI)",
                    _sma_flag(tf, k, "any RSI (no rule)"),
                )
            )
            comps.append(
                (
                    f"{TF_NAMES[tf]} SMA 20 ahead within {k:g} ATR, RSI 40-60",
                    _sma_flag(tf, k, MAIN_RULE),
                )
            )
    for label, tfs in (("15 m only", ("15m",)), ("1 h only", ("1h",))):
        comps.append((f"confluence ≥ 1 on the {label}", _tf_conf_flag(tfs)))
    unit = "reversal share" if kind == "touch" else "expectancy"
    lines = [
        f"| component | with: {unit} | without: {unit} | difference [95 % CI] |",
        "|---|---|---|---|",
    ]
    data = {}
    for name, f in comps:
        yes = [e for e in events if f(e) is True]
        no = [e for e in events if f(e) is False]
        d = diff(yes, no)
        lines.append(
            f"| {name} | {cell(kind, values(yes))} | {cell(kind, values(no))} | {d.text(kind)} |"
        )
        data[name] = d.json()
    return lines, data


def _swing_flag(tf: str) -> Flag:
    def f(e: Event) -> bool | None:
        return None if e.ctx.swing_distance(tf) is None else e.ctx.swing_near(tf)

    return f


def _sma_flag(tf: str, k: float, rule: str) -> Flag:
    def f(e: Event) -> bool | None:
        if e.ctx.sma_ahead(tf) is None or e.ctx.move_rsi(tf) is None:
            return None
        return e.ctx.sma_rule(tf, k, rule)

    return f


def _tf_conf_flag(tfs: Sequence[str]) -> Flag:
    def f(e: Event) -> bool | None:
        c = e.ctx.confluence(MAIN_K, MAIN_RULE, tfs)
        return None if c is None else c >= 1

    return f


@dataclass(frozen=True)
class RuleResult:
    rule: str
    k: float
    in_sample: Diff
    out_sample: Diff


def rsi_rules(events: Sequence[Event], kind: str) -> tuple[list[str], list[RuleResult]]:
    """Among the events with a 15 m or 1 h SMA 20 about to be touched (k ATR): the RSI rule met
    (on a timeframe whose SMA is about to be touched) vs not met; in and out of sample."""
    lines = [
        "| k | RSI rule (with the move) | in sample: met vs not | out of sample: met vs not |",
        "|---|---|---|---|",
    ]
    out = []
    for k in KS:
        for rule in RULES:
            if rule.startswith("any"):
                continue
            res = []
            for sample in (False, True):
                evs = [e for e in events if e.oos == sample]
                near = [e for e in evs if any(e.ctx.sma_touch(tf, k) for tf in TIMEFRAMES)]
                met = [e for e in near if any(e.ctx.sma_rule(tf, k, rule) for tf in TIMEFRAMES)]
                ids = {id(e) for e in met}
                res.append(diff(met, [e for e in near if id(e) not in ids]))
            out.append(RuleResult(rule, k, res[0], res[1]))
            lines.append(f"| {k:g} | {rule} | {res[0].text(kind)} | {res[1].text(kind)} |")
    return lines, out


def best_rule(results: Sequence[RuleResult]) -> RuleResult | None:
    """The rule with the largest in-sample difference, both sides with 30 cases."""
    ok = [r for r in results if r.in_sample.enough and r.in_sample.diff is not None]
    return max(ok, key=lambda r: r.in_sample.diff or 0.0) if ok else None


def rsi_bucket_table(
    events: Sequence[Event], kind: str, k: float | None = MAIN_K
) -> tuple[list[str], dict[str, Any]]:
    """The RSI with the move, by bucket, per timeframe, for the events with that timeframe's SMA
    about to be touched within k ATR (None: every event)."""
    unit = "reversal share" if kind == "touch" else "expectancy"
    lines = [f"| RSI with the move | 15 m: {unit} | 1 h: {unit} |", "|---|---|---|"]
    data: dict[str, Any] = {}
    for b in RSI_BUCKETS:
        cells = []
        for tf in TIMEFRAMES:
            xs = values(
                e
                for e in events
                if (k is None or e.ctx.sma_touch(tf, k))
                and (r := e.ctx.move_rsi(tf)) is not None
                and rsi_bucket(r) == b
            )
            cells.append(cell(kind, xs))
            data.setdefault(b, {})[tf] = summary(kind, xs)
        lines.append(f"| {b} | " + " | ".join(cells) + " |")
    return lines, data


def swing_bucket(d: float | None) -> str | None:
    if d is None:
        return None
    return "< 0.5 ATR" if d < 0.5 else "0.5-1 ATR" if d < 1 else "1-2 ATR" if d < 2 else "≥ 2 ATR"


def sma_bucket(d: float | None) -> str | None:
    if d is None:
        return None
    if d < 0:
        return "behind (already crossed)"
    return (
        "ahead 0-0.5 ATR"
        if d <= 0.5
        else "ahead 0.5-1 ATR"
        if d <= 1
        else ("ahead 1-2 ATR" if d <= 2 else "ahead ≥ 2 ATR")
    )


SWING_ORDER = ("< 0.5 ATR", "0.5-1 ATR", "1-2 ATR", "≥ 2 ATR")
SMA_ORDER = (
    "behind (already crossed)",
    "ahead 0-0.5 ATR",
    "ahead 0.5-1 ATR",
    "ahead 1-2 ATR",
    "ahead ≥ 2 ATR",
)


def override_lines(events: Sequence[Event], kind: str) -> tuple[list[str], dict[str, Any]]:
    """Among the events with confluence >= 1: net >= T vs net < T; and confluence >= 1 with net
    >= T vs confluence 0 with net < T (the flow beats the confluence when it is lower)."""
    with_conf = [e for e in events if conf(e) in ("1", "2+") and e.ctx.net is not None]
    no_conf = [e for e in events if conf(e) == "0" and e.ctx.net is not None]
    down, up = (
        ("strong flow lowers it (override)", "strong flow raises it")
        if kind == "touch"
        else ("strong flow does worse (override)", "strong flow does better")
    )
    lines = [
        "| threshold | confluence ≥ 1: net ≥ T vs net < T | verdict | confluence ≥ 1 with net ≥ T "
        "vs confluence 0 with net < T | every event (the flow alone): net ≥ T vs net < T |",
        "|---|---|---|---|---|",
    ]
    data = {}
    known = [*with_conf, *no_conf]
    for t in THRESHOLDS:
        strong = [e for e in with_conf if (e.ctx.net or 0.0) >= t]
        weak = [e for e in with_conf if (e.ctx.net or 0.0) < t]
        base = [e for e in no_conf if (e.ctx.net or 0.0) < t]
        d = diff(strong, weak, kind == "touch")
        d0 = diff(strong, base)
        da = diff(
            [e for e in known if (e.ctx.net or 0.0) >= t],
            [e for e in known if (e.ctx.net or 0.0) < t],
            kind == "touch",
        )
        lines.append(
            f"| {t / 1000:g}K | {d.text(kind)} | {d.word(up, down)} | {d0.text(kind)} "
            f"| {da.text(kind)} |"
        )
        data[f"{t:g}"] = {
            "strong_vs_weak": d.json(),
            "strong_vs_no_confluence": d0.json(),
            "flow_alone": da.json(),
        }
    return lines, data


def wf_text(wf: WalkForward, kind: str, words: tuple[str, str]) -> tuple[str, dict[str, Any]]:
    if wf.days == 0:
        return (
            f"**Not run: no day had {MIN_TRAIN} earlier cases on each side for a candidate.**",
            {"days": 0},
        )
    d = wf.diff()
    picks = ", ".join(f"{n} ({c} days)" for n, c in sorted(wf.picks.items(), key=lambda x: -x[1]))
    word = d.word(*words)
    text = (
        f"{wf.days} days predicted; chosen: {picks}. Flagged out of sample "
        f"{cell(kind, values(wf.flagged))} vs the rest {cell(kind, values(wf.rest))}; "
        f"difference {d.text(kind)}. **{word.capitalize()}.**"
    )
    return text, {"days": wf.days, "picks": wf.picks, "diff": d.json()}


def render(
    touches: Sequence[Event],
    signals: Sequence[Event],
    first: date,
    last: date,
    skipped: int,
    flow_days: int,
    days: int,
) -> tuple[str, dict[str, Any]]:
    data: dict[str, Any] = {
        "first": first.isoformat(),
        "last": last.isoformat(),
        "oos_from": OOS_FROM.isoformat(),
        "main_definition": {
            "k_atr": MAIN_K,
            "rsi_rule": MAIN_RULE,
            "swing_near_atr": SWING_NEAR,
            "fractal": FRACTAL,
        },
        "touches": len(touches),
        "signals": len(signals),
    }
    tk = [e for e in touches if e.reversal is not None]
    lines = [
        f"Generated by `adl-research htf-confluence` ({first} → {last}; {days} days, "
        f"{flow_days} with the flow, Deribit's perpetual). In sample to "
        f"{OOS_FROM - timedelta(days=1)}, out of sample from {OOS_FROM}.",
        "",
        f"- **Touches:** {len(touches)} ({len(tk)} resolved: a reversal to X1 or a pass-through; "
        f"{len(touches) - len(tk)} unresolved in 4 h, left out of the shares).",
        f"- **Playbook signals:** {len(signals)} taken ({skipped} more came while a simulated trade"
        f" was open); expectancy of all {r_text(values(signals))}.",
        f"- **The main confluence** (pre-registered): per timeframe (15 m, 1 h), the swing on the "
        f"trade's side within {SWING_NEAR:g} ATR, and the SMA 20 ahead in the move's direction "
        f"within {MAIN_K:g} ATR with that timeframe's RSI 14 at 40-60 (E4 §7 at the SMA 20); "
        "0 to 4, bucketed 0 / 1 / 2+.",
        "- Cells: the reversal share (touches) with its Wilson 95 % interval, or the expectancy in"
        " R (signals) with its normal 95 % interval; n; below 30, *too few cases to conclude*.",
        "",
    ]
    for kind, evs, title in (
        ("touch", touches, "Touches: the reversal share"),
        ("signal", signals, "Playbook signals: the expectancy in R"),
    ):
        block: dict[str, Any] = {}
        for name, mine in samples(evs):
            t, d = main_table(mine, kind)
            lines += [f"**Main table, {title}, {name}**", "", *t, ""]
            block[name] = d
        data[f"main_{kind}"] = block
    for kind, evs, title in (("touch", touches, "touches"), ("signal", signals, "signals")):
        t, d = tests_lines(evs, kind)
        unit = "pp of reversal share" if kind == "touch" else "R"
        extra = "; by day: a day-clustered bootstrap" if kind == "touch" else ""
        lines += [
            f"**H1 + H2, {title}: confluence vs none** (difference in {unit}, 95 % CI{extra})",
            "",
            *t,
            "",
        ]
        data[f"tests_{kind}"] = d
    for kind, evs, title in (("touch", touches, "touches"), ("signal", signals, "signals")):
        t, d = override_lines(evs, kind)
        lines += [f"**H3, the flow override, {title}**", "", *t, ""]
        data[f"override_{kind}"] = d
    for kind, evs, title in (("touch", touches, "touches"), ("signal", signals, "signals")):
        t, d = component_lines(evs, kind)
        lines += [f"**The components and 15 m vs 1 h, {title}** (all days)", "", *t, ""]
        data[f"components_{kind}"] = d
    rule_data: dict[str, Any] = {}
    for kind, evs, title in (("touch", touches, "touches"), ("signal", signals, "signals")):
        t, results = rsi_rules(evs, kind)
        best = best_rule(results)
        lines += [
            f"**Which RSI reading separates best, {title}** (the events with a 15 m or 1 h SMA 20 "
            "ahead within k ATR: the rule met on such a timeframe vs not)",
            "",
            *t,
            "",
        ]
        if best is not None:
            lines += [
                f"Best in sample: k {best.k:g}, RSI {best.rule}: {best.in_sample.text(kind)}; "
                f"read once out of sample: {best.out_sample.text(kind)}.",
                "",
            ]
        b, bd = rsi_bucket_table(evs, kind)
        b_all, bd_all = rsi_bucket_table(evs, kind, None)
        lines += [
            f"**The RSI with the move by bucket, {title}** (SMA 20 ahead within 1 ATR on "
            "that timeframe; all days)",
            "",
            *b,
            "",
            f"**The RSI with the move by bucket, every {kind}** (whatever the SMA; all days)",
            "",
            *b_all,
            "",
        ]
        rule_data[kind] = {
            "rules": [
                {
                    "k": r.k,
                    "rule": r.rule,
                    "in_sample": r.in_sample.json(),
                    "out_of_sample": r.out_sample.json(),
                }
                for r in results
            ],
            "best_in_sample": None if best is None else {"k": best.k, "rule": best.rule},
            "buckets": bd,
            "buckets_all": bd_all,
        }
    data["rsi"] = rule_data
    dist: dict[str, Any] = {}
    for kind, evs, title in (("touch", touches, "touches"), ("signal", signals, "signals")):
        for tf in TIMEFRAMES:
            name = TF_NAMES[tf]
            t1, d1 = grouped(evs, _swing_key(tf), SWING_ORDER, kind)
            t2, d2 = grouped(evs, _sma_key(tf), SMA_ORDER, kind)
            lines += [
                f"**Distance to the {name} swing on the trade's side, {title}**",
                "",
                *t1,
                "",
                f"**The {name} SMA 20 relative to the move, {title}**",
                "",
                *t2,
                "",
            ]
            dist[f"{kind}_{tf}"] = {"swing": d1, "sma20": d2}
    data["distance"] = dist
    wf: dict[str, Any] = {}
    up = ("confluence raises the reversal share out of sample", "confluence lowers it")
    text, d = wf_text(walk_forward(touches, confluence_candidates(), True), "touch", up)
    lines += [
        "**Walk-forward by day, the confluence definition (touches):** each day, the k and "
        "RSI rule whose confluence ≥ 1 did best on the earlier days only.",
        "",
        text,
        "",
    ]
    wf["confluence_touch"] = d
    text, d = wf_text(
        walk_forward(signals, confluence_candidates(), True),
        "signal",
        ("confluence does better out of sample", "confluence does worse"),
    )
    lines += ["**Walk-forward by day, the confluence definition (signals):**", "", text, ""]
    wf["confluence_signal"] = d
    with_conf = [e for e in touches if conf(e) in ("1", "2+")]
    text, d = wf_text(
        walk_forward(with_conf, override_candidates(), False),
        "touch",
        ("strong flow raises the reversal share", "strong flow lowers it out of sample (override)"),
    )
    lines += [
        "**Walk-forward by day, the flow threshold (touches with confluence ≥ 1):** each "
        "day, the net threshold whose strong-flow touches reversed least on the earlier "
        "days only.",
        "",
        text,
        "",
    ]
    wf["override_touch"] = d
    sig = [e.signal for e in signals if e.signal is not None]
    lines += [
        "**M11's own tests on these signals** (`higher_tf`, unchanged):",
        "",
        f"- 'Stronger' (a level of its side within 1 ATR): {ht.stronger_test(sig)}",
        f"- 'Weaker', out of sample (the low-volume test, walk-forward by day): "
        f"{ht.walk_forward_text(ht.walk_forward(sig))}",
    ]
    data["walk_forward"] = wf
    return "\n".join(lines), data


def _swing_key(tf: str) -> Callable[[Event], str | None]:
    return lambda e: swing_bucket(e.ctx.swing_distance(tf))


def _sma_key(tf: str) -> Callable[[Event], str | None]:
    return lambda e: sma_bucket(e.ctx.sma_ahead(tf))


# --------------------------------------------------------------------------- the data


@dataclass(frozen=True)
class Study:
    touches: list[Event]
    signals: list[Event]
    skipped: int
    flow_days: int
    days: int


def day_data(
    c5: Sequence[Candle], rows: Sequence[WallRow | None], lo: int, hi: int
) -> list[DayData]:
    """The days lo..hi of the 5-minute series as M11's `DayData`: the day's candles, the rows
    repriced at each close (each stamped at the close it was read at), the day before as the
    warm-up."""
    by_day: dict[date, list[int]] = {}
    for j in range(lo, hi):
        by_day.setdefault(c5[j].start.date(), []).append(j)
    out = []
    for d, js in sorted(by_day.items()):
        warm = [c for c in c5[max(0, js[0] - 288) : js[0]] if c.start.date() == d - timedelta(1)]
        walls = [r for j in js if (r := rows[j]) is not None]
        out.append(DayData(d, [c5[j] for j in js], walls, None, warm))
    return out


def study(store: ResearchStore, first: date, last: date, fractal: int = FRACTAL) -> Study:
    inputs = ps.load(store, first, last)
    series, used = inputs.series()
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    rw = RepricedWalls(inputs.chains, series, spot_days, ww.MAX_AGE)
    a = ps._midnight(first)
    b = ps._midnight(last) + timedelta(days=1)
    c5 = series.c5
    starts = [c.start for c in c5]
    lo, hi = bisect.bisect_left(starts, a), bisect.bisect_left(starts, b)
    ind = indicator_set(c5)
    rows: list[WallRow | None] = [None] * len(c5)
    day = None
    for j in range(max(lo - 1, 0), hi - 1):
        c = c5[j]
        if c.start.date() != day:
            day = c.start.date()
            check_load(LOAD)
        if c5[j + 1].start != c.end:
            continue
        row, fresh = rw.row(series.five_last[j], c.end, c.close, True)
        if row is not None and fresh:
            rows[j + 1] = row
    # the touches: the row known at a candle's open (repriced at the close before it)
    found = ww.touches(c5[lo:hi], rows[lo:hi], ind.ema9[lo:hi], ind.sma20[lo:hi])
    frames = Frames.of(c5, fractal)
    touches = touch_events(c5, found, atr(c5), frames, series)
    # the playbook: the row stamped at a candle's open is the newest known at its close
    signals: list[ht.Signal] = []
    skipped = 0
    for dd in day_data(c5, rows, lo, hi):
        check_load(LOAD)
        s, n = ht.signals_of_day(dd, fractal, walls_age=FIVE)
        signals += s
        skipped += n
    events = signal_events(signals, frames, series)
    flow_days = sum(1 for d, s in used.items() if s != BINANCE_SPOT and first <= d <= last)
    return Study(touches, events, skipped, flow_days, (last - first).days + 1)


def write_block(report: Path, text: str) -> None:
    ww.write_block(report, text, MARKS)


def run(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    try:
        s = study(store, first, last)
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render(s.touches, s.signals, first, last, s.skipped, s.flow_days, s.days)
    print(text)
    if report is not None:
        write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
