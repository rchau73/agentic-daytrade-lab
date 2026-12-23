"""#237 (E5, M10's seed): the data for "will this trade pay its fees?".

At each decision of the playbook replay that opens a trade, the features known at that moment;
for each trade that filled, its label: the net result after fees is > 0 (and its net bp and R).
The model and the walk-forward live in `pays_fees_model` (the optional `ml` extra); this module
needs numpy only, so the CI without the extra still tests it.

**Two sets of decisions**, each the bot's own playbook replayed by `playbook_replay` (one trade
at a time, fees on every fill, C3-C5 out of the way so a losing morning does not hide the
afternoon's trades):

- *rebuilt walls* (#198): the walls rebuilt from the copied option chains, repriced at each
  5-minute close, 2026-10-07 → 2026-12-19 (74 days; the Deribit perpetual with its flow where it
  is on disk, Binance spot elsewhere);
- *% walls* (#231): the open's 0 / ±1 / ±2 / ±3 % levels as walls (zones ± 0.30 %, a 25 bp stop
  floor), 2026-05-20 → 2026-12-19 (214 days of 30 s bars).

**Known at the decision, nothing after.** Every bar-level feature at index k reads bars <= k only
(`BarFeatures`: `analyst.case_study.features` plus RSI 14, the 5-candle body and the EMA 9 /
SMA 20 crossings on the 5-minute candles closed by then); the tests cut the bars after the moment
and compare. The decision's own inputs (the walls row, the regime, the wall, the build's stop)
are what the replay knew at the close. The daily inputs are read as of the moment: DVOL's last
hourly candle closed by then, the day's sigma from DVOL at 00:00, the cycle label of the day
before (`cycle_label.known_at`), and the BTC / Nasdaq-100 30-day correlation (#217) of the last
US close before the moment.

Read only: nothing in `trading/`, `bot/` or `shadow/` imports this (a test checks).
"""

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta

import numpy as np

from agentic_daytrade_lab.analyst import case_study
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import cross_asset, cycle_label, open_grid
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.harness import LONG, SHORT
from agentic_daytrade_lab.research.playbook_replay import (
    QUIET_DAYS,
    Admit,
    HourlyWalls,
    Replay,
    ReplayConfig,
    ReplayTrade,
    RepricedWalls,
    Run,
    Series,
    WallsSource,
    build_series,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    Floats,
    ResearchStore,
    aggregate,
)
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig
from agentic_daytrade_lab.trading.entries import Build
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule
from agentic_daytrade_lab.trading.quiet_days import quiet_reason

DAY = 86400
FIVE = timedelta(minutes=5)
THIRTY = timedelta(seconds=30)
RSI_N = 14
BODY_N = 5
LATERAL_N = 12
CONST = ConstitutionConfig()

FEATURES: tuple[str, ...] = (
    "side",
    "rule",
    "rank",
    "regime",
    "wall_dist_bp",
    "range_half_bp",
    "target_wall_bp",
    "flip_dist_bp",
    "stop_bp",
    "from_open_pct",
    "from_open_sigma",
    "beyond_sigma",
    "sweep_kind",
    "sweep_depth_bp",
    "sweep_bars",
    "flow_share",
    "delta_btc",
    "volume_ratio",
    "ema9_bp",
    "sma20_bp",
    "vwap_bp",
    "trend_gap_bodies",
    "body5_bp",
    "crossings12",
    "rsi14",
    "hour",
    "session",
    "weekday",
    "quiet_day",
    "dvol",
    "sigma_pct",
    "cycle_phase",
    "cycle_drawdown_pct",
    "cycle_sma_gap_pct",
    "nasdaq_corr30",
    "nasdaq_regime",
    "has_flow",
)
"""The model's inputs, in order. Directional ones are signed for the trade's side: positive is
"in the trade's favour" (above the open for a buy, below for a sell; the buy share for a buy, the
sell share for a sell; RSI for a buy, 100 - RSI for a sell)."""

CATEGORICAL: tuple[str, ...] = (
    "rule",
    "regime",
    "beyond_sigma",
    "sweep_kind",
    "session",
    "weekday",
    "cycle_phase",
    "nasdaq_regime",
)
"""Small integer codes: one-hot for the logistic baseline, as they are for the trees."""

