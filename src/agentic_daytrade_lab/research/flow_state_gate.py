"""The flow state as the gate and the exit (#341, E5, research): never the bot's rules.

The owner (27/12), with the DCA order gone (PRD v3.40) so that the flow gate alone confirms each
slice: "the flow study is more important than ever to confirm the trade ... stops matter less
when the data flow is in sync." The hypothesis: gating slices on the flow state "for"
(`trading/flow_state.py`, #325) and closing the whole trade on a confirmed "against" (a spike
stays "turning") beats today's live rules net of fees.

**The variants** (all the live rules of PRD v3.40-3.41: `--single --pullback-live`, `dca="both"`):

- **L**: the flow gate as it was (`gate_min_ratio` 1.0);
- **L12**: the gate at 1.2 (PRD v3.41, the baseline);
- **G**: a slice only while the trade side's confirmed flow state is "for", in place of the gate
  (every place the replay reads the gate: the build's slices, the pullback slices, the
  re-entries). No reading (missing seconds) is no-go: missing stays missing;
- **X**: L12, and a confirmed "against" that is not a spike, read at any second of a 30 s bar
  while a slice is open, closes every open slice at that bar's close less a tick (taker) and
  ends the trade. The replay acts at 30 s closes, so the exit lags the reading by up to 29 s;
  `AgainstExit` keeps the price at the reading so the report can show what the lag cost;
- **GX**: G and X together;
- *the tape-only sensitivities* (`tape="tape"`): the same state with the DOM left out, as the
  27/12 trades can only be read (Deribit's public trades have no book).

**The data.** The live recorder's own files (a read-only copy of its `data/`, `--data-root`):
its 30 s candles, its per-minute walls rows (`WallStore`, fresh for `WALLS_MAX_AGE`, as the bot
read them, not rebuilt from chains) and its per-second flow rows with the DOM (`FlowStore`),
which feed the one `FlowStateTracker` the bot's shadow runs. The research store's 30 s bars
warm the indicators up before the recorder's first candle; the DVOL (C1's B) comes from the
research store given (`--dvol-root`). C3-C5 are out of the way (`NO_LIMITS`), as in `--single`.

**The tape** (`StateTape`): the confirmed state of each direction at the end of every second,
computed once over the window (O(1) per second) and read by index, so a variant's replay costs
what the baseline's does. The 30 s gate reads the state of the bar's last second (its close).

**The 27/12 trades** (`live_whatif`): trades 5994517 and 5994544 are later than the recorder's
copy, so they are not in the replay. Their journaled fills (the monitor's trade review) and the
public trades of their window (1 s, no DOM) show what each variant would have done to *those*
fills: which slices the 1.2 gate and G would have let in, and where X would have closed them.
"""

import json
import math
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np
import pyarrow.parquet as pq

from agentic_daytrade_lab.data.store import FlowStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.monitor.schema import TradeReview
from agentic_daytrade_lab.research.harness import session
from agentic_daytrade_lab.research.playbook_replay import (
    EPS,
    THIRTY,
    HourlyWalls,
    Replay,
    ReplayConfig,
    ReplayTrade,
    Run,
    Series,
    WallsSource,
    first_bar_at,
    flow_row,
)
from agentic_daytrade_lab.research.store import DERIBIT_PERP, Bars, ResearchStore
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.flow_state import (
    DEFAULT_FLOW_STATE,
    STATES,
    FlowStateSettings,
    FlowStateTracker,
    Second,
    second_from_row,
)

INSTRUMENT = "BTC-PERPETUAL"
ASSET = "BTC"
NONE = -1
"""A second with no confirmed reading (a gap, a window not yet full): missing, never a state."""
CODE: dict[str, int] = {s: i for i, s in enumerate(STATES)}
FOR, AGAINST = CODE["for"], CODE["against"]
WARM = timedelta(days=3)
"""The 30 s bars read before the study's start: the 5-minute indicators warmed up."""
WALLS_MAX_AGE = timedelta(minutes=5)
"""The recorder writes a walls row a minute; one older than this counts as stale (C10)."""
OOS_FROM = date(2026, 12, 24)
"""The trades entered from this day on are out of sample (the last days held out)."""
TAKER_FEE = 0.0005
TICK = 0.5
AGAINST_EXIT = "flow state against (#341 X): close all"
NO_LIMITS = ConstitutionConfig(
    daily_target_pct=100.0, daily_drawdown_pct=100.0, weekly_drawdown_pct=100.0
)
"""C3-C5 out of the way (100 x B), as `--single`: the per-trade edge without the day's limits."""
LIVE = ReplayConfig(name="the live rules (PRD v3.40-3.41)", pullback=True, dca="both")
"""`--single --pullback-live --dca both`: the live no-DCA rule, the pullback slices live."""


