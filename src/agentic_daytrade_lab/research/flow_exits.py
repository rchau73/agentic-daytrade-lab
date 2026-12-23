"""#248: the flow-trailed last target and the exit on reversal, replayed (E4 §6, PRD v3.28).

The rules are the shadow's (`shadow/flow_exits.py`), called here as the live shadow calls them.
Four parts, each in `docs/research/flow-trailed-exits.md`:

1. **The playbook replay on the rebuilt walls** (#198, `playbook_replay.Replay`): today's exits,
   the trailed target, the reversal exit, and both together, net of fees. `FlowExitReplay` is the
   bot's replay with the two rules applied to the trade (the counterfactual, not a shadow):
   - *the trail*: once the trade has an X5 its last exit rests at the trailed target, not at X5's
     far edge (`Position.x5` is narrowed so its far edge is the target). Before each 30 s bar's
     fills the target steps out while the price is within k x ATR of it and the flow, as known at
     the close before, is strong (the bot reads every second, so it steps before a touch). The
     X5 30-second exception is skipped while the flow is strong (it would end the trail).
     `trail_start="far"` is a variant that starts at X5's far edge (today's resting price).
   - *the reversal*: at each 5-minute close, before today's exits, a fired reversal closes every
     open slice, the runner included (market: the close less a tick, the taker fee).
   The daily sigma is the DVOL at 00:00 UTC (the recorded `sigma` store starts in Dec 2026; the live
   shadow reads the 0DTE ATM IV): sigma = open x DVOL / sqrt(365).
2. **The event study of impulse moves** on the Binance 5-minute candles with the taker-buy volume
   (`binance-spot-taker`, from data.binance.vision's monthly klines, `download_taker`; the
   imported `binance-spot` candles have no aggressor side). An impulse: a 5-minute candle with a
   range of at least sigma / 4, a taker imbalance |buy - sell| / volume of at least
   `IMPULSE_IMBALANCE` in its direction, and a close beyond the last 12 candles' extreme. Its run
   lasts until a 5-minute close back through EMA 9 (at most a day); the report gives how often,
   how far (sigma, ATR), how long, and where it ends (sigma from the open, ATR from SMA 20).
3. **Calibration**: the reversal's thresholds (the balance ratio, the run, the stretch m, the sigma
   band) and the trail's flow (the half-life and the share) on the earlier months; reported on
   the held-out months, split by session and cycle phase (`cycle_label`). The trail's k on the
   replay's first half, reported on its second.
4. **2026-12-22 20:00-22:45 UTC step by step** from the bot's recorded stores (a copy).
"""

import io
import logging
import math
import statistics
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Any, Literal

