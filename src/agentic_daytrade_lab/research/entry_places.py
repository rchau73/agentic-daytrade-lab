"""Where to enter inside the range, once the direction is right (the owner, 2026-12-29; study 2).

The owner: "once inside the range with a good direction, what are the best places to enter."
Study 1 (`research/direction.py`, a sibling study) measures how often the 5-minute decision's
direction is right; this one asks, for the same decisions, **where** the entry should sit.

**The decisions** are the playbook replay's (`playbook_replay.Replay`, the live rules of
`first_exit_target.LIVE`): every look-to decision at a 5-minute close, on walls rebuilt per
5-minute close from the copied chains, each with its build (the range, its edge and the PRD's
initial stop: the last 5-minute swing, capped at the edge, `entries.start_build`). They are
captured through the replay's `admit` hook, which declines every one: no trade is ever open, so
every decision is captured, not only those that found the bot flat (`capture`).

**Each place is simulated on every decision, alone** (`simulate`): one order, working from the
decision's close to the next 5-minute close (the decision's lifetime), then, once filled, the
whole trade (5 slices of B / 5, B / 10 on a quiet day) entered at that one price and led by the
bot's own exits (`trading/exits`, the replay's settings: the first exit at EMA 9 or SMA 20 paying
the slice's fees, one exit per slice, the break-even that pays its fees, the wall ladder, X5's
30 s signal, the runner), the same stop for every place. The places (`PLACES`):

- **TODAY**: the bot's entry (E4 §3): a stop at the last 30 s close, moved by each new 30 s close
  inside the range and its edge, short of the stop, while the flow gate is go; taker, 10-point
  slip cap. **TODAY-NG** is the same without the gate (a reference, to separate the gate).
- **MARKET**: a market entry at the decision's close (gate go at the close), taker.
- **WALL**: a limit at the wall (the range's middle; the 50 % point of the grid below), maker.
- **EDGE**: a limit at the range's near edge (its low for a buy, its high for a sell), maker.
- **PROFILE**: a limit at the anchored VPVR's POC, VAL (VAH for a sell) or its node's middle, the
  first the price meets inside the range (`data/volume_profile.summarize`, the bot's), maker.
- **AVERAGE**: a limit at the 5-minute EMA 9, SMA 20 or VWAP, the first inside the range, maker.
- **SWEEP**: a 30 s bar trades beyond the range's stop-side border (below its low for a buy), then
  a 30 s close back inside the range: a stop entry at that close (gate go), taker.
- **TURN**: the first 30 s close our way after a 30 s candle against us, inside the range: a stop
  entry at that close (gate go), taker.
- **F25, F75**: a limit 25 % and 75 % of the range's width into it, from the border the price
  enters through (a buy: the range's high minus 25 % of its width), maker. 50 % is WALL.

A limit that the decision's close has already passed (it would be a market order) is not placed,
nor one at or beyond the stop: both count as not filled. The limits are not gated: the gate (our
side's aggression at least 1.2x the other's) is no-go by construction while the price falls into
a buy limit; the stop entries are.

**Conditions.** (a) every decision (what the bot faces); (b) only decisions whose direction proved
right, study 1's definition: one range width our way before one against, from the decision's
close, within 60 minutes (`direction_label`). (b) is an oracle: an upper bound, never tradable.

**Walk-forward.** In sample to 2026-12-01, out of sample from 2026-12-02 (the last ~25 % of the
days, 18 of 74), never tuned on. Nothing here is tuned: the places are fixed before the run.

**Costs.** Taker 0.05 % a side (stop and market entries, stops, X5, the runner, the close at the
horizon); maker 0 % (limit entries, resting exits). A stop entry fills at its trigger plus a tick
(the open on a gap), never past its 10-point limit. A limit fills when the price trades a tick
through it. Inside a 30 s bar the worse order: a bar that fills the entry and reaches the stop
stops it. A trade still open 24 h after its fill closes at market (`HORIZON_BARS`).

**Flow.** The T&T aggression of the fill's 30 s bar (ours ahead or theirs) on the perpetual's
days; on the spot days (no aggressor side) it is missing, never invented.

**Live.** The bot's testnet trades (its journal, through the monitor's read-only API) are
described apart, labelled live: where in the range their first slice filled, with their stop
and net result. Never mixed with the backtest.

**Resumable.** The capture and the simulation run once (`<root>/entry-places/`, git-ignored);
`--report-only` rewrites the report from the cache.
"""

