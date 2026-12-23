"""#249: stable rank-1 walls. The candidates of `data/stable_walls.py` replayed on the recorded
live walls and on walls rebuilt from the copied chains, against today's rule.

**Two samples.**
- *Recorded:* the live recorder's minute rows (`/app/data/walls/BTC/<day>.parquet`, copied out of
  the container read-only by the owner, `--live-walls`). Only the top three walls a side are on
  file, with their GEX and OI, so a candidate chooses among those three; the OI floor's share is
  of the three's OI (an upper bound of the share of the side's whole 0DTE OI, so it drops fewer
  strikes than on the whole chain). The replay trades these rows (fresh up to 2 minutes, the live
  limit) on the live perpetual's 30 s candles (`--live-candles`), the research store's perpetual
  before them for the indicators' warm-up.
- *Rebuilt:* each minute, the walls recomputed from the last hourly snapshot's 0DTE chain (#198,
  `walls_history.Chain`) at the price of the minute (the 30 s close + the basis at the snapshot):
  every strike is a candidate, and the OI floor is of the side's whole 0DTE OI. The rebuilt
  chains never hold the expiry of their own day, so the roll is at 00:00 UTC there, not 08:00,
  and a new snapshot each hour moves the open interest at once.

**Per candidate**, by type of day (`wall_range.day_type`: quiet = weekend or holiday, normal,
high = Friday, month-end, monthly expiry):
- switches per day (per 1,440 minutes observed) and the A → B → A share (a switch whose next
  switch goes back to the previous holder);
- the median life of a wall (minutes from one switch to the next, a gap or a roll);
- the lag: after a *real, lasting change* (today's rule switches to a strike that then leads for
  at least `LASTING` minutes, not at a roll), the minutes until the candidate holds that strike
  (0 when it already does); not followed within the lasting run = missed;
- the playbook replay (`playbook_replay`, C3-C5 out of the way: the per-trade edge) with the
  candidate's wall as rank 1 (ranks 2-3: today's others, in their order): net bp a trade and the
  look-to decisions.

**Load:** the live bot runs on this machine. One process; the study stops (exit 3) when the
1-minute load average passes `MAX_LOAD` between candidates. Each replay result is kept on disk
(`ReplayCache`), so running the same command again goes on where it stopped.
"""

