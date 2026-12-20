"""The replay harness (E2): trades simulated over 30-second bars, measured in R.

**Signals in, trades out.** A study turns closed bars into `Signal`s (decided at the close of a
30 s bar). The harness never looks at a signal before the bar after it: an entry order works
from the next bar on, so a signal can never fill on the bar that produced it.

**Fills (one trade at a time, long or short):**
- *Entry*: a stop order (a buy-stop above the market for a long) fills at its price plus
  slippage, or at the bar's open plus slippage when the bar opens beyond it (a gap). A market
  entry (`entry=None`) fills at the next bar's open plus slippage. A working entry is cancelled
  when its time runs out or when the price reaches the stop first.
- *Stops* rest on the exchange: filled at the stop minus slippage, or at the open when the bar
  opens beyond the stop (a gap: never better than the open).
- *Targets* rest as limits: filled at the target, never better.
- *Inside one bar the order of high and low is unknown*, so the worse is assumed: a bar that
  reaches both the stop and a target is stopped; on the entry bar only the stop is checked
  (the favourable excursion counts from the close).
- *Costs*: Deribit's taker fee (0.05 % of the notional) on every fill, entry and exits, and one
  tick (0.5 USD on BTC-PERPETUAL) plus `slippage_bp` on every market or stop fill.
- *Maker fills* (#189): a limit entry (`Signal.order="limit"`: a buy limit below the market) or,
  with `Costs.maker_targets`, a resting target fills only when the price trades **through** it:
  by one tick plus `queue_bp` (the queue ahead of us), never on a touch. It fills at its own
  price, never better, with no slippage, and pays `maker_fee`. A limit that is already
  through the market when the signal closes is marketable: it fills at the next open as a taker.

**The trade (the mantra: fail fast, then aim far):** an initial stop; a **time stop** (out at the
close if the trade has not gone `time_stop_r` R in its favour within `time_stop_bars` bars); the
stop to **break-even** once it has gone `breakeven_r` R; a **partial exit** at `target_r` R; the
rest is the **runner**: its stop is trailed, at each 5-minute close, under the last confirmed
5-minute swing (`trail="swing"`) or at the open of the last impulsive 5-minute candle
(`trail="impulse"`) once a **breakout** is confirmed (a 5-minute candle in the trade's direction
whose range is ≥ `breakout_atr` x ATR 14 and whose volume is ≥ `breakout_volume` x the median of
the 20 before it). A maximum holding time closes what is left.

**R** = |planned entry - initial stop|: a gap that fills the entry worse makes the trade worse in
R, not smaller. Results are net of costs; `r_gross` keeps the result before costs.
"""

import math
import statistics
from bisect import bisect_right
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Protocol

import numpy as np

from agentic_daytrade_lab.research.store import Bars, Floats, Ints, aggregate

LONG, SHORT = 1, -1
FIVE_MIN = timedelta(minutes=5)
ATR_PERIOD = 14
VOLUME_PERIOD = 20
SWING_FRACTAL = 5


@dataclass(frozen=True)
class Costs:
    fee: float = 0.0005
    """Taker fee per side, a share of the notional (Deribit BTC-PERPETUAL: 0.05 %)."""
    tick: float = 0.5
    slippage_bp: float = 0.0
    target_fee: float | None = None
    """The fee on a target (a resting limit) fill; None = `fee` (taker, the conservative case).
    0.0 models a maker fill."""
    maker_fee: float = 0.0
    """The maker fee per side (Deribit BTC-PERPETUAL: 0.00 % at the time of writing; a
    parameter, so a changed schedule or a rebate is one number)."""
    queue_bp: float = 0.0
    """The queue penalty of a resting limit: it fills only when the price trades this far past
    it, on top of the one tick that makes a touch a trade-through."""
    maker_targets: bool = False
    """Targets rest as maker limits: they need a trade-through and pay `maker_fee`."""

    def slip(self, price: float) -> float:
        return self.tick + price * self.slippage_bp / 1e4

    def through(self, price: float) -> float:
        """How far past a resting limit the price must trade for it to fill (never a touch)."""
        return max(self.tick, 1e-9) + price * self.queue_bp / 1e4

    def maker_filled(self, side: int, limit: float, extreme: float) -> bool:
        """A resting limit that works for `side` (a buy limit: side = LONG, below the market;
        a sell limit: SHORT) filled, given the bar's extreme against it (its low for a buy)."""
        return side * (limit - extreme) >= self.through(limit) - 1e-9