import bisect
import json
import math
import random
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from agentic_daytrade_lab.data import volume_profile as vp
from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.first_exit_target import LIVE
from agentic_daytrade_lab.research.flow_state_gate import max_drawdown
from agentic_daytrade_lab.research.playbook_replay import (
    DAY,
    HourlyWalls,
    Replay,
    RepricedWalls,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import ResearchStore
from agentic_daytrade_lab.research.wall_magnet import wilson
from agentic_daytrade_lab.trading import entries, exits
from agentic_daytrade_lab.trading.constitution import slice_amount
from agentic_daytrade_lab.trading.playbook import Action
from agentic_daytrade_lab.trading.playbook import Decision as PlaybookDecision

KEY = "entry-places"
OOS_FROM = date(2026, 12, 2)
"""The out-of-sample days: 2026-12-02 → 2026-12-19, 18 of the 74 (~25 %)."""
DIRECTION_MINUTES = 60
"""Study 1's horizon: one range width our way before one against, within this."""
HORIZON_BARS = 2880
"""A trade still open this many 30 s bars (24 h) after its fill closes at market."""
SLICES = 5
TICK = 0.5
TAKER = 0.0005
MAKER = 0.0
SLIP_TICKS = entries.DEFAULT_SETTINGS.limit_offset_ticks
"""The stop entry's limit, ticks past its trigger (20 = the PRD's 10 points)."""
WINDOW_BARS = 10
"""The decision's lifetime: the 30 s bars up to the next 5-minute close."""
MIN_BUCKET = 30
"""A bucket under this many trades is flagged: too few to read."""
BOOT = 2000
SEED = 20261229
LIVE_FIRST = date(2026, 12, 20)
JOURNAL_URL = ps.JOURNAL_URL
SESSIONS = ("Asia 00-08", "Europe 08-13", "US 13-24")

Side = Literal[1, -1]


# --------------------------------------------------------------------------- the decisions


@dataclass
class Decision:
    """One look-to decision as every place reads it: known at its 5-minute close, nothing later
    (but `right`, the oracle label, which reads the next 60 minutes)."""

    k: int  # the 30 s bar closing at the decision
    time: datetime
    direction: entries.Direction
    rule: str
    regime: str
    wall_side: str  # "put", "call", or "none"
    rank: int | None
    wall: float | None
    range_low: float
    range_high: float
    continuation: bool  # a trend continuation's pullback build: its zone has both edges
    stop: float  # the trade's one stop, on the tick grid
    close: float
    gate: bool | None  # the flow gate at the close; None: the bars have no aggressor side
    gate_net: float | None
    ema9: float | None
    sma20: float | None
    vwap: float | None
    poc: float | None
    va_low: float | None
    va_high: float | None
    node_low: float | None
    node_high: float | None
    b_btc: float
    slice_usd: float
    source: str  # "deribit-perp" or "binance-spot"
    right: str = ""  # "right", "wrong", "neither" (study 1's label)

    @property
    def side(self) -> Side:
        return 1 if self.direction == "buy" else -1

    @property
    def width(self) -> float:
        return self.range_high - self.range_low

    @property
    def zone(self) -> tuple[float, float]:
        half = self.width / 2
        if self.continuation:
            return self.range_low - half, self.range_high + half
        if self.direction == "buy":
            return self.range_low, self.range_high + half
        return self.range_low - half, self.range_high

    def in_zone(self, price: float) -> bool:
        low, high = self.zone
        return low - 1e-9 <= price <= high + 1e-9

    def in_range(self, price: float) -> bool:
        return self.range_low - 1e-9 <= price <= self.range_high + 1e-9

    def short_of_stop(self, price: float) -> bool:
        """At least a tick inside the stop (a buy: above it)."""
        return self.side * (price - self.stop) >= TICK - 1e-9

    @property
    def oos(self) -> bool:
        return self.time.date() >= OOS_FROM

    @property
    def session(self) -> str:
        h = self.time.hour
        return SESSIONS[0] if h < 8 else SESSIONS[1] if h < 13 else SESSIONS[2]


def on_grid(price: float, side: Side) -> float:
    """A stop on the tick grid, rounded away from the price (down for a buy's stop)."""
    steps = price / TICK
    return (math.floor(steps + 1e-9) if side == 1 else math.ceil(steps - 1e-9)) * TICK


# --------------------------------------------------------------------------- the tape


@dataclass
class Tape:
    """The replayed bars and what the exits read at each: the walls row known at each 30 s close,
    and the 5-minute market (`exits.market_5m`) at each 5-minute close, built on demand."""

    t: list[int]
    o: list[float]
    h: list[float]
    lo: list[float]
    c: list[float]
    buy: list[float]
    sell: list[float]
    agg: list[bool]
    c30: list[Candle]
    five_last: list[int]
    rows: list[WallRow | None]
    market_of: Callable[[int], exits.Market5m | None]
    """The market at the close of 5-minute candle `five` (None: not computable)."""
    settings: exits.ExitSettings
    gate_of: Callable[[int, entries.Direction], bool]
    """The flow gate at the close of bar k (go where the bars have no aggressor side)."""
    _cache: dict[int, exits.Market5m | None] = field(default_factory=dict)

    def __len__(self) -> int:
        return len(self.c)

    def five_before(self, k: int) -> int:
        """The last 5-minute candle closed before bar k (its market rules during bar k)."""
        return bisect.bisect_left(self.five_last, k) - 1

    def five_at(self, k: int) -> int | None:
        """The 5-minute candle that closes with bar k, if one does."""
        j = bisect.bisect_left(self.five_last, k)
        return j if j < len(self.five_last) and self.five_last[j] == k else None

    def market(self, five: int) -> exits.Market5m | None:
        if five < 0:
            return None
        if five not in self._cache:
            self._cache[five] = self.market_of(five)
        return self._cache[five]

    def forget_before(self, five: int) -> None:
        for j in [j for j in self._cache if j < five]:
            del self._cache[j]


# --------------------------------------------------------------------------- the places


Kind = Literal["follow", "market", "limit", "sweep", "turn"]


@dataclass(frozen=True)
class Place:
    pid: str
    name: str
    kind: Kind
    gated: bool = True
    level: Callable[[Decision], float | None] | None = None


def _first_met(d: Decision, levels: Sequence[float | None]) -> float | None:
    """Of `levels`, those inside the range and better than the close (below it for a buy), the
    one the price meets first: the nearest to the close."""
    ok = [x for x in levels if x is not None and d.in_range(x) and d.side * (d.close - x) > 0]
    if not ok:
        return None
    return max(ok) if d.side == 1 else min(ok)


def wall_level(d: Decision) -> float:
    return d.wall if d.wall is not None else (d.range_low + d.range_high) / 2


def edge_level(d: Decision) -> float:
    return d.range_low if d.side == 1 else d.range_high


def profile_level(d: Decision) -> float | None:
    node = None if d.node_low is None or d.node_high is None else (d.node_low + d.node_high) / 2
    va = d.va_low if d.side == 1 else d.va_high
    return _first_met(d, (d.poc, va, node))


def average_level(d: Decision) -> float | None:
    return _first_met(d, (d.ema9, d.sma20, d.vwap))


def fraction_level(f: float) -> Callable[[Decision], float]:
    def level(d: Decision) -> float:
        return d.range_high - f * d.width if d.side == 1 else d.range_low + f * d.width

    return level


PLACES: tuple[Place, ...] = (
    Place("TODAY", "today's entry: a stop at the last 30 s close, moved by each close", "follow"),
    Place("TODAY-NG", "today's entry without the flow gate (a reference)", "follow", False),
    Place("MARKET", "a market entry at the decision's close", "market"),
    Place("WALL", "a limit at the wall (the range's middle, 50 %)", "limit", False, wall_level),
    Place("EDGE", "a limit at the range's near edge (a buy: its low)", "limit", False, edge_level),
    Place(
        "PROFILE",
        "a limit at the VPVR's POC, VAL/VAH or node, first met in the range",
        "limit",
        False,
        profile_level,
    ),
    Place(
        "AVERAGE",
        "a limit at EMA 9, SMA 20 or VWAP (5 m), first met in the range",
        "limit",
        False,
        average_level,
    ),
    Place(
        "SWEEP", "a sweep beyond the range's border, a 30 s close back in: a stop there", "sweep"
    ),
    Place(
        "TURN", "the first 30 s close our way after one against, in the range: a stop there", "turn"
    ),
    Place("F25", "a limit 25 % of the width into the range", "limit", False, fraction_level(0.25)),
    Place("F75", "a limit 75 % of the width into the range", "limit", False, fraction_level(0.75)),
)
BY_ID = {p.pid: p for p in PLACES}
BASE = "TODAY"


# --------------------------------------------------------------------------- the outcome


@dataclass
class Outcome:
    pid: str
    filled: bool
    why: str = ""  # not filled: "not placed: ...", "not reached", "gate no-go"
    fill_k: int = -1
    fill_price: float = math.nan
    maker: bool = False
    stop_bp: float = math.nan
    pnl_btc: float = 0.0
    notional_btc: float = 0.0
    fees_btc: float = 0.0
    mae_bp: float = math.nan
    mfe_bp: float = math.nan
    first_exit: bool = False
    ended: str = ""
    close_k: int = -1
    tt: str = "missing"  # the T&T at the fill's bar: "ours ahead", "theirs ahead", "missing"

    @property
    def bp(self) -> float:
        return self.pnl_btc / self.notional_btc * 1e4 if self.notional_btc > 0 else math.nan


def stop_fill(tape: Tape, k: int, side: Side, trigger: float) -> float | None:
    """A stop entry at `trigger` in bar k: its trigger plus a tick (the open plus a tick on a
    gap), never past its limit (`SLIP_TICKS`); None: not filled in bar k."""
    o, h, lo = tape.o[k], tape.h[k], tape.lo[k]
    fav, adverse = (h, lo) if side == 1 else (lo, h)
    if side * (fav - trigger) < 0:
        return None
    price = (o if side * (o - trigger) >= 0 else trigger) + side * TICK
    limit = trigger + side * SLIP_TICKS * TICK
    if side * (price - limit) > 0:
        return limit if side * (adverse - limit) <= 0 else None
    return price


def limit_fill(tape: Tape, k: int, side: Side, level: float) -> float | None:
    """A limit at `level` in bar k: filled at it when the price trades a tick through it."""
    adverse = tape.lo[k] if side == 1 else tape.h[k]
    return level if side * (level - adverse) >= TICK - 1e-9 else None


def window(tape: Tape, d: Decision) -> range:
    """The bars the decision's order may fill in: up to the next 5-minute close."""
    end = d.k + 1
    limit = tape.t[d.k] + 30 + WINDOW_BARS * 30
    while end < len(tape) and tape.t[end] + 30 <= limit:
        end += 1
    return range(d.k + 1, end)


def entry(tape: Tape, d: Decision, place: Place) -> tuple[int, float, bool] | str:
    """Where and when the place's order fills: (bar, price, maker), or why it did not."""
    side = d.side
    if place.kind == "market":
        if place.gated and not tape.gate_of(d.k, d.direction):
            return "gate no-go"
        return (d.k, d.close + side * TICK, False)
    if place.kind == "limit":
        assert place.level is not None
        level = place.level(d)
        if level is None:
            return "not placed: no level inside the range on the near side"
        level = round(level / TICK) * TICK
        if side * (d.close - level) <= 0:
            return "not placed: the close is already past it"
        if not d.short_of_stop(level):
            return "not placed: at or beyond the stop"
        for k in window(tape, d):
            price = limit_fill(tape, k, side, level)
            if price is not None:
                return (k, price, True)
        return "not reached"
    trigger: float | None = None
    gate_blocked = False
    if place.kind == "follow" and d.in_zone(d.close) and d.short_of_stop(d.close):
        if not place.gated or tape.gate_of(d.k, d.direction):
            trigger = d.close
        else:
            gate_blocked = True
    swept = False
    used = False  # SWEEP and TURN: one order a decision
    for k in window(tape, d):
        if trigger is not None:
            price = stop_fill(tape, k, side, trigger)
            if price is not None:
                return (k, price, False)
        close = tape.c[k]
        if place.kind == "follow":
            if not d.in_zone(close) or not d.short_of_stop(close):
                trigger = None
            elif place.gated and not tape.gate_of(k, d.direction):
                trigger, gate_blocked = None, True
            else:
                trigger = close
        elif place.kind == "sweep" and not used:
            border = d.range_low if side == 1 else d.range_high
            beyond = tape.lo[k] if side == 1 else tape.h[k]
            swept = swept or side * (border - beyond) >= TICK - 1e-9
            if swept and d.in_range(close) and d.short_of_stop(close):
                if tape.gate_of(k, d.direction):
                    trigger, used = close, True
                else:
                    gate_blocked = True
        elif place.kind == "turn" and not used:
            j = k - 1
            against = side * (tape.c[j] - tape.o[j]) < 0
            ours = side * (close - tape.o[k]) > 0
            if against and ours and d.in_range(close) and d.short_of_stop(close):
                if tape.gate_of(k, d.direction):
                    trigger, used = close, True
                else:
                    gate_blocked = True
    if gate_blocked and trigger is None:
        return "gate no-go"
    if place.kind in ("sweep", "turn") and not used:
        return "no signal in the decision's lifetime"
    return "not reached"


def simulate(tape: Tape, d: Decision, place: Place) -> Outcome:
    """The place's order on decision `d`, and the trade it fills, to its end."""
    found = entry(tape, d, place)
    if isinstance(found, str):
        return Outcome(place.pid, False, found)
    k, price, maker = found
    out = follow(tape, d, k, price, maker, in_bar=place.kind != "market")
    out.pid = place.pid
    return out


def follow(tape: Tape, d: Decision, fill_k: int, price: float, maker: bool,
           in_bar: bool) -> Outcome:  # fmt: skip
    """The trade entered at `price` in bar `fill_k` (at its close for a market entry), its 5
    slices led by the bot's exits, the replay's way (`Replay._intrabar`, `_aim`, `_x5`,
    `_on_5m`)."""
    side = d.side
    sname: exits.Side = "long" if side == 1 else "short"
    usd = d.slice_usd
    stop = d.stop
    own = (d.range_low, d.range_high)
    pos = exits.Position(
        sname,
        tuple(exits.Slice(f"s{i}", price, usd, usd, stop) for i in range(1, SLICES + 1)),
        entry_range=own,
    )
    total_usd = usd * SLICES
    fee = (MAKER if maker else TAKER) * total_usd / price
    out = Outcome("", True, fill_k=fill_k, fill_price=price, maker=maker)
    out.stop_bp = abs(price - stop) / price * 1e4
    out.notional_btc = total_usd / price
    out.fees_btc = fee
    out.pnl_btc = -fee
    if tape.agg[fill_k]:
        net = side * (tape.buy[fill_k] - tape.sell[fill_k])
        out.tt = "ours ahead" if net > 0 else "theirs ahead"
    best = worst = price

    def book(exit_price: float, amount: float, taker: bool) -> None:
        f = (TAKER if taker else MAKER) * amount / exit_price
        out.pnl_btc += side * amount * (1 / price - 1 / exit_price) - f
        out.fees_btc += f

    def stops(k: int) -> float | None:
        """Each slice's stop in bar k; the farthest one that fired (None: none did)."""
        nonlocal pos
        o = tape.o[k]
        adverse = tape.lo[k] if side == 1 else tape.h[k]
        fired: float | None = None
        kept = []
        for s in pos.slices:
            if s.size > 1e-9 and side * (adverse - s.stop) <= 0:
                at = (o if side * (o - s.stop) <= 0 else s.stop) - side * TICK
                book(at, s.size, True)
                kept.append(replace(s, size=0.0))
                fired = at if fired is None or side * (at - fired) < 0 else fired
            else:
                kept.append(s)
        pos = replace(pos, slices=tuple(kept))
        return fired

    def take(dec: exits.ExitDecision, at: float | None, taker: bool) -> None:
        for st in dec.steps:
            for _, amount in st.allocations:
                if amount > 1e-9:
                    book(st.price if at is None else at, amount, taker)
                    out.first_exit = True

    def close_of(k: int) -> None:
        nonlocal pos
        row = tape.rows[k]
        if row is not None and pos.size > 1e-9:
            ranges = exits.wall_ranges(row, sname)
            pos = exits.aim(pos, ranges, own, tape.c[k])
            if k >= 2:
                recent = tape.c30[k - 2 : k + 1]
                if recent[0].end == recent[1].start and recent[1].end == recent[2].start:
                    dec = exits.on_close_30s(pos, recent, ranges, tape.settings, own)
                    if dec.steps:
                        take(dec, tape.c[k] - side * TICK, True)
                        pos = dec.position
        five = tape.five_at(k)
        if five is not None and pos.size > 1e-9:
            market = tape.market(five)
            if market is not None:
                dec = exits.on_close_5m(pos, market, tape.settings)
                take(dec, tape.c[k] - side * TICK, True)
                pos = dec.position

    planned: tuple[int, exits.Position, tuple[exits.RestingExit, ...]] | None = None
    k = fill_k
    if in_bar:
        best = max(best, tape.h[k]) if side == 1 else min(best, tape.lo[k])
        adverse = tape.lo[k] if side == 1 else tape.h[k]
        if side * (adverse - stop) <= 0:  # the worse order: the bar that filled it stops it
            book(stop - side * TICK, total_usd, True)
            worst = stop - side * TICK
            return _done(out, side, best, worst, k, "stopped in the fill's bar")
        worst = min(worst, adverse) if side == 1 else max(worst, adverse)
    close_of(k)
    end = min(len(tape), fill_k + 1 + HORIZON_BARS)
    for k in range(fill_k + 1, end):
        if pos.size <= 1e-9:
            break
        best = max(best, tape.h[k]) if side == 1 else min(best, tape.lo[k])
        fired = stops(k)
        # the adverse extreme lived: the bar's, or down to the stop that closed the trade
        adverse = tape.lo[k] if side == 1 else tape.h[k]
        if fired is not None and pos.size <= 1e-9:
            adverse = fired
        worst = min(worst, adverse) if side == 1 else max(worst, adverse)
        if fired is None:
            five = tape.five_before(k)
            market = tape.market(five)
            if market is not None and pos.size > 1e-9:
                through = (tape.h[k] if side == 1 else tape.lo[k]) - side * TICK
                if planned is None or planned[0] != five or planned[1] != pos:
                    planned = (five, pos, exits.resting_exits(pos, market, tape.settings))
                if any(side * (through - o.price) >= 0 for o in planned[2]):
                    dec = exits.on_touch(pos, market, through, _now(tape, k), tape.settings,
                                         tape.c[k - 1])  # fmt: skip
                    take(dec, None, False)
                    pos = dec.position
        if pos.size <= 1e-9:
            return _done(out, side, best, worst, k, "exits and stops")
        close_of(k)
        if pos.size <= 1e-9:
            return _done(out, side, best, worst, k, "exits and stops")
    k = end - 1
    left = pos.size
    if left > 1e-9:
        book(tape.c[k] - side * TICK, left, True)
    why = "the 24 h horizon" if end == fill_k + 1 + HORIZON_BARS else "the end of the data"
    return _done(out, side, best, worst, k, why if left > 1e-9 else "exits and stops")


def _now(tape: Tape, k: int) -> datetime:
    return datetime.fromtimestamp(tape.t[k] + 30, tz=UTC)


def _done(out: Outcome, side: Side, best: float, worst: float, k: int, why: str) -> Outcome:
    """`best` and `worst`: the favourable and adverse extremes from the fill to the close."""
    price = out.fill_price
    out.mfe_bp = max(0.0, side * (best - price)) / price * 1e4
    out.mae_bp = max(0.0, side * (price - worst)) / price * 1e4
    out.close_k = k
    out.ended = why
    return out


def direction_label(tape: Tape, d: Decision) -> str:
    """Study 1's label: "right" when the price goes one range width our way from the decision's
    close before one against, within 60 minutes; "wrong" when against first (or both in one 30 s
    bar: the worse order); "neither" in 60 minutes."""
    w = d.width
    up, down = d.close + d.side * w, d.close - d.side * w
    limit = tape.t[d.k] + 30 + DIRECTION_MINUTES * 60
    for k in range(d.k + 1, len(tape)):
        if tape.t[k] + 30 > limit:
            break
        fav = tape.h[k] if d.side == 1 else tape.lo[k]
        adv = tape.lo[k] if d.side == 1 else tape.h[k]
        against = d.side * (adv - down) <= 0
        ours = d.side * (fav - up) >= 0
        if against:
            return "wrong"
        if ours:
            return "right"
    return "neither"


# --------------------------------------------------------------------------- the capture


class _Recorder:
    """The replay's walls source, keeping the row it returned for each bar."""

    def __init__(self, inner: HourlyWalls | RepricedWalls, n: int) -> None:
        self.inner = inner
        self.name = inner.name
        self.rows: list[WallRow | None] = [None] * n

    def reset(self) -> None:
        self.inner.reset()

    def row(self, k: int, now: datetime, close: float, five: bool) -> tuple[WallRow | None, bool]:
        row, fresh = self.inner.row(k, now, close, five)
        self.rows[k] = row
        return row, fresh


def _regime(r: str | None) -> str:
    return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
        r or "", (r or "unknown").lower()
    )


