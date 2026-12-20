"""The owner's cases studied (#203): features at the moment, similar moments, the plan replayed.

The owner tags a candle "I'd take this" on the monitor (`monitor/case_store.py`, `cases.json`).
Each night the analyst, for each case:

1. **Features at the moment** (the close of the tagged candle), from the 30 s bars closed by
   then and nothing after (`features`: every value at bar i reads bars <= i only; the tests cut
   the bars at a moment and compare): the price against the UTC day's open in % and in the day's
   sigma, whether the day had already traded beyond +-1 sigma, a **sweep** (in the last 5
   minutes a wick through a level that the close took back: for a long a level below, the open
   +- 0.5 % grid or the day's low so far; how deep in bp and how many bars ago), the aggression
   over the last 5 minutes (buy share, delta in BTC) and the tagged candle's delta, the volume
   against the 2 hours before, EMA 9 and SMA 20 on 5 minutes and the session VWAP (the trend),
   the session, the gamma regime and the nearest walls, the DOM's signs when the flow recorder
   has them, and what the bot's journal says it did then.
2. **Similar moments** in the research store (Deribit 30 s with the aggressor side, Binance
   30 s on the days Deribit does not cover; the walls rebuilt in #198 for the regime), found in
   two explainable steps rather than a model nobody can read:
   - *the pattern* (a rule): the same side of the day's open, and a sweep if and only if the case
     has one;
   - *the nearest*: among those, a distance over the numeric features, each in standard
     deviations of the candidates (the extension from the open in sigma, the sweep's depth and
     its bars, the log volume ratio, the VWAP distance, the buy share when both have it), plus
     one standard deviation for each differing label (session, trend, beyond 1 sigma, regime
     when both are known). The 30 nearest are kept, at least 30 minutes apart, none within 12 h
     of the case itself.
   A nearest neighbour on a handful of named features says *why* a moment is similar (the page
   shows each moment's features), needs no training, and cannot overfit the owner's few cases.
3. **The plan replayed** on each moment with the harness (`research/harness.py`): a market
   entry at the next 30 s open, the case's stop distance (at least the 25 bp minimum), the whole
   position out at the case's target in R (else 2 R), Deribit's taker fee on every fill: R is
   net of fees, and the fees' cost in R is shown. Results with their counts: all, the older and
   the newer half by time (the newer half is out of sample: nothing was tuned on either, so a
   pattern that only worked long ago shows), and per source.
4. When at least `MIN_CASES` cases share a pattern, it is proposed as a **shadow hypothesis**:
   a proposal only, the owner approves it, and it would run in shadow mode first.

Read only: the stores, the journal and `cases.json` are read; nothing here can place an order
or steer the bot. No model writes about the cases: every number is computed here.
"""

import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from agentic_daytrade_lab.bot.journal import BotJournal, parse_time
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, SigmaStore, WallStore
from agentic_daytrade_lab.monitor.case_store import moment as case_moment
from agentic_daytrade_lab.monitor.schema import (
    AnalystCases,
    CaseData,
    CaseFeatures,
    CaseMoment,
    CasePlan,
    CaseResult,
    CaseStudy,
    ShadowHypothesis,
)
from agentic_daytrade_lab.research.harness import (
    LONG,
    SHORT,
    Costs,
    ExitPlan,
    Harness,
    Signal,
    context,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    Floats,
    ResearchStore,
    aggregate,
)

log = logging.getLogger(__name__)

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
DAY_S = 86400
TICK = 0.5
WINDOW = 10
"""5 minutes of 30 s bars: the sweep's and the aggression's window."""
VOLUME_BEFORE = 240
"""2 hours of 30 s bars: the volume the window is compared with."""
GRID = 0.005
"""The open's % levels a sweep can take: every 0.5 % (the monitor's "Open % levels")."""
MIN_STOP_BP = 25.0
DEFAULT_TARGET_R = 2.0
K_NEAREST = 30
SPACING_S = 1800
"""Two similar moments are at least 30 minutes apart (one sweep is one moment, not 20 bars)."""
EXCLUDE_AROUND_S = 12 * 3600
MIN_CASES = 10
LOOKBACK = timedelta(days=2)
"""The bars read for a case: the day so far and the 2 hours of volume before need less."""
STALE_WALLS_S = 2 * 3600
BOT_WINDOW = timedelta(minutes=10)
MAX_HOLD_BARS = 2880
R_DIGITS, PCT_DIGITS, PRICE_DIGITS = 3, 2, 1

METHOD = (
    "Rule, then nearest: a past 30 s close is a candidate when it is on the same side of the "
    "day's open as the case and has a sweep if and only if the case has one; among the "
    "candidates, the distance sums the squared differences of the extension from the open (in "
    "the day's sigma), the sweep's depth (bp) and bars, the log volume ratio, the distance to "
    "VWAP and the 5-minute buy share (when both have it), each in standard deviations of the "
    "candidates, plus one for each differing label (session, trend, beyond 1 sigma, gamma regime "
    f"when both are known). The {K_NEAREST} nearest are kept, at least 30 minutes apart and "
    "none within 12 h of the case. The plan is replayed on each with the harness: a market "
    f"entry at the next 30 s open, the case's stop (at least {MIN_STOP_BP:g} bp), the whole "
    f"position out at its target (else {DEFAULT_TARGET_R:g} R), Deribit's taker fee (0.05 %) "
    "on every fill; R is net of fees. The newer half of the moments by time is out of sample."
)


# --------------------------------------------------------------------------- features