@dataclass(frozen=True)
class ExitPlan:
    time_stop_bars: int | None = 20
    time_stop_r: float = 0.5
    breakeven_r: float | None = 1.0
    target_r: float | None = 2.0
    target_fraction: float = 0.5
    trail: str = "swing"
    """"swing", "impulse" or "none" (the runner keeps its break-even stop)."""
    breakout_atr: float = 1.5
    breakout_volume: float = 1.5
    max_hold_bars: int = 2880
    """24 hours of 30 s bars."""


FIXED_2R = ExitPlan(
    time_stop_bars=None, breakeven_r=None, target_r=2.0, target_fraction=1.0, trail="none"
)
"""Baseline (a): the initial stop or a 2R target for the whole position, nothing else."""


@dataclass(frozen=True)
class Signal:
    bar: int
    """The 30 s bar whose close decided it: the entry works from `bar + 1`."""
    side: int
    entry: float | None
    """The stop-entry price; None = a market order at the next bar's open."""
    stop: float
    """The initial stop (ignored for a market entry with `stop_distance`)."""
    expires: int = 6
    """How many bars after `bar` the entry order works."""
    tag: str = ""
    stop_distance: float | None = None
    """For a market entry: the stop this far from the fill's open, against the trade."""
    order: str = "stop"
    """"stop" (a buy-stop above the market for a long) or "limit" (a buy limit below it, #189)."""
    level: float | None = None
    """The level the signal is about, when there is one (a defended level's price)."""


@dataclass(frozen=True)
class Trade:
    signal: Signal
    entry_bar: int
    exit_bar: int
    entry_time: datetime
    fill: float
    stop: float
    risk: float
    r: float
    r_gross: float
    bp: float
    mfe_r: float
    mae_r: float
    reason: str
    exits: tuple[tuple[int, float, float, str], ...] = field(default=())
    """(bar, price, fraction, why) for each exit fill."""
    entry_maker: bool = False
    """The entry was a resting limit that filled as a maker."""

    @property
    def side(self) -> int:
        return self.signal.side

    @property
    def bars(self) -> int:
        return self.exit_bar - self.entry_bar + 1

    @property
    def stop_bp(self) -> float:
        return self.risk / self.fill * 1e4


# --------------------------------------------------------------------------- 5-minute context


def fractal_swings(
    high: Floats, low: Floats, n: int
) -> tuple[list[tuple[int, float]], list[tuple[int, float]]]:
    """(pivot index, price) of swing highs and swing lows: strictly beyond the `n` bars before,
    not beyond by the `n` after (the live indicator's rule). Known when bar `pivot + n` closes."""
    highs: list[tuple[int, float]] = []
    lows: list[tuple[int, float]] = []
    size = len(high)
    if size < 2 * n + 1:
        return highs, lows
    win = 2 * n + 1
    hw = np.lib.stride_tricks.sliding_window_view(high, win)
    lw = np.lib.stride_tricks.sliding_window_view(low, win)
    mid_h, mid_l = hw[:, n], lw[:, n]
    is_high = (mid_h > hw[:, :n].max(axis=1)) & (mid_h >= hw[:, n + 1 :].max(axis=1))
    is_low = (mid_l < lw[:, :n].min(axis=1)) & (mid_l <= lw[:, n + 1 :].min(axis=1))
    for k in np.flatnonzero(is_high):
        highs.append((int(k) + n, float(high[k + n])))
    for k in np.flatnonzero(is_low):
        lows.append((int(k) + n, float(low[k + n])))
    return highs, lows