# --------------------------------------------------------------------------- the state tape


@dataclass(frozen=True)
class StateTape:
    """Each direction's confirmed state at the end of every second from `t0` (epoch seconds):
    index i is the second [t0 + i, t0 + i + 1). `NONE` where there was no reading."""

    t0: int
    buy: np.ndarray  # int8 state codes (`CODE`), NONE when missing
    sell: np.ndarray
    buy_spike: np.ndarray  # bool: the confirmed reading was a spike
    sell_spike: np.ndarray
    price: np.ndarray  # float64: the second's price (the top of book's middle), NaN missing

    def __len__(self) -> int:
        return len(self.buy)

    def _codes(self, direction: Direction) -> tuple[np.ndarray, np.ndarray]:
        if direction == "buy":
            return self.buy, self.buy_spike
        return self.sell, self.sell_spike

    def code(self, direction: Direction, second: int) -> int:
        """The confirmed state's code after the second starting at `second` (epoch)."""
        i = second - self.t0
        if i < 0 or i >= len(self):
            return NONE
        return int(self._codes(direction)[0][i])

    def first_against(self, direction: Direction, start: int, end: int) -> int | None:
        """The first second in [start, end) whose confirmed state is "against" and not a spike
        (a spike is held at "turning"; this only makes sure), or None."""
        a, b = max(start - self.t0, 0), min(end - self.t0, len(self))
        if a >= b:
            return None
        codes, spikes = self._codes(direction)
        hit = np.nonzero((codes[a:b] == AGAINST) & ~spikes[a:b])[0]
        return None if len(hit) == 0 else self.t0 + a + int(hit[0])

    def price_at(self, second: int) -> float | None:
        i = second - self.t0
        if i < 0 or i >= len(self) or not math.isfinite(float(self.price[i])):
            return None
        return float(self.price[i])

    def share(self, direction: Direction) -> dict[str, float]:
        """Each state's share of the seconds with a reading (and the missing share)."""
        codes = self._codes(direction)[0]
        known = codes[codes != NONE]
        out: dict[str, float] = {
            s: float(np.mean(known == CODE[s])) if len(known) else math.nan for s in STATES
        }
        out["missing"] = float(np.mean(codes == NONE)) if len(codes) else math.nan
        return out

    def save(self, path: Path) -> None:
        np.savez_compressed(
            path, t0=np.int64(self.t0), buy=self.buy, sell=self.sell, buy_spike=self.buy_spike,
            sell_spike=self.sell_spike, price=self.price,
        )  # fmt: skip

    @staticmethod
    def load(path: Path) -> "StateTape":
        z = np.load(path)
        return StateTape(int(z["t0"]), z["buy"], z["sell"], z["buy_spike"], z["sell_spike"],
                         z["price"])  # fmt: skip


def tape_of(
    seconds: Iterable[Second],
    t0: int,
    n: int,
    settings: FlowStateSettings = DEFAULT_FLOW_STATE,
) -> StateTape:
    """The tape of `n` seconds from `t0` from the seconds given (oldest first), fed one at a time
    to the bot's `FlowStateTracker`. A second not given stays `NONE`."""
    buy = np.full(n, NONE, dtype=np.int8)
    sell = np.full(n, NONE, dtype=np.int8)
    buy_spike = np.zeros(n, dtype=bool)
    sell_spike = np.zeros(n, dtype=bool)
    price = np.full(n, np.nan)
    tracker = FlowStateTracker(settings)
    for s in seconds:
        i = int(s.time.timestamp()) - t0
        if i < 0 or i >= n:
            continue
        tracker.add(s)
        if s.price is not None:
            price[i] = s.price
        sides: tuple[tuple[Direction, np.ndarray, np.ndarray], ...] = (
            ("buy", buy, buy_spike),
            ("sell", sell, sell_spike),
        )
        for direction, codes, spikes in sides:
            state = tracker.state(direction)
            if state is not None:
                codes[i] = CODE[state.state]
                spikes[i] = state.spike
    return StateTape(t0, buy, sell, buy_spike, sell_spike, price)


