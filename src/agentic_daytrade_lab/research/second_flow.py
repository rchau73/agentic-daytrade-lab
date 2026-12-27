"""The 1 s bars with their aggression, and the fast exit's rule read on them (#309, research).

The owner's stopped slices last 0.8 min, the bot's 6 min (`docs/research/fast-exit.md`). The fast
exit cuts a slice that has not moved its way, or meets strong opposing flow, before its
structural stop. This module holds the pieces the event study (`research/fast_exit.py`) and the
replay (`ReplayConfig.fast_*`) share:

- `SecondFlow`: the perpetual's 1 s bars (`source=deribit-perp-1s`, rebuilt from the public
  trades) with their buy and sell aggression (USD), read **one UTC day at a time** with a bounded
  cache: a day is 86,400 rows and a slice reads only minutes of it. The live flow store
  (`data/store.FlowStore`) starts on 2026-12-18; the replay's window (07/10-19/12) has these 1 s
  bars only, from the same trades the recorder reads, so the net aggression is the same figure.
- `second_path` / `bar_path`: a slice's path after its fill, on 1 s bars or, when a second is
  missing, on the 30 s bars ("missing stays missing": never filled in);
- `net_flow`: the decayed net aggression at each second's end as the gate's meter reads it
  (`entries.flow_gate`: a 15 s half-life, rows up to 10 half-lives old), in USD;
- `due`: when and at what price a `FastRule` closes the slice.

**No look-ahead.** `due` reads the path bar by bar: a rule fires at a bar from the bars up to it
only (the MFE so far, the flow known at its end). The replay computes the due bar at the fill and
acts on it when the clock reaches it, if the slice is still open then.
"""

import math
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq

from agentic_daytrade_lab.trading.entries import DEFAULT_SETTINGS, GATE_HORIZON
from agentic_daytrade_lab.trading.entry_filter import live_net

EPS = 1e-9
DAY = 86_400
SECONDS = 30  # one 30 s candle in 1 s bars
HALF_LIFE_S = DEFAULT_SETTINGS.gate_half_life.total_seconds()
WARM_S = int(GATE_HORIZON * HALF_LIFE_S)
"""The seconds of flow before the first one the gate still weighs (150 s)."""
NO_PROGRESS, OPPOSING_FLOW, TIGHT_STOP = "no progress", "opposing flow", "tight stop"


# --------------------------------------------------------------------------- the 1 s bars


@dataclass(frozen=True)
class DaySeconds:
    """1 s bars as arrays: the start in epoch seconds, prices, aggressor volumes in USD."""

    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    buy: np.ndarray
    sell: np.ndarray

    def __len__(self) -> int:
        return len(self.t)

    def between(self, start: int, end: int) -> "DaySeconds":
        """The seconds starting in [start, end)."""
        a = int(np.searchsorted(self.t, start))
        b = int(np.searchsorted(self.t, end))
        return DaySeconds(*(x[a:b] for x in self._arrays()))

    def _arrays(self) -> tuple[np.ndarray, ...]:
        return (self.t, self.o, self.h, self.low, self.c, self.buy, self.sell)

    @staticmethod
    def concat(parts: list["DaySeconds"]) -> "DaySeconds":
        return DaySeconds(*(np.concatenate(xs) for xs in zip(*(p._arrays() for p in parts),
                                                              strict=True)))  # fmt: skip


def read_day(root: Path, day: date) -> DaySeconds | None:
    """One UTC day of the research store's 1 s bars (None: not on disk)."""
    path = (
        root / "candles" / "source=deribit-perp-1s" / "interval=1s" / f"date={day}" / "part.parquet"
    )
    if not path.exists():
        return None
    cols = ["start", "open", "high", "low", "close", "buy_volume", "sell_volume"]
    table = pq.read_table(path, columns=cols)
    per_s = {"s": 1, "ms": 1_000, "us": 1_000_000, "ns": 1_000_000_000}
    unit = table.schema.field("start").type.unit
    t = table.column("start").cast("int64").to_numpy() // per_s[unit]
    order = np.argsort(t, kind="stable")

    def col(name: str) -> np.ndarray:
        values = table.column(name).to_numpy(zero_copy_only=False)
        out: np.ndarray = np.asarray(values, dtype=np.float64)[order]
        return out

    return DaySeconds(
        np.asarray(t, dtype=np.int64)[order], col("open"), col("high"), col("low"),
        col("close"), col("buy_volume"), col("sell_volume"),
    )  # fmt: skip