def capture(inputs: ps.Inputs, first: date, last: date) -> tuple[list[Decision], Tape]:
    """Every look-to decision of the replay (the live rules, C3-C5 out of the way), with the
    tape the places are simulated on."""
    series, used = inputs.series(True)
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s != "deribit-perp"}
    walls = _Recorder(RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE), len(series.c30))
    found: list[Decision] = []
    rep: Replay

    def admit(
        k: int, decision: PlaybookDecision, build: entries.Build, row: WallRow | None
    ) -> bool:
        found.append(_decision(rep, k, decision, build, row, used))
        return False  # no trade opens: every decision is seen

    rep = Replay(series, walls, inputs.dvol_t, inputs.dvol, LIVE, ps.NO_LIMITS, admit=admit)
    start = first_bar_at(series, ps._midnight(first))
    end = first_bar_at(series, ps._midnight(last) + timedelta(days=1))
    rep.run(start, end)

    def market_of(five: int) -> exits.Market5m | None:
        ind = rep._indicators(five)
        now = series.c5[five].end
        try:
            return exits.market_5m(ind, now)
        except ValueError:
            return None

    def gate_of(k: int, direction: entries.Direction) -> bool:
        now = datetime.fromtimestamp(rep.t[k] + 30, tz=UTC)
        return entries.flow_gate(rep.flow(k, direction), direction, now, rep.entry_settings).go

    tape = Tape(
        t=rep.t[:end], o=rep.o[:end], h=rep.h[:end], lo=rep.lo[:end], c=rep.c[:end],
        buy=rep.buy[:end], sell=rep.sell[:end], agg=rep.agg[:end], c30=series.c30[:end],
        five_last=series.five_last, rows=walls.rows[:end], market_of=market_of,
        settings=rep.exit_settings, gate_of=gate_of,
    )  # fmt: skip
    for d in found:
        d.right = direction_label(tape, d)
    return found, tape