@dataclass(frozen=True)
class Features:
    """Each feature at the close of every 30 s bar, for one side (the sweep is side's)."""

    t: np.ndarray
    close: Floats
    day_open: Floats
    from_open_pct: Floats
    sigma_pct: Floats
    from_open_sigma: Floats
    beyond: np.ndarray
    """0 no, 1 above +1 sigma, 2 below -1 sigma, 3 both; -1 unknown (no sigma)."""
    sweep_level: Floats
    sweep_kind: np.ndarray
    """0 none, 1 the open's % grid, 2 the day's extreme so far."""
    sweep_depth_bp: Floats
    reclaim_bars: np.ndarray
    buy_share: Floats
    delta_btc: Floats
    volume_ratio: Floats
    ema9: Floats
    sma20: Floats
    vwap: Floats
    trend: np.ndarray
    """1 up, -1 down, 0 mixed, -9 unknown."""
    session: np.ndarray
    """0 Asia, 1 Europe, 2 US (the analyst's sessions)."""


SESSIONS = ("Asia", "Europe", "US")
TRENDS = {1: "up", -1: "down", 0: "mixed", -9: "unknown"}
BEYOND = {0: "no", 1: "above", 2: "below", 3: "both", -1: None}


def features(bars: Bars, side: int, sigma_of: dict[date, float], usd: bool) -> Features:
    """The features at every bar's close for a trade on `side`. Each index reads only the bars
    at or before it (causal), so the last index of bars cut at a moment is that moment's.

    `sigma_of`: the day's sigma in % of the open, by UTC day; `usd`: volumes are USD (Deribit's
    inverse perpetual), so a delta in BTC is the USD delta over the price."""
    n = len(bars)
    t = bars.t
    c, h, lo, v = bars.c, bars.h, bars.low, bars.v
    day = t // DAY_S
    starts = np.flatnonzero(np.r_[True, day[1:] != day[:-1]])
    seg = np.repeat(np.arange(len(starts)), np.diff(np.r_[starts, n]))
    first = starts[seg]
    day_open = bars.o[first]
    from_open_pct = (c / day_open - 1) * 100
    days = [datetime.fromtimestamp(int(d) * DAY_S, tz=UTC).date() for d in day[starts]]
    sigma_day = np.array([sigma_of.get(d, math.nan) for d in days], dtype=np.float64)
    sigma_pct = sigma_day[seg] if n else np.zeros(0)
    with np.errstate(invalid="ignore", divide="ignore"):
        from_open_sigma = from_open_pct / sigma_pct
    run_high = _segment_accumulate(h, starts, np.maximum)
    run_low = _segment_accumulate(lo, starts, np.minimum)
    above = run_high >= day_open * (1 + sigma_pct / 100)
    below = run_low <= day_open * (1 - sigma_pct / 100)
    beyond = np.where(np.isfinite(sigma_pct), above * 1 + below * 2, -1).astype(np.int64)

    # the sweep: the window's extreme went through a level the close is back beyond
    extreme_src = lo if side == LONG else h
    pad = np.full(WINDOW - 1, np.inf if side == LONG else -np.inf)
    windows = np.lib.stride_tricks.sliding_window_view(np.r_[pad, extreme_src], WINDOW)
    pos = windows.argmin(axis=1) if side == LONG else windows.argmax(axis=1)
    extreme = windows[np.arange(n), pos] if n else np.zeros(0)
    ago = (WINDOW - 1 - pos).astype(np.int64)
    ratio = extreme / day_open - 1
    if side == LONG:
        grid = day_open * (1 + GRID * np.ceil(np.round(ratio / GRID, 9)))
    else:
        grid = day_open * (1 + GRID * np.floor(np.round(ratio / GRID, 9)))
    shifted = (
        np.r_[np.full(WINDOW, np.nan), extreme_src[:-WINDOW]] if n > WINDOW else np.full(n, np.nan)
    )
    before = _segment_accumulate(
        np.where(np.isnan(shifted), np.inf if side == LONG else -np.inf, shifted),
        starts,
        np.minimum if side == LONG else np.maximum,
    )
    # the day's extreme before the window, only when the window starts inside the day
    inside = np.arange(n) - WINDOW >= first
    prior = np.where(inside & np.isfinite(before), before, np.nan)

    def swept(level: Floats) -> np.ndarray:
        with np.errstate(invalid="ignore"):
            if side == LONG:
                return (extreme < level - 1e-9) & (c > level)
            return (extreme > level + 1e-9) & (c < level)

    by_day_extreme = swept(prior)
    by_grid = swept(grid)
    kind = np.where(by_day_extreme, 2, np.where(by_grid, 1, 0)).astype(np.int64)
    level = np.where(kind == 2, prior, np.where(kind == 1, grid, np.nan))
    depth = np.where(kind > 0, side * (level - extreme) / level * 1e4, np.nan)
    reclaim = np.where(kind > 0, ago, -1).astype(np.int64)

    # aggression over the window; the volume against the 2 hours before it
    buy, sell = bars.buy, bars.sell
    buy_w, sell_w, vol_w = (
        _rolling_sum(buy, WINDOW),
        _rolling_sum(sell, WINDOW),
        _rolling_sum(v, WINDOW),
    )
    with np.errstate(invalid="ignore", divide="ignore"):
        buy_share = buy_w / (buy_w + sell_w)
        delta_btc = (buy_w - sell_w) / c if usd else buy_w - sell_w
        before_mean = (
            np.r_[np.full(WINDOW, np.nan), _rolling_sum(v, VOLUME_BEFORE)[:-WINDOW]][:n]
            / VOLUME_BEFORE
        )
        volume_ratio = (vol_w / WINDOW) / before_mean

    # EMA 9 and SMA 20 of the 5-minute closes known at each bar; the session (UTC day) VWAP
    five, last = aggregate(bars, FIVE_MIN)
    ema9_5 = _ema(five.c, 9)
    sma20_5 = _sma(five.c, 20)
    k = np.searchsorted(last, np.arange(n), side="right") - 1
    known = k >= 0
    kk = np.where(known, k, 0)
    ema9 = np.where(known, ema9_5[kk] if len(five) else np.nan, np.nan)
    sma20 = np.where(known, sma20_5[kk] if len(five) else np.nan, np.nan)
    typical = (h + lo + c) / 3
    pv = _segment_accumulate(typical * v, starts, np.add)
    vv = _segment_accumulate(v, starts, np.add)
    with np.errstate(invalid="ignore", divide="ignore"):
        vwap = np.where(vv > 0, pv / vv, np.nan)
    up = (ema9 > sma20) & (c > vwap)
    down = (ema9 < sma20) & (c < vwap)
    unknown = ~(np.isfinite(ema9) & np.isfinite(sma20) & np.isfinite(vwap))
    trend = np.where(unknown, -9, np.where(up, 1, np.where(down, -1, 0))).astype(np.int64)
    hour = (t % DAY_S) // 3600
    session = np.where(hour < 8, 0, np.where(hour < 13, 1, 2)).astype(np.int64)
    return Features(
        t=t,
        close=c,
        day_open=day_open,
        from_open_pct=from_open_pct,
        sigma_pct=sigma_pct,
        from_open_sigma=from_open_sigma,
        beyond=beyond,
        sweep_level=level,
        sweep_kind=kind,
        sweep_depth_bp=depth,
        reclaim_bars=reclaim,
        buy_share=buy_share,
        delta_btc=delta_btc,
        volume_ratio=volume_ratio,
        ema9=ema9,
        sma20=sma20,
        vwap=vwap,
        trend=trend,
        session=session,
    )