class SecondFlow:
    """The 1 s bars, read a UTC day at a time through `read` and kept for the last
    `cache_days` days read (the replay and the study walk forward in time)."""

    def __init__(self, read: Callable[[date], DaySeconds | None], cache_days: int = 3) -> None:
        self._read = read
        self._cache: OrderedDict[date, DaySeconds | None] = OrderedDict()
        self._cache_days = cache_days
        self.reads = 0
        """Days read from `read` (a test checks the cache)."""

    @staticmethod
    def of_store(root: Path, cache_days: int = 3) -> "SecondFlow":
        return SecondFlow(lambda day: read_day(root, day), cache_days)

    @staticmethod
    def of(seconds: DaySeconds) -> "SecondFlow":
        """In memory (tests): the days of `seconds`."""

        def read(day: date) -> DaySeconds | None:
            a = int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())
            part = seconds.between(a, a + DAY)
            return part if len(part) else None

        return SecondFlow(read)

    def day(self, day: date) -> DaySeconds | None:
        if day in self._cache:
            self._cache.move_to_end(day)
            return self._cache[day]
        self.reads += 1
        value = self._read(day)
        self._cache[day] = value
        while len(self._cache) > self._cache_days:
            self._cache.popitem(last=False)
        return value

    def window(self, start: int, end: int) -> DaySeconds | None:
        """Every second starting in [start, end), or None when any one is missing."""
        if end <= start:
            return None
        parts = []
        for d in range(start // DAY, (end - 1) // DAY + 1):
            day = self.day(datetime.fromtimestamp(d * DAY, tz=UTC).date())
            if day is None:
                return None
            parts.append(day.between(max(start, d * DAY), min(end, (d + 1) * DAY)))
        out = parts[0] if len(parts) == 1 else DaySeconds.concat(parts)
        if len(out) != end - start or int(out.t[0]) != start or int(out.t[-1]) != end - 1:
            return None
        return out

    def candle(
        self, start: int
    ) -> tuple[list[float], list[float], list[float], list[float]] | None:
        """The 30 seconds of the 30 s candle starting at `start`, as `SecondBars.candle`."""
        if start % SECONDS:
            return None
        w = self.window(start, start + SECONDS)
        if w is None:
            return None
        return w.o.tolist(), w.h.tolist(), w.low.tolist(), w.c.tolist()


# --------------------------------------------------------------------------- a slice's path


@dataclass(frozen=True)
class SlicePath:
    """The bars after a slice's fill: each bar's end (epoch s), prices, and the decayed net
    aggression known at its end (buy - sell, USD, the meter's scale; NaN: unknown)."""

    end: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray
    net_buy: np.ndarray
    seconds: bool
    """1 s bars (True), or the 30 s bars where a second was missing."""

    def __len__(self) -> int:
        return len(self.end)


def net_flow(buy: np.ndarray, sell: np.ndarray, warm: int) -> np.ndarray:
    """The meter's decayed net (buy - sell) at the end of each second from index `warm` on: each
    second weighs 2^(-age / 15 s), age from its end, up to 10 half-lives (150 s), as
    `entries.flow_gate` reads the recorder's 1 s rows."""
    ages = np.arange(WARM_S + 1, dtype=np.float64)
    weights = 2.0 ** (-ages / HALF_LIFE_S)
    delta = np.nan_to_num(buy - sell)
    full = np.convolve(delta, weights)[: len(delta)]
    return full[warm:]


def fill_second(h: list[float], low: list[float], side: int, price: float, tick: float) -> int:
    """The second (0-29) of its 30 s bar a stop entry filled in: the first whose high (a sell: low)
    reaches its trigger, the fill less a tick; else the last second (the path starts at the bar's
    close, never before the fill)."""
    trigger = price - side * tick
    fav = h if side == 1 else low
    for j, x in enumerate(fav):
        if side * (x - trigger) >= -EPS:
            return j
    return SECONDS - 1


def second_path(flow: SecondFlow, start: int, length_s: int, flow_s: int) -> SlicePath | None:
    """The 1 s bars starting at `start` (the end of the fill's second) for `length_s` seconds,
    the net flow over the first `flow_s` of them (NaN after); None when a second is missing in
    them or in the 150 s of flow before."""
    w = flow.window(start - WARM_S, start + length_s)
    if w is None:
        return None
    net = np.full(length_s, math.nan)
    k = min(flow_s, length_s)
    if k > 0:
        net[:k] = net_flow(w.buy[: WARM_S + k], w.sell[: WARM_S + k], WARM_S)
    p = slice(WARM_S, None)
    return SlicePath(w.t[p] + 1, w.o[p], w.h[p], w.low[p], w.c[p], net, True)


def bar_path(
    t: np.ndarray,
    o: np.ndarray,
    h: np.ndarray,
    low: np.ndarray,
    c: np.ndarray,
    buy: np.ndarray,
    sell: np.ndarray,
    aggressor: np.ndarray,
    first: int,
    length_s: int,
) -> SlicePath:
    """The 30 s bars from index `first` covering `length_s` seconds (fewer at the data's end).
    The net at each close is the replay's gate (the last 6 bars, 15 s half-life, one row per
    bar) in the meter's scale (`live_net`); NaN on a bar without the aggressor side."""
    n = max(0, min(len(t) - first, math.ceil(length_s / SECONDS)))
    idx = np.arange(first, first + n)
    net = np.full(n, math.nan)
    for i, k in enumerate(int(x) for x in idx):
        if not aggressor[k]:
            continue
        total = 0.0
        for j in range(max(0, k - 5), k + 1):
            age = (int(t[k]) - int(t[j])) / HALF_LIFE_S
            total += (float(np.nan_to_num(buy[j])) - float(np.nan_to_num(sell[j]))) * 2**-age
        net[i] = live_net(total)
    end = t[idx] + SECONDS
    return SlicePath(end, o[idx], h[idx], low[idx], c[idx], net, False)


# --------------------------------------------------------------------------- the rule


@dataclass(frozen=True)
class FastRule:
    """#309's variants. A: `no_progress_s` N, `no_progress_bp` x; B: `flow_usd`, `flow_window_s`;
    C: `tight_bp` y, `release_bp` z, for at most `horizon_s` after the fill. D is A + B."""

    no_progress_s: int | None = None
    no_progress_bp: float = 5.0
    flow_usd: float | None = None
    flow_window_s: int = 120
    tight_bp: float | None = None
    release_bp: float = 10.0
    horizon_s: int = 1800

    @property
    def on(self) -> bool:
        return (
            self.no_progress_s is not None or self.flow_usd is not None or self.tight_bp is not None
        )

    @property
    def length_s(self) -> int:
        """The seconds of path the rule reads after the fill."""
        out = 0
        if self.no_progress_s is not None:
            out = max(out, self.no_progress_s)
        if self.flow_usd is not None:
            out = max(out, self.flow_window_s)
        if self.tight_bp is not None:
            out = max(out, self.horizon_s)
        return out

    @property
    def flow_s(self) -> int:
        return self.flow_window_s if self.flow_usd is not None else 0


@dataclass(frozen=True)
class Due:
    end: int
    """The end (epoch s) of the bar the rule fires in."""
    price: float
    """The exit: that bar's close less a tick (A, B: a market order at once), or the tight stop
    (or the bar's open past it) less a tick (C, a stop order)."""
    kind: str


def tight_level(price: float, side: int, bp: float, tick: float) -> float:
    """C's provisional stop `bp` from the fill, on the tick grid away from the price."""
    raw = price * (1 - side * bp / 1e4)
    return math.floor(raw / tick + EPS) * tick if side == 1 else math.ceil(raw / tick - EPS) * tick


def due(path: SlicePath, start: int, side: int, price: float, rule: FastRule,
        tick: float) -> Due | None:  # fmt: skip
    """The first bar of `path` (the bars after the fill, `start` the fill's reference end) at
    which `rule` closes the slice, or None. In one bar C (a stop) comes before A and B (decided
    at the close), and C's release needs the MFE of the bars before (the worse order)."""
    if not len(path) or not rule.on:
        return None
    fav = path.h if side == 1 else path.low
    adv = path.low if side == 1 else path.h
    mfe = np.maximum.accumulate(side * (fav - price) / price * 1e4)
    age = path.end - start
    found: list[tuple[int, int, Due]] = []  # (bar, order in the bar, due)
    if rule.tight_bp is not None:
        stop = tight_level(price, side, rule.tight_bp, tick)
        before = np.concatenate(([-math.inf], mfe[:-1]))
        hit = (side * (adv - stop) <= EPS) & (before < rule.release_bp) & (age <= rule.horizon_s)
        if hit.any():
            i = int(np.argmax(hit))
            o = float(path.o[i])
            exit_at = (o if side * (o - stop) <= 0 else stop) - side * tick
            found.append((i, 0, Due(int(path.end[i]), exit_at, TIGHT_STOP)))
    if rule.flow_usd is not None:
        against = -side * path.net_buy
        hit = (age <= rule.flow_window_s) & (np.nan_to_num(against, nan=-math.inf) >= rule.flow_usd)
        if hit.any():
            i = int(np.argmax(hit))
            found.append((i, 1, Due(int(path.end[i]), float(path.c[i]) - side * tick,
                                    OPPOSING_FLOW)))  # fmt: skip
    if rule.no_progress_s is not None:
        at = np.nonzero(age >= rule.no_progress_s)[0]
        if len(at):
            i = int(at[0])
            if mfe[i] < rule.no_progress_bp:
                found.append((i, 1, Due(int(path.end[i]), float(path.c[i]) - side * tick,
                                        NO_PROGRESS)))  # fmt: skip
    if not found:
        return None
    return min(found, key=lambda x: (x[0], x[1]))[2]