def recorded_seconds(
    root: Path, start: datetime, end: datetime, dom: bool = True
) -> Iterable[Second]:
    """The recorder's per-second rows in [start, end), a UTC day at a time (a day's rows are
    dropped before the next is read); `dom` False leaves the book out (the tape alone)."""
    store = FlowStore(root)
    day = start
    while day < end:
        nxt = min(datetime(day.year, day.month, day.day, tzinfo=UTC) + timedelta(days=1), end)
        for row in store.read_features(INSTRUMENT, day, nxt):
            second = second_from_row(row)
            yield second if dom else replace(second, book=None)
        day = nxt


# --------------------------------------------------------------------------- the inputs


def recorder_bars(root: Path, start: datetime, end: datetime) -> Bars:
    """The recorder's 30 s candles starting in [start, end), with their aggressor volumes (the
    volume is buy + sell: the book's trades, as the flow reads them)."""
    base = root / "candles" / "interval=30s" / f"instrument={INSTRUMENT}"
    tables = []
    day = start.date()
    while day <= (end - timedelta(seconds=1)).date():
        path = base / f"date={day.isoformat()}" / "part.parquet"
        if path.exists():
            tables.append(pq.read_table(path, columns=[
                "start", "open", "high", "low", "close", "buy_volume", "sell_volume"]))  # fmt: skip
        day += timedelta(days=1)
    if not tables:
        return Bars.empty(THIRTY)
    cols: dict[str, list[Any]] = {k: [] for k in tables[0].column_names}
    for table in tables:
        for k in cols:
            cols[k].extend(table[k].to_pylist())
    t = np.asarray([int(x.timestamp()) for x in cols["start"]], dtype=np.int64)
    keep = (t >= int(start.timestamp())) & (t < int(end.timestamp()))
    order = np.argsort(t[keep], kind="stable")

    def arr(name: str) -> np.ndarray:
        return np.asarray(cols[name], dtype=np.float64)[keep][order]

    buy, sell = arr("buy_volume"), arr("sell_volume")
    return Bars(THIRTY, t[keep][order], arr("open"), arr("high"), arr("low"), arr("close"),
                buy + sell, buy, sell)  # fmt: skip


def joined(warm: Bars, recorded: Bars) -> Bars:
    """The research store's bars before the recorder's first candle, then the recorder's."""
    if len(recorded) == 0:
        return warm
    cut = int(np.searchsorted(warm.t, int(recorded.t[0])))
    parts = (warm.slice(0, cut), recorded)
    return Bars(THIRTY, *(np.concatenate([getattr(p, k) for p in parts])
                          for k in ("t", "o", "h", "low", "c", "v", "buy", "sell")))  # fmt: skip


def walls_rows(root: Path, start: datetime, end: datetime) -> list[WallRow]:
    """The recorder's per-minute walls rows of the days in [start, end), oldest first."""
    store = WallStore(root)
    rows: list[WallRow] = []
    day = start.date()
    while day <= (end - timedelta(seconds=1)).date():
        rows.extend(store.read(ASSET, day))
        day += timedelta(days=1)
    return sorted(rows, key=lambda r: r.time)


@dataclass(frozen=True)
class Inputs:
    series: Series
    walls: WallsSource
    dvol_t: np.ndarray
    dvol: np.ndarray
    start: datetime
    end: datetime


def load(
    data_root: Path, store: ResearchStore, dvol_store: ResearchStore, start: datetime,
    end: datetime,
) -> Inputs:  # fmt: skip
    warm = store.load(DERIBIT_PERP, THIRTY, start - WARM, start)
    rec = recorder_bars(data_root, start - WARM, end)
    bars = joined(warm, rec)
    if len(bars) == 0:
        raise ValueError(f"no 30 s bars under {data_root} or {store.root}")
    series = Series.of(bars, np.isfinite(bars.buy))
    walls = HourlyWalls(walls_rows(data_root, start, end), WALLS_MAX_AGE)
    dvol_t, dvol = dvol_store.load_dvol()
    return Inputs(series, walls, dvol_t, dvol, start, end)