def _decision(rep: Replay, k: int, decision: PlaybookDecision, build: entries.Build,
              row: WallRow | None, used: dict[date, str]) -> Decision:  # fmt: skip
    snap = decision.snapshot
    direction: entries.Direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
    side: Side = 1 if direction == "buy" else -1
    now = decision.time
    five = rep.s.closing[k]
    ind = rep._indicators(five)
    try:
        market: exits.Market5m | None = exits.market_5m(ind, now)
    except ValueError:
        market = None
    stop = build.fixed_stop if build.fixed_stop is not None else build.edge
    lo5 = bisect.bisect_left(rep.s.c5_start, int(now.timestamp()) - 2 * DAY)
    c5 = rep.s.c5[lo5 : five + 1]
    summary = None
    if c5:
        at = vp.anchor(c5, ind.swings, row, now)
        a = bisect.bisect_left(rep.t, int(at.time.timestamp()))
        summary = vp.summarize(c5, ind.swings, rep.s.c30[a : k + 1], row, now,
                               (build.range_low, build.range_high), at=at)  # fmt: skip
    va = summary.value_area if summary is not None else None
    node = summary.node if summary is not None else None
    gate: bool | None = None
    net: float | None = None
    if rep.agg[k]:
        g = entries.flow_gate(rep.real_flow(k), direction, now, rep.entry_settings)
        gate, net = g.go, g.net
    book = rep.book
    b_btc = book.b_btc if book is not None else 0.0
    usd = slice_amount(book.b_usd, rep.const, book.size_factor) if book is not None else 0.0
    wall = snap.wall
    return Decision(
        k=k, time=now, direction=direction,
        rule=decision.rule.value if decision.rule else "", regime=_regime(snap.regime),
        wall_side=wall.side if wall else "none", rank=wall.rank if wall else None,
        wall=wall.strike if wall else None, range_low=build.range_low,
        range_high=build.range_high, continuation=build.continuation,
        stop=on_grid(stop, side), close=snap.close, gate=gate, gate_net=net,
        ema9=market.ema9 if market else None, sma20=market.sma20 if market else None,
        vwap=market.vwap if market else None,
        poc=summary.poc if summary is not None else None,
        va_low=va[0] if va else None, va_high=va[1] if va else None,
        node_low=node[0] if node else None, node_high=node[1] if node else None,
        b_btc=b_btc, slice_usd=usd, source=used.get(now.date(), "unknown"),
    )  # fmt: skip