RULES = {Rule.CLOSE_INSIDE: 0, Rule.REJECTION: 1, Rule.PULLBACK: 2}
PHASES = {p: i for i, p in enumerate(cycle_label.PHASES)}
NASDAQ_REGIMES = {"coupled": 1, "decoupled": 0, "inverse": -1}


# --------------------------------------------------------------------------- bar features


@dataclass(frozen=True)
class BarFeatures:
    """Every bar-level feature at the close of every 30 s bar, causal (index k reads bars <= k)."""

    long: case_study.Features
    short: case_study.Features
    rsi: Floats
    body: Floats
    crossings: Floats


def btc_units(bars: Bars, aggressor: np.ndarray) -> Bars:
    """The perpetual's USD volumes in BTC (÷ the bar's close), so a series that mixes the
    perpetual and Binance spot (BTC) has one unit."""
    scale = np.where(aggressor, 1.0 / bars.c, 1.0)
    return replace(bars, v=bars.v * scale, buy=bars.buy * scale, sell=bars.sell * scale)


def bar_features(bars: Bars, aggressor: np.ndarray, sigma_of: Mapping[date, float]) -> BarFeatures:
    b = btc_units(bars, aggressor)
    sig = dict(sigma_of)
    five, last = aggregate(b, FIVE)
    n = len(b)
    k = np.searchsorted(last, np.arange(n), side="right") - 1
    known = k >= 0
    kk = np.where(known, k, 0)

    def at_bars(x: Floats) -> Floats:
        if len(x) == 0:
            return np.full(n, np.nan)
        return np.where(known, x[kk], np.nan)

    # the aggression over the window, NaN only where the window holds a bar without the side
    # (case_study's running sum would carry a spot day's NaN into every later bar)
    buy_w = nan_rolling_sum(b.buy, case_study.WINDOW)
    sell_w = nan_rolling_sum(b.sell, case_study.WINDOW)
    with np.errstate(invalid="ignore", divide="ignore"):
        flow = {"buy_share": buy_w / (buy_w + sell_w), "delta_btc": buy_w - sell_w}
    return BarFeatures(
        long=replace(case_study.features(b, LONG, sig, usd=False), **flow),
        short=replace(case_study.features(b, SHORT, sig, usd=False), **flow),
        rsi=at_bars(rsi(five.c, RSI_N)),
        body=at_bars(case_study._sma(np.abs(five.c - five.o), BODY_N)),
        crossings=at_bars(crossings(five.c, LATERAL_N)),
    )


def rsi(close: Floats, n: int = RSI_N) -> Floats:
    """Wilder's RSI: the first average over `n` changes, then (avg x (n - 1) + new) / n."""
    out = np.full(len(close), np.nan)
    if len(close) <= n:
        return out
    d = np.diff(close)
    up, down = np.clip(d, 0, None), np.clip(-d, 0, None)
    au, ad = float(up[:n].mean()), float(down[:n].mean())
    for i in range(n, len(close)):
        if i > n:
            au = (au * (n - 1) + float(up[i - 1])) / n
            ad = (ad * (n - 1) + float(down[i - 1])) / n
        out[i] = 100.0 if ad == 0 else 100 - 100 / (1 + au / ad)
    return out


def crossings(close: Floats, window: int = LATERAL_N) -> Floats:
    """EMA 9 / SMA 20 crossings in the `window` candles ending at each (each compared with the
    one before it: `trading.pullback.crossings`' count)."""
    gap = case_study._ema(close, 9) - case_study._sma(close, 20)
    sign = np.sign(gap)
    change = np.r_[np.nan, (sign[1:] != sign[:-1]).astype(np.float64)]
    change[~np.isfinite(np.r_[np.nan, gap[:-1]]) | ~np.isfinite(gap)] = np.nan
    return nan_rolling_sum(change, window)


def nan_rolling_sum(x: Floats, n: int) -> Floats:
    """The sum of the last `n` values up to each; NaN where any of them is NaN (or before n)."""
    ok = np.isfinite(x)
    total = case_study._rolling_sum(np.where(ok, x, 0.0), n)
    count = case_study._rolling_sum(ok.astype(np.float64), n)
    return np.where(count == n, total, np.nan)