# --------------------------------------------------------------------------- the variants


@dataclass(frozen=True)
class Variant:
    name: str
    gate_min_ratio: float = 1.2
    gate: Literal["ratio", "state"] = "ratio"
    """"ratio": the bot's flow gate (`entries.flow_gate`); "state": go only on "for"."""
    exit_against: bool = False
    tape: Literal["dom", "tape"] = "dom"
    """The flow state's input: the recorded rows with the DOM, or the tape alone."""

    @property
    def needs_tape(self) -> bool:
        return self.gate == "state" or self.exit_against


VARIANTS: tuple[Variant, ...] = (
    Variant("L", gate_min_ratio=1.0),
    Variant("L12"),
    Variant("G", gate="state"),
    Variant("X", exit_against=True),
    Variant("GX", gate="state", exit_against=True),
    Variant("G (tape only)", gate="state", tape="tape"),
    Variant("X (tape only)", exit_against=True, tape="tape"),
    Variant("GX (tape only)", gate="state", exit_against=True, tape="tape"),
)


@dataclass(frozen=True)
class AgainstExit:
    """Where X closed a trade: the second the state read "against", its price then, the bar's
    close it was filled at (less a tick), and the open slices it closed."""

    seen: datetime
    seen_price: float | None
    filled: datetime
    fill_price: float
    slices: int


class FlowStateReplay(Replay):
    """The research replay with the gate and the exit of a `Variant`; every other rule is the
    replay's (the bot's). The gate reads the tape at each 30 s close the replay reads the gate
    at; the exit reads every second of the bar."""

    def __init__(
        self,
        inputs: Inputs,
        variant: Variant,
        tape: StateTape | None,
        config: ReplayConfig = LIVE,
    ) -> None:
        if variant.needs_tape and tape is None:
            raise ValueError(f"variant {variant.name} reads the flow state: give a tape")
        super().__init__(inputs.series, inputs.walls, inputs.dvol_t, inputs.dvol,
                         replace(config, name=variant.name), NO_LIMITS)  # fmt: skip
        self.entry_settings = self.entry_settings.model_copy(
            update={"gate_min_ratio": variant.gate_min_ratio}
        )
        self.variant = variant
        self.tape = tape
        self.against: dict[int, AgainstExit] = {}

    def flow(self, k: int, direction: Direction) -> list[Any]:
        if self.variant.gate != "state" or self.tape is None:
            return super().flow(k, direction)
        end = datetime.fromtimestamp(self.t[k] + 30, tz=UTC)
        go = self.tape.code(direction, self.t[k] + 29) == FOR
        buy = 1.0 if (direction == "buy") == go else 0.0
        return [flow_row(end, buy, 1.0 - buy)]  # a row that makes the gate go, or no-go

    def _intrabar(self, op: Any, k: int, now: datetime) -> tuple[bool, bool]:
        stopped, stepped = super()._intrabar(op, k, now)
        if not self.variant.exit_against or self.tape is None or op.size <= EPS:
            return stopped, stepped
        entries_ = op.trade.entries
        # a position whose every slice filled in this bar: only the close's reading is after it
        first = self.t[k] if entries_ and entries_[0].time < now else self.t[k] + 29
        seen = self.tape.first_against(op.trade.direction, first, self.t[k] + 30)
        if seen is None:
            return stopped, stepped
        side = 1 if op.side == "long" else -1
        price = self.c[k] - side * self.cfg.tick
        open_slices = sum(1 for s in op.position.slices if s.size > EPS)
        self._close_all(op, now, price, AGAINST_EXIT)
        op.pb = op.pb_check = op.add = None
        self.against[op.trade.number] = AgainstExit(
            datetime.fromtimestamp(seen + 1, tz=UTC), self.tape.price_at(seen), now, price,
            open_slices,
        )  # fmt: skip
        return stopped, stepped


def run_variant(
    inputs: Inputs, variant: Variant, tape: StateTape | None, config: ReplayConfig = LIVE
) -> tuple[Run, dict[int, AgainstExit]]:
    rep = FlowStateReplay(inputs, variant, tape, config)
    start = first_bar_at(inputs.series, inputs.start)
    end = first_bar_at(inputs.series, inputs.end)
    return rep.run(start, end), rep.against