import httpx
import numpy as np
import pyarrow as pa

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import atr, ema, indicator_set, sma
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import cycle_label, playbook_study
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook_replay import (
    DAY,
    Replay,
    ReplayConfig,
    ReplayTrade,
    RepricedWalls,
    Run,
    dvol_at_midnight,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import SCHEMA, Bars, ResearchStore, finding, write_report
from agentic_daytrade_lab.shadow import flow_exits as fx
from agentic_daytrade_lab.shadow.flow_exits import FlowExitSettings, ReversalInputs, Side, Trail
from agentic_daytrade_lab.trading import exits

log = logging.getLogger(__name__)

FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
TAKER_SOURCE = "binance-spot-taker"
VISION = "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/5m/BTCUSDT-5m-{}.zip"
FEE_BP = 5.0  # Deribit's taker fee each side, the replay's (0.05 %)
IMPULSE_IMBALANCE = 0.15
BREAKOUT_BARS = 12
RUN_MAX_BARS = 288
CONTINUE_BARS = 6
WARM = 40
YEAR_DAYS = 365.0

# --------------------------------------------------------------------------- the taker volume


def months(first: str, last: str) -> list[str]:
    """'2025-12', '2026-11' -> every month 'YYYY-MM' between them."""
    y, m = map(int, first.split("-"))
    y2, m2 = map(int, last.split("-"))
    out = []
    while (y, m) <= (y2, m2):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def parse_klines(raw: bytes) -> pa.Table:
    """A monthly klines CSV (open time, o, h, l, c, base volume, close time, quote volume,
    trades, taker-buy base, taker-buy quote, ignore) in the store's schema, in USDT: the volume
    is the quote volume, the buy volume the taker-buy quote, the sell volume the rest. The open
    time is in ms, or microseconds in the files from 2025 on."""
    rows = [line.split(",") for line in raw.decode().splitlines() if line and line[0].isdigit()]
    t = np.array([int(r[0]) for r in rows], dtype=np.int64)
    t = np.where(t > 10**14, t // 1000, t)
    quote = np.array([float(r[7]) for r in rows])
    buy = np.array([float(r[10]) for r in rows])
    cols = [np.array([float(r[k]) for r in rows]) for k in (1, 2, 3, 4)]
    return pa.Table.from_arrays(
        [
            pa.array(t, pa.timestamp("ms", tz="UTC")),
            *(pa.array(c, pa.float64()) for c in cols),
            pa.array(quote, pa.float64()),
            pa.array(buy, pa.float64()),
            pa.array(quote - buy, pa.float64()),
            pa.array([int(r[8]) for r in rows], pa.int64()),
        ],
        schema=SCHEMA,
    )


def download_taker(
    store: ResearchStore, wanted: Sequence[str], get: Callable[[str], bytes] | None = None
) -> int:
    """The months not on disk yet, from data.binance.vision (public files, no key); the days
    written. One request a month."""
    fetch = get or _http_bytes
    have = {d.strftime("%Y-%m") for d in store.days(TAKER_SOURCE, FIVE)}
    written = 0
    for month in wanted:
        if month in have:
            continue
        data = fetch(VISION.format(month))
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            raw = z.read(z.namelist()[0])
        written += len(store.write_table(TAKER_SOURCE, FIVE, parse_klines(raw)))
        log.info("binance taker volume %s written", month)
    return written


def _http_bytes(url: str) -> bytes:
    with httpx.Client(timeout=60, headers={"User-Agent": "research-client"}) as client:
        response = client.get(url)
        response.raise_for_status()
        return response.content


# --------------------------------------------------------------------------- arrays


@dataclass
class Frame:
    """5-minute bars with the indicators and the day's sigma, as numpy arrays."""

    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    lo: np.ndarray
    c: np.ndarray
    v: np.ndarray
    buy: np.ndarray
    sell: np.ndarray
    ema9: np.ndarray
    sma20: np.ndarray
    atr: np.ndarray
    day_open: np.ndarray
    sd: np.ndarray
    candles: list[Candle] = field(repr=False, default_factory=list)


def _nan(xs: Sequence[float | None]) -> np.ndarray:
    return np.array([math.nan if x is None else x for x in xs], dtype=np.float64)


def frame(bars: Bars, dvol_t: np.ndarray, dvol: np.ndarray) -> Frame:
    candles = [
        Candle(
            datetime.fromtimestamp(int(bars.t[i]), tz=UTC),
            FIVE,
            float(bars.o[i]),
            float(bars.h[i]),
            float(bars.low[i]),
            float(bars.c[i]),
            float(bars.buy[i]),
            float(bars.sell[i]),
            1,
        )
        for i in range(len(bars))
    ]
    closes = bars.c.tolist()
    day = bars.t // DAY
    first = np.r_[True, day[1:] != day[:-1]]
    idx = np.maximum.accumulate(np.where(first, np.arange(len(day)), 0))
    day_open = bars.o[idx]
    vols = {int(d): dvol_at_midnight(dvol_t, dvol, int(d)) for d in np.unique(day)}
    iv = np.array([math.nan if vols[int(d)] is None else vols[int(d)] for d in day], float)
    return Frame(
        t=bars.t,
        o=bars.o,
        h=bars.h,
        lo=bars.low,
        c=bars.c,
        v=bars.v,
        buy=np.nan_to_num(bars.buy),
        sell=np.nan_to_num(bars.sell),
        ema9=_nan(ema(closes, 9)),
        sma20=_nan(sma(closes, 20)),
        atr=_nan(atr(candles)),
        day_open=day_open,
        sd=day_open * iv / 100 / math.sqrt(YEAR_DAYS),
        candles=candles,
    )


def inputs_at(f: Frame, m: int, side: Side, lookback: int = 20) -> ReversalInputs | None:
    """The reversal's figures at bar m's close, read as the shadow reads them."""
    if m < lookback + 6:
        return None
    return fx.reversal_inputs(
        side,
        f.candles[m - lookback - 6 : m + 1],
        ema9=_f(f.ema9[m]),
        sma20=_f(f.sma20[m]),
        atr=_f(f.atr[m]),
        sigma_open=float(f.day_open[m]),
        sigma_sd=_f(f.sd[m]),
        lookback=lookback,
    )


def _f(x: float) -> float | None:
    return None if not math.isfinite(x) else float(x)


def shares(f: Frame, half_life_bars: float) -> np.ndarray:
    """The buy share of the decayed taker volume at each close (half-life in 5-minute bars)."""
    a = 2.0 ** (-1.0 / half_life_bars)
    buy = np.zeros(len(f.c))
    tot = np.zeros(len(f.c))
    b = s = 0.0
    for i in range(len(f.c)):
        b = a * b + f.buy[i]
        s = a * s + f.buy[i] + f.sell[i]
        buy[i], tot[i] = b, s
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(tot > 0, buy / tot, np.nan)


# --------------------------------------------------------------------------- the impulses


@dataclass(frozen=True)
class Impulse:
    i: int
    time: datetime
    side: Side
    entry: float
    stop: float
    range_sigma: float
    imbalance: float
    end: int  # the bar whose close came back through EMA 9 (or the last one read)
    extreme: int  # the bar of the run's extreme
    run_sigma: float
    run_atr: float
    bars_to_extreme: int
    z_extreme: float  # the extreme in sigma from the open, on the trade's side
    sma20_atr_extreme: float
    session: str
    phase: str


def impulses(f: Frame, phases: dict[date, str]) -> list[Impulse]:
    out: list[Impulse] = []
    n = len(f.c)
    i = WARM
    while i < n - 1:
        sd, a = f.sd[i], f.atr[i]
        vol = f.buy[i] + f.sell[i]
        if not (math.isfinite(sd) and math.isfinite(a) and sd > 0 and vol > 0):
            i += 1
            continue
        imb = (f.buy[i] - f.sell[i]) / vol
        rng = f.h[i] - f.lo[i]
        side: Side | None = None
        if rng >= sd / 4 and imb >= IMPULSE_IMBALANCE and f.c[i] > f.o[i]:
            side = "long" if f.c[i] > f.h[i - BREAKOUT_BARS : i].max() else None
        elif rng >= sd / 4 and imb <= -IMPULSE_IMBALANCE and f.c[i] < f.o[i]:
            side = "short" if f.c[i] < f.lo[i - BREAKOUT_BARS : i].min() else None
        if side is None:
            i += 1
            continue
        sign = fx.sign_of(side)
        j = i + 1
        last = min(n - 1, i + RUN_MAX_BARS)
        while j < last and not (math.isfinite(f.ema9[j]) and sign * (f.c[j] - f.ema9[j]) < 0):
            j += 1
        seg = f.h[i + 1 : j + 1] if side == "long" else f.lo[i + 1 : j + 1]
        k = i + 1 + int(np.argmax(seg) if side == "long" else np.argmin(seg))
        ext = float(f.h[k] if side == "long" else f.lo[k])
        when = datetime.fromtimestamp(int(f.t[i]), tz=UTC)
        out.append(
            Impulse(
                i=i,
                time=when,
                side=side,
                entry=float(f.c[i]),
                stop=float(f.lo[i] if side == "long" else f.h[i]),
                range_sigma=float(rng / sd),
                imbalance=float(imb),
                end=j,
                extreme=k,
                run_sigma=float(sign * (ext - f.c[i]) / sd),
                run_atr=float(sign * (ext - f.c[i]) / a),
                bars_to_extreme=k - i,
                z_extreme=float(sign * (ext - f.day_open[k]) / f.sd[k]),
                sma20_atr_extreme=float(sign * (ext - f.sma20[k]) / f.atr[k]),
                session=session(when),
                phase=phases.get(when.date(), "unknown"),
            )
        )
        i = j + 1
    return out


@dataclass(frozen=True)
class ExitResult:
    bp: float  # net of the taker fee on both sides
    got: float  # the exit's move from the entry, on the trade's side (USD)
    move: float  # the run's extreme from the entry, on the trade's side (USD)
    fired: bool
    left_atr: float  # how far the run went on after the exit, in ATR


def exit_of(f: Frame, e: Impulse, fired_at: int | None) -> ExitResult:
    """The trade from the impulse's close: its stop at the impulse candle's far side, out at the
    close back through EMA 9, or at the reversal's close when it fired first."""
    sign = fx.sign_of(e.side)
    end = e.end if fired_at is None else min(fired_at, e.end)
    price = float(f.c[end])
    for m in range(e.i + 1, end + 1):
        adverse = f.lo[m] if e.side == "long" else f.h[m]
        if sign * (adverse - e.stop) <= 0:
            price, end = e.stop, m
            fired_at = None
            break
    move = float(f.h[e.extreme] if e.side == "long" else f.lo[e.extreme]) - e.entry
    bp = sign * (price / e.entry - 1) * 1e4 - 2 * FEE_BP
    seg = f.h[end + 1 : e.end + 1] if e.side == "long" else f.lo[end + 1 : e.end + 1]
    further = 0.0
    if len(seg):
        best = float(seg.max() if e.side == "long" else seg.min())
        further = max(0.0, sign * (best - price) / float(f.atr[end]))
    fired = fired_at is not None and fired_at <= e.end
    return ExitResult(bp, sign * (price - e.entry), sign * move, fired, further)


@dataclass(frozen=True)
class Grid:
    balance: float
    run: int
    stretch: float
    band: float

    def settings(self, base: FlowExitSettings = fx.DEFAULT_FLOW_EXITS) -> FlowExitSettings:
        return replace(
            base,
            reversal_balance_ratio=self.balance,
            reversal_run=self.run,
            stretch_atr=self.stretch,
            sigma_band=self.band,
        )


GRID = [
    Grid(b, r, m, w)
    for b, r, m, w in product((0.3, 0.5, 0.8), (2, 3), (1.5, 2.0, 2.5, 3.0), (0.2, 0.35, 0.5))
]


def run_inputs(f: Frame, events: Sequence[Impulse]) -> dict[int, list[ReversalInputs | None]]:
    """Per event, the reversal's figures at each close of its run (read once, then decided for
    every grid point)."""
    return {e.i: [inputs_at(f, m, e.side) for m in range(e.i + 1, e.end + 1)] for e in events}


def first_fired(e: Impulse, xs: Sequence[ReversalInputs | None], s: FlowExitSettings) -> int | None:
    for off, x in enumerate(xs):
        if x is not None and fx.decide(x, s).fired:
            return e.i + 1 + off
    return None


@dataclass(frozen=True)
class Score:
    n: int
    fired: int
    base_bp: float
    rule_bp: float
    capture_base: float
    capture_rule: float
    left_atr: float  # after a fired reversal: how far the run went on

    @property
    def gain(self) -> float:
        return self.rule_bp - self.base_bp


def score(
    f: Frame,
    events: Sequence[Impulse],
    xs: dict[int, list[ReversalInputs | None]],
    s: FlowExitSettings | None,
) -> Score:
    base = [exit_of(f, e, None) for e in events]
    rule = [exit_of(f, e, None if s is None else first_fired(e, xs[e.i], s)) for e in events]
    fired = [r for r in rule if r.fired]
    return Score(
        n=len(events),
        fired=len(fired),
        base_bp=_mean(r.bp for r in base),
        rule_bp=_mean(r.bp for r in rule),
        capture_base=_capture(base),
        capture_rule=_capture(rule),
        left_atr=_mean(r.left_atr for r in fired),
    )


def _capture(rs: Sequence[ExitResult]) -> float:
    """The share of the runs' moves the exits kept: the sum of the exits' moves over the sum of
    the runs' extremes (a ratio of totals: a run of 0 does not blow it up)."""
    total = sum(r.move for r in rs)
    return sum(r.got for r in rs) / total if total > 0 else math.nan


def _mean(xs: Iterable[float]) -> float:
    xs = list(xs)
    return statistics.fmean(xs) if xs else math.nan


def calibrate(
    f: Frame, events: Sequence[Impulse], xs: dict[int, list[ReversalInputs | None]], min_fired: int
) -> tuple[Grid, list[tuple[Grid, Score]]]:
    """The grid point with the best mean net bp over the base exit, among those that fire at
    least `min_fired` times; ties go to the fewest exits."""
    scored = [(g, score(f, events, xs, g.settings())) for g in GRID]
    ok = [(g, sc) for g, sc in scored if sc.fired >= min_fired] or scored
    best = max(ok, key=lambda gs: (round(gs[1].gain, 3), -gs[1].fired))
    return best[0], scored


# --- the trail's flow: does strong flow predict a continuation? ---------------------------------


@dataclass(frozen=True)
class Lift:
    half_life: float
    share: float
    k: float
    strong_n: int
    strong_p: float
    weak_n: int
    weak_p: float

    @property
    def lift(self) -> float:
        return self.strong_p - self.weak_p


def continuation(
    f: Frame,
    events: Sequence[Impulse],
    half_life: float,
    share: float,
    k: float,
    sh: np.ndarray | None = None,
) -> Lift:
    """At each close of each run: strong flow (the trade's side's decayed share >= `share`, the
    candle not back to EMA 9) vs not; P(the price goes k x ATR further within 30 minutes)."""
    sh = shares(f, half_life) if sh is None else sh
    hits = {True: [0, 0], False: [0, 0]}
    n = len(f.c)
    for e in events:
        sign = fx.sign_of(e.side)
        for m in range(e.i, e.end):
            if m + CONTINUE_BARS >= n or not math.isfinite(f.atr[m]) or not math.isfinite(sh[m]):
                continue
            ours = sh[m] if e.side == "long" else 1 - sh[m]
            before = f.ema9[m - 1]  # EMA 9 as it stood when the candle opened
            back = f.lo[m] <= before if e.side == "long" else f.h[m] >= before
            strong = bool(ours >= share and not back)
            seg = (
                f.h[m + 1 : m + 1 + CONTINUE_BARS]
                if e.side == "long"
                else f.lo[m + 1 : m + 1 + CONTINUE_BARS]
            )
            best = seg.max() if e.side == "long" else seg.min()
            went = sign * (best - f.c[m]) >= k * f.atr[m]
            hits[strong][0] += 1
            hits[strong][1] += int(went)
    s_n, s_h = hits[True]
    w_n, w_h = hits[False]
    return Lift(
        half_life,
        share,
        k,
        s_n,
        s_h / s_n if s_n else math.nan,
        w_n,
        w_h / w_n if w_n else math.nan,
    )


# --------------------------------------------------------------------------- the wall replay


Variant = Literal["today", "trail", "reversal", "both", "trail from the top"]
VARIANTS: tuple[Variant, ...] = ("today", "trail", "reversal", "both", "trail from the top")


class FlowExitReplay(Replay):
    """The bot's replay with the flow exits applied to the trade (see the module)."""

    def __init__(
        self,
        *args: Any,
        variant: Variant = "today",
        flow: FlowExitSettings = fx.DEFAULT_FLOW_EXITS,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.variant = variant
        self.fx = flow
        self.trail_on = variant in ("trail", "both", "trail from the top")
        self.reversal_on = variant in ("reversal", "both")
        self.day_open: dict[int, float] = {}
        self.steps: Counter[int] = Counter()
        self.reversals: dict[int, dict[str, Any]] = {}

    def _reset(self) -> None:
        super()._reset()
        self.trails: dict[int, Trail] = {}
        self.strong = False
        self.share: float | None = None

    # the sigma: the day's open x DVOL at 00:00 / sqrt(365)
    def _sigma(self, k: int) -> tuple[float | None, float | None]:
        day = self.t[k] // DAY
        if day not in self.day_open:
            first = int(np.searchsorted(self.s.bars.t, day * DAY))
            self.day_open[day] = self.o[first]
        dv = dvol_at_midnight(self.dvol_t, self.dvol, day)
        o = self.day_open[day]
        return o, None if dv is None else o * dv / 100 / math.sqrt(YEAR_DAYS)

    def _flow_share(self, k: int, side: Side) -> float | None:
        half = self.fx.trail_half_life_s
        bars = max(1, int(10 * half / 30))
        rows = [
            (datetime.fromtimestamp(self.t[j] + 30, tz=UTC), self.buy[j], self.sell[j])
            for j in range(max(0, k - bars), k + 1)
            if self.agg[j]
        ]
        return fx.decayed_share(rows, side, datetime.fromtimestamp(self.t[k] + 30, tz=UTC), half)

    def _intrabar(self, op: Any, k: int, now: datetime) -> tuple[bool, bool]:
        if self.trail_on and op.position is not None and op.size > 1e-9:
            self._step(op, k, now)
        return super()._intrabar(op, k, now)

    def _step(self, op: Any, k: int, now: datetime) -> None:
        trail = self.trails.get(op.trade.number)
        if trail is None or self.market is None:
            return
        move = fx.trail_step(
            trail,
            time=now,
            high=self.h[k],
            low=self.lo[k],
            atr=self.market.atr,
            strong=self.strong,
            s=self.fx,
        )
        if move.steps:
            self.steps[op.trade.number] += len(move.steps)
        # the hit is the resting exit's fill (`_resting`): the trail never fills by itself
        self.trails[op.trade.number] = replace(move.trail, hit_at=None)
        self._narrow(op)

    def _narrow(self, op: Any) -> None:
        trail = self.trails.get(op.trade.number)
        pos = op.position
        if trail is None or pos is None or pos.x5 is None:
            return
        target = trail.target.price
        x5 = (pos.x5[0], target) if op.side == "long" else (target, pos.x5[1])
        if x5[0] <= x5[1]:
            op.position = replace(pos, x5=x5)

    def _aim(self, op: Any, k: int, row: WallRow) -> None:
        super()._aim(op, k, row)
        if not self.trail_on or op.position is None or op.position.x5 is None:
            return
        side: Side = op.side
        trail = self.trails.get(op.trade.number)
        if trail is None:
            rungs = fx.ladder(side, exits.wall_ranges(row, side), op.position.x5)
            made = fx.start_trail(side, rungs)
            if made is None:
                return
            if self.variant == "trail from the top" and len(made.rungs) > 2:
                made = replace(made, index=2)
            self.trails[op.trade.number] = made
        else:
            first = trail.rungs[0]
            ranges = exits.wall_ranges(row, side)
            base = next((r for r in ranges if r[0] <= first.wall <= r[1]), None)
            if base is not None:
                self.trails[op.trade.number] = trail.extend(fx.ladder(side, ranges, base))
        m = self.market
        self.share = self._flow_share(k, side)
        last5 = m.candles[-1] if m is not None and m.candles else None
        self.strong = (
            last5 is not None
            and m is not None
            and fx.flow_strong(side, self.share, last5, m.ema9, self.fx)
        )
        self._narrow(op)

    def _x5(self, op: Any, k: int, now: datetime, row: WallRow) -> None:
        if self.trail_on and self.strong and op.trade.number in self.trails:
            return
        super()._x5(op, k, now, row)

    def _on_5m(self, five: int, k: int, now: datetime, row: WallRow | None) -> None:
        op = self.open
        if self.reversal_on and op is not None and op.size > 1e-9:
            self._reversal(op, five, k, now)
        super()._on_5m(five, k, now, row)

    def _reversal(self, op: Any, five: int, k: int, now: datetime) -> None:
        if not self.agg[k]:
            return  # no aggressor side: no balance to read
        ind = self._indicators(five)
        try:
            market = exits.market_5m(ind, now)
        except ValueError:
            return
        o, sd = self._sigma(k)
        check = fx.reversal(
            op.side,
            market.candles,
            ema9=market.ema9,
            sma20=market.sma20,
            atr=market.atr,
            sigma_open=o,
            sigma_sd=sd,
            s=self.fx,
        )
        if check is None or not check.fired:
            return
        side = 1 if op.side == "long" else -1
        runner = exits.has_runner(op.position) if op.position is not None else False
        self.reversals[op.trade.number] = {"time": now, "runner": runner, **check.inputs()}
        self._close_all(op, now, self.c[k] - side * self.cfg.tick, "reversal exit (#248)")


def replay_variant(
    inputs: playbook_study.Inputs,
    variant: Variant,
    flow: FlowExitSettings,
    first: date,
    last: date,
) -> tuple[Run, FlowExitReplay]:
    series, used = inputs.series(True)
    spot_days = {
        int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp()) // DAY
        for d, s in used.items()
        if s == "binance-spot"
    }
    walls = RepricedWalls(inputs.chains, series, spot_days, playbook_study.MAX_AGE)
    rep = FlowExitReplay(
        series, walls, inputs.dvol_t, inputs.dvol, ReplayConfig(), variant=variant, flow=flow
    )
    a = datetime(first.year, first.month, first.day, tzinfo=UTC)
    b = datetime(last.year, last.month, last.day, tzinfo=UTC) + timedelta(days=1)
    return rep.run(first_bar_at(series, a), first_bar_at(series, b)), rep


# --------------------------------------------------------------------------- the case: 2026-12-22


def walkthrough(
    root: Path, start: datetime, end: datetime, side: Side, s: FlowExitSettings
) -> list[str]:
    """Each 5-minute close in (start, end] from a copy of the bot's stores (`root`), for a trade
    on `side` open at `start` in the wall range the price is in (else the nearest behind it):
    the trail at each 30 s close (its target from the next range out, X5; the decayed share; the
    last 5-minute candle against EMA 9; the steps; the walls read again at each 5-minute close)
    and the reversal's three conditions at each 5-minute close (a: the flow, b: the stretch,
    c: near a sigma level)."""
    cs = CandleStore(root)
    c5 = cs.read("BTC-PERPETUAL", FIVE, start - timedelta(days=2), end + FIVE)
    c30 = cs.read("BTC-PERPETUAL", THIRTY, start - timedelta(hours=2), end + FIVE)
    sig = SigmaStore(root).read("BTC", start.date())
    walls = list(WallStore(root).read("BTC", start.date()))
    if not c5 or sig is None or not walls:
        return ["(the recorded stores are not there: candles, sigma or walls missing)"]
    ind = indicator_set(c5, 5)
    atrs = atr(c5)

    def row_at(t: datetime) -> WallRow:
        return max((r for r in walls if r.time <= t), key=lambda r: r.time)

    price = next(c.close for c in reversed(c5) if c.end <= start)
    ranges = exits.wall_ranges(row_at(start), side)
    sign = fx.sign_of(side)
    behind = [r for r in ranges if sign * (r[0] if side == "long" else r[1]) <= sign * price]
    own = max(behind, key=lambda r: sign * r[0]) if behind else None
    x5 = exits.x5_range(ranges, side, price, own)
    lines = [
        f"sigma from the 00:00 UTC open {sig.open:,.0f}, sd {sig.sd:,.1f}. The walls at "
        f"{row_at(start).time:%H:%M}: call ranges "
        + ", ".join(f"{a:,.0f}-{b:,.0f}" for a, b in ranges)
        + f". A {side} open at {price:,.1f} (the {start:%H:%M} close) in the range "
        + ("none" if own is None else f"{own[0]:,.0f}-{own[1]:,.0f}")
        + ": its last target X5 is "
        + ("none" if x5 is None else f"{x5[0]:,.0f}-{x5[1]:,.0f}")
        + f" (today's exit rests at its top, {x5[1]:,.0f})."
        if x5
        else "no X5",
        "",
        "| close (UTC) | close | balance (M) | ratio | run | close-EMA 9 (ATR) | close-SMA 20 "
        "(ATR) | sigma | low-EMA 9 before | share | trail target | steps in the 5 minutes "
        "| reversal (a b c) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    if x5 is None:
        return lines
    trail = Trail(side, fx.ladder(side, ranges, x5))
    fired: datetime | None = None
    for i, c in enumerate(c5):
        if not start < c.end <= end:
            continue
        m = exits.market_5m(ind, c.end)
        prev = c5[i - 1]
        notes = []
        if not trail.hit:
            more = exits.wall_ranges(row_at(c.start), side)
            base = next((r for r in more if r[0] <= trail.rungs[0].wall <= r[1]), x5)
            trail = trail.extend(fx.ladder(side, more, base))
            for b in (x for x in c30 if c.start < x.end <= c.end):
                rows = [
                    (x.end, x.buy_volume, x.sell_volume)
                    for x in c30
                    if b.end - timedelta(seconds=10 * s.trail_half_life_s) < x.end <= b.end
                ]
                share = fx.decayed_share(rows, side, b.end, s.trail_half_life_s)
                strong = fx.flow_strong(side, share, prev, ind.ema9[i - 1], s)
                move = fx.trail_step(
                    trail, time=b.end, high=b.high, low=b.low, atr=atrs[i - 1], strong=strong,
                    share=share, s=s,
                )  # fmt: skip
                trail = move.trail
                notes += [
                    f"{st.time:%H:%M:%S} {st.before.price:,.0f}->{st.after.price:,.0f}"
                    for st in move.steps
                ]
                if move.hit is not None:
                    notes.append(f"{b.end:%H:%M:%S} **hit {move.hit.price:,.0f}**")
                    break
        rows = [(x.end, x.buy_volume, x.sell_volume) for x in c30 if x.end <= c.end]
        share = fx.decayed_share(rows, side, c.end, s.trail_half_life_s)
        check = fx.reversal(
            side, m.candles, ema9=m.ema9, sma20=m.sma20, atr=m.atr, sigma_open=sig.open,
            sigma_sd=sig.sd, s=s,
        )  # fmt: skip
        assert check is not None
        e9 = ind.ema9[i]
        before = None if e9 is None else fx.ema9_before(e9, c.close)
        lines.append(
            f"| {c.end:%H:%M} | {c.close:,.0f} | {c.delta / 1e6:+.2f} | "
            f"{_x(check.balance_ratio)} | {check.run} | {_x(check.ema9_atr)} | "
            f"{_x(check.sma20_atr)} | {_x(check.z)} | "
            f"{'n/a' if before is None else f'{sign * (c.low - before):+,.0f}'} | {_x(share)} | "
            f"{trail.target.name} {trail.target.price:,.0f}{' (hit)' if trail.hit else ''} | "
            f"{'; '.join(notes) or '-'} | "
            f"{'**FIRES** ' if check.fired else ''}{'a' if check.flow else '·'} "
            f"{'b' if check.stretch else '·'} {'c' if check.sigma else '·'} |"
        )
        if check.fired and fired is None:
            fired = c.end
            lines += [
                "",
                f"The reversal fires at the {c.end:%H:%M} close, {c.close:,.1f}: {check.reason}.",
                "",
            ]
            break
    if fired is None:
        lines += ["", "No reversal fired in the window."]
    return lines


def _x(v: float | None, d: int = 2) -> str:
    return "n/a" if v is None or not math.isfinite(v) else f"{v:+.{d}f}"


# --------------------------------------------------------------------------- the report


@dataclass(frozen=True)
class Plan:
    replay_first: date
    replay_split: date  # the trail's k: calibrated before, reported from
    replay_last: date
    binance_first: str
    binance_split: str  # calibrated before this month, reported from it
    binance_last: str
    case_root: Path | None
    sample: bool
    download: bool = True


def run(store: ResearchStore, plan: Plan, report: Path | None) -> int:
    label = "**Sample**" if plan.sample else "Full run"
    out = [
        f"{label}: wall replay {plan.replay_first} -> {plan.replay_last}; Binance "
        f"{plan.binance_first} -> {plan.binance_last} (calibration before {plan.binance_split}"
        f", held out from it); generated {date.today()}.",
        "",
    ]
    summary: list[dict[str, Any]] = []
    # --- 2 and 3: the event study and the calibration
    if plan.download:
        download_taker(store, months(plan.binance_first, plan.binance_last))
    a = _month_start(plan.binance_first) - timedelta(days=2)
    b = _month_end(plan.binance_last)
    bars = store.load(TAKER_SOURCE, FIVE, a, b)
    dvol_t, dvol = store.load_dvol()
    chosen = fx.DEFAULT_FLOW_EXITS
    if len(bars) == 0:
        out.append("No Binance taker volume in the store: run `adl-research binance-taker`.")
    else:
        f = frame(bars, dvol_t, dvol)
        labels = cycle_label.load_labels(store.root)
        phases = _all_days({}, labels, f)
        events = impulses(f, phases)
        split = _month_start(plan.binance_split)
        cal = [e for e in events if e.time < split]
        held = [e for e in events if e.time >= split]
        xs = run_inputs(f, events)
        out += events_section(f, events, cal, held)
        best, scored = calibrate(f, cal, xs, max(10, len(cal) // 50))
        chosen = best.settings()
        out += reversal_section(f, cal, held, xs, best, scored)
        out += split_section(f, held, xs, chosen)
        lifts = trail_section(f, cal, held)
        out += lifts[0]
        if lifts[1] is not None:
            chosen = replace(chosen, trail_half_life_s=lifts[1][0], trail_share=lifts[1][1])
        summary += [
            finding("impulses (held out)", len(held), "events"),
            finding(
                "reversal gain over the EMA 9 exit (held out)",
                score(f, held, xs, chosen).gain,
                "bp",
            ),
        ]
    # --- 1: the wall replay
    out += replay_section(store, plan, chosen)
    # --- 4: the case
    if plan.case_root is not None:
        out += ["", "## 2026-12-22 20:00-22:45 UTC, step by step", ""]
        out += [
            "### With the issue's thresholds (balance 0.5, run 3, stretch 2 ATR, band 0.35)",
            "",
        ]
        out += walkthrough(
            plan.case_root,
            datetime(2026, 12, 22, 20, 0, tzinfo=UTC),
            datetime(2026, 12, 22, 22, 45, tzinfo=UTC),
            "long",
            replace(
                chosen, reversal_balance_ratio=0.5, reversal_run=3, stretch_atr=2.0, sigma_band=0.35
            ),
        )
        out += ["", "### With the calibrated thresholds", ""]
        out += walkthrough(
            plan.case_root,
            datetime(2026, 12, 22, 20, 0, tzinfo=UTC),
            datetime(2026, 12, 22, 22, 45, tzinfo=UTC),
            "long",
            chosen,
        )
    out += ["", "Settings used for the replay and the case: " + _settings_text(chosen)]
    text = "\n".join(out)
    print(text)
    if report is not None:
        write_report(
            report,
            text,
            {
                "study": "flow-trailed-exits",
                "sample": plan.sample,
                "title": "Flow-trailed last target and exit on reversal",
                "status": "inconclusive (sample)" if plan.sample else "inconclusive",
                "summary": (
                    "Shadow only: the flow-trailed last target and the reversal exit replayed on "
                    "the rebuilt walls and on Binance impulses; the findings give the reversal's "
                    "held-out gain."
                    + (" Sample: two weeks of walls, one year of Binance." if plan.sample else "")
                ),
                "findings": summary,
            },
        )
    return 0


def _all_days(phases: dict[date, str], labels: Any, f: Frame) -> dict[date, str]:
    days = {datetime.fromtimestamp(int(t), tz=UTC).date() for t in np.unique(f.t // DAY * DAY)}
    out = dict(phases)
    for d in days:
        lab = cycle_label.known_at(labels, d)
        if lab is not None:
            out[d] = lab.phase or "unknown"
    return out


def _month_start(m: str) -> datetime:
    y, mo = map(int, m.split("-"))
    return datetime(y, mo, 1, tzinfo=UTC)


def _month_end(m: str) -> datetime:
    y, mo = map(int, m.split("-"))
    return datetime(y + (mo == 12), 1 if mo == 12 else mo + 1, 1, tzinfo=UTC)


def _settings_text(s: FlowExitSettings) -> str:
    return (
        f"trail half-life {s.trail_half_life_s:g} s, share >= {s.trail_share:g}, "
        f"k = {s.trail_k_atr:g} ATR; reversal balance >= {s.reversal_balance_ratio:g}x the "
        f"average volume or {s.reversal_run} candles against while extending, stretch >= "
        f"{s.stretch_atr:g} ATR from EMA 9 and SMA 20, within {s.sigma_band:g} sigma of a level "
        f">= {s.sigma_min_level}"
    )


def _q(xs: Sequence[float], q: float) -> float:
    return float(np.quantile(np.asarray(xs), q)) if xs else math.nan


def events_section(
    f: Frame, events: Sequence[Impulse], cal: Sequence[Impulse], held: Sequence[Impulse]
) -> list[str]:
    days = max(1.0, (f.t[-1] - f.t[0]) / DAY)
    out = [
        "## Impulse moves (Binance 5-minute candles, taker-buy volume)",
        "",
        f"{len(events):,} impulses in {days:,.0f} days ({len(events) / days:.2f} a day): a "
        f"5-minute candle with a range >= sigma/4, a taker imbalance >= {IMPULSE_IMBALANCE:g} "
        f"and a close beyond the last {BREAKOUT_BARS} candles; {len(cal):,} for calibration, "
        f"{len(held):,} held out.",
        "",
        "| | n | run sigma (median, p75, p90) | run ATR (median, p90) | bars to the extreme "
        "(median) | ends at sigma (median) | ends at SMA 20 + ATR (median) |",
        "|---|---|---|---|---|---|---|",
    ]
    groups: list[tuple[str, Sequence[Impulse]]] = [("all", events), ("held out", held)]
    for key in ("session", "phase"):
        for v in sorted({getattr(e, key) for e in events}):
            groups.append((f"{key}: {v}", [e for e in events if getattr(e, key) == v]))
    for name, es in groups:
        if not es:
            continue
        rs = [e.run_sigma for e in es]
        ra = [e.run_atr for e in es]
        out.append(
            f"| {name} | {len(es):,} | {_q(rs, 0.5):.2f}, {_q(rs, 0.75):.2f}, {_q(rs, 0.9):.2f} | "
            f"{_q(ra, 0.5):.1f}, {_q(ra, 0.9):.1f} | "
            f"{_q([e.bars_to_extreme for e in es], 0.5):.0f} | "
            f"{_q([e.z_extreme for e in es], 0.5):+.2f} | "
            f"{_q([e.sma20_atr_extreme for e in es], 0.5):+.1f} |"
        )
    hist = Counter(round(e.z_extreme * 2) / 2 for e in events if math.isfinite(e.z_extreme))
    out += [
        "",
        "Where the runs end, in sigma from the 00:00 UTC open (on the trade's side, all "
        "impulses): "
        + ", ".join(f"{k:+.1f}sigma {v}" for k, v in sorted(hist.items()) if -1 <= k <= 4),
        "",
    ]
    return out


def reversal_section(
    f: Frame,
    cal: Sequence[Impulse],
    held: Sequence[Impulse],
    xs: dict[int, list[ReversalInputs | None]],
    best: Grid,
    scored: Sequence[tuple[Grid, Score]],
) -> list[str]:
    out = [
        "## The reversal exit on the impulses",
        "",
        "Each impulse as a trade from its close, its stop at the candle's far side, out at the "
        "first close back through EMA 9 (the base) or at the reversal's close when it fires "
        f"first; net of {2 * FEE_BP:g} bp of taker fees.",
        "",
        "Calibration (earlier months), the 8 best grid points by gain:",
        "",
        "| balance x vol | run | stretch ATR | sigma band | fired | base bp | with reversal bp | "
        "gain bp | capture base -> rule | run left after (ATR) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for g, sc in sorted(scored, key=lambda gs: -gs[1].gain)[:8]:
        out.append(_score_row(g, sc))
    out += [
        "",
        f"Chosen: {best}. Held out:",
        "",
        "| balance x vol | run | stretch ATR | sigma band | fired | base bp | with reversal bp | "
        "gain bp | capture base -> rule | run left after (ATR) |",
        "|---|---|---|---|---|---|---|---|---|---|",
        _score_row(best, score(f, held, xs, best.settings())),
        _score_row(Grid(0.5, 3, 2.0, 0.35), score(f, held, xs, Grid(0.5, 3, 2.0, 0.35).settings()))
        + " ← the issue's scenarios' values",
        "",
    ]
    return out


def _score_row(g: Grid, sc: Score) -> str:
    return (
        f"| {g.balance:g} | {g.run} | {g.stretch:g} | {g.band:g} | {sc.fired}/{sc.n} | "
        f"{sc.base_bp:+.1f} | {sc.rule_bp:+.1f} | {sc.gain:+.2f} | "
        f"{sc.capture_base:.2f} -> {sc.capture_rule:.2f} | {_x(sc.left_atr)} |"
    )


def split_section(
    f: Frame,
    held: Sequence[Impulse],
    xs: dict[int, list[ReversalInputs | None]],
    s: FlowExitSettings,
) -> list[str]:
    out = [
        "Held out, by session and cycle phase (the chosen reversal):",
        "",
        "| | n | fired | base bp | with reversal bp | gain bp |",
        "|---|---|---|---|---|---|",
    ]
    for key in ("session", "phase"):
        for v in sorted({getattr(e, key) for e in held}):
            es = [e for e in held if getattr(e, key) == v]
            sc = score(f, es, xs, s)
            out.append(
                f"| {key}: {v} | {sc.n} | {sc.fired} | {sc.base_bp:+.1f} | "
                f"{sc.rule_bp:+.1f} | {sc.gain:+.2f} |"
            )
    return [*out, ""]


def trail_section(
    f: Frame, cal: Sequence[Impulse], held: Sequence[Impulse]
) -> tuple[list[str], tuple[float, float] | None]:
    out = [
        "## The trail's flow: does strong flow carry the move on?",
        "",
        f"At each close of each run: P(the price goes k ATR further within "
        f"{CONTINUE_BARS * 5} minutes) when the trade's side has the decayed share >= s and the "
        "candle did not come back to EMA 9 (strong), against the other closes.",
        "",
        "| half-life | share >= | k ATR | strong n | P strong | other n | P other | lift |",
        "|---|---|---|---|---|---|---|---|",
    ]
    best: tuple[float, Lift] | None = None
    for hl in (0.5, 1.0, 3.0):  # 5-minute bars: 150 s, 300 s, 900 s
        sh = shares(f, hl)
        for share, k in product((0.52, 0.55, 0.6), (0.5,)):
            lift = continuation(f, cal, hl, share, k, sh)
            out.append(_lift_row(lift))
            if lift.strong_n >= 100 and (best is None or lift.lift > best[1].lift):
                best = (hl, lift)
    if best is None:
        return [*out, ""], None
    hl, lift = best
    held_lift = continuation(f, held, hl, lift.share, lift.k)
    out += [
        "",
        f"Chosen on the calibration months: half-life {hl * 300:g} s, share >= "
        f"{lift.share:g}. Held out:",
        "",
        "| half-life | share >= | k ATR | strong n | P strong | other n | P other | lift |",
        "|---|---|---|---|---|---|---|---|",
        _lift_row(held_lift),
        "",
    ]
    return out, (hl * 300, lift.share)


def _lift_row(x: Lift) -> str:
    return (
        f"| {x.half_life * 300:g} s | {x.share:g} | {x.k:g} | {x.strong_n:,} | "
        f"{x.strong_p * 100:.1f} % | {x.weak_n:,} | {x.weak_p * 100:.1f} % | "
        f"{x.lift * 100:+.1f} pp |"
    )


def replay_section(store: ResearchStore, plan: Plan, s: FlowExitSettings) -> list[str]:
    out = ["", "## The playbook replay on the rebuilt walls (#198)", ""]
    inputs = playbook_study.load(store, plan.replay_first, plan.replay_last)
    if not inputs.chains:
        return [*out, "No rebuilt walls in the store for these days."]
    # the trail's k on the first half
    day_before = plan.replay_split - timedelta(days=1)
    ks = []
    for k in (0.25, 0.5, 1.0):
        run_k, _ = replay_variant(
            inputs, "trail", replace(s, trail_k_atr=k), plan.replay_first, day_before
        )
        ks.append((k, sum(t.pnl_btc for t in run_k.filled), len(run_k.filled)))
    k_best = max(ks, key=lambda x: (round(x[1], 9), x[0] == s.trail_k_atr))[0]
    s = replace(s, trail_k_atr=k_best)
    out += [
        f"The trail's k on {plan.replay_first} -> {day_before}: "
        + ", ".join(f"k {k:g}: {pnl * 1e3:+.3f} mBTC ({n} trades)" for k, pnl, n in ks)
        + f"; chosen k = {k_best:g}.",
        "",
    ]
    runs: dict[Variant, tuple[Run, FlowExitReplay]] = {
        v: replay_variant(inputs, v, s, plan.replay_first, plan.replay_last) for v in VARIANTS
    }
    for name, lo, hi in (
        ("all days", plan.replay_first, plan.replay_last),
        ("held out (from the split)", plan.replay_split, plan.replay_last),
    ):
        rows: list[tuple[str, Sequence[ReplayTrade]]] = []
        for v, (run_v, _) in runs.items():
            rows.append((v, [t for t in run_v.filled if lo <= t.entry_time.date() <= hi]))
        out += [
            f"**{name}** (net of fees: maker 0 % on the resting exits, taker 0.05 % elsewhere):",
            "",
            *playbook_study.table(rows),
        ]
        out += [
            "",
            "| variant | trades | P&L (mBTC) | trail steps | reversals (runner open) |",
            "|---|---|---|---|---|",
        ]
        for v, (run_v, rep) in runs.items():
            ts = [t for t in run_v.filled if lo <= t.entry_time.date() <= hi]
            nums = {t.number for t in ts}
            revs = [r for n, r in rep.reversals.items() if n in nums]
            out.append(
                f"| {v} | {len(ts)} | {sum(t.pnl_btc for t in ts) * 1e3:+.3f} | "
                f"{sum(c for n, c in rep.steps.items() if n in nums)} | {len(revs)} "
                f"({sum(1 for r in revs if r['runner'])}) |"
            )
        out.append("")
    both = runs["both"][1]
    if both.reversals:
        out += [
            "Reversal exits in the replay (both):",
            "",
            "| time | balance ratio | run | close-EMA 9 ATR | sigma | runner |",
            "|---|---|---|---|---|---|",
        ]
        for r in both.reversals.values():
            out.append(
                f"| {r['time']:%Y-%m-%d %H:%M} | {r['balance_ratio']} | {r['run']} | "
                f"{r['ema9_atr']} | {r['sigma_z']} | {r['runner']} |"
            )
    return out