def simulate_all(tape: Tape, decisions: Sequence[Decision],
                 places: Sequence[Place] = PLACES) -> dict[str, list[Outcome]]:  # fmt: skip
    """Every place on every decision, in time order (the 5-minute markets kept while needed)."""
    out: dict[str, list[Outcome]] = {p.pid: [] for p in places}
    for d in decisions:
        tape.forget_before(tape.five_before(d.k))
        for p in places:
            out[p.pid].append(simulate(tape, d, p))
    return out


# --------------------------------------------------------------------------- the figures


@dataclass(frozen=True)
class Row:
    decisions: int
    filled: int
    fill_rate: float
    fill_ci: tuple[float, float] | None
    missed_right: float  # of the decisions whose direction proved right, the share not filled
    right_n: int
    mae_bp: float
    mfe_bp: float
    stop_bp: float
    first_exit: float  # the first target filled before the stop
    bp: float
    bp_ci: tuple[float, float]
    gross_bp: float  # before every fee: what the place itself is worth
    win: float
    fee_bp: float
    week_b: float
    week_ci: tuple[float, float]
    dd_b: float
    seq_trades: int


def _mean(xs: Sequence[float]) -> float:
    xs = [x for x in xs if math.isfinite(x)]
    return statistics.fmean(xs) if xs else math.nan


def _ci95(xs: Sequence[float]) -> tuple[float, float]:
    if len(xs) < 2:
        return (math.nan, math.nan)
    m, sd = statistics.fmean(xs), statistics.stdev(xs)
    h = 1.959964 * sd / math.sqrt(len(xs))
    return (m - h, m + h)


def _day(d: Decision) -> int:
    return int(d.time.timestamp()) // DAY


def by_day_boot(pairs: Sequence[tuple[Decision, Outcome]], seed: int = SEED,
                n: int = BOOT) -> tuple[float, float]:  # fmt: skip
    """The 95 % interval of the mean bp a trade, resampling whole days (the decisions of one day
    overlap: one move counted many times)."""
    days: dict[int, list[float]] = {}
    for d, o in pairs:
        if o.filled and math.isfinite(o.bp):
            days.setdefault(_day(d), []).append(o.bp)
    keys = list(days)
    if len(keys) < 2:
        return (math.nan, math.nan)
    sums = [(sum(days[k]), len(days[k])) for k in keys]
    rng = random.Random(seed)
    means = []
    for _ in range(n):
        s = c = 0.0
        for _ in keys:
            a, b = sums[rng.randrange(len(sums))]
            s += a
            c += b
        if c:
            means.append(s / c)
    means.sort()
    return (means[int(0.025 * len(means))], means[int(0.975 * len(means)) - 1])


def diff_boot(a: Sequence[tuple[Decision, Outcome]], b: Sequence[tuple[Decision, Outcome]],
              seed: int = SEED, n: int = BOOT) -> tuple[float, float, float]:  # fmt: skip
    """The mean bp a trade of `a` minus `b`'s, and its 95 % interval, resampling the same days
    for both (they are the same decisions)."""

    def per_day(pairs: Sequence[tuple[Decision, Outcome]]) -> dict[int, tuple[float, int]]:
        out: dict[int, tuple[float, int]] = {}
        for d, o in pairs:
            if o.filled and math.isfinite(o.bp):
                s, c = out.get(_day(d), (0.0, 0))
                out[_day(d)] = (s + o.bp, c + 1)
        return out

    da, db = per_day(a), per_day(b)
    keys = sorted(set(da) | set(db))
    if len(keys) < 2:
        return (math.nan, math.nan, math.nan)

    def mean(sel: Sequence[int], src: dict[int, tuple[float, int]]) -> float:
        s = sum(src.get(k, (0.0, 0))[0] for k in sel)
        c = sum(src.get(k, (0.0, 0))[1] for k in sel)
        return s / c if c else math.nan

    point = mean(keys, da) - mean(keys, db)
    rng = random.Random(seed)
    diffs = []
    for _ in range(n):
        sel = [keys[rng.randrange(len(keys))] for _ in keys]
        x = mean(sel, da) - mean(sel, db)
        if math.isfinite(x):
            diffs.append(x)
    diffs.sort()
    if not diffs:
        return (point, math.nan, math.nan)
    return (point, diffs[int(0.025 * len(diffs))], diffs[int(0.975 * len(diffs)) - 1])


def sequence(pairs: Sequence[tuple[Decision, Outcome]]) -> list[tuple[Decision, Outcome]]:
    """The trades one account could have held: in decision order, a decision while the previous
    trade is still open is skipped (the bot holds one trade at a time)."""
    out = []
    busy_until = -1
    for d, o in sorted(pairs, key=lambda p: p[0].k):
        if not o.filled or d.k <= busy_until:
            continue
        out.append((d, o))
        busy_until = o.close_k
    return out