def _segment_accumulate(x: Floats, starts: np.ndarray, op: np.ufunc) -> Floats:
    """`op.accumulate` restarted at each segment start (each UTC day)."""
    out = np.empty(len(x), dtype=np.float64)
    ends = np.r_[starts[1:], len(x)]
    for a, b in zip(starts, ends, strict=True):
        out[a:b] = op.accumulate(x[a:b])
    return out


def _rolling_sum(x: Floats, n: int) -> Floats:
    """The sum of the last `n` values up to each (NaN before `n`)."""
    out = np.full(len(x), np.nan)
    if len(x) >= n:
        cs = np.cumsum(np.r_[0.0, x])
        out[n - 1 :] = cs[n:] - cs[:-n]
    return out


def _sma(x: Floats, n: int) -> Floats:
    return _rolling_sum(x, n) / n


def _ema(x: Floats, n: int) -> Floats:
    """Seeded with the SMA of the first `n`, weight 2 / (n + 1), as the live indicator."""
    out = np.full(len(x), np.nan)
    if len(x) < n:
        return out
    alpha = 2 / (n + 1)
    current = float(np.mean(x[:n]))
    out[n - 1] = current
    for i in range(n, len(x)):
        current += alpha * (float(x[i]) - current)
        out[i] = current
    return out


# --------------------------------------------------------------------------- the history


@dataclass(frozen=True)
class WallTimeline:
    """Wall rows as arrays: when each was computed, its regime, its walls (all ranks)."""

    t: np.ndarray
    regime: list[str | None]
    walls: list[list[float]]

    def at(self, when: int) -> int | None:
        k = int(np.searchsorted(self.t, when, side="right")) - 1
        if k < 0 or when - int(self.t[k]) > STALE_WALLS_S:
            return None
        return k

    def regimes(self, times: np.ndarray) -> list[str | None]:
        out: list[str | None] = []
        for when in times:
            k = self.at(int(when))
            out.append(None if k is None else self.regime[k])
        return out


def regime_word(text: str | None) -> str | None:
    """ "NEGATIVE/ACCELERATION" (the rebuilt walls) and "negative" (the recorder) alike."""
    if not text:
        return None
    word = text.split("/")[0].strip().lower()
    return word or None


def wall_timeline(store: WallStore, asset: str, interval: timedelta | None) -> WallTimeline:
    """Every wall row of `asset` at one interval (None: the recorder's 1-minute rows)."""
    found = store.days(asset)
    key = interval if interval is not None else timedelta(minutes=1)
    times: list[int] = []
    regimes: list[str | None] = []
    walls: list[list[float]] = []
    for day in found.get(key, []):
        try:
            rows = store.read(asset, day, key)
        except (OSError, ValueError):
            continue
        for row in rows:
            times.append(int(row.time.timestamp()))
            regimes.append(regime_word(row.regime))
            ranked = [w.strike for w in [*row.call_walls, *row.put_walls]]
            main = [w for w in (row.call_wall, row.put_wall) if w is not None]
            walls.append(ranked or main)
    order = np.argsort(times, kind="stable")
    return WallTimeline(
        np.asarray(times, dtype=np.int64)[order],
        [regimes[i] for i in order],
        [walls[i] for i in order],
    )