import bisect
import json
import logging
import math
import os
import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.gex import strike_gex
from agentic_daytrade_lab.data.stable_walls import (
    TODAY,
    Candidate,
    StableRanker,
    StableRule,
    candidates_of,
    stable_ranked,
)
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE, day_type
from agentic_daytrade_lab.data.walls import WallRow, to_option_rows
from agentic_daytrade_lab.data.zero_dte import parse_book_summary
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import walls_history
from agentic_daytrade_lab.research.playbook_replay import (
    Replay,
    RepricedWalls,
    Run,
    Series,
    build_series,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import (
    BINANCE_SPOT,
    DERIBIT_PERP,
    Bars,
    ResearchStore,
    finding,
)
from agentic_daytrade_lab.research.walls_history import Chain, reprice, shifted

log = logging.getLogger(__name__)

MINUTE = timedelta(minutes=1)
THIRTY = timedelta(seconds=30)
DAY = 86400
LASTING = 30
"""A real change: today's leader stays the new strike for at least this many minutes."""
GAP = timedelta(minutes=5)
LIVE_MAX_AGE = timedelta(minutes=2)
MAX_LOAD = 10.0
WARM_DAYS = 3
DAY_TYPES = ("quiet", "normal", "high")
SIDECAR = "stable-walls.json"

CANDIDATES: tuple[StableRule, ...] = (
    TODAY,
    StableRule("hysteresis 10 %", hysteresis_pct=10),
    StableRule("hysteresis 20 %", hysteresis_pct=20),
    StableRule("hysteresis 30 %", hysteresis_pct=30),
    StableRule("held 3 min", min_hold_min=3),
    StableRule("held 5 min", min_hold_min=5),
    StableRule("held 10 min", min_hold_min=10),
    StableRule("EMA 5 min", ema_min=5),
    StableRule("EMA 15 min", ema_min=15),
    StableRule("EMA 30 min", ema_min=30),
    StableRule("OI floor 3 %", oi_floor_pct=3),
    StableRule("OI floor 5 %", oi_floor_pct=5),
    StableRule("OI floor 10 %", oi_floor_pct=10),
    StableRule("OI ranking", rank_by="oi"),
    StableRule("hyst 10 % + held 3", hysteresis_pct=10, min_hold_min=3),
    StableRule("hyst 20 % + held 5", hysteresis_pct=20, min_hold_min=5),
    StableRule("EMA 5 + hyst 10 %", ema_min=5, hysteresis_pct=10),
    StableRule("EMA 15 + held 3", ema_min=15, min_hold_min=3),
    StableRule("hyst 20 % + held 5 + OI 5 %", hysteresis_pct=20, min_hold_min=5, oi_floor_pct=5),
    StableRule("buffer 0.1 %", cross_buffer_pct=0.1),
    StableRule("buffer 0.25 %", cross_buffer_pct=0.25),
    StableRule("buffer 0.25 % + hyst 20 %", cross_buffer_pct=0.25, hysteresis_pct=20),
    StableRule("buffer 0.25 % + held 3", cross_buffer_pct=0.25, min_hold_min=3),
    StableRule(
        "buffer 0.25 % + hyst 10 % + held 3",
        cross_buffer_pct=0.25,
        hysteresis_pct=10,
        min_hold_min=3,
    ),
    StableRule(
        "buffer 0.25 % + hyst 20 % + held 5",
        cross_buffer_pct=0.25,
        hysteresis_pct=20,
        min_hold_min=5,
    ),
)


class TooBusy(RuntimeError):
    """The machine's load passed `MAX_LOAD`: the study stops rather than slow the live bot."""


def check_load(limit: float = MAX_LOAD) -> None:
    load = os.getloadavg()[0]
    if load > limit:
        raise TooBusy(f"load average {load:.1f} > {limit:.0f}: stopped (the live bot runs here)")


# --------------------------------------------------------------------------- observations


@dataclass(frozen=True)
class Minute:
    """One minute's candidates per side (only the strikes on their side of the price)."""

    time: datetime
    expiry: datetime | None
    day_type: str
    call: tuple[Candidate, ...]
    put: tuple[Candidate, ...]
    call_oi: float | None = None  # the side's whole 0DTE OI; None: not known (recorded rows)
    put_oi: float | None = None
    spot: float | None = None  # the price the sides are read at (the crossing buffer)


def kind_of(t: datetime) -> str:
    return day_type(t.astimezone(UTC).date(), DEFAULT_RANGE_RULE.holidays)


def recorded_minutes(rows: Sequence[WallRow]) -> list[Minute]:
    """The recorded rows as observations: the top three walls a side are the candidates."""
    return [
        Minute(
            r.time,
            r.expiry,
            r.day_type or kind_of(r.time),
            tuple(candidates_of(r.call_walls)),
            tuple(candidates_of(r.put_walls)),
            spot=r.spot,
        )
        for r in sorted(rows, key=lambda r: r.time)
        if r.reason is None
    ]


def chain_minute(chain: Chain, now: datetime, underlying: float) -> Minute | None:
    """Every strike of `chain` at `underlying` and `now` as a candidate of both sides (the
    ranker keeps each side's own, with the spot)."""
    payload = {"result": [{**r, "underlying_price": underlying} for r in chain.rows]}
    try:
        expiry, spot, rows = parse_book_summary(payload, now)
    except ValueError:
        return None
    strikes = strike_gex(to_option_rows(rows), now)
    return Minute(
        now,
        expiry,
        kind_of(now),
        tuple(Candidate(s.strike, s.gex_call, s.call_oi) for s in strikes),
        tuple(Candidate(s.strike, s.gex_put, s.put_oi) for s in strikes),
        call_oi=sum(s.call_oi for s in strikes),
        put_oi=sum(s.put_oi for s in strikes),
        spot=spot,
    )


def rebuilt_minutes(
    chains: Sequence[Chain], series: Series, first: date, last: date
) -> list[Minute]:
    """Each minute of [first, last]: the last snapshot's chain at the 30 s close ending on the
    minute + the snapshot's basis (`RepricedWalls`' rule; nothing after the minute is read)."""
    basis_of = RepricedWalls(chains, series, set(), ps.MAX_AGE)
    times = [c.time for c in basis_of.chains]
    ends = series.bars.t + series.bars.seconds
    lo, hi = _midnight(first).timestamp(), (_midnight(last) + timedelta(days=1)).timestamp()
    out: list[Minute] = []
    for j in np.flatnonzero((ends % 60 == 0) & (ends > lo) & (ends <= hi)):
        now = datetime.fromtimestamp(int(ends[j]), UTC)
        i = bisect.bisect_right(times, now) - 1
        if i < 0 or now - times[i] > ps.MAX_AGE:
            continue
        chain = basis_of.chains[i]
        basis = basis_of.basis(chain)
        if basis is None:
            continue
        m = chain_minute(chain, now, float(series.bars.c[j]) + basis)
        if m is not None:
            out.append(m)
    return out


# --------------------------------------------------------------------------- the holders


@dataclass(frozen=True)
class Holders:
    """A candidate's rank-1 strike per minute and side, keyed by the minute's time."""

    rule: StableRule
    times: tuple[datetime, ...]
    call: tuple[float | None, ...]
    put: tuple[float | None, ...]
    by_time: dict[datetime, tuple[float | None, float | None]] = field(compare=False)


def holders(minutes: Sequence[Minute], rule: StableRule) -> Holders:
    calls, puts = StableRanker(rule, "call"), StableRanker(rule, "put")
    c_out: list[float | None] = []
    p_out: list[float | None] = []
    for m in minutes:
        c_out.append(calls.update(m.time, m.expiry, m.call, m.call_oi, m.spot))
        p_out.append(puts.update(m.time, m.expiry, m.put, m.put_oi, m.spot))
    times = tuple(m.time for m in minutes)
    return Holders(
        rule, times, tuple(c_out), tuple(p_out), dict(zip(times, zip(c_out, p_out, strict=True),
                                                          strict=True))
    )  # fmt: skip


# --------------------------------------------------------------------------- the metrics


@dataclass
class Flap:
    minutes: int = 0
    switches: int = 0
    pairs: int = 0  # switches with a next switch
    back: int = 0  # ... that went back to the previous holder (A → B → A)
    lives: list[int] = field(default_factory=list)
    lags: list[int] = field(default_factory=list)
    missed: int = 0

    def add(self, other: "Flap") -> None:
        self.minutes += other.minutes
        self.switches += other.switches
        self.pairs += other.pairs
        self.back += other.back
        self.lives += other.lives
        self.lags += other.lags
        self.missed += other.missed

    @property
    def per_day(self) -> float:
        return self.switches / self.minutes * 1440 if self.minutes else math.nan

    @property
    def aba(self) -> float:
        return self.back / self.pairs if self.pairs else math.nan

    @property
    def life(self) -> float:
        return float(statistics.median(self.lives)) if self.lives else math.nan

    @property
    def lag(self) -> float:
        return float(statistics.median(self.lags)) if self.lags else math.nan

    @property
    def lag_p90(self) -> float:
        if not self.lags:
            return math.nan
        return float(np.percentile(self.lags, 90))

    @property
    def missed_share(self) -> float:
        n = len(self.lags) + self.missed
        return self.missed / n if n else math.nan


def segments(minutes: Sequence[Minute]) -> list[tuple[int, int]]:
    """[a, b) index runs with no gap over `GAP` and one expiry: a roll or a gap ends a run."""
    out = []
    a = 0
    for i in range(1, len(minutes) + 1):
        if (
            i == len(minutes)
            or minutes[i].time - minutes[i - 1].time > GAP
            or minutes[i].expiry != minutes[i - 1].expiry
        ):
            out.append((a, i))
            a = i
    return out


def flaps(
    minutes: Sequence[Minute],
    held: Sequence[float | None],
    raw: Sequence[float | None],
    keep: Callable[[Minute], bool],
) -> Flap:
    """The flapping of one side's `held` series (and its lag behind `raw`, today's leader),
    counted on the minutes `keep` accepts (a switch, a life or a lag belongs to its minute)."""
    out = Flap(minutes=sum(1 for m in minutes if keep(m)))
    for a, b in segments(minutes):
        switches: list[tuple[int, float, float]] = []  # (index, from, to)
        start = a
        for i in range(a + 1, b):
            prev, cur = held[i - 1], held[i]
            if cur != prev:
                if prev is not None and keep(minutes[start]):
                    out.lives.append(i - start)
                start = i
                if prev is not None and cur is not None:
                    switches.append((i, prev, cur))
        if held[b - 1] is not None and keep(minutes[start]):
            out.lives.append(b - start)  # the last wall of the run, to the gap or the roll
        for n, (i, frm, _to) in enumerate(switches):
            if not keep(minutes[i]):
                continue
            out.switches += 1
            if n + 1 < len(switches):
                out.pairs += 1
                out.back += switches[n + 1][2] == frm
        _lags(minutes, held, raw, a, b, keep, out)
    return out


def _lags(
    minutes: Sequence[Minute],
    held: Sequence[float | None],
    raw: Sequence[float | None],
    a: int,
    b: int,
    keep: Callable[[Minute], bool],
    out: Flap,
) -> None:
    i = a + 1
    while i < b:
        new = raw[i]
        if new is None or new == raw[i - 1] or raw[i - 1] is None:
            i += 1
            continue
        end = i
        while end < b and raw[end] == new:
            end += 1
        if end - i >= LASTING and keep(minutes[i]):
            k = next((j for j in range(i, end) if held[j] == new), None)
            if k is None:
                out.missed += 1
            else:
                out.lags.append(k - i)
        i = end if end - i >= LASTING else i + 1


@dataclass(frozen=True)
class SideFlaps:
    call: Flap
    put: Flap

    @property
    def both(self) -> Flap:
        f = Flap()
        f.add(self.call)
        f.add(self.put)
        f.minutes = self.call.minutes  # switches per day are per side: (call + put) / 2 below
        return f


def flap_table(minutes: Sequence[Minute], held: Holders, raw: Holders) -> dict[str, SideFlaps]:
    """Per day type and for all days."""
    out = {}
    for kind in (*DAY_TYPES, "all"):

        def keep(m: Minute, kind: str = kind) -> bool:
            return kind == "all" or m.day_type == kind

        out[kind] = SideFlaps(
            flaps(minutes, held.call, raw.call, keep), flaps(minutes, held.put, raw.put, keep)
        )
    return out


def causes(minutes: Sequence[Minute], held: Sequence[float | None], side: str) -> dict[str, int]:
    """Why today's rank 1 switched: the price crossed the old wall (it is not on its side any
    more), a GEX swap (the old wall is still a candidate on its side, another one leads), or the
    old wall fell out of the candidates (out of the recorded top three, or no GEX left)."""
    out = {"price crossed the wall": 0, "GEX swap": 0, "fell out of the candidates": 0}
    for a, b in segments(minutes):
        for i in range(a + 1, b):
            old, new = held[i - 1], held[i]
            if old is None or new is None or old == new:
                continue
            m = minutes[i]
            spot = m.spot
            crossed = spot is not None and (old <= spot if side == "call" else old >= spot)
            listed = any(c.strike == old for c in (m.call if side == "call" else m.put))
            key = (
                "price crossed the wall"
                if crossed
                else ("GEX swap" if listed else "fell out of the candidates")
            )
            out[key] += 1
    return out


# --------------------------------------------------------------------------- the replay


def with_holders(
    row: WallRow, call: float | None, put: float | None, minute: Minute | None
) -> WallRow:
    """The row with the candidate's holders as rank 1 (today's others after them)."""
    if row.reason is not None:
        return row
    cc = minute.call if minute else ()
    pc = minute.put if minute else ()
    call_walls = (
        stable_ranked(row.call_walls, call, cc, row.width_pct("call"))
        if call is not None
        else row.call_walls
    )
    put_walls = (
        stable_ranked(row.put_walls, put, pc, row.width_pct("put"))
        if put is not None
        else row.put_walls
    )
    top_c = call_walls[0] if call_walls else None
    top_p = put_walls[0] if put_walls else None
    return replace(
        row,
        call_walls=call_walls,
        put_walls=put_walls,
        call_wall=top_c.strike if top_c else row.call_wall,
        call_low=top_c.low if top_c else row.call_low,
        call_high=top_c.high if top_c else row.call_high,
        put_wall=top_p.strike if top_p else row.put_wall,
        put_low=top_p.low if top_p else row.put_low,
        put_high=top_p.high if top_p else row.put_high,
    )


class RecordedWalls:
    """The recorded minute rows (the live `walls_at` rule: the newest row stamped by `now`, fresh
    up to 2 minutes), with the candidate's holders as rank 1."""

    name = "recorded minute rows"

    def __init__(self, rows: Sequence[WallRow], held: Holders, minutes: Sequence[Minute]):
        self.rows = sorted(rows, key=lambda r: r.time)
        self.times = [r.time for r in self.rows]
        self.held = held
        self.minute = {m.time: m for m in minutes}
        self.cache: dict[int, WallRow] = {}

    def reset(self) -> None:
        return None

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        i = bisect.bisect_right(self.times, now) - 1
        if i < 0:
            return None, False
        if i not in self.cache:
            r = self.rows[i]
            c, p = self.held.by_time.get(r.time, (None, None))
            self.cache[i] = with_holders(r, c, p, self.minute.get(r.time))
        r = self.cache[i]
        return r, r.reason is None and now - r.time <= LIVE_MAX_AGE


class StableRepriced(RepricedWalls):
    """`RepricedWalls` (at each 5-minute close, the last snapshot's chain at the close + basis)
    with the candidate's holders of that minute as rank 1, before the move to spot terms."""

    def __init__(
        self,
        chains: Sequence[Chain],
        series: Series,
        spot_days: set[int],
        held: Holders,
        minutes: Sequence[Minute],
    ) -> None:
        super().__init__(chains, series, spot_days, ps.MAX_AGE)
        self.held = held
        self.minute = {m.time: m for m in minutes}
        self.name = f"repriced, {held.rule.name}"

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        if not five and self.at_k >= 0:
            return self.current
        self.at_k = k
        i = bisect.bisect_right(self.times, now) - 1
        chain = self.chains[i] if i >= 0 else None
        basis = self.basis(chain) if chain is not None else None
        if chain is None or basis is None:
            self.current = (None, False)
            return self.current
        row = reprice(chain, now, close + basis)
        c, p = self.held.by_time.get(now, (None, None))
        row = with_holders(row, c, p, self.minute.get(now))
        if (int(now.timestamp()) - 1) // DAY in self.spot_days:
            row = shifted(row, -basis)
        self.current = (row, row.reason is None and now - chain.time <= self.max_age)
        return self.current


@dataclass(frozen=True)
class ReplayResult:
    n: int
    bp: float
    decisions: int
    by_kind: dict[str, tuple[int, float, int]]  # day type -> (trades, bp, decisions)


def replay_result(run: Run) -> ReplayResult:
    trades = run.filled
    by_kind: dict[str, tuple[int, float, int]] = {}
    for kind in DAY_TYPES:
        ts = [t for t in trades if kind_of(t.entry_time) == kind]
        ds = [d for d in run.decisions if kind_of(d.time) == kind]
        by_kind[kind] = (len(ts), _mean(t.bp for t in ts), len(ds))
    return ReplayResult(len(trades), _mean(t.bp for t in trades), len(run.decisions), by_kind)


def _mean(xs: Iterable[float]) -> float:
    v = [x for x in xs if math.isfinite(x)]
    return statistics.fmean(v) if v else math.nan


# --------------------------------------------------------------------------- inputs


def read_live_walls(directory: Path) -> list[WallRow]:
    rows: list[WallRow] = []
    for path in sorted(directory.glob("*.parquet")):
        rows += [WallRow.from_dict(r) for r in pq.read_table(path).to_pylist()]
    return sorted(rows, key=lambda r: r.time)


def read_live_candles(directory: Path) -> Bars:
    """The live recorder's 30 s perpetual candles (`.../instrument=BTC-PERPETUAL/date=*/`)."""
    parts = sorted(directory.glob("**/date=*/part.parquet"))
    cols: dict[str, list[np.ndarray]] = {k: [] for k in ("t", "o", "h", "l", "c", "b", "s")}
    for path in parts:
        t = pq.read_table(path)
        cols["t"].append(t["start"].cast("int64").to_numpy() // 1000)
        for key, name in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"),
                          ("b", "buy_volume"), ("s", "sell_volume")):  # fmt: skip
            cols[key].append(np.asarray(t[name].to_numpy(), dtype=np.float64))
    if not parts:
        return Bars.empty(THIRTY)
    cat = {k: np.concatenate(v) for k, v in cols.items()}
    order = np.argsort(cat["t"], kind="stable")
    cat = {k: v[order] for k, v in cat.items()}
    return Bars(THIRTY, cat["t"].astype(np.int64), cat["o"], cat["h"], cat["l"], cat["c"],
                cat["b"] + cat["s"], cat["b"], cat["s"])  # fmt: skip


def joined(before: Bars, live: Bars) -> Bars:
    """The research store's bars before the live candles start, then the live candles."""
    if len(live) == 0:
        return before
    k = int(np.searchsorted(before.t, live.t[0]))
    head = before.slice(0, k)
    return Bars(
        THIRTY,
        np.concatenate([head.t, live.t]),
        np.concatenate([head.o, live.o]),
        np.concatenate([head.h, live.h]),
        np.concatenate([head.low, live.low]),
        np.concatenate([head.c, live.c]),
        np.concatenate([head.v, live.v]),
        np.concatenate([head.buy, live.buy]),
        np.concatenate([head.sell, live.sell]),
    )


def carried_dvol(dvol_t: np.ndarray, dvol: np.ndarray, until: datetime) -> tuple[Any, Any]:
    """The DVOL with its last hour carried to `until` (B only sizes the trades; bp a trade does
    not depend on it). Stated in the report when used."""
    if len(dvol_t) == 0:
        return dvol_t, dvol
    last = int(dvol_t[-1])
    extra = np.arange(last + 3600, int(until.timestamp()) + 3600, 3600, dtype=np.int64)
    return np.concatenate([dvol_t, extra]), np.concatenate([dvol, np.full(len(extra), dvol[-1])])


def _midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


# --------------------------------------------------------------------------- one sample


@dataclass
class Sample:
    name: str
    first: date
    last: date
    minutes: list[Minute]
    flaps: dict[str, dict[str, SideFlaps]] = field(default_factory=dict)
    causes: dict[str, dict[str, int]] = field(default_factory=dict)
    replays: dict[str, ReplayResult] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


class ReplayCache:
    """Each candidate's replay result on disk (`<root>/stable_walls/replays.json`), so a run
    stopped by the load guard starts again where it stopped. Keyed by the sample, its days and
    the rule's every setting; a change to the replay's code needs `--fresh`."""

    def __init__(self, path: Path | None, fresh: bool = False) -> None:
        self.path = path
        self.data: dict[str, Any] = {}
        if path is not None and path.exists() and not fresh:
            self.data = json.loads(path.read_text())

    @staticmethod
    def key(sample: str, first: date, last: date, rule: StableRule) -> str:
        return f"{sample} {first} {last} {rule!r}"

    def get(self, key: str) -> ReplayResult | None:
        raw = self.data.get(key)
        if raw is None:
            return None
        by_kind = {k: (int(v[0]), float(v[1]), int(v[2])) for k, v in raw["by_kind"].items()}
        return ReplayResult(int(raw["n"]), float(raw["bp"]), int(raw["decisions"]), by_kind)

    def put(self, key: str, result: ReplayResult) -> ReplayResult:
        self.data[key] = {
            "n": result.n,
            "bp": result.bp,
            "decisions": result.decisions,
            "by_kind": {k: list(v) for k, v in result.by_kind.items()},
        }
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_text(self.path, json.dumps(self.data, indent=1) + "\n")
        return result


NO_CACHE = ReplayCache(None)


def recorded_sample(
    store: ResearchStore,
    walls_dir: Path,
    candles_dir: Path | None,
    replay: bool = True,
    cache: ReplayCache = NO_CACHE,
) -> Sample:
    rows = read_live_walls(walls_dir)
    if not rows:
        raise ValueError(f"no recorded walls under {walls_dir}")
    minutes = recorded_minutes(rows)
    first, last = rows[0].time.date(), rows[-1].time.date()
    s = Sample("recorded", first, last, minutes)
    raw = holders(minutes, TODAY)
    s.causes = {"call": causes(minutes, raw.call, "call"), "put": causes(minutes, raw.put, "put")}
    s.notes.append(
        f"{len(minutes):,} minute rows, {first} → {last} (the last day to "
        f"{rows[-1].time:%H:%M} UTC)."
    )
    series = None
    if replay and candles_dir is not None:
        live = read_live_candles(candles_dir)
        a = _midnight(first) - timedelta(days=WARM_DAYS)
        b = _midnight(last) + timedelta(days=1)
        before = store.load(DERIBIT_PERP, THIRTY, a, b)
        bars = joined(before, live)
        days = [a.date() + timedelta(days=i) for i in range((b - a).days)]
        series, used = build_series(bars, bars, days)
        dvol_t, dvol = store.load_dvol()
        if len(dvol_t) and int(dvol_t[-1]) < b.timestamp() - 3600:
            s.notes.append(
                f"DVOL on file to {datetime.fromtimestamp(int(dvol_t[-1]), UTC):%Y-%m-%d %H:%M}; "
                "carried forward for B (sizes only)."
            )
        dvol_t, dvol = carried_dvol(dvol_t, dvol, b)
        short = sorted(d for d, src in used.items() if src != DERIBIT_PERP and d >= first)
        if short:
            days_txt = ", ".join(d.isoformat() for d in short)
            s.notes.append(f"Not replayed (no whole perpetual day of 30 s candles): {days_txt}.")
    for rule in CANDIDATES:
        check_load()
        held = raw if rule == TODAY else holders(minutes, rule)
        s.flaps[rule.name] = flap_table(minutes, held, raw)
        if series is not None:
            key = cache.key("recorded", first, last, rule)
            got = cache.get(key)
            if got is None:
                rep = Replay(series, RecordedWalls(rows, held, minutes), dvol_t, dvol, None,
                             ps.NO_LIMITS)  # fmt: skip
                start = first_bar_at(series, _midnight(first))
                got = cache.put(key, replay_result(rep.run(start, len(series.bars))))
            s.replays[rule.name] = got
        log.info("recorded: %s done", rule.name)
    return s


def rebuilt_sample(
    store: ResearchStore,
    first: date,
    last: date,
    replay: bool = True,
    cache: ReplayCache = NO_CACHE,
) -> Sample:
    inputs = ps.load(store, first, last)
    if not inputs.chains:
        raise ValueError("no option chains: run `adl-history import` first")
    series, used = inputs.series()
    minutes = rebuilt_minutes(inputs.chains, series, first, last)
    s = Sample("rebuilt", first, last, minutes)
    s.notes.append(f"{len(minutes):,} minutes repriced from the hourly chains, {first} → {last}.")
    spot_days = {
        int(_midnight(d).timestamp()) // DAY for d, src in used.items() if src == BINANCE_SPOT
    }
    raw = holders(minutes, TODAY)
    s.causes = {"call": causes(minutes, raw.call, "call"), "put": causes(minutes, raw.put, "put")}
    for rule in CANDIDATES:
        check_load()
        held = raw if rule == TODAY else holders(minutes, rule)
        s.flaps[rule.name] = flap_table(minutes, held, raw)
        if replay:
            key = cache.key("rebuilt", first, last, rule)
            got = cache.get(key)
            if got is None:
                walls = StableRepriced(inputs.chains, series, spot_days, held, minutes)
                rep = Replay(series, walls, inputs.dvol_t, inputs.dvol, None, ps.NO_LIMITS)
                start = first_bar_at(series, _midnight(first))
                end = first_bar_at(series, _midnight(last) + timedelta(days=1))
                got = cache.put(key, replay_result(rep.run(start, end)))
            s.replays[rule.name] = got
        log.info("rebuilt: %s done", rule.name)
    return s


# --------------------------------------------------------------------------- the verdict


@dataclass(frozen=True)
class Verdict:
    rule: str
    fewer: float  # share fewer switches than today (call + put)
    lag: float  # median minutes
    bp_delta: float  # replay bp a trade - today's (the recorded sample's)
    wins: bool


def verdicts(sample: Sample) -> list[Verdict]:
    """The issue's bar: >= 80 % fewer switches, a median lag <= 5 min, the replay no worse."""
    base = sample.flaps[TODAY.name]["all"].both
    base_bp = sample.replays[TODAY.name].bp if TODAY.name in sample.replays else math.nan
    out = []
    for name, table in sample.flaps.items():
        if name == TODAY.name:
            continue
        both = table["all"].both
        fewer = 1 - both.switches / base.switches if base.switches else math.nan
        rep = sample.replays.get(name)
        delta = rep.bp - base_bp if rep is not None else math.nan
        no_worse = not math.isfinite(delta) or delta >= 0
        wins = fewer >= 0.8 and both.lag <= 5 and no_worse
        out.append(Verdict(name, fewer, both.lag, delta, wins))
    return out


def best(sample: Sample) -> Verdict | None:
    """The winner with the most switches removed; else, among those that follow a lasting
    change within 5 minutes, the one with the most switches removed."""
    vs = verdicts(sample)
    wins = [v for v in vs if v.wins]
    pool = wins or [v for v in vs if math.isfinite(v.lag) and v.lag <= 5]
    if not pool:
        return None
    return max(pool, key=lambda v: (v.fewer, -v.lag))


# --------------------------------------------------------------------------- the report


def g(x: float, d: int = 1, pct: bool = False) -> str:
    if not math.isfinite(x):
        return "-"
    return f"{x * 100:.0f} %" if pct else f"{x:.{d}f}"


def sb(x: float) -> str:
    return "-" if not math.isfinite(x) else f"{x:+.1f}"


def main_table(sample: Sample) -> list[str]:
    base = sample.flaps[TODAY.name]["all"].both.switches
    lines = [
        "| candidate | switches / day (call, put) | fewer | A → B → A | median life (min) "
        "| lag median / p90 (min) | missed | trades | net bp / trade | decisions |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, table in sample.flaps.items():
        sf = table["all"]
        both = sf.both
        fewer = 1 - both.switches / base if base else math.nan
        rep = sample.replays.get(name)
        trades = f"{rep.n}" if rep else "-"
        bp = sb(rep.bp) if rep else "-"
        dec = f"{rep.decisions}" if rep else "-"
        lines.append(
            f"| {name} | {g(sf.call.per_day)}, {g(sf.put.per_day)} | {g(fewer, pct=True)} "
            f"| {g(both.aba, pct=True)} | {g(both.life, 0)} | {g(both.lag, 0)} / "
            f"{g(both.lag_p90, 0)} | {g(both.missed_share, pct=True)} | {trades} | {bp} | {dec} |"
        )
    return lines


def kind_table(sample: Sample) -> list[str]:
    lines = [
        "| candidate | day type | minutes | switches / day (call, put) | A → B → A "
        "| median life | lag median | trades | net bp / trade | decisions |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, table in sample.flaps.items():
        rep = sample.replays.get(name)
        for kind in DAY_TYPES:
            sf = table[kind]
            if not sf.call.minutes:
                continue
            both = sf.both
            n, bp, dec = rep.by_kind[kind] if rep else (0, math.nan, 0)
            r = (f"{n} | {sb(bp)} | {dec}") if rep else "- | - | -"
            lines.append(
                f"| {name} | {kind} | {sf.call.minutes:,} | {g(sf.call.per_day)}, "
                f"{g(sf.put.per_day)} | {g(both.aba, pct=True)} | {g(both.life, 0)} "
                f"| {g(both.lag, 0)} | {r} |"
            )
    return lines


def render(samples: Sequence[Sample], command: str) -> tuple[str, dict[str, Any]]:
    lines = [
        f"_Run: `{command.replace(str(Path.home()), '~')}`, "
        f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC._",
        "",
        "Switches count every change of the rank-1 strike within one expiry (a roll is not a "
        "switch); per day = per 1,440 minutes observed. A → B → A: a switch whose next switch "
        "goes back. Life: minutes from one switch to the next (or to a gap or the roll). Lag: "
        f"after today's leader changes to a strike that then leads for ≥ {LASTING} min, the "
        "minutes until the candidate holds it; missed = not within that run. The replay is the "
        "playbook (C3-C5 out of the way) with the candidate's wall as rank 1; net bp a trade "
        "after fees; decisions = look-to decisions.",
        "",
    ]
    sidecar: dict[str, Any] = {"samples": {}}
    findings = []
    for s in samples:
        lines += [f"### {s.name.capitalize()} walls, {s.first} → {s.last}", ""]
        lines += [f"- {n}" for n in s.notes]
        if s.causes:
            parts = [
                f"{side}s: " + ", ".join(f"{k} {n}" for k, n in c.items())
                for side, c in s.causes.items()
            ]
            lines += [f"- Why today's rank 1 switched: {'; '.join(parts)}."]
        lines += ["", *main_table(s), "", "**By type of day**", "", *kind_table(s), ""]
        v = best(s)
        both = s.flaps[v.rule]["all"].both if v is not None else None
        verdict_line = (
            "No candidate follows a lasting change within 5 minutes."
            if v is None or both is None
            else (
                f"**Best on this sample: {v.rule}** ({g(v.fewer, pct=True)} fewer switches, "
                f"lag median {g(v.lag, 0)} / p90 {g(both.lag_p90, 0)} min, "
                f"{g(both.missed_share, pct=True)} of lasting changes missed, replay "
                f"{sb(v.bp_delta)} bp a trade vs today); "
                + (
                    "it meets the issue's bar (on the median lag)."
                    if v.wins
                    else "it does **not** meet the bar."
                )
            )
        )
        lines += [verdict_line, ""]
        sidecar["samples"][s.name] = {
            "first": s.first.isoformat(),
            "last": s.last.isoformat(),
            "minutes": len(s.minutes),
            "best": v.rule if v else None,
            "candidates": {
                name: {
                    "switches_per_day_call": _num(t["all"].call.per_day),
                    "switches_per_day_put": _num(t["all"].put.per_day),
                    "aba": _num(t["all"].both.aba),
                    "life_min": _num(t["all"].both.life),
                    "lag_min": _num(t["all"].both.lag),
                    "missed": _num(t["all"].both.missed_share),
                    "trades": s.replays[name].n if name in s.replays else None,
                    "bp": _num(s.replays[name].bp) if name in s.replays else None,
                    "decisions": s.replays[name].decisions if name in s.replays else None,
                }
                for name, t in s.flaps.items()
            },
        }
        base = s.flaps[TODAY.name]["all"]
        findings.append(
            finding(f"{s.name}: today's call switches a day", base.call.per_day, "switches")
        )
        findings.append(finding(f"{s.name}: today's A → B → A share", base.both.aba, "share"))
        if v is not None:
            findings.append(
                finding(f"{s.name}: best ({v.rule}) fewer switches", v.fewer, "share", note=None)
            )
    sidecar["findings"] = findings
    return "\n".join(lines), sidecar


def _num(x: float) -> float | None:
    return round(x, 4) if math.isfinite(x) else None


def write_report(report: Path, text: str, sidecar: dict[str, Any]) -> None:
    """The results between the report's markers (the prose around them is kept)."""
    start, end = "<!-- stable-walls:start -->", "<!-- stable-walls:end -->"
    doc = report.read_text() if report.exists() else f"# Stable walls (#249)\n\n{start}\n{end}\n"
    if start not in doc:
        doc = f"{doc.rstrip()}\n\n{start}\n{end}\n"
    head, rest = doc.split(start, 1)
    tail = rest.split(end, 1)[1]
    write_text(report, f"{head}{start}\n{text}\n{end}{tail}")
    body = {
        "updated": date.today().isoformat(),
        "doc": str(report),
        "study": "stable-walls",
        "title": "Stable rank-1 walls (#249)",
        **sidecar,
    }
    write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")


def run(
    store: ResearchStore,
    report: Path | None,
    live_walls: Path | None,
    live_candles: Path | None,
    first: date | None,
    last: date | None,
    replay: bool = True,
    command: str = "adl-research stable-walls",
    fresh: bool = False,
) -> int:
    samples: list[Sample] = []
    cache = ReplayCache(store.root / "stable_walls" / "replays.json", fresh)
    try:
        if live_walls is not None:
            samples.append(recorded_sample(store, live_walls, live_candles, replay, cache))
        if first is not None:
            days = walls_history.chain_days(store.root, "BTC")
            end = last or (days[-1] if days else first)
            samples.append(rebuilt_sample(store, first, end, replay, cache))
    except TooBusy as e:
        print(e)
        return 3
    if not samples:
        print("nothing to compare: give --live-walls and/or --first")
        return 2
    text, sidecar = render(samples, command)
    print(text)
    if report is not None:
        write_report(report, text, sidecar)
    return 0