def weekly(seq: Sequence[tuple[Decision, Outcome]], days: Sequence[int]) -> list[float]:
    """The P&L in B of each ISO week over `days` (a week with no trade is 0)."""
    weeks: dict[tuple[int, int], float] = {}
    for day in days:
        iso = (date(1970, 1, 1) + timedelta(days=day)).isocalendar()
        weeks.setdefault((iso.year, iso.week), 0.0)
    for d, o in seq:
        if d.b_btc > 0:
            iso = d.time.date().isocalendar()
            key = (iso.year, iso.week)
            weeks[key] = weeks.get(key, 0.0) + o.pnl_btc / d.b_btc
    return [weeks[k] for k in sorted(weeks)]


def row_of(pairs: Sequence[tuple[Decision, Outcome]], days: Sequence[int]) -> Row:
    n = len(pairs)
    done = [(d, o) for d, o in pairs if o.filled]
    bps = [o.bp for _, o in done if math.isfinite(o.bp)]
    right = [o for d, o in pairs if d.right == "right"]
    seq = sequence(pairs)
    weeks = weekly(seq, days)
    pnl_b = [o.pnl_btc / d.b_btc for d, o in seq if d.b_btc > 0]
    return Row(
        decisions=n,
        filled=len(done),
        fill_rate=len(done) / n if n else math.nan,
        fill_ci=wilson(len(done), n) if n else None,
        missed_right=sum(not o.filled for o in right) / len(right) if right else math.nan,
        right_n=len(right),
        mae_bp=_mean([o.mae_bp for _, o in done]),
        mfe_bp=_mean([o.mfe_bp for _, o in done]),
        stop_bp=_mean([o.stop_bp for _, o in done]),
        first_exit=sum(o.first_exit for _, o in done) / len(done) if done else math.nan,
        bp=_mean(bps),
        bp_ci=by_day_boot(done),
        gross_bp=_mean(
            [(o.pnl_btc + o.fees_btc) / o.notional_btc * 1e4 for _, o in done if o.notional_btc]
        ),
        win=sum(o.pnl_btc > 0 for _, o in done) / len(done) if done else math.nan,
        fee_bp=_mean([o.fees_btc / o.notional_btc * 1e4 for _, o in done if o.notional_btc]),
        week_b=_mean(weeks),
        week_ci=_ci95(weeks),
        dd_b=max_drawdown(pnl_b),
        seq_trades=len(seq),
    )


# --------------------------------------------------------------------------- the verdict


def verdict(place: str, results: "Results") -> str:
    """The study's decision rule, out of sample, every decision (condition a): CHALLENGER IN
    PAPER when it beats TODAY with the difference's interval above 0, n >= 30, and better in at
    least two of the three sessions; ITERATE when the point estimate is better; else REJECT."""
    oos = results.pairs(place, "out", "a")
    base = results.pairs(BASE, "out", "a")
    n = sum(o.filled for _, o in oos)
    point, lo, _ = diff_boot(oos, base)
    if n < MIN_BUCKET:
        return f"REJECT: {n} trades out of sample, under {MIN_BUCKET}"
    if not math.isfinite(point) or point <= 0:
        return "REJECT: no better than today's entry out of sample"
    better = 0
    for s in SESSIONS:
        a = [o.bp for d, o in oos if d.session == s and o.filled]
        b = [o.bp for d, o in base if d.session == s and o.filled]
        if a and b and statistics.fmean(a) > statistics.fmean(b):
            better += 1
    if lo > 0 and better >= 2:
        return f"CHALLENGER IN PAPER: beats today's entry out of sample, in {better} of 3 sessions"
    if lo > 0:
        return f"ITERATE: beats today's entry out of sample, but in only {better} of 3 sessions"
    return "ITERATE: a better point estimate out of sample, the interval includes 0"


# --------------------------------------------------------------------------- the results


@dataclass
class Results:
    decisions: list[Decision]
    outcomes: dict[str, list[Outcome]]
    first: date
    last: date
    seconds: float = math.nan

    def pairs(self, pid: str, sample: str = "all", cond: str = "a",
              key: Callable[[Decision, Outcome], bool] | None = None,
              ) -> list[tuple[Decision, Outcome]]:  # fmt: skip
        out = []
        for d, o in zip(self.decisions, self.outcomes[pid], strict=True):
            if (sample == "in" and d.oos) or (sample == "out" and not d.oos):
                continue
            if cond == "b" and d.right != "right":
                continue
            if key is not None and not key(d, o):
                continue
            out.append((d, o))
        return out

    def days(self, sample: str) -> list[int]:
        a, b = ps._epoch_day(self.first), ps._epoch_day(self.last)
        oos = ps._epoch_day(OOS_FROM)
        if sample == "in":
            return list(range(a, min(b + 1, oos)))
        if sample == "out":
            return list(range(max(a, oos), b + 1))
        return list(range(a, b + 1))


def save(path: Path, res: Results) -> None:
    body = {
        "first": str(res.first),
        "last": str(res.last),
        "seconds": res.seconds,
        "decisions": [
            {**{k: v for k, v in asdict(d).items() if k != "time"}, "time": d.time.isoformat()}
            for d in res.decisions
        ],
        "outcomes": {pid: [_finite(asdict(o)) for o in os_] for pid, os_ in res.outcomes.items()},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    write_text(path, json.dumps(body))


def load(path: Path) -> Results:
    body = json.loads(path.read_text())
    decisions = []
    for x in body["decisions"]:
        x = dict(x)
        x["time"] = datetime.fromisoformat(x["time"])
        decisions.append(Decision(**x))
    outcomes: dict[str, list[Outcome]] = {}
    for pid, os_ in body["outcomes"].items():
        row: dict[str, Any]
        outcomes[pid] = []
        for row in os_:
            clean: dict[str, Any] = {k: math.nan if v is None else v for k, v in row.items()}
            outcomes[pid].append(Outcome(**clean))
    first, last = date.fromisoformat(body["first"]), date.fromisoformat(body["last"])
    return Results(decisions, outcomes, first, last, float(body.get("seconds") or math.nan))


def _finite(x: Any) -> Any:
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_finite(v) for v in x]
    return x


# --------------------------------------------------------------------------- live trades


@dataclass(frozen=True)
class LiveTrade:
    trade_id: str
    side: str
    rule: str
    decided_at: str
    range_low: float
    range_high: float
    first_fill: float
    stop: float
    pnl_bp: float
    gate: bool | None

    @property
    def depth(self) -> float:
        """How far into the range the first slice filled, from the border the price enters
        through (0: that border, 0.5: the wall, 1: the near edge; < 0 outside it, on the
        entry side's half-width)."""
        w = self.range_high - self.range_low
        if w <= 0:
            return math.nan
        if self.side == "buy":
            return (self.range_high - self.first_fill) / w
        return (self.first_fill - self.range_low) / w

    @property
    def stop_bp(self) -> float:
        return abs(self.first_fill - self.stop) / self.first_fill * 1e4