@dataclass
class Pool:
    """One source of history: its bars, the features per side, the regime at each bar, and a
    harness to replay on it."""

    name: str
    bars: Bars
    usd: bool
    sigma_of: dict[date, float]
    regime: list[str | None]
    _features: dict[int, Features]
    _harness: Harness | None = None

    def features(self, side: int) -> Features:
        if side not in self._features:
            self._features[side] = features(self.bars, side, self.sigma_of, self.usd)
        return self._features[side]

    def harness(self) -> Harness:
        if self._harness is None:
            self._harness = Harness(context(self.bars), Costs())
        return self._harness

    def span(self) -> str:
        if len(self.bars) == 0:
            return f"{self.name}: no bars"
        first = datetime.fromtimestamp(int(self.bars.t[0]), tz=UTC).date()
        last = datetime.fromtimestamp(int(self.bars.t[-1]), tz=UTC).date()
        return f"{self.name}: {len(self.bars):,} bars, {first} to {last}"


def dvol_sigma(store: ResearchStore) -> dict[date, float]:
    """Each UTC day's sigma in % of the open from DVOL: the hourly candle closed by 00:00 UTC
    (it started at 23:00 the day before), / sqrt(365)."""
    t, close = store.load_dvol()
    out: dict[date, float] = {}
    for start, value in zip(t.tolist(), close.tolist(), strict=True):
        if start % DAY_S == DAY_S - 3600 and math.isfinite(value) and value > 0:
            day = datetime.fromtimestamp(start + 3600, tz=UTC).date()
            out[day] = value / math.sqrt(365)
    return out