# --------------------------------------------------------------------------- daily inputs


@dataclass(frozen=True)
class Daily:
    """The slow inputs, each read as of a moment."""

    dvol_t: np.ndarray
    dvol: np.ndarray
    sigma_of: Mapping[date, float]
    cycle: Mapping[date, cycle_label.CycleLabel]
    nasdaq_t: np.ndarray
    """Each US trading day's close (epoch seconds, 16:00 New York) with a 30-day correlation."""
    nasdaq_corr: np.ndarray

    def dvol_at(self, ts: int) -> float:
        """The close of the last hourly DVOL candle ended by `ts`."""
        i = int(np.searchsorted(self.dvol_t + 3600, ts, side="right")) - 1
        if i < 0 or ts - int(self.dvol_t[i]) > 6 * 3600:
            return math.nan
        return float(self.dvol[i])

    def corr_at(self, ts: int) -> float:
        """BTC / Nasdaq-100 30-day correlation as of the last US close at or before `ts`."""
        i = int(np.searchsorted(self.nasdaq_t, ts, side="right")) - 1
        return float(self.nasdaq_corr[i]) if i >= 0 else math.nan


def nasdaq_correlation(store: cross_asset.CrossAssetStore) -> tuple[np.ndarray, np.ndarray]:
    """#217's 30-day correlation of BTC's and the Nasdaq-100's daily moves, by US close."""
    series = {s: store.read(s) for s in ("SP500", cross_asset.BENCHMARK)}
    days = cross_asset.trading_days(series)
    btc = cross_asset.moves(store.read(cross_asset.BTC_NY), days, "log")
    ndx = cross_asset.moves(series[cross_asset.BENCHMARK], days, "log")
    corr = cross_asset.rolling(btc, ndx, 30, "corr")
    ok = np.isfinite(corr)
    t = np.array([int(cross_asset.us_close(d).timestamp()) for d in days], dtype=np.int64)
    return t[ok], corr[ok]


def load_daily(store: ResearchStore) -> Daily:
    dvol_t, dvol = store.load_dvol()
    nt, nc = nasdaq_correlation(cross_asset.CrossAssetStore(store.root))
    return Daily(
        dvol_t=dvol_t,
        dvol=dvol,
        sigma_of=case_study.dvol_sigma(store),
        cycle=cycle_label.load_labels(store.root),
        nasdaq_t=nt,
        nasdaq_corr=nc,
    )


# --------------------------------------------------------------------------- one moment


def _bp(x: float | None, ref: float) -> float:
    return math.nan if x is None or not math.isfinite(x) else x / ref * 1e4