# --------------------------------------------------------------------------- the figures


@dataclass(frozen=True)
class Figures:
    n: int
    slices: float  # mean slices entered per trade
    at5: float  # share of trades with 5 slices or more
    bp: float  # mean bp per trade, net of fees
    net_btc: float
    win: float
    payoff: float
    dd_b: float  # max drawdown of the cumulative P&L, in B (each trade over its day's B)


def filled(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in trades if t.entries]


def payoff(trades: Sequence[ReplayTrade]) -> float:
    wins = [t.bp for t in trades if t.pnl_btc > 0]
    losses = [t.bp for t in trades if t.pnl_btc <= 0]
    if not wins or not losses or statistics.fmean(losses) >= 0:
        return math.nan
    return statistics.fmean(wins) / -statistics.fmean(losses)


def max_drawdown(values: Sequence[float]) -> float:
    """The largest fall of the running sum from its running peak (the peak starts at 0)."""
    peak = total = worst = 0.0
    for v in values:
        total += v
        peak = max(peak, total)
        worst = max(worst, peak - total)
    return worst


def figures(trades: Sequence[ReplayTrade], b_btc: Callable[[ReplayTrade], float]) -> Figures:
    ts = filled(trades)
    if not ts:
        return Figures(0, math.nan, math.nan, math.nan, 0.0, math.nan, math.nan, 0.0)
    order = sorted(ts, key=lambda t: t.closed_at or t.entry_time)
    in_b = [t.pnl_btc / b_btc(t) if b_btc(t) > 0 else 0.0 for t in order]
    return Figures(
        n=len(ts),
        slices=statistics.fmean(len(t.entries) for t in ts),
        at5=sum(1 for t in ts if len(t.entries) >= 5) / len(ts),
        bp=statistics.fmean(t.bp for t in ts),
        net_btc=sum(t.pnl_btc for t in ts),
        win=sum(1 for t in ts if t.pnl_btc > 0) / len(ts),
        payoff=payoff(ts),
        dd_b=max_drawdown(in_b),
    )


def day_b(run: Run) -> Callable[[ReplayTrade], float]:
    """Each trade's B in BTC: its entry day's book."""
    books = {d.day: d.b_btc for d in run.days}

    def at(t: ReplayTrade) -> float:
        return books.get(int(t.entry_time.timestamp()) // 86400, 0.0)

    return at


def in_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in filled(trades) if t.entry_time.date() < OOS_FROM]


def out_of_sample(trades: Sequence[ReplayTrade]) -> list[ReplayTrade]:
    return [t for t in filled(trades) if t.entry_time.date() >= OOS_FROM]


def by_session(trades: Sequence[ReplayTrade]) -> dict[str, list[ReplayTrade]]:
    out: dict[str, list[ReplayTrade]] = {}
    for t in filled(trades):
        out.setdefault(session(t.entry_time), []).append(t)
    return out


def _f(x: float, d: int = 1) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:+.{d}f}" if d else f"{x:.0f}"


def table_row(name: str, f: Figures) -> str:
    if f.n == 0:
        return f"| {name} | 0 | | | | | | | |"
    pay = "n/a" if not math.isfinite(f.payoff) else f"{f.payoff:.2f}"
    return (
        f"| {name} | {f.n} | {f.slices:.2f} | {f.at5:.0%} | {_f(f.bp)} | {f.net_btc:+.5f} | "
        f"{f.win:.0%} | {pay} | {f.dd_b:.3f} |"
    )


HEAD = [
    "| Variant | Trades | Slices/trade | At 5 slices | bp/trade (net) | Net BTC | Win | Payoff "
    "| Max DD (B) |",
    "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
]


def session_row(name: str, trades: Sequence[ReplayTrade]) -> str:
    cells = []
    groups = by_session(trades)
    for s in ("Asia 00-08", "Europe 08-13", "US 13-21", "late US 21-24"):
        ts = groups.get(s, [])
        if not ts:
            cells.append("0")
            continue
        bp = statistics.fmean(t.bp for t in ts)
        cells.append(f"{len(ts)} / {bp:+.1f} / {sum(t.pnl_btc for t in ts):+.5f}")
    return f"| {name} | " + " | ".join(cells) + " |"