def load_pools(store: ResearchStore, asset: str = "BTC") -> list[Pool]:
    """Deribit 30 s (with the aggressor side), then Binance 30 s on the other days; the regime
    from the walls rebuilt in #198 (`walls/<asset>/60m`), when there."""
    sigma = dvol_sigma(store)
    walls = wall_timeline(WallStore(store.root), asset, timedelta(hours=1))
    pools: list[Pool] = []
    deribit = store.load(DERIBIT_PERP, THIRTY_S)
    covered = set((deribit.t // DAY_S).tolist())
    if len(deribit):
        pools.append(Pool("Deribit 30 s", deribit, True, sigma, walls.regimes(deribit.t), {}))
    binance = store.load(BINANCE_SPOT, THIRTY_S)
    if len(binance):
        keep = ~np.isin(binance.t // DAY_S, list(covered))
        idx = np.flatnonzero(keep)
        if len(idx):
            # whole days only were dropped, so the kept bars stay in order and in whole days
            cut = _take(binance, idx)
            pools.append(Pool("Binance 30 s", cut, False, sigma, walls.regimes(cut.t), {}))
    return pools


def _take(bars: Bars, idx: np.ndarray) -> Bars:
    return Bars(
        bars.interval,
        bars.t[idx],
        bars.o[idx],
        bars.h[idx],
        bars.low[idx],
        bars.c[idx],
        bars.v[idx],
        bars.buy[idx],
        bars.sell[idx],
    )


# --------------------------------------------------------------------------- one case


@dataclass(frozen=True)
class Roots:
    """Where a case's own moment is read: the recorders' stores and the bot's journal (both
    read only), and the research store."""

    data: Path
    journal: Path
    research: Path


def case_bars(case: CaseData, roots: Roots, asset: str) -> tuple[Bars, str, bool]:
    """The 30 s bars closed by the case's moment: the live store first (Deribit, recorded),
    then the research store's Deribit, then Binance. (bars, source, volumes in USD)."""
    when = case_moment(case)
    start = when - LOOKBACK
    candles = CandleStore(roots.data).read(f"{asset}-PERPETUAL", THIRTY_S, start, when)
    if candles:
        bars = Bars(
            THIRTY_S,
            np.array([int(x.start.timestamp()) for x in candles], dtype=np.int64),
            np.array([x.open for x in candles]),
            np.array([x.high for x in candles]),
            np.array([x.low for x in candles]),
            np.array([x.close for x in candles]),
            np.array([x.volume for x in candles]),
            np.array([x.buy_volume for x in candles]),
            np.array([x.sell_volume for x in candles]),
        )
        return bars, "Deribit 30 s (recorded)", True
    research = ResearchStore(roots.research)
    for source, name, usd in (
        (DERIBIT_PERP, "Deribit 30 s (research store)", True),
        (BINANCE_SPOT, "Binance 30 s (research store)", False),
    ):
        bars = research.load(source, THIRTY_S, start, when)
        if len(bars):
            return bars, name, usd
    return Bars.empty(THIRTY_S), "none", True


def case_sigma(case: CaseData, roots: Roots, asset: str, dvol: dict[date, float]) -> float | None:
    """The day's sigma in %: the recorded one (`SigmaStore`), else DVOL's."""
    day = case_moment(case).date()
    try:
        row = SigmaStore(roots.data).read(asset, day)
    except (OSError, ValueError):
        row = None
    if row is not None and row.open > 0 and row.sd > 0 and row.time <= case_moment(case):
        return row.sd / row.open * 100
    return dvol.get(day)


def case_walls(
    case: CaseData, roots: Roots, asset: str, price: float
) -> tuple[str | None, float | None, float | None]:
    """(regime, the nearest wall above `price`, the nearest below) at the moment: the
    recorder's rows, else the rebuilt ones; any rank, either side."""
    when = case_moment(case)
    for store, interval in (
        (WallStore(roots.data), timedelta(minutes=1)),
        (WallStore(roots.research), timedelta(hours=1)),
    ):
        try:
            rows = [r for r in store.read(asset, when.date(), interval) if r.time <= when]
        except (OSError, ValueError):
            rows = []
        if not rows:
            continue
        row = rows[-1]
        if (when - row.time).total_seconds() > STALE_WALLS_S:
            continue
        strikes = [w.strike for w in [*row.call_walls, *row.put_walls]] or [
            w for w in (row.call_wall, row.put_wall) if w is not None
        ]
        above = [s for s in strikes if s > price]
        below = [s for s in strikes if s < price]
        return (
            regime_word(row.regime),
            min(above) if above else None,
            max(below) if below else None,
        )
    return None, None, None


def case_dom(case: CaseData, roots: Roots, asset: str) -> str | None:
    """The DOM's signs over the 30 s to the moment, when the flow recorder has them."""
    when = case_moment(case)
    try:
        rows = FlowStore(roots.data).read_features(f"{asset}-PERPETUAL", when - THIRTY_S, when)
    except Exception:  # an unreadable flow store: no DOM, the rest of the study stands
        log.exception("analyst: the flow features around %s", when)
        return None
    rows = [r for r in rows if r.book_ok]
    if not rows:
        return None
    bid_abs = sum(r.bid_absorption for r in rows)
    ask_abs = sum(r.ask_absorption for r in rows)
    return (
        f"the 30 s to the close: bid absorption {bid_abs:,.0f} USD, ask absorption "
        f"{ask_abs:,.0f} USD; bids added {sum(r.bid_added for r in rows):,.0f}, pulled "
        f"{sum(r.bid_pulled for r in rows):,.0f}; asks added {sum(r.ask_added for r in rows):,.0f}"
        f", pulled {sum(r.ask_pulled for r in rows):,.0f} USD"
    )


def case_bot(case: CaseData, roots: Roots, asset: str) -> str:
    """What the bot's journal says it did in the 10 minutes to the moment."""
    when = case_moment(case)
    journal = BotJournal(roots.journal, asset)
    said: list[str] = []
    found = False
    for day in sorted({(when - BOT_WINDOW).date(), when.date()}):
        for record in journal.lines(day):
            found = True
            try:
                at = parse_time(str(record["time"]))
            except (KeyError, ValueError):
                continue
            if not when - BOT_WINDOW <= at <= when:
                continue
            if record.get("decision"):
                said.append(f"{at:%H:%M} UTC {record['decision']} ({record.get('reason', '')})")
            elif record.get("event") in ("trade", "fill", "stop", "trade closed", "bot"):
                said.append(f"{at:%H:%M:%S} UTC {record['event']}")
    if not found:
        return "no journal that day"
    if not said:
        return "no decision or order in the 10 minutes to the moment"
    return "; ".join(said[-4:])


def case_features(
    case: CaseData, roots: Roots, asset: str, dvol: dict[date, float]
) -> tuple[CaseFeatures | None, Features | None, Bars, list[str]]:
    """The case's features (the model, and the raw arrays whose last index is the moment), the
    bars they were computed from, and what is missing."""
    missing: list[str] = []
    side = LONG if case.side == "long" else SHORT
    bars, source, usd = case_bars(case, roots, asset)
    when = case_moment(case)
    if len(bars) == 0:
        return None, None, bars, [f"no 30 s bars before {when:%Y-%m-%d %H:%M:%S} UTC"]
    last_end = int(bars.t[-1]) + 30
    if last_end != int(when.timestamp()):
        missing.append(
            f"the 30 s bar closing at the moment is missing: features at "
            f"{datetime.fromtimestamp(last_end, tz=UTC):%H:%M:%S} UTC"
        )
    sigma = case_sigma(case, roots, asset, dvol)
    sigma_of = {} if sigma is None else {datetime.fromtimestamp(last_end - 1, tz=UTC).date(): sigma}
    f = features(bars, side, sigma_of, usd)
    i = len(bars) - 1
    regime, above, below = case_walls(case, roots, asset, float(f.close[i]))
    candle_from = int(case.candle.timestamp())
    in_candle = bars.t >= candle_from
    candle_delta: float | None = None
    if bars.has_aggressor and in_candle.any():
        delta = float(np.sum(bars.buy[in_candle] - bars.sell[in_candle]))
        candle_delta = delta / float(bars.c[i]) if usd else delta
    model = CaseFeatures(
        moment=when,
        source=source,
        price=round(float(f.close[i]), PRICE_DIGITS),
        day_open=round(float(f.day_open[i]), PRICE_DIGITS),
        from_open_pct=round(float(f.from_open_pct[i]), PCT_DIGITS),
        sigma_pct=_num(f.sigma_pct[i], 3),
        from_open_sigma=_num(f.from_open_sigma[i], PCT_DIGITS),
        beyond_1sigma=BEYOND[int(f.beyond[i])],
        sweep_level=_num(f.sweep_level[i], PRICE_DIGITS),
        sweep_kind=sweep_words(f, i, side),
        sweep_depth_bp=_num(f.sweep_depth_bp[i], 1),
        reclaim_bars=int(f.reclaim_bars[i]) if f.sweep_kind[i] > 0 else None,
        buy_share_pct=_num(f.buy_share[i] * 100, 1),
        delta_btc=_num(f.delta_btc[i], 3),
        candle_delta_btc=None if candle_delta is None else round(candle_delta, 3),
        volume_ratio=_num(f.volume_ratio[i], PCT_DIGITS),
        ema9=_num(f.ema9[i], PRICE_DIGITS),
        sma20=_num(f.sma20[i], PRICE_DIGITS),
        vwap=_num(f.vwap[i], PRICE_DIGITS),
        trend=TRENDS[int(f.trend[i])],
        session=SESSIONS[int(f.session[i])],
        regime=regime,
        wall_above=above,
        wall_below=below,
        dom=case_dom(case, roots, asset),
        bot=case_bot(case, roots, asset),
    )
    if sigma is None:
        missing.append("no sigma that day: the extension is matched in % of the open")
    if regime is None:
        missing.append("no wall row at the moment: the gamma regime is unknown")
    if not bars.has_aggressor:
        missing.append("no aggressor side in the case's bars: no buy share or delta")
    return model, f, bars, missing


def sweep_words(f: Features, i: int, side: int) -> str | None:
    kind = int(f.sweep_kind[i])
    if kind == 0:
        return None
    if kind == 2:
        return "the day's low" if side == LONG else "the day's high"
    pct = round((float(f.sweep_level[i]) / float(f.day_open[i]) - 1) * 100, 1)
    return "the open" if pct == 0 else f"open {pct:+.1f} %"


def _num(value: float, digits: int) -> float | None:
    value = float(value)
    return round(value, digits) if math.isfinite(value) else None


# --------------------------------------------------------------------------- matching


@dataclass(frozen=True)
class Probe:
    """The case's features as plain numbers, what the matching compares."""

    side: int
    above_open: bool
    sweep: bool
    sigma_pct: float | None
    ext: float
    depth: float
    reclaim: float
    log_volume: float
    vwap_pct: float
    buy_share: float | None
    session: int
    trend: int
    beyond: int
    regime: str | None
    time: int


def probe_of(f: Features, i: int, side: int, regime: str | None) -> Probe:
    sigma = float(f.sigma_pct[i])
    has_sigma = math.isfinite(sigma) and sigma > 0
    sweep = bool(f.sweep_kind[i] > 0)
    share = float(f.buy_share[i])
    ratio = float(f.volume_ratio[i])
    vwap = float(f.vwap[i])
    return Probe(
        side=side,
        above_open=bool(f.from_open_pct[i] >= 0),
        sweep=sweep,
        sigma_pct=sigma if has_sigma else None,
        ext=float(f.from_open_sigma[i]) if has_sigma else float(f.from_open_pct[i]),
        depth=float(f.sweep_depth_bp[i]) if sweep else 0.0,
        reclaim=float(f.reclaim_bars[i]) if sweep else 0.0,
        log_volume=math.log(ratio) if math.isfinite(ratio) and ratio > 0 else 0.0,
        vwap_pct=(float(f.close[i]) / vwap - 1) * 100 if math.isfinite(vwap) and vwap else 0.0,
        buy_share=share if math.isfinite(share) else None,
        session=int(f.session[i]),
        trend=int(f.trend[i]),
        beyond=int(f.beyond[i]),
        regime=regime,
        time=int(f.t[i]) + 30,
    )


@dataclass(frozen=True)
class Match:
    pool: int
    bar: int
    distance: float


def candidates(probe: Probe, pool: Pool, f: Features) -> np.ndarray:
    """The bars passing the pattern's rule: the same side of the open, a sweep iff the case
    has one, known features, a bar left to enter on, not within 12 h of the case."""
    n = len(f.t)
    ok = np.isfinite(f.from_open_pct) & np.isfinite(f.volume_ratio)
    ok &= (f.from_open_pct >= 0) == probe.above_open
    ok &= (f.sweep_kind > 0) == probe.sweep
    ok &= np.arange(n) < n - 1
    ok &= np.abs(f.t + 30 - probe.time) > EXCLUDE_AROUND_S
    return np.flatnonzero(ok)


def nearest(probe: Probe, pools: Sequence[Pool]) -> tuple[list[Match], int]:
    """The `K_NEAREST` moments nearest the probe (at least 30 minutes apart), and how many
    passed the rule."""
    parts: list[tuple[int, np.ndarray, dict[str, np.ndarray]]] = []
    for p, pool in enumerate(pools):
        f = pool.features(probe.side)
        idx = candidates(probe, pool, f)
        if len(idx) == 0:
            continue
        sigma = f.sigma_pct[idx]
        has_sigma = np.isfinite(sigma) & (sigma > 0)
        if probe.sigma_pct is not None:
            ext = np.where(
                has_sigma, f.from_open_sigma[idx], f.from_open_pct[idx] / probe.sigma_pct
            )
        else:
            ext = f.from_open_pct[idx]
        regime = (
            np.array([pool.regime[i] or "" for i in idx]) if pool.regime else np.full(len(idx), "")
        )
        with np.errstate(invalid="ignore", divide="ignore"):
            cols = {
                "ext": ext,
                "depth": np.nan_to_num(f.sweep_depth_bp[idx]),
                "reclaim": np.where(f.reclaim_bars[idx] >= 0, f.reclaim_bars[idx], 0).astype(
                    np.float64
                ),
                "log_volume": np.log(np.where(f.volume_ratio[idx] > 0, f.volume_ratio[idx], 1.0)),
                "vwap_pct": np.nan_to_num((f.close[idx] / f.vwap[idx] - 1) * 100),
                "buy_share": f.buy_share[idx],
                "session": f.session[idx],
                "trend": f.trend[idx],
                "beyond": f.beyond[idx],
                "regime": regime,
                "time": f.t[idx] + 30,
            }
        parts.append((p, idx, cols))
    total = sum(len(idx) for _, idx, _ in parts)
    if total == 0:
        return [], 0

    def joined(key: str) -> np.ndarray:
        return np.concatenate([cols[key] for _, _, cols in parts])

    squared = np.zeros(total)
    for key, value in (
        ("ext", probe.ext),
        ("depth", probe.depth),
        ("reclaim", probe.reclaim),
        ("log_volume", probe.log_volume),
        ("vwap_pct", probe.vwap_pct),
    ):
        column = joined(key).astype(np.float64)
        squared += ((column - value) / _scale(column)) ** 2
    if probe.buy_share is not None:
        share = joined("buy_share").astype(np.float64)
        known = np.isfinite(share)
        if known.any():
            scale = _scale(share[known])
            squared += np.where(known, ((share - probe.buy_share) / scale) ** 2, 0.0)
    squared += (joined("session") != probe.session).astype(np.float64)
    squared += (joined("trend") != probe.trend).astype(np.float64)
    squared += (joined("beyond") != probe.beyond).astype(np.float64)
    if probe.regime is not None:
        regimes = joined("regime")
        squared += ((regimes != "") & (regimes != probe.regime)).astype(np.float64)
    distance = np.sqrt(squared)
    pool_of = np.concatenate([np.full(len(idx), p) for p, idx, _ in parts])
    bar_of = np.concatenate([idx for _, idx, _ in parts])
    times = joined("time")
    chosen: list[Match] = []
    taken: list[int] = []
    for k in np.argsort(distance, kind="stable"):
        when = int(times[k])
        if any(abs(when - other) < SPACING_S for other in taken):
            continue
        taken.append(when)
        chosen.append(Match(int(pool_of[k]), int(bar_of[k]), float(distance[k])))
        if len(chosen) == K_NEAREST:
            break
    return chosen, total


def _scale(column: np.ndarray) -> float:
    finite = column[np.isfinite(column)]
    sd = float(np.std(finite)) if len(finite) > 1 else 0.0
    return sd if sd > 1e-12 else 1.0


# --------------------------------------------------------------------------- the replay


def plan_of(case: CaseData, f: CaseFeatures, bars_low: float, bars_high: float) -> CasePlan:
    """The case's plan as the replay runs it (prices default as the form prefills them: the
    close, beyond the candle's extreme by a tick, 2 R)."""
    long = case.side == "long"
    notes: list[str] = []
    entry = case.entry if case.entry is not None else f.price
    if case.entry is None:
        notes.append("no entry set: the close")
    stop = case.stop
    if stop is None:
        stop = bars_low - TICK if long else bars_high + TICK
        notes.append("no stop set: beyond the candle's extreme")
    stop_bp_case = abs(entry - stop) / entry * 1e4
    stop_bp = max(stop_bp_case, MIN_STOP_BP)
    if stop_bp > stop_bp_case:
        notes.append(f"stop widened to the {MIN_STOP_BP:g} bp minimum")
    if case.target is not None:
        target_r = abs(case.target - entry) / (entry * stop_bp / 1e4)
    else:
        target_r = DEFAULT_TARGET_R
        notes.append(f"no target set: {DEFAULT_TARGET_R:g} R")
    return CasePlan(
        side=case.side,
        entry=round(entry, PRICE_DIGITS),
        stop_bp_case=round(stop_bp_case, 1),
        stop_bp=round(stop_bp, 1),
        target_r=round(target_r, 2),
        notes=notes,
    )


def exit_plan(plan: CasePlan) -> ExitPlan:
    return ExitPlan(
        time_stop_bars=None,
        breakeven_r=None,
        target_r=plan.target_r,
        target_fraction=1.0,
        trail="none",
        max_hold_bars=MAX_HOLD_BARS,
    )


@dataclass(frozen=True)
class Replayed:
    pool: str
    time: int
    r: float | None
    r_gross: float | None


def replay(
    plan: CasePlan, matches: Sequence[Match], pools: Sequence[Pool]
) -> list[tuple[Match, Replayed, str | None]]:
    side = LONG if plan.side == "long" else SHORT
    rules = exit_plan(plan)
    out: list[tuple[Match, Replayed, str | None]] = []
    for m in matches:
        pool = pools[m.pool]
        price = float(pool.bars.c[m.bar])
        signal = Signal(
            bar=m.bar,
            side=side,
            entry=None,
            stop=0.0,
            expires=1,
            tag="case",
            stop_distance=price * plan.stop_bp / 1e4,
        )
        trade, _ = pool.harness().simulate(signal, rules)
        when = int(pool.bars.t[m.bar]) + 30
        if trade is None:
            out.append((m, Replayed(pool.name, when, None, None), None))
        else:
            out.append((m, Replayed(pool.name, when, trade.r, trade.r_gross), trade.reason))
    return out


def result(key: str, rows: Sequence[Replayed]) -> CaseResult:
    done = [r for r in rows if r.r is not None and r.r_gross is not None]
    rs = [r.r for r in done if r.r is not None]
    gross = [r.r_gross for r in done if r.r_gross is not None]
    wins = sum(1 for r in rs if r > 0)
    n = len(rs)
    return CaseResult(
        key=key,
        count=n,
        wins=wins,
        losses=n - wins,
        win_rate_pct=round(wins / n * 100, 1) if n else None,
        expectancy_r=round(float(np.mean(rs)), R_DIGITS) if n else None,
        gross_r=round(float(np.mean(gross)), R_DIGITS) if n else None,
        fees_r=round(float(np.mean(gross) - np.mean(rs)), R_DIGITS) if n else None,
        total_r=round(float(np.sum(rs)), R_DIGITS) if n else None,
    )


def results(rows: Sequence[Replayed]) -> list[CaseResult]:
    """All, the older and the newer half by time (the newer: out of sample), each source."""
    ordered = sorted(rows, key=lambda r: r.time)
    half = (len(ordered) + 1) // 2
    out = [
        result("all", ordered),
        result("older half", ordered[:half]),
        result("newer half (out of sample)", ordered[half:]),
    ]
    for name in sorted({r.pool for r in ordered}):
        out.append(result(name, [r for r in ordered if r.pool == name]))
    return out


# --------------------------------------------------------------------------- patterns


def pattern_of(case: CaseData, f: CaseFeatures) -> str:
    """The case's pattern in words: the side, the extension band, a sweep or not. Cases with
    the same words share a pattern (the shadow hypothesis counts them)."""
    if f.from_open_sigma is not None:
        x, unit = f.from_open_sigma, "sigma"
    else:
        x, unit = f.from_open_pct, "%"
    edges = (-2.0, -1.0, 0.0, 1.0, 2.0)
    if x < edges[0]:
        band = f"below -2 {unit}"
    elif x >= edges[-1]:
        band = f"above +2 {unit}"
    else:
        k = next(j for j in range(len(edges) - 1) if edges[j] <= x < edges[j + 1])
        band = f"{_signed(edges[k])} to {_signed(edges[k + 1])} {unit}"
    sweep = "after a sweep" if f.sweep_kind else "no sweep"
    return f"{case.side} · {band} from the open · {sweep}"


def _signed(x: float) -> str:
    return "0" if x == 0 else f"{x:+g}"


# --------------------------------------------------------------------------- the whole study


def study_cases(
    cases: Sequence[CaseData],
    roots: Roots,
    asset: str,
    pools: Sequence[Pool] | None = None,
) -> AnalystCases:
    """Every case studied, and the shadow hypotheses. `pools` default: the research store."""
    missing: list[str] = []
    research = ResearchStore(roots.research)
    if pools is None:
        try:
            pools = load_pools(research, asset) if cases else []
        except Exception as error:  # an unreadable store: the cases are still listed
            log.exception("analyst: the research store")
            missing.append(f"the research store could not be read ({type(error).__name__})")
            pools = []
        if cases and not pools:
            missing.append(f"no history in the research store ({roots.research})")
    try:
        dvol = dvol_sigma(research)
    except Exception:
        dvol = {}
    studies: list[CaseStudy] = []
    rows_of: dict[str, list[Replayed]] = {}
    patterns: dict[str, list[str]] = {}
    for case in sorted(cases, key=lambda c: c.candle):
        study, rows = study_one(case, roots, asset, pools, dvol)
        studies.append(study)
        rows_of[case.id] = rows
        if study.pattern is not None:
            patterns.setdefault(study.pattern, []).append(case.id)
    hypotheses: list[ShadowHypothesis] = []
    for pattern, ids in sorted(patterns.items()):
        if len(ids) < MIN_CASES:
            continue
        pooled = {(r.pool, r.time): r for i in ids for r in rows_of[i]}
        res = result("all similar moments of these cases", list(pooled.values()))
        hypotheses.append(
            ShadowHypothesis(
                pattern=pattern,
                cases=ids,
                result=res,
                proposal=(
                    f"Run '{pattern}' as a shadow setup: {len(ids)} of the owner's cases share "
                    f"it. Proposal — needs the owner's approval; shadow mode first, no order."
                ),
            )
        )
    return AnalystCases(
        method=METHOD,
        pools=[p.span() for p in pools],
        min_cases=MIN_CASES,
        studies=studies,
        hypotheses=hypotheses,
        missing=missing,
    )


def study_one(
    case: CaseData,
    roots: Roots,
    asset: str,
    pools: Sequence[Pool],
    dvol: dict[date, float],
) -> tuple[CaseStudy, list[Replayed]]:
    try:
        model, f, bars, missing = case_features(case, roots, asset, dvol)
    except Exception as error:  # one unreadable case never stops the others
        log.exception("analyst: case %s", case.id)
        model, f, bars = None, None, Bars.empty(THIRTY_S)
        missing = [f"its features failed ({type(error).__name__})"]
    if model is None or f is None:
        empty = CaseStudy(
            case=case,
            features=None,
            pattern=None,
            plan=None,
            candidates=0,
            moments=[],
            results=[],
            missing=missing,
        )
        return empty, []
    side = LONG if case.side == "long" else SHORT
    i = len(bars) - 1
    first = min(int(np.searchsorted(bars.t, int(case.candle.timestamp()))), i)
    plan = plan_of(case, model, float(np.min(bars.low[first:])), float(np.max(bars.h[first:])))
    probe = probe_of(f, i, side, model.regime)
    matches, total = nearest(probe, pools)
    replayed = replay(plan, matches, pools)
    times = sorted(r.time for _, r, _ in replayed)
    middle = times[(len(times) + 1) // 2 - 1] if times else 0
    moments: list[CaseMoment] = []
    for m, r, why in replayed:
        g = pools[m.pool].features(side)
        moments.append(
            CaseMoment(
                time=datetime.fromtimestamp(r.time, tz=UTC),
                source=r.pool,
                distance=round(m.distance, 3),
                from_open_pct=round(float(g.from_open_pct[m.bar]), PCT_DIGITS),
                from_open_sigma=_num(g.from_open_sigma[m.bar], PCT_DIGITS),
                sweep_depth_bp=_num(g.sweep_depth_bp[m.bar], 1),
                session=SESSIONS[int(g.session[m.bar])],
                trend=TRENDS[int(g.trend[m.bar])],
                r=None if r.r is None else round(r.r, R_DIGITS),
                r_gross=None if r.r_gross is None else round(r.r_gross, R_DIGITS),
                exit=why,
                sample="older" if r.time <= middle else "newer",
            )
        )
    if not pools:
        missing.append("no history to match against")
    elif not matches:
        missing.append("no past moment passed the pattern's rule")
    rows = [r for _, r, _ in replayed]
    study = CaseStudy(
        case=case,
        features=model,
        pattern=pattern_of(case, model),
        plan=plan,
        candidates=total,
        moments=moments,
        results=results(rows) if rows else [],
        missing=missing,
    )
    return study, rows