def moment(
    bf: BarFeatures,
    daily: Daily,
    aggressor: bool,
    k: int,
    decision: Decision,
    build: Build,
    row: WallRow | None,
) -> list[float]:
    """The features (in `FEATURES` order, NaN when unknown) of a decision at the close of 30 s
    bar k: the bars to k, the decision's walls row and build, the daily inputs as of then."""
    buy = decision.action is Action.LOOK_TO_BUY
    side = 1.0 if buy else -1.0
    f = bf.long if buy else bf.short
    snap = decision.snapshot
    close = float(f.close[k])
    now = decision.time
    ts = int(now.timestamp())
    wall = snap.wall
    regime = (snap.regime or "").upper()
    regime_code = 1.0 if regime.startswith("POS") else -1.0 if regime.startswith("NEG") else 0.0
    target: float | None = None
    if row is not None:
        target = row.call_wall if buy else row.put_wall
    stop = build.fixed_stop if build.fixed_stop is not None else build.edge
    share = float(f.buy_share[k])
    body = float(bf.body[k])
    gap = float(f.ema9[k] - f.sma20[k])
    r = float(bf.rsi[k])
    day = now.date() if now.time() != datetime.min.time() else (now - THIRTY).date()
    label = cycle_label.known_at(daily.cycle, day)
    corr = daily.corr_at(ts)
    phase = math.nan if label is None or label.phase is None else float(PHASES[label.phase])
    sma_gap = (
        math.nan if label is None or label.sma is None else (label.close / label.sma - 1) * 100
    )
    values = {
        "side": side,
        "rule": float(RULES.get(decision.rule, -1)) if decision.rule else -1.0,
        "rank": float(wall.rank) if wall else 0.0,
        "regime": regime_code,
        "wall_dist_bp": side * _bp(close - wall.strike, close) if wall else math.nan,
        "range_half_bp": _bp((wall.high - wall.low) / 2, close) if wall else math.nan,
        "target_wall_bp": side * _bp(target - close, close) if target else math.nan,
        "flip_dist_bp": side * _bp(close - snap.flip, close) if snap.flip else math.nan,
        "stop_bp": side * _bp(close - stop, close),
        "from_open_pct": side * float(f.from_open_pct[k]),
        "from_open_sigma": side * float(f.from_open_sigma[k]),
        "beyond_sigma": float(f.beyond[k]),
        "sweep_kind": float(f.sweep_kind[k]),
        "sweep_depth_bp": float(f.sweep_depth_bp[k]),
        "sweep_bars": float(f.reclaim_bars[k]),
        "flow_share": share if buy else 1 - share,
        "delta_btc": side * float(f.delta_btc[k]),
        "volume_ratio": float(f.volume_ratio[k]),
        "ema9_bp": side * _bp(close - float(f.ema9[k]), close),
        "sma20_bp": side * _bp(close - float(f.sma20[k]), close),
        "vwap_bp": side * _bp(close - float(f.vwap[k]), close),
        "trend_gap_bodies": side * gap / body if body > 0 else math.nan,
        "body5_bp": _bp(body, close),
        "crossings12": float(bf.crossings[k]),
        "rsi14": r if buy else 100 - r,
        "hour": now.hour + now.minute / 60,
        "session": float(f.session[k]),
        "weekday": float(day.weekday()),
        "quiet_day": 0.0 if quiet_reason(day, QUIET_DAYS) is None else 1.0,
        "dvol": daily.dvol_at(ts),
        "sigma_pct": float(f.sigma_pct[k]),
        "cycle_phase": phase,
        "cycle_drawdown_pct": label.drawdown_pct if label else math.nan,
        "cycle_sma_gap_pct": sma_gap,
        "nasdaq_corr30": corr,
        "nasdaq_regime": (
            float(NASDAQ_REGIMES[cross_asset.regime_of(corr) or "decoupled"])
            if math.isfinite(corr)
            else math.nan
        ),
        "has_flow": 1.0 if aggressor else 0.0,
    }
    return [float(values[name]) for name in FEATURES]


# --------------------------------------------------------------------------- the decisions


@dataclass
class Scored:
    """One decision the replay asked about: when, its features, and the model's answer."""

    k: int
    time: datetime
    x: list[float]
    p: float | None = None
    admitted: bool = True


@dataclass
class Collector:
    """The replay's `Admit`: records every opening decision's features (by trade number) and asks
    `decide` (none: admit everything, today's rule)."""

    bf: BarFeatures
    daily: Daily
    aggressor: np.ndarray
    decide: Callable[[datetime, list[float]], tuple[float | None, bool]] | None = None
    moments: dict[int, Scored] = field(default_factory=dict)

    def __call__(self, k: int, decision: Decision, build: Build, row: WallRow | None) -> bool:
        x = moment(self.bf, self.daily, bool(self.aggressor[k]), k, decision, build, row)
        p, ok = (None, True) if self.decide is None else self.decide(decision.time, x)
        self.moments[build.trade] = Scored(k, decision.time, x, p, ok)
        return ok


@dataclass(frozen=True)
class Rows:
    """The labelled trades: one row per filled trade, oldest first."""

    x: np.ndarray
    pays: np.ndarray
    bp: np.ndarray
    r: np.ndarray
    decided: list[datetime]
    closed: list[datetime]

    def __len__(self) -> int:
        return len(self.pays)