@dataclass(frozen=True)
class Context:
    """The 5-minute view of the 30 s bars, each value stamped with the 30 s bar at whose close it
    becomes known."""

    bars: Bars
    five: Bars
    known: list[int]
    """For each 5-minute bar, the 30 s index of its last bar: known from that bar's close."""
    closing: dict[int, int]
    """30 s index → the 5-minute bar that closes with it."""
    atr: list[float]
    """ATR 14 of the 5-minute bars, up to and including each (NaN before 14 bars)."""
    vol_median: list[float]
    """The median volume of the 20 five-minute bars before each (NaN before 20)."""
    swing_highs: list[tuple[int, float]]
    """(30 s index at which it is known, price), ordered by that index."""
    swing_lows: list[tuple[int, float]]
    dvol_t: Ints
    dvol: Floats

    def swing_known(self, kind: str, at: int) -> float | None:
        """The latest swing of `kind` ("high"/"low") known at the close of 30 s bar `at`."""
        rows = self.swing_highs if kind == "high" else self.swing_lows
        k = bisect_right(rows, (at, math.inf)) - 1
        return rows[k][1] if k >= 0 else None

    def dvol_at(self, t: int) -> float | None:
        """The DVOL of the last hourly candle closed by epoch second `t` (None if unknown)."""
        if len(self.dvol_t) == 0:
            return None
        k = int(np.searchsorted(self.dvol_t + 3600, t, side="right")) - 1
        if k < 0 or t - int(self.dvol_t[k]) > 6 * 3600:
            return None
        return float(self.dvol[k])


def context(
    bars: Bars, dvol_t: Ints | None = None, dvol: Floats | None = None, fractal: int = 5
) -> Context:
    five, last = aggregate(bars, FIVE_MIN)
    known = [int(x) for x in last]
    prev_close = np.r_[np.nan, five.c[:-1]]
    tr = np.fmax(five.h - five.low, np.fmax(abs(five.h - prev_close), abs(five.low - prev_close)))
    if len(tr):
        tr[0] = five.h[0] - five.low[0]
    atr = _rolling_mean(tr, ATR_PERIOD)
    vol_med = _rolling_median_before(five.v, VOLUME_PERIOD)
    highs, lows = fractal_swings(five.h, five.low, fractal)
    return Context(
        bars=bars,
        five=five,
        known=known,
        closing={k: j for j, k in enumerate(known)},
        atr=[float(x) for x in atr],
        vol_median=[float(x) for x in vol_med],
        swing_highs=sorted((known[j + fractal], p) for j, p in highs if j + fractal < len(known)),
        swing_lows=sorted((known[j + fractal], p) for j, p in lows if j + fractal < len(known)),
        dvol_t=dvol_t if dvol_t is not None else np.zeros(0, np.int64),
        dvol=dvol if dvol is not None else np.zeros(0, np.float64),
    )


def _rolling_mean(x: Floats, n: int) -> Floats:
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        c = np.cumsum(np.r_[0.0, x])
        out[n - 1 :] = (c[n:] - c[:-n]) / n
    return out


def _rolling_median_before(x: Floats, n: int) -> Floats:
    """The median of the `n` values before each (the value itself excluded)."""
    out = np.full(len(x), np.nan)
    if len(x) > n:
        win = np.lib.stride_tricks.sliding_window_view(x, n)
        out[n:] = np.median(win[:-1], axis=1)
    return out


def rolling_median_before(x: Floats, n: int) -> Floats:
    return _rolling_median_before(x, n)


# --------------------------------------------------------------------------- the simulation


class _Series:
    """Plain lists: element access in the bar loop is much faster than on numpy arrays."""

    def __init__(self, bars: Bars) -> None:
        self.t = [int(x) for x in bars.t]
        self.o = bars.o.tolist()
        self.h = bars.h.tolist()
        self.low = bars.low.tolist()
        self.c = bars.c.tolist()