SESSION_HEAD = [
    "| Variant (n / bp per trade / net BTC) | Asia 00-08 | Europe 08-13 | US 13-21 | "
    "late US 21-24 |",
    "|---|---|---|---|---|",
]


@dataclass
class Result:
    variant: Variant
    run: Run
    against: dict[int, AgainstExit] = field(default_factory=dict)

    @property
    def trades(self) -> list[ReplayTrade]:
        return filled(self.run.trades)


def lag_bp(result: Result) -> float | None:
    """X's lag: the mean bp, in the trade's favour, from the price when the state read
    "against" to the close it was filled at (negative: the lag cost)."""
    out = []
    by_number = {t.number: t for t in result.trades}
    for number, x in result.against.items():
        t = by_number.get(number)
        if t is None or x.seen_price is None:
            continue
        out.append(t.side * (x.fill_price - x.seen_price) / x.seen_price * 1e4)
    return statistics.fmean(out) if out else None


def render(results: Sequence[Result], tapes: dict[str, StateTape], start: datetime,
           end: datetime) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """The report's results block (markdown) and its sidecar."""
    lines = [
        f"Window {start:%Y-%m-%d %H:%M} -> {end:%Y-%m-%d %H:%M} UTC; out of sample from "
        f"{OOS_FROM} (UTC day of the first fill). Net of fees, C3-C5 out of the way.",
        "",
    ]
    sidecar: dict[str, Any] = {"window": [start.isoformat(), end.isoformat()],
                               "oos_from": OOS_FROM.isoformat(), "variants": {}}  # fmt: skip
    for title, pick in (("All", filled), ("In sample", in_sample),
                        ("Out of sample", out_of_sample)):  # fmt: skip
        lines += [f"### {title}", "", *HEAD]
        for r in results:
            f = figures(pick(r.run.trades), day_b(r.run))
            lines.append(table_row(r.variant.name, f))
            sidecar["variants"].setdefault(r.variant.name, {})[title] = f.__dict__
        lines.append("")
    lines += ["### By session (all days; UTC hours, the entry's)", "", *SESSION_HEAD]
    lines += [session_row(r.variant.name, r.trades) for r in results]
    lines += ["", '### X: the exits on a confirmed "against"', ""]
    for r in results:
        if not r.variant.exit_against:
            continue
        lag = lag_bp(r)
        by_number = {t.number: t for t in r.trades}
        exits = [by_number[n] for n in r.against if n in by_number]
        wins = sum(1 for t in exits if t.pnl_btc > 0)
        lines.append(
            f"- {r.variant.name}: {len(exits)} trades closed by it ({wins} with a net gain); "
            f"lag from the reading to the 30 s close: "
            f"{'n/a' if lag is None else f'{lag:+.1f} bp in the trade favour'}"
        )
        sidecar["variants"][r.variant.name]["against_exits"] = len(exits)
        sidecar["variants"][r.variant.name]["lag_bp"] = lag
    lines += ["", "### The flow state's seconds (share of the seconds with a reading)", "",
              "| Tape | Direction | for | neutral | turning | against | missing |",
              "|---|---|---:|---:|---:|---:|---:|"]  # fmt: skip
    for name, tape in tapes.items():
        for d in ("buy", "sell"):
            s = tape.share(d)
            lines.append(f"| {name} | {d} | " + " | ".join(
                f"{s[k]:.1%}" for k in (*STATES, "missing")) + " |")  # fmt: skip
            sidecar.setdefault("tape_share", {}).setdefault(name, {})[d] = s
    return "\n".join(lines), sidecar


# --------------------------------------------------------------------------- the 27/12 trades


@dataclass(frozen=True)
class SliceWhatIf:
    label: str
    time: datetime
    price: float
    usd: float
    ratio: float | None  # our decayed aggression over theirs at the fill (1 s rows)
    state: str | None  # the confirmed flow state at the fill


@dataclass(frozen=True)
class TradeWhatIf:
    trade: str
    direction: Direction
    slices: tuple[SliceWhatIf, ...]
    exit_time: datetime
    exit_price: float
    against_at: datetime | None
    """The first confirmed, non-spike "against" after the first fill and before the close."""
    against_price: float | None
    pnl_btc: dict[str, float | None]
    """Per variant: the P&L of the slices it would have kept, net of taker fees both ways."""
    kept: dict[str, int]