def live_trade(t: dict[str, Any]) -> LiveTrade | None:
    """A closed journal trade with a fill, its first slice's price and its initial stop."""
    if t.get("status") != "closed" or not t.get("filled_btc") or t.get("pnl_btc") is None:
        return None  # open, never filled, or its P&L not journaled: not a closed result
    events = t.get("events") or []
    fills = [e for e in events if e.get("kind") == "entry" and e.get("price")]
    signal = next((e for e in events if e.get("kind") == "signal"), None)
    if not fills or t.get("range_low") is None or t.get("range_high") is None:
        return None
    evidence = (signal or {}).get("evidence") or {}
    stop = evidence.get("stop") or (signal or {}).get("stop") or t.get("stop")
    if stop is None:
        return None
    gate = evidence.get("gate")
    return LiveTrade(
        trade_id=str(t["trade_id"]), side=str(t.get("side")), rule=str(t.get("rule") or ""),
        decided_at=str(t.get("decided_at")), range_low=float(t["range_low"]),
        range_high=float(t["range_high"]), first_fill=float(fills[0]["price"]),
        stop=float(stop), pnl_bp=float(t["pnl_btc"]) / float(t["filled_btc"]) * 1e4,
        gate=gate if isinstance(gate, bool) else None,
    )  # fmt: skip


def fetch_live(first: date, last: date, url: str = JOURNAL_URL) -> list[dict[str, Any]] | None:
    """The monitor's read-only journal (GET only), day by day; None when it is not reachable."""
    trades: dict[str, dict[str, Any]] = {}
    day = first
    try:
        while day <= last:
            body = httpx.get(url, params={"date": day.isoformat()}, timeout=10).json()
            for t in body.get("trades") or []:
                trades[str(t["trade_id"])] = t
            day += timedelta(days=1)
    except (httpx.HTTPError, ValueError):
        return None
    return list(trades.values())


DEPTHS = ((-math.inf, 0.0, "beyond the entry border (the edge's half-width)"),
          (0.0, 0.25, "0-25 % (F25 at 25 %)"), (0.25, 0.5, "25-50 % (WALL at 50 %)"),
          (0.5, 0.75, "50-75 % (F75 at 75 %)"), (0.75, 1.0, "75-100 % (EDGE at 100 %)"),
          (1.0, math.inf, "past the near edge"))  # fmt: skip


def live_lines(trades: Sequence[LiveTrade] | None, first: date, last: date) -> list[str]:
    if trades is None:
        return [f"The monitor's journal was not reachable for {first} → {last}: no live figures."]
    if not trades:
        return [f"No closed live trade in the journal for {first} → {last}."]
    lines = [
        f"**Live (testnet, the bot's journal, {first} → {last}): {len(trades)} closed trades.** "
        "Today's entry only, so this says where today's entry fills, not what another place "
        "would have done. Net bp of the filled notional, all slices.",
        "",
        "| first slice's depth into the range | trades | mean net bp | median stop bp | win |",
        "|---|---:|---:|---:|---:|",
    ]
    for lo, hi, name in DEPTHS:
        ts = [t for t in trades if lo <= t.depth < hi]
        if not ts:
            lines.append(f"| {name} | 0 | | | |")
            continue
        flag = " ⚠" if len(ts) < MIN_BUCKET else ""
        lines.append(
            f"| {name} | {len(ts)}{flag} | {_f(_mean([t.pnl_bp for t in ts]))} | "
            f"{statistics.median(t.stop_bp for t in ts):.0f} | "
            f"{sum(t.pnl_bp > 0 for t in ts) / len(ts):.0%} |"
        )
    depths = [t.depth for t in trades if math.isfinite(t.depth)]
    lines += [
        "",
        f"Median depth {statistics.median(depths):.0%} of the width; mean net "
        f"{_f(_mean([t.pnl_bp for t in trades]))} bp a trade; median stop "
        f"{statistics.median(t.stop_bp for t in trades):.0f} bp. ⚠: under {MIN_BUCKET} trades.",
    ]
    return lines


# --------------------------------------------------------------------------- the report


def _f(x: float, d: int = 1) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:+.{d}f}"


def _u(x: float, d: int = 0) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:.{d}f}"


def _pct(x: float) -> str:
    return "n/a" if not math.isfinite(x) else f"{x:.0%}"


def _ci(c: tuple[float, float] | None, d: int = 1) -> str:
    if c is None or not all(math.isfinite(x) for x in c):
        return "(n/a)"
    return f"({_f(c[0], d)}, {_f(c[1], d)})"


HEAD = [
    "| place | decisions | filled (95 % CI) | right moves missed | MAE bp | MFE bp | stop bp | "
    "first target before the stop | net bp/trade (95 % CI, by day) | Δ vs TODAY (95 % CI) | "
    "gross bp | "
    "win | fees bp | weekly B (95 % CI) | max DD B (one at a time) |",
    "|---|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---:|---|---:|",
]


def table(res: Results, sample: str, cond: str) -> tuple[list[str], dict[str, Any]]:
    lines = list(HEAD)
    side: dict[str, Any] = {}
    base = res.pairs(BASE, sample, cond)
    for p in PLACES:
        pairs = res.pairs(p.pid, sample, cond)
        r = row_of(pairs, res.days(sample))
        point, lo, hi = diff_boot(pairs, base) if p.pid != BASE else (math.nan,) * 3
        fill = f"{r.filled:,} {_pct(r.fill_rate)}"
        if r.fill_ci is not None:
            fill += f" ({r.fill_ci[0]:.0%}-{r.fill_ci[1]:.0%})"
        flag = " ⚠" if r.filled < MIN_BUCKET else ""
        delta = "—" if p.pid == BASE else f"{_f(point)} {_ci((lo, hi))}"
        lines.append(
            f"| {p.pid}{flag} | {r.decisions:,} | {fill} | {_pct(r.missed_right)} | "
            f"{_u(r.mae_bp)} | {_u(r.mfe_bp)} | {_u(r.stop_bp)} | {_pct(r.first_exit)} | "
            f"{_f(r.bp)} {_ci(r.bp_ci)} | {delta} | {_f(r.gross_bp)} | {_pct(r.win)} | "
            f"{_u(r.fee_bp, 1)} | "
            f"{_f(r.week_b, 3)} {_ci(r.week_ci, 3)} | {r.dd_b:.2f} |"
        )
        side[p.pid] = _finite({**asdict(r), "delta_bp": point, "delta_ci": (lo, hi)})
    return lines, side


SPLITS: tuple[tuple[str, Callable[[Decision, Outcome], str]], ...] = (
    ("Wall side", lambda d, o: d.wall_side),
    ("Gamma regime", lambda d, o: d.regime),
    ("Session (UTC)", lambda d, o: d.session),
    ("The rule that fired", lambda d, o: d.rule or "unknown"),
    (
        "Flow gate at the decision",
        lambda d, o: "not recorded (spot)" if d.gate is None else "go" if d.gate else "no-go",
    ),
    ("T&T at the fill's 30 s bar", lambda d, o: o.tt),
)