class Harness:
    def __init__(self, ctx: Context, costs: Costs | None = None) -> None:
        self.ctx = ctx
        self.costs = costs or Costs()
        self.s = _Series(ctx.bars)
        f = ctx.five
        self._five_o = f.o.tolist()
        self._five_c = f.c.tolist()
        self._five_h = f.h.tolist()
        self._five_l = f.low.tolist()
        self._five_v = f.v.tolist()

    def run(self, signals: Iterable[Signal], plan: ExitPlan) -> list[Trade]:
        """One trade at a time: a signal while an order works or a trade is open is skipped."""
        trades: list[Trade] = []
        busy = -1
        for sig in sorted(signals, key=lambda s: s.bar):
            if sig.bar < busy:
                continue
            trade, until = self.simulate(sig, plan)
            busy = until
            if trade is not None:
                trades.append(trade)
        return trades

    def simulate(self, sig: Signal, plan: ExitPlan) -> tuple[Trade | None, int]:
        """The trade a signal gives (None if its entry never filled) and the last bar it used."""
        s, costs, side = self.s, self.costs, sig.side
        n = len(s.c)
        k = sig.bar + 1
        last_entry = min(n - 1, sig.bar + max(1, sig.expires))
        fill: float | None = None
        planned = 0.0
        stop = sig.stop
        maker = False
        if sig.order == "limit" and sig.entry is not None:
            if side * (s.c[sig.bar] - sig.entry) < 0:  # through the market: marketable
                sig = replace(sig, entry=None, stop_distance=abs(sig.entry - sig.stop))
            else:
                maker = True
        while k <= last_entry:
            if maker:
                assert sig.entry is not None
                planned = sig.entry
                adverse = s.low[k] if side == LONG else s.h[k]
                if costs.maker_filled(side, sig.entry, adverse):
                    fill = sig.entry  # a resting limit: its own price, no slippage
                    break
                k += 1
                continue
            if sig.entry is None:
                planned = s.o[k]
                fill = planned + side * costs.slip(planned)
                stop = planned - side * (sig.stop_distance or 0.0)
                break
            planned = sig.entry
            if side * (s.o[k] - sig.entry) >= 0:
                fill = s.o[k] + side * costs.slip(s.o[k])
                break
            extreme = s.h[k] if side == LONG else s.low[k]
            if side * (extreme - sig.entry) >= 0:
                fill = sig.entry + side * costs.slip(sig.entry)
                break
            adverse = s.low[k] if side == LONG else s.h[k]
            if side * (adverse - stop) <= 0:
                return None, k  # the level broke before the entry triggered
            k += 1
        if fill is None:
            return None, last_entry
        risk = abs(planned - stop)
        if risk <= 0 or side * (planned - stop) <= 0:
            return None, k
        trade = self._manage(sig, plan, k, fill, planned, stop, risk, maker)
        return trade, trade.exit_bar

    def _manage(
        self,
        sig: Signal,
        plan: ExitPlan,
        k: int,
        fill: float,
        planned: float,
        stop0: float,
        risk: float,
        maker: bool = False,
    ) -> Trade:
        s, ctx, costs, side = self.s, self.ctx, self.costs, sig.side
        n = len(s.c)
        stop = stop0
        remaining = 1.0
        exits: list[tuple[int, float, float, str]] = []
        mfe = 0.0
        mae = 0.0
        partial_done = plan.target_r is None or plan.target_fraction <= 0
        # the target rests from the plan: the planned entry + target_r x R
        target = planned + side * plan.target_r * risk if plan.target_r else math.nan
        breakout = False
        impulse_open: float | None = None
        reason = ""
        j = k
        while True:
            hi, lo = s.h[j], s.low[j]
            fav, adv = (hi, lo) if side == LONG else (lo, hi)
            if j > k and side * (s.o[j] - stop) <= 0:
                price = s.o[j] - side * costs.slip(s.o[j])
                exits.append((j, price, remaining, "stop-gap"))
                remaining, reason = 0.0, "stop"
            elif side * (adv - stop) <= 0:
                price = stop - side * costs.slip(stop)
                exits.append((j, price, remaining, "stop"))
                remaining, reason = 0.0, "stop"
            elif j > k and not partial_done and self._target_hit(side, fav, target):
                part = min(plan.target_fraction, remaining)
                exits.append((j, target, part, "target"))
                remaining -= part
                partial_done = True
                if remaining <= 1e-9:
                    remaining, reason = 0.0, "target"
            mae = max(mae, side * (fill - adv))
            mfe = max(mfe, side * ((fav if j > k else s.c[j]) - fill))
            if remaining <= 0:
                break
            # decisions at the bar's close, effective from the next bar
            held = j - k + 1
            if plan.breakeven_r is not None and mfe >= plan.breakeven_r * risk:
                be = fill
                stop = max(stop, be) if side == LONG else min(stop, be)
            if (
                plan.time_stop_bars is not None
                and held == plan.time_stop_bars
                and mfe < plan.time_stop_r * risk
            ):
                exits.append((j, s.c[j] - side * costs.slip(s.c[j]), remaining, "time"))
                remaining, reason = 0.0, "time"
                break
            five = ctx.closing.get(j)
            if five is not None and plan.trail != "none" and j > k:
                if self._impulsive(five, side, plan):
                    breakout = True
                    impulse_open = self._five_o[five]
                if breakout and partial_done:
                    level: float | None
                    if plan.trail == "impulse":
                        level = impulse_open
                    else:
                        sw = ctx.swing_known("low" if side == LONG else "high", j)
                        level = None if sw is None else sw - side * costs.tick
                    if level is not None and side * (s.c[j] - level) > 0:
                        stop = max(stop, level) if side == LONG else min(stop, level)
            if held >= plan.max_hold_bars or j == n - 1:
                exits.append((j, s.c[j] - side * costs.slip(s.c[j]), remaining, "max-hold"))
                remaining, reason = 0.0, "max-hold" if held >= plan.max_hold_bars else "end"
                break
            j += 1
        gross = sum(f * side * (p - fill) for _, p, f, _ in exits)
        target_fee = costs.fee if costs.target_fee is None else costs.target_fee
        if costs.maker_targets:
            target_fee = costs.maker_fee
        fees = (costs.maker_fee if maker else costs.fee) * fill + sum(
            (target_fee if why == "target" else costs.fee) * f * p for _, p, f, why in exits
        )
        return Trade(
            signal=sig,
            entry_bar=k,
            exit_bar=j,
            entry_time=datetime.fromtimestamp(s.t[k], tz=UTC),
            fill=fill,
            stop=stop0,
            risk=risk,
            r=(gross - fees) / risk,
            r_gross=gross / risk,
            bp=(gross - fees) / fill * 1e4,
            mfe_r=mfe / risk,
            mae_r=mae / risk,
            reason=reason,
            exits=tuple(exits),
            entry_maker=maker,
        )

    def _target_hit(self, side: int, fav: float, target: float) -> bool:
        if self.costs.maker_targets:
            return side * (fav - target) >= self.costs.through(target) - 1e-9
        return side * (fav - target) >= 0

    def _impulsive(self, j: int, side: int, plan: ExitPlan) -> bool:
        """A 5-minute candle in the trade's direction with range ≥ z x ATR (of the bar before)
        and volume ≥ v x the median of the 20 before it."""
        if j < 1:
            return False
        atr, med = self.ctx.atr[j - 1], self.ctx.vol_median[j]
        if not (atr > 0 and med > 0):
            return False
        body = self._five_c[j] - self._five_o[j]
        rng = self._five_h[j] - self._five_l[j]
        return bool(
            side * body > 0
            and rng >= plan.breakout_atr * atr
            and self._five_v[j] >= plan.breakout_volume * med
        )