def rows_of(run: Run, moments: Mapping[int, Scored]) -> Rows:
    trades = sorted((t for t in run.filled if t.number in moments), key=lambda t: t.decided_at)
    x = np.array([moments[t.number].x for t in trades], dtype=np.float64).reshape(-1, len(FEATURES))
    return Rows(
        x=x,
        pays=np.array([t.pnl_btc > 0 for t in trades], dtype=bool),
        bp=np.array([t.bp for t in trades], dtype=np.float64),
        r=np.array([t.r(CONST) for t in trades], dtype=np.float64),
        decided=[t.decided_at for t in trades],
        closed=[t.closed_at or t.decided_at for t in trades],
    )


# --------------------------------------------------------------------------- the replays


@dataclass
class DecisionSet:
    """One set of decisions: its series, walls and replay settings."""

    key: str
    name: str
    first: date
    last: date
    series: Series
    used: dict[date, str]
    walls: Callable[[], WallsSource]
    config: ReplayConfig
    dvol_t: np.ndarray
    dvol: np.ndarray
    bf: BarFeatures | None = None

    def features(self, daily: Daily) -> BarFeatures:
        if self.bf is None:
            self.bf = bar_features(self.series.bars, self.series.aggressor, daily.sigma_of)
        return self.bf

    def replay(self, admit: Admit | None, limits: bool) -> Run:
        rep = Replay(
            self.series,
            self.walls(),
            self.dvol_t,
            self.dvol,
            self.config,
            None if limits else ps.NO_LIMITS,
            admit=admit,
        )
        start = first_bar_at(self.series, _midnight(self.first))
        end = first_bar_at(self.series, _midnight(self.last) + timedelta(days=1))
        return rep.run(start, end)


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def walls_set(store: ResearchStore) -> DecisionSet | None:
    """#198's rebuilt walls, repriced at each 5-minute close."""
    inputs = ps.load(store)
    if not inputs.chains:
        return None
    series, used = inputs.series()
    spot_days = {int(_midnight(d).timestamp()) // DAY for d, s in used.items() if s == BINANCE_SPOT}

    def walls() -> WallsSource:
        return RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE)

    return DecisionSet(
        "walls",
        "rebuilt walls (#198)",
        ps.FIRST,
        ps.LAST,
        series,
        used,
        walls,
        ReplayConfig(name="the playbook on the rebuilt walls"),
        inputs.dvol_t,
        inputs.dvol,
    )


def pct_set(store: ResearchStore) -> DecisionSet | None:
    """#231's % walls: the open's 0 / ±1 / ±2 / ±3 % levels, zones ± 0.30 %."""
    first, last = open_grid.FIRST, open_grid.LAST
    a = _midnight(first) - timedelta(days=1)
    b = _midnight(last) + timedelta(days=1)
    spot = store.load(BINANCE_SPOT, THIRTY, a, b)
    perp = store.load(DERIBIT_PERP, THIRTY, a, b)
    if len(spot) == 0:
        return None
    days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
    series, used = build_series(spot, perp, days)
    dvol_t, dvol = store.load_dvol()

    def walls() -> WallsSource:
        return open_grid.PctWalls(series, open_grid.GRID, open_grid.MAIN_ZONE)

    return DecisionSet(
        "pct",
        "% walls (#231: the open's 0 / ±1 / ±2 / ±3 %, ± 0.30 %)",
        first,
        last,
        series,
        used,
        walls,
        open_grid.replay_config(open_grid.MAIN_ZONE),
        dvol_t,
        dvol,
    )


def hourly_set(rows: Sequence[WallRow], series: Series, first: date, last: date) -> DecisionSet:
    """A set on given wall rows (the tests' hand-made ones)."""
    return DecisionSet(
        "test",
        "hand-made walls",
        first,
        last,
        series,
        {},
        lambda: HourlyWalls(rows, timedelta(hours=6)),
        ReplayConfig(),
        np.zeros(0, np.int64),
        np.zeros(0, np.float64),
    )


def collect(ds: DecisionSet, daily: Daily) -> tuple[Run, Rows]:
    """Today's rule (every decision admitted), C3-C5 out of the way: the labelled trades."""
    col = Collector(ds.features(daily), daily, ds.series.aggressor)
    run = ds.replay(col, limits=False)
    return run, rows_of(run, col.moments)


def trades_in(run: Run, months: Sequence[str]) -> list[ReplayTrade]:
    return [t for t in run.filled if t.decided_at.strftime("%Y-%m") in months]