def split_table(res: Results, title: str, key: Callable[[Decision, Outcome], str],
                sample: str, cond: str) -> list[str]:  # fmt: skip
    """One row a bucket, one cell a place: trades / net bp a trade (⚠ under 30 trades)."""
    groups = sorted({key(d, o) for p in PLACES for d, o in res.pairs(p.pid, sample, cond)
                     if o.filled})  # fmt: skip
    lines = [f"| {title} (trades / net bp) | " + " | ".join(p.pid for p in PLACES) + " |",
             "|---|" + "---:|" * len(PLACES)]  # fmt: skip
    for g in groups:
        cells = []
        for p in PLACES:
            bps = [o.bp for d, o in res.pairs(p.pid, sample, cond) if o.filled and key(d, o) == g]
            flag = "⚠" if len(bps) < MIN_BUCKET else ""
            cells.append(f"{len(bps)}{flag} / {_f(_mean(bps))}" if bps else "0")
        lines.append(f"| {g} | " + " | ".join(cells) + " |")
    return lines


def why_not(res: Results, sample: str) -> list[str]:
    lines = ["| place | not filled: why (every decision) |", "|---|---|"]
    for p in PLACES:
        counts: dict[str, int] = {}
        for _, o in res.pairs(p.pid, sample, "a"):
            if not o.filled:
                counts[o.why] = counts.get(o.why, 0) + 1
        text = "; ".join(f"{k} {v:,}" for k, v in sorted(counts.items(), key=lambda x: -x[1]))
        lines.append(f"| {p.pid} | {text or '—'} |")
    return lines


def render(res: Results, live: Sequence[LiveTrade] | None, live_span: tuple[date, date],
           ) -> tuple[str, dict[str, Any]]:  # fmt: skip
    n = len(res.decisions)
    right = sum(d.right == "right" for d in res.decisions)
    wrong = sum(d.right == "wrong" for d in res.decisions)
    oos_n = sum(d.oos for d in res.decisions)
    lines = [
        f"### Results, {res.first} → {res.last} (backtest: the replay's decisions on rebuilt "
        "walls; each place simulated on every decision alone)",
        "",
        f"**{n:,} decisions** ({n - oos_n:,} in sample to {OOS_FROM - timedelta(days=1)}, "
        f"{oos_n:,} out of sample from {OOS_FROM}). Direction (study 1's label): right "
        f"{right:,} ({right / n:.0%}), wrong {wrong:,} ({wrong / n:.0%}), neither "
        f"{n - right - wrong:,}. **Places tried: {len(PLACES)}** (TODAY, TODAY-NG and MARKET "
        "included), none tuned.",
        "",
        "Net of fees: taker 0.05 % (stop and market entries, stops, X5, the runner), maker 0 % "
        "(limit entries and resting exits). bp of the trade's notional (5 slices). The "
        "intervals resample whole days. Weekly B and the drawdown are the trades one account "
        "could hold, one at a time, in decision order. ⚠: under 30 trades.",
    ]
    side: dict[str, Any] = {"first": str(res.first), "last": str(res.last), "decisions": n,
                            "right": right, "wrong": wrong, "oos_from": str(OOS_FROM),
                            "places": {p.pid: p.name for p in PLACES}, "tables": {}}  # fmt: skip
    for cond, title in (("a", "(a) every decision: what the bot faces"),
                        ("b", "(b) only decisions whose direction proved right: an oracle, an "
                              "upper bound, not tradable alone")):  # fmt: skip
        for sample, name in (("in", "in sample"), ("out", "out of sample")):
            t, s = table(res, sample, cond)
            lines += ["", f"#### {title}, {name}", "", *t]
            side["tables"][f"{cond}-{sample}"] = s
    verdicts = {p.pid: verdict(p.pid, res) for p in PLACES if p.pid != BASE}
    side["verdicts"] = verdicts
    lines += ["", "#### Verdicts (out of sample, every decision, against TODAY)", "",
              "| place | verdict |", "|---|---|"]  # fmt: skip
    lines += [f"| {pid} | {v} |" for pid, v in verdicts.items()]
    for sample, name in (("in", "in sample"), ("out", "out of sample")):
        lines += ["", f"#### Splits, every decision, {name}"]
        for title, key in SPLITS:
            lines += ["", *split_table(res, title, key, sample, "a")]
    lines += ["", "#### Why a place did not fill (every decision, the whole period)", "",
              *why_not(res, "all")]  # fmt: skip
    lines += ["", "#### Live", "", *live_lines(live, *live_span)]
    if math.isfinite(res.seconds):
        lines += ["", f"Capture and simulation: {res.seconds / 60:.0f} min."]
    side["live"] = None if live is None else [
        {**asdict(t), "depth": t.depth, "stop_bp": t.stop_bp} for t in live
    ]  # fmt: skip
    return "\n".join(lines), _finite(side)


# --------------------------------------------------------------------------- the study


def cache_path(cache: Path, first: date, last: date) -> Path:
    return cache / f"{KEY}-{first}-{last}.json"


def live_path(cache: Path, first: date, last: date) -> Path:
    return cache / f"live-{first}-{last}.json"


def study(
    store: ResearchStore,
    first: date,
    last: date,
    report: Path | None,
    cache: Path,
    report_only: bool = False,
    live_first: date = LIVE_FIRST,
    live_last: date | None = None,
    say: Callable[[str], None] = print,
) -> int:
    """Capture the decisions and simulate every place (once, cached), then write the report."""
    path = cache_path(cache, first, last)
    if not path.exists():
        if report_only:
            say(f"nothing cached for {first} → {last} at {path}: run without --report-only")
            return 1
        t0 = time.monotonic()
        inputs = ps.load(store, first, last)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        say(f"loaded in {time.monotonic() - t0:.0f} s; capturing the decisions")
        decisions, tape = capture(inputs, first, last)
        say(f"{len(decisions):,} decisions in {time.monotonic() - t0:.0f} s; simulating "
            f"{len(PLACES)} places")  # fmt: skip
        outcomes = simulate_all(tape, decisions)
        res = Results(decisions, outcomes, first, last, time.monotonic() - t0)
        save(path, res)
        say(f"done in {res.seconds / 60:.1f} min; cached at {path}")
    res = load(path)
    live_last = live_last or date.today() - timedelta(days=1)
    lpath = live_path(cache, live_first, live_last)
    live_raw: list[dict[str, Any]] | None
    if lpath.exists():
        live_raw = json.loads(lpath.read_text())
    else:
        live_raw = None if report_only else fetch_live(live_first, live_last)
        if live_raw is not None:
            write_text(lpath, json.dumps(live_raw))
    live = None
    if live_raw is not None:
        live = [x for x in (live_trade(t) for t in live_raw) if x is not None]
    text, side = render(res, live, (live_first, live_last))
    say(text)
    if report is not None:
        ps.write_single(report, text, f"{KEY}:{first}:{last}")
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        sidecar = report.with_name(f"{KEY}-{first}-{last}.json")
        write_text(sidecar, json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0