# --------------------------------------------------------------------------- metrics


class Result(Protocol):
    """What the metrics read from a trade: the harness's `Trade`, or the playbook replay's."""

    @property
    def r(self) -> float: ...
    @property
    def r_gross(self) -> float: ...
    @property
    def bp(self) -> float: ...
    @property
    def mfe_r(self) -> float: ...
    @property
    def mae_r(self) -> float: ...
    @property
    def entry_time(self) -> datetime: ...
    @property
    def side(self) -> int: ...
    @property
    def bars(self) -> int: ...
    @property
    def stop_bp(self) -> float: ...


@dataclass(frozen=True)
class Summary:
    n: int
    win_rate: float
    expectancy_r: float
    ci_r: tuple[float, float]
    expectancy_bp: float
    gross_r: float
    avg_win_r: float
    avg_loss_r: float
    profit_factor: float
    max_drawdown_r: float
    total_r: float
    mfe_q: tuple[float, float, float, float]
    """MFE in R: 25th, 50th, 75th, 90th percentiles."""
    mae_q: tuple[float, float, float, float]
    reach: tuple[float, float, float, float]
    """The share of trades whose MFE reached +1R, +2R, +3R, +5R."""
    hold_median_min: float
    stop_bp_median: float


def summarize(trades: Sequence[Result]) -> Summary | None:
    if not trades:
        return None
    rs = [t.r for t in trades]
    n = len(rs)
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    mean = statistics.fmean(rs)
    sd = statistics.stdev(rs) if n > 1 else 0.0
    half = 1.959964 * sd / math.sqrt(n) if n > 1 else math.nan
    gain, loss = sum(wins), -sum(losses)
    cum = np.cumsum(rs)
    dd = float(np.max(np.maximum.accumulate(np.r_[0.0, cum])[1:] - cum)) if n else 0.0
    mfe = np.array([t.mfe_r for t in trades])
    mae = np.array([t.mae_r for t in trades])
    q = (25, 50, 75, 90)
    return Summary(
        n=n,
        win_rate=len(wins) / n,
        expectancy_r=mean,
        ci_r=(mean - half, mean + half),
        expectancy_bp=statistics.fmean(t.bp for t in trades),
        gross_r=statistics.fmean(t.r_gross for t in trades),
        avg_win_r=statistics.fmean(wins) if wins else 0.0,
        avg_loss_r=statistics.fmean(losses) if losses else 0.0,
        profit_factor=gain / loss if loss > 0 else math.inf,
        max_drawdown_r=max(dd, 0.0),
        total_r=float(cum[-1]),
        mfe_q=_quartiles(mfe, q),
        mae_q=_quartiles(mae, q),
        reach=(
            float(np.mean(mfe >= 1)),
            float(np.mean(mfe >= 2)),
            float(np.mean(mfe >= 3)),
            float(np.mean(mfe >= 5)),
        ),
        hold_median_min=statistics.median(t.bars for t in trades) * 0.5,
        stop_bp_median=statistics.median(t.stop_bp for t in trades),
    )