def _pnl(direction: Direction, legs: Sequence[tuple[float, float]], exit_price: float,
         fee: float = TAKER_FEE) -> float:  # fmt: skip
    """Inverse perpetual: each (usd, entry) leg closed at `exit_price`, taker fees both ways."""
    sign = 1 if direction == "buy" else -1
    return sum(sign * usd * (1 / entry - 1 / exit_price) - fee * usd / entry
               - fee * usd / exit_price for usd, entry in legs)  # fmt: skip


def gate_ratio(seconds: Sequence[Second], direction: Direction, now: datetime) -> float | None:
    """The live gate's ours / theirs at `now` from the 1 s rows before it (the bot reads its
    flow rows every second); None with no flow."""
    rows = [flow_row(s.end, s.buy_usd, s.sell_usd) for s in seconds
            if s.known and now - timedelta(seconds=150) < s.end <= now]  # fmt: skip
    if not rows:
        return None
    gate = entries.flow_gate(rows, direction, now, entries.DEFAULT_SETTINGS)
    if gate.theirs <= EPS:
        return math.inf
    return gate.ours / gate.theirs


def live_whatif(review: TradeReview, seconds: Sequence[Second],
                settings: FlowStateSettings = DEFAULT_FLOW_STATE) -> TradeWhatIf:  # fmt: skip
    """What each variant would have done to a live trade's own fills: L kept them all; L12 the
    ones its 1.2 gate passes at the fill; G those the state read "for" at; X closes those filled
    by the first confirmed "against" at that second's price less a tick; GX both. The exit is
    the trade's own (its stop) for the slices not closed by X. A slice a variant drops is simply
    not there: the path after it is the live one (an approximation, said in the report)."""
    if review.side is None or review.closed_at is None:
        raise ValueError(f"trade {review.trade_id}: no side or no close in the journal")
    direction: Direction = review.side
    fills = [e for e in review.events if e.kind == "entry" and e.price is not None]
    exits_ = [e for e in review.events if e.kind == "exit" and e.price is not None]
    if not fills or not exits_:
        raise ValueError(f"trade {review.trade_id}: no entry or no exit fill")
    t0 = int(min(s.time for s in seconds).timestamp())
    n = int(max(s.time for s in seconds).timestamp()) - t0 + 1
    tape = tape_of(seconds, t0, n, settings)

    def state_at(t: datetime) -> str | None:
        code = tape.code(direction, int(t.timestamp()) - 1)  # the last second ended by t
        return None if code == NONE else STATES[code]

    slices = tuple(
        SliceWhatIf(e.label, e.time, float(e.price or 0.0), float(e.amount or 0.0),
                    gate_ratio(seconds, direction, e.time), state_at(e.time))
        for e in fills
    )  # fmt: skip
    exit_price = sum(float(e.price or 0.0) * float(e.amount or 0.0) for e in exits_) / max(
        sum(float(e.amount or 0.0) for e in exits_), EPS
    )
    exit_time = exits_[-1].time
    seen = tape.first_against(direction, int(fills[0].time.timestamp()),
                              int(review.closed_at.timestamp()))  # fmt: skip
    against_at = None if seen is None else datetime.fromtimestamp(seen + 1, tz=UTC)
    seen_price = None if seen is None else tape.price_at(seen)
    side = 1 if direction == "buy" else -1
    keep: dict[str, Callable[[SliceWhatIf], bool]] = {
        "L": lambda s: True,
        "L12": lambda s: s.ratio is None or s.ratio >= 1.2,
        "G": lambda s: s.state == "for",
    }
    pnl: dict[str, float | None] = {}
    kept: dict[str, int] = {}
    for name, ok in (*keep.items(), ("X", keep["L12"]), ("GX", keep["G"])):
        legs = [s for s in slices if ok(s)]
        if name in ("X", "GX") and against_at is not None and seen_price is not None:
            legs = [s for s in legs if s.time < against_at]
            price = seen_price - side * TICK
        else:
            price = exit_price
        kept[name] = len(legs)
        pnl[name] = _pnl(direction, [(s.usd, s.price) for s in legs], price) if legs else 0.0
    return TradeWhatIf(review.trade_id, direction, slices, exit_time, exit_price, against_at,
                       seen_price, pnl, kept)  # fmt: skip


def whatif_lines(w: TradeWhatIf, brt: Callable[[datetime], str]) -> list[str]:
    lines = [f"**Trade {w.trade}** ({'short' if w.direction == 'sell' else 'long'}): exit "
             f"{w.exit_price:,.1f} at {brt(w.exit_time)} BRT; first confirmed \"against\" after "
             f"the first fill: " + (f"{brt(w.against_at)} BRT at {w.against_price:,.1f}"
                                    if w.against_at and w.against_price else "none"), "",
             "| Slice | Fill (BRT) | Price | Gate ours/theirs (1 s rows) | Flow state then |",
             "|---|---|---:|---:|---|"]  # fmt: skip
    for s in w.slices:
        ratio = "n/a" if s.ratio is None else "inf" if math.isinf(s.ratio) else f"{s.ratio:.2f}"
        lines.append(f"| {s.label} | {brt(s.time)} | {s.price:,.1f} | {ratio} | "
                     f"{s.state or 'no reading'} |")  # fmt: skip
    lines += ["", "| Variant | Slices kept | Net BTC |", "|---|---:|---:|"]
    for name, v in w.pnl_btc.items():
        lines.append(f"| {name} | {w.kept[name]} | {'n/a' if v is None else f'{v:+.5f}'} |")
    return lines


def write_sidecar(path: Path, sidecar: dict[str, Any]) -> None:
    def clean(x: Any) -> Any:
        if isinstance(x, float) and not math.isfinite(x):
            return None
        if isinstance(x, dict):
            return {k: clean(v) for k, v in x.items()}
        if isinstance(x, list | tuple):
            return [clean(v) for v in x]
        return x

    path.write_text(json.dumps(clean(sidecar), indent=2) + "\n")


# --------------------------------------------------------------------------- the command


Brt = Callable[[datetime], str]


def tapes_for(
    data_root: Path, start: datetime, end: datetime, cache: Path | None = None
) -> dict[str, StateTape]:
    """The two tapes (with the DOM, the tape alone) over [start - 2 min, end), cached as .npz
    files under `cache` when given (a tape is a pure function of the copy and the settings)."""
    a = start - timedelta(minutes=2)
    t0, n = int(a.timestamp()), int((end - a).total_seconds())
    out: dict[str, StateTape] = {}
    for name, dom in (("dom", True), ("tape", False)):
        path = None if cache is None else cache / f"tape-{name}-{t0}-{n}.npz"
        if path is not None and path.exists():
            out[name] = StateTape.load(path)
            continue
        out[name] = tape_of(recorded_seconds(data_root, a, end, dom=dom), t0, n)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            out[name].save(path)
    return out


def study(
    inputs: Inputs,
    tapes: dict[str, StateTape],
    variants: Sequence[Variant] = VARIANTS,
    progress: Callable[[str], None] | None = None,
) -> list[Result]:
    results = []
    for v in variants:
        if progress is not None:
            progress(f"replaying {v.name}")
        run_, against = run_variant(inputs, v, tapes.get(v.tape) if v.needs_tape else None)
        results.append(Result(v, run_, against))
    return results


def live_trades(
    trades: Sequence[str],
    review: Callable[[str], TradeReview],
    seconds: Callable[[datetime, datetime], Sequence[Second]],
    brt: Brt,
) -> tuple[list[str], dict[str, Any]]:
    """The what-if of each live trade (its review and its window's seconds from the callers:
    the monitor and the public trades in the command, fakes in the tests)."""
    lines: list[str] = []
    side: dict[str, Any] = {}
    for trade in trades:
        r = review(trade)
        start = r.decided_at or r.first_fill or r.closed_at
        if start is None or r.closed_at is None:
            lines += [f"**Trade {trade}**: not found closed in the journal", ""]
            continue
        secs = seconds(start - timedelta(minutes=3), r.closed_at + timedelta(seconds=30))
        w = live_whatif(r, secs)
        lines += [*whatif_lines(w, brt), ""]
        seen = None if w.against_at is None else w.against_at.isoformat()
        side[trade] = {"pnl_btc": w.pnl_btc, "kept": w.kept, "against_at": seen}
    return lines, side