def _quartiles(x: Floats, q: tuple[int, ...]) -> tuple[float, float, float, float]:
    v = np.percentile(x, q)
    return (float(v[0]), float(v[1]), float(v[2]), float(v[3]))


# --------------------------------------------------------------------------- splits


def session(t: datetime) -> str:
    h = t.hour
    if h < 8:
        return "Asia 00-08"
    if h < 13:
        return "Europe 08-13"
    if h < 21:
        return "US 13-21"
    return "late US 21-24"


def weekpart(t: datetime) -> str:
    return "weekend" if t.weekday() >= 5 else "weekday"


def dvol_band(value: float | None) -> str:
    if value is None:
        return "DVOL unknown"
    if value <= 45:
        return "DVOL ≤45"
    if value <= 70:
        return "DVOL 45-70"
    return "DVOL >70"


Key = Callable[[Result], str]


def splits(ctx: Context) -> list[tuple[str, Key]]:
    return [
        ("Side", lambda t: "long" if t.side == LONG else "short"),
        ("Month", lambda t: t.entry_time.strftime("%Y-%m")),
        ("Session (UTC)", lambda t: session(t.entry_time)),
        ("Weekday / weekend", lambda t: weekpart(t.entry_time)),
        (
            "Volatility (DVOL at entry)",
            lambda t: dvol_band(ctx.dvol_at(int(t.entry_time.timestamp()))),
        ),
    ]


def group[T: Result](trades: Sequence[T], key: Callable[[T], str]) -> dict[str, list[T]]:
    out: dict[str, list[T]] = {}
    for t in trades:
        out.setdefault(key(t), []).append(t)
    return dict(sorted(out.items()))


# --------------------------------------------------------------------------- report helpers


def fmt_r(x: float) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.2f}"


def summary_header() -> list[str]:
    return [
        "| | n | win % | E [R] (95 % CI) | E [bp] | gross E [R] | avg win / loss [R] | PF "
        "| max DD [R] | MFE p50/p90 [R] | reach 2R / 3R / 5R | hold p50 [min] | stop p50 [bp] |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]


def summary_row(name: str, s: Summary | None) -> str:
    if s is None:
        return f"| {name} | 0 | | | | | | | | | | | |"
    pf = "∞" if math.isinf(s.profit_factor) else f"{s.profit_factor:.2f}"
    return (
        f"| {name} | {s.n:,} | {s.win_rate * 100:.0f} | {fmt_r(s.expectancy_r)} "
        f"({fmt_r(s.ci_r[0])}, {fmt_r(s.ci_r[1])}) | {s.expectancy_bp:+.1f} | {fmt_r(s.gross_r)} | "
        f"{fmt_r(s.avg_win_r)} / {fmt_r(s.avg_loss_r)} | {pf} | {s.max_drawdown_r:.1f} | "
        f"{s.mfe_q[1]:.2f} / {s.mfe_q[3]:.2f} | "
        f"{s.reach[1] * 100:.0f} / {s.reach[2] * 100:.0f} / {s.reach[3] * 100:.0f} % | "
        f"{s.hold_median_min:.1f} | {s.stop_bp_median:.1f} |"
    )


def split_tables[T: Result](
    trades: Sequence[T], keys: Sequence[tuple[str, Callable[[T], str]]]
) -> list[str]:
    lines: list[str] = []
    for title, key in keys:
        lines += ["", f"**{title}**", "", *summary_header()]
        for name, group_trades in group(trades, key).items():
            lines.append(summary_row(name, summarize(group_trades)))
    return lines
