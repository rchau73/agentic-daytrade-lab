"""Entry triggers inside the range: wait deeper, then a hammer or an inner breakout (the owner,
2026-12-30; study 4, `docs/research/entry-triggers.md`, which holds the pre-registration).

The owner: most slices enter in the first 60-90 s after the price enters the range; let the price
go deeper and, when it returns, trigger the slice on a 30 s rejection: a hammer, two or three
candles blended into one, or an inner breakout of a 30 s swing on the 3:2 rule.

**Part 1, the claim** (`live_timing`, `replay_timing`): for each entry slice, the seconds from the
5-minute decision and from the price's first entry into the range to the fill, and the fill's
depth into the range; live (the bot's journal, read-only) and in the playbook replay with the
live rules.

**Part 2, the triggers** (`VARIANTS`): study 2's decisions (`entry_places.capture`), each armed
once the price has gone D into the range (D in 0, 25, 50 %), then a slice's stop entry one tick
beyond the trigger candle on T1 (a hammer), T2 (2-3 candles blended into a hammer), T3a (an
inner breakout of the owner's 3:2 swings: 3 bars on the left, 2 on the right), or the first of
them (ANYa). A trigger fills one slice; a later slice needs a new one. The stop is the PRD's, or
a tighter one beyond the trigger candle ("-tight"). The trade is then led by the bot's exits
(`trading/exits`) through study 2's simulation, extended here to slices filled at different bars
(`follow_build`). TODAY (sliced) is today's entry under the same simulation.

T3b and ANYb (swings 2/2 and a reward of 1.5 x the risk: the other reading of "3:2") were
pre-registered before the owner clarified the rule (2026-12-30); they are kept as diagnostics,
"not the owner's rule", out of the verdict and the variant count.

Nothing here is tuned; the variants were fixed and committed before the run. Bars only: a trigger
candle is used once closed, a swing once its 2nd right-hand bar has closed, the worse order inside
a bar. The live journal is read with GET only; a missing candle is missing, never filled in.
"""

import bisect
import json
import math
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.research import direction as di
from agentic_daytrade_lab.research import entry_places as ep
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.entry_places import TICK, Decision, Side, Tape, on_grid
from agentic_daytrade_lab.research.first_exit_target import LIVE
from agentic_daytrade_lab.research.playbook_replay import (
    Replay,
    ReplayTrade,
    RepricedWalls,
    first_bar_at,
)
from agentic_daytrade_lab.research.store import DERIBIT_PERP, ResearchStore
from agentic_daytrade_lab.trading import exits

KEY = "entry-triggers"
OOS_FROM = ps.OOS_FROM
"""Out of sample from 2026-11-26 (`playbook_study.OOS_FROM`)."""
DEPTHS = (0.0, 0.25, 0.5)
TRIGGERS = ("T1", "T2", "T3a", "ANYa", "T3b", "ANYb")
DIAGNOSTIC = frozenset({"T3b", "ANYb"})
"""The other reading of "3:2", dropped by the owner's clarification: reported, never judged."""
STOPS = ("swing", "tight")
SWING_LOOKBACK = 40
"""The 30 s bars (20 min) looked back over for T3's swings."""
RR_MIN = 1.5
"""T3b (a diagnostic): the reward to the first target at least this times the risk."""
SLICES = ep.SLICES
TAKER = ep.TAKER
MIN_BUCKET = ep.MIN_BUCKET
SESSIONS = ep.SESSIONS
BASE = "TODAY"
LIVE_FIRST = date(2026, 12, 19)
ENTRY_LOOKBACK = 720
"""Part 1: the 30 s bars (6 h) looked back over from a fill for the price's entry into the range."""


# --------------------------------------------------------------------------- the variants


Kind = Literal["today", "trigger", "place"]


@dataclass(frozen=True)
class Variant:
    vid: str
    name: str
    kind: Kind
    depth: float = 0.0
    trigger: str = ""
    stop: str = "swing"
    place: str = ""  # study 2's place, for kind "place"
    gated: bool = True

    @property
    def diagnostic(self) -> bool:
        """T3b/ANYb (not the owner's rule) and the post-hoc ungated runs: reported, not judged."""
        return self.trigger in DIAGNOSTIC or not self.gated

    @property
    def tested(self) -> bool:
        """One of the pre-registered trigger variants the verdict judges."""
        return self.kind == "trigger" and not self.diagnostic


_TRIGGER_NAMES = {
    "T1": "a hammer",
    "T2": "2-3 candles blended into a hammer",
    "T3a": "an inner breakout of the 3:2 swings (3 left / 2 right)",
    "ANYa": "the first of T1, T2, T3a",
    "T3b": "an inner breakout, swings 2/2, reward >= 1.5 x risk (not the owner's rule)",
    "ANYb": "the first of T1, T2, T3b (not the owner's rule)",
}


def _variants() -> tuple[Variant, ...]:
    out = [
        Variant(BASE, "today's entry, sliced: a stop at each 30 s close, moved by each", "today"),
        Variant(
            "TODAY-1P", "study 2's TODAY: the whole trade at its first fill", "place", place="TODAY"
        ),
        Variant(
            "F25", "study 2's F25: a limit 25 % into the range, one price", "place", place="F25"
        ),
        Variant("WALL", "study 2's WALL: a limit at the wall, one price", "place", place="WALL"),
        Variant(
            "AVERAGE",
            "study 2's AVERAGE: a limit at EMA 9/SMA 20/VWAP, one price",
            "place",
            place="AVERAGE",
        ),
    ]
    for stop in STOPS:
        for d in DEPTHS:
            for trig in TRIGGERS:
                vid = f"D{round(d * 100):02d}-{trig}" + ("-tight" if stop == "tight" else "")
                name = (f"armed {d:.0%} deep, {_TRIGGER_NAMES[trig]}"
                        + (", the trigger candle's stop" if stop == "tight" else ""))  # fmt: skip
                out.append(Variant(vid, name, "trigger", d, trig, stop))
    for d in DEPTHS:  # added after the first run (post hoc): the gate blocked most triggers
        out.append(Variant(f"D{round(d * 100):02d}-ANYa-NG", f"armed {d:.0%} deep, the first "
                           "of T1, T2, T3a, without the flow gate (post hoc)", "trigger", d,
                           "ANYa", gated=False))  # fmt: skip
    return tuple(out)


VARIANTS = _variants()
BY_ID = {v.vid: v for v in VARIANTS}
TESTED = tuple(v for v in VARIANTS if v.tested)


# --------------------------------------------------------------------------- the candles


Bar = tuple[float, float, float, float]  # open, high, low, close


def hammer(bar: Bar, side: Side) -> bool:
    """T1's test: the wick on the stop side (a buy: the lower one) at least twice the body and
    60 % of the high-low, the close in the third away from it (a buy: the upper third)."""
    o, h, lo, c = bar
    span = h - lo
    if span <= 0:
        return False
    body = abs(c - o)
    if side == 1:
        wick, placed = min(o, c) - lo, c >= h - span / 3 - 1e-9
    else:
        wick, placed = h - max(o, c), c <= lo + span / 3 + 1e-9
    return wick >= 2 * body - 1e-9 and wick >= 0.6 * span - 1e-9 and placed


def merge(bars: Sequence[Bar]) -> Bar:
    """Consecutive candles as one: the first open, the highest high, the lowest low, the last
    close."""
    return (bars[0][0], max(b[1] for b in bars), min(b[2] for b in bars), bars[-1][3])


def bar_at(tape: Tape, j: int) -> Bar:
    return (tape.o[j], tape.h[j], tape.lo[j], tape.c[j])


def is_swing_low(lo: Sequence[float], i: int, left: int, right: int, known: int | None = None,
                 ) -> bool:  # fmt: skip
    """The owner's 3:2 rule (left 3, right 2): the `left` candles before it and the `right`
    after it all have higher lows. Known only once the last right-hand candle has closed: with
    `known` the last closed bar, a swing needs i + right <= known."""
    last = len(lo) - 1 if known is None else min(known, len(lo) - 1)
    if i - left < 0 or i + right > last:
        return False
    return all(lo[i] < lo[i - a] for a in range(1, left + 1)) and all(
        lo[i] < lo[i + b] for b in range(1, right + 1)
    )


def is_swing_high(h: Sequence[float], i: int, left: int, right: int, known: int | None = None,
                  ) -> bool:  # fmt: skip
    """The mirror: the candles on both sides have lower highs."""
    last = len(h) - 1 if known is None else min(known, len(h) - 1)
    if i - left < 0 or i + right > last:
        return False
    return all(h[i] > h[i - a] for a in range(1, left + 1)) and all(
        h[i] > h[i + b] for b in range(1, right + 1)
    )


@dataclass(frozen=True)
class Trigger:
    kind: str  # "T1", "T2", "T3a", "T3b"
    high: float  # the trigger candle's
    low: float


def t1(tape: Tape, d: Decision, j: int) -> Trigger | None:
    bar = bar_at(tape, j)
    return Trigger("T1", bar[1], bar[2]) if hammer(bar, d.side) else None


def t2(tape: Tape, d: Decision, j: int) -> Trigger | None:
    for n in (2, 3):
        if j - n + 1 < 0:
            break
        if any(tape.t[i + 1] - tape.t[i] != 30 for i in range(j - n + 1, j)):
            break  # not consecutive: a gap in the bars
        m = merge([bar_at(tape, i) for i in range(j - n + 1, j + 1)])
        if hammer(m, d.side):
            return Trigger("T2", m[1], m[2])
    return None


def t3(tape: Tape, d: Decision, j: int, left: int, right: int, kind: str) -> Trigger | None:
    """At bar j's close: a swing low inside the range (from the decision's 5-minute candle on),
    then the first close above the last swing high, both confirmed by bar j (their last
    right-hand candle closed at or before j). Mirrored for a sell."""
    side = d.side
    start = max(0, j - SWING_LOOKBACK)
    first = max(0, d.k - 9)  # the decision's own 5-minute candle
    own, other = (tape.lo, tape.h) if side == 1 else (tape.h, tape.lo)
    own_swing = is_swing_low if side == 1 else is_swing_high
    other_swing = is_swing_high if side == 1 else is_swing_low
    # a swing at i is known at the close of bar i + right: only i + right <= j counts
    inside = any(
        own_swing(own, i, left, right, j) and d.in_range(own[i])
        for i in range(max(start, first), j - right + 1)
    )
    if not inside or j < 1:
        return None
    level = None
    for i in range(j - right, start - 1, -1):
        if other_swing(other, i, left, right, j):
            level = other[i]
            break
    if level is None:
        return None
    c, before = tape.c[j], tape.c[j - 1]
    if side * (c - level) > 0 and side * (before - level) <= 0:
        return Trigger(kind, tape.h[j], tape.lo[j])
    return None


def depth(d: Decision, price: float) -> float:
    """How far into the range, from the border the price enters through: 0 that border, 0.5 the
    wall, 1 the far border (a buy: the range's low); below 0 on the entry side's edge."""
    w = d.width
    if w <= 0:
        return math.nan
    return (d.range_high - price) / w if d.side == 1 else (price - d.range_low) / w


def first_target(tape: Tape, d: Decision, j: int, price: float, stop: float) -> float | None:
    """The bot's first resting exit for a one-slice position at `price`, with the walls row and
    the last 5-minute market at bar j's close (None: no row, no market or no exit)."""
    row = tape.rows[j] if j < len(tape.rows) else None
    market = tape.market(tape.five_before(j + 1))
    if row is None or market is None:
        return None
    sname: exits.Side = "long" if d.side == 1 else "short"
    usd = d.slice_usd if d.slice_usd > 0 else 10_000.0
    own = (d.range_low, d.range_high)
    pos = exits.Position(sname, (exits.Slice("s1", price, usd, usd, stop),), entry_range=own)
    pos = exits.aim(pos, exits.wall_ranges(row, sname), own, tape.c[j])
    prices = [r.price for r in exits.resting_exits(pos, market, tape.settings)
              if d.side * (r.price - price) > 0]  # fmt: skip
    return min(prices, key=lambda p: abs(p - price)) if prices else None


Target = Callable[[Tape, Decision, int, float, float], float | None]


def find_trigger(tape: Tape, d: Decision, j: int, trig: str, stop_kind: str,
                 target: Target = first_target) -> Trigger | None:  # fmt: skip
    """The variant's trigger at bar j's close, if one fires (ANY: the first of its three)."""
    order = {"T1": ("T1",), "T2": ("T2",), "T3a": ("T3a",), "T3b": ("T3b",),
             "ANYa": ("T1", "T2", "T3a"), "ANYb": ("T1", "T2", "T3b")}[trig]  # fmt: skip
    for kind in order:
        got: Trigger | None
        if kind == "T1":
            got = t1(tape, d, j)
        elif kind == "T2":
            got = t2(tape, d, j)
        elif kind == "T3a":
            got = t3(tape, d, j, 3, 2, "T3a")
        else:
            got = t3(tape, d, j, 2, 2, "T3b")
            if got is not None:
                price = order_price(got, d.side) + d.side * TICK
                stop = slice_stop(d, got, stop_kind)
                aim = target(tape, d, j, price, stop)
                risk = d.side * (price - stop)
                if aim is None or risk <= 0 or d.side * (aim - price) < RR_MIN * risk:
                    got = None
        if got is not None:
            return got
    return None


def order_price(trig: Trigger, side: Side) -> float:
    """The stop entry's trigger: one tick beyond the trigger candle (a buy: above its high)."""
    return trig.high + TICK if side == 1 else trig.low - TICK


def slice_stop(d: Decision, trig: Trigger | None, stop_kind: str) -> float:
    """The PRD's stop, or ("tight") one tick beyond the trigger candle, never farther."""
    if stop_kind != "tight" or trig is None:
        return d.stop
    tight = on_grid(trig.low - TICK if d.side == 1 else trig.high + TICK, d.side)
    return tight if d.side * (tight - d.stop) > 0 else d.stop


# --------------------------------------------------------------------------- the slices


@dataclass(frozen=True)
class SliceFill:
    k: int  # the bar it filled in
    price: float
    stop: float
    trig_k: int  # the bar whose close placed it
    kind: str  # "TODAY", "T1", ...


def armed_at(tape: Tape, d: Decision, need: float, bars: Sequence[int]) -> int | None:
    """The first bar by which the price has gone `need` into the range: the decision's close,
    then each later bar's adverse extreme (a buy: its low)."""
    if depth(d, tape.c[d.k]) >= need - 1e-9:
        return d.k
    for j in bars:
        extreme = tape.lo[j] if d.side == 1 else tape.h[j]
        if depth(d, extreme) >= need - 1e-9:
            return j
    return None


def today_fills(tape: Tape, d: Decision, gate: Callable[[int], bool]) -> list[SliceFill]:
    """Today's entry, sliced: a stop at each 30 s close inside the range and its edge, short of
    the stop, with the gate go; filled, the next slice's stop is placed at the next close."""
    fills: list[SliceFill] = []
    working: tuple[float, int] | None = None
    c = tape.c[d.k]
    if d.in_zone(c) and d.short_of_stop(c) and gate(d.k):
        working = (c, d.k)
    for j in ep.window(tape, d):
        if working is not None:
            price = ep.stop_fill(tape, j, d.side, working[0])
            if price is not None:
                fills.append(SliceFill(j, price, d.stop, working[1], "TODAY"))
                working = None
                if len(fills) == SLICES:
                    break
        c = tape.c[j]
        working = (c, j) if d.in_zone(c) and d.short_of_stop(c) and gate(j) else None
    return fills


def trigger_fills(tape: Tape, d: Decision, v: Variant, gate: Callable[[int], bool],
                  target: Target = first_target) -> tuple[list[SliceFill], str]:  # fmt: skip
    """The variant's slices over the decision's lifetime, and, with none, why."""
    if not v.gated:

        def gate(j: int) -> bool:
            return True

    bars = list(ep.window(tape, d))
    armed = armed_at(tape, d, v.depth, bars)
    if armed is None:
        return [], "never armed"
    fills: list[SliceFill] = []
    working: tuple[float, float, int, str] | None = None  # trigger, stop, its bar, its kind
    seen = blocked = False
    for j in [d.k, *bars]:
        if j > d.k and working is not None:
            price = ep.stop_fill(tape, j, d.side, working[0])
            if price is not None:
                fills.append(SliceFill(j, price, working[1], working[2], working[3]))
                working = None
                if len(fills) == SLICES:
                    break
        if j < armed:
            continue
        trig = find_trigger(tape, d, j, v.trigger, v.stop, target)
        if not gate(j):
            if trig is not None:
                seen = blocked = True
            working = None
            continue
        if trig is None:
            continue
        seen = True
        at = order_price(trig, d.side)
        stop = slice_stop(d, trig, v.stop)
        if d.in_zone(at) and d.side * (at - stop) >= TICK - 1e-9:
            working = (at, stop, j, trig.kind)
    if fills:
        return fills, ""
    if not seen:
        return [], "no trigger in the decision's lifetime"
    if blocked and working is None:
        return [], "gate no-go"
    return [], "not reached"


# --------------------------------------------------------------------------- the trade


@dataclass
class TOutcome(ep.Outcome):
    """Study 2's outcome, with the slices: their number, depths and the seconds to the first."""

    slices: int = 0
    depth_first: float = math.nan
    depth_avg: float = math.nan
    first_secs: float = math.nan  # from the decision's close to the first fill's bar's close
    kind: str = ""  # the first slice's trigger
    fill_ks: list[int] = field(default_factory=list)


def follow_build(tape: Tape, d: Decision, fills: Sequence[SliceFill]) -> TOutcome:
    """The trade built from `fills` (each one slice of B / 5, taker), led by the bot's exits the
    way study 2's `follow` does. A slice is taken only while the build lasts: it ends at the
    first stop that fires or the first exit taken. In the bar a slice fills, the worse order: a
    bar that reaches its stop stops it."""
    side = d.side
    sname: exits.Side = "long" if side == 1 else "short"
    usd = d.slice_usd
    own = (d.range_low, d.range_high)
    first = fills[0]
    out = TOutcome("", True, fill_k=first.k, maker=False, kind=first.kind)
    out.depth_first = depth(d, first.price)
    out.first_secs = float(tape.t[first.k] - tape.t[d.k])
    if tape.agg[first.k]:
        net = side * (tape.buy[first.k] - tape.sell[first.k])
        out.tt = "ours ahead" if net > 0 else "theirs ahead"
    pos: exits.Position | None = None
    taken: list[SliceFill] = []
    building = True
    pending = list(fills)
    best = worst = first.price

    def book(exit_price: float, amount: float, taker: bool, entry: float) -> None:
        f = (TAKER if taker else ep.MAKER) * amount / exit_price
        out.pnl_btc += side * amount * (1 / entry - 1 / exit_price) - f
        out.fees_btc += f

    def entry_of(label: str) -> float:
        assert pos is not None
        return next(s.fill_price for s in pos.slices if s.label == label)

    def add(f: SliceFill) -> None:
        nonlocal pos
        s = exits.Slice(f"s{len(taken) + 1}", f.price, usd, usd, f.stop)
        pos = (exits.Position(sname, (s,), entry_range=own) if pos is None
               else replace(pos, slices=(*pos.slices, s)))  # fmt: skip
        taken.append(f)
        fee = TAKER * usd / f.price
        out.pnl_btc -= fee
        out.fees_btc += fee
        out.notional_btc += usd / f.price

    def stops(k: int) -> float | None:
        nonlocal pos
        assert pos is not None
        o = tape.o[k]
        adverse = tape.lo[k] if side == 1 else tape.h[k]
        fired: float | None = None
        kept = []
        for s in pos.slices:
            if s.size > 1e-9 and side * (adverse - s.stop) <= 0:
                at = (o if side * (o - s.stop) <= 0 else s.stop) - side * TICK
                book(at, s.size, True, s.fill_price)
                kept.append(replace(s, size=0.0))
                fired = at if fired is None or side * (at - fired) < 0 else fired
            else:
                kept.append(s)
        pos = replace(pos, slices=tuple(kept))
        return fired

    def take(dec: exits.ExitDecision, at: float | None, taker: bool) -> None:
        for st in dec.steps:
            for label, amount in st.allocations:
                if amount > 1e-9:
                    book(st.price if at is None else at, amount, taker, entry_of(label))
                    out.first_exit = True

    def close_of(k: int) -> None:
        nonlocal pos
        assert pos is not None
        row = tape.rows[k]
        if row is not None and pos.size > 1e-9:
            ranges = exits.wall_ranges(row, sname)
            pos = exits.aim(pos, ranges, own, tape.c[k])
            if k >= 2 and tape.c30:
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
    end = min(len(tape), first.k + 1 + ep.HORIZON_BARS)
    k = first.k
    for k in range(first.k, end):
        if building and pending and pending[0].k == k:
            add(pending.pop(0))
        assert pos is not None
        best = max(best, tape.h[k]) if side == 1 else min(best, tape.lo[k])
        fired = stops(k)
        adverse = tape.lo[k] if side == 1 else tape.h[k]
        if fired is not None and pos.size <= 1e-9:
            adverse = fired
        worst = min(worst, adverse) if side == 1 else max(worst, adverse)
        if fired is not None:
            building = False
        if fired is None and k > first.k and pos.size > 1e-9:
            five = tape.five_before(k)
            market = tape.market(five)
            if market is not None:
                through = (tape.h[k] if side == 1 else tape.lo[k]) - side * TICK
                if planned is None or planned[0] != five or planned[1] != pos:
                    planned = (five, pos, exits.resting_exits(pos, market, tape.settings))
                if any(side * (through - o.price) >= 0 for o in planned[2]):
                    dec = exits.on_touch(pos, market, through, ep._now(tape, k), tape.settings,
                                         tape.c[k - 1])  # fmt: skip
                    take(dec, None, False)
                    pos = dec.position
        if pos.size > 1e-9:
            close_of(k)
        if out.first_exit or len(taken) == SLICES:
            building = False
        if not building:
            pending = []
        if pos.size <= 1e-9 and not pending:
            return _finish(out, d, taken, best, worst, k, "exits and stops")
    assert pos is not None
    left = pos.size
    if left > 1e-9:
        for s in pos.slices:
            if s.size > 1e-9:
                book(tape.c[k] - side * TICK, s.size, True, s.fill_price)
    why = "the 24 h horizon" if end == first.k + 1 + ep.HORIZON_BARS else "the end of the data"
    return _finish(out, d, taken, best, worst, k, why if left > 1e-9 else "exits and stops")


def _finish(out: TOutcome, d: Decision, taken: Sequence[SliceFill], best: float, worst: float,
            k: int, why: str) -> TOutcome:  # fmt: skip
    """The average entry (equal USD slices: the harmonic mean), its depth, the stop distance
    (the slices' mean), and MAE/MFE from the average entry."""
    side = d.side
    avg = len(taken) / sum(1 / f.price for f in taken)
    out.slices = len(taken)
    out.fill_ks = [f.k for f in taken]
    out.fill_price = avg
    out.depth_avg = depth(d, avg)
    out.stop_bp = statistics.fmean(abs(f.price - f.stop) / f.price * 1e4 for f in taken)
    out.mfe_bp = max(0.0, side * (best - avg)) / avg * 1e4
    out.mae_bp = max(0.0, side * (avg - worst)) / avg * 1e4
    out.close_k = k
    out.ended = why
    return out


def simulate(tape: Tape, d: Decision, v: Variant, gate: Callable[[int], bool] | None = None,
             target: Target = first_target,
             memo: dict[tuple[SliceFill, ...], TOutcome] | None = None) -> TOutcome:  # fmt: skip
    """The variant on decision `d`: its slices, then the trade they build, to its end. `memo`
    reuses the trade of an identical set of slices (variants often agree)."""
    if gate is None:

        def gate(j: int) -> bool:
            return tape.gate_of(j, d.direction)

    if v.kind == "place":
        o = ep.simulate(tape, d, ep.BY_ID[v.place])
        t = TOutcome(**asdict(o))
        t.pid = v.vid
        if t.filled:
            t.slices = SLICES
            t.depth_first = t.depth_avg = depth(d, t.fill_price)
            t.first_secs = float(tape.t[t.fill_k] - tape.t[d.k])
            t.fill_ks = [t.fill_k] * SLICES
        return t
    if v.kind == "today":
        fills, why = today_fills(tape, d, gate), "not reached or gate no-go"
    else:
        fills, why = trigger_fills(tape, d, v, gate, target)
    if not fills:
        return TOutcome(v.vid, False, why)
    key = tuple(fills)
    if memo is not None and key in memo:
        return replace(memo[key], pid=v.vid, fill_ks=list(memo[key].fill_ks))
    got = follow_build(tape, d, fills)
    got.pid = v.vid
    if memo is not None:
        memo[key] = got
    return got


def simulate_all(tape: Tape, decisions: Sequence[Decision], variants: Sequence[Variant] = VARIANTS,
                 say: Callable[[str], None] = print) -> dict[str, list[TOutcome]]:  # fmt: skip
    out: dict[str, list[TOutcome]] = {v.vid: [] for v in variants}
    t0 = time.monotonic()
    for i, d in enumerate(decisions):
        tape.forget_before(tape.five_before(d.k) - 1)
        cache: dict[int, bool] = {}

        def gate(j: int, d: Decision = d, cache: dict[int, bool] = cache) -> bool:
            if j not in cache:
                cache[j] = tape.gate_of(j, d.direction)
            return cache[j]

        memo: dict[tuple[SliceFill, ...], TOutcome] = {}
        for v in variants:
            out[v.vid].append(simulate(tape, d, v, gate, memo=memo))
        if i and i % 500 == 0:
            say(f"  {i:,} / {len(decisions):,} decisions, {time.monotonic() - t0:.0f} s")
    return out


# --------------------------------------------------------------------------- sigma-defence


def sigma_defence(path: Path, decisions: Sequence[Decision]) -> list[bool | None]:
    """Study 3's sigma-defence label for each decision, matched on its time and direction: the wall
    range within one width of a ±1/±2 sigma level and the decision in the wall's defence direction.
    None: no matching row, or the row has no sigma."""
    import pyarrow.parquet as pq

    table = pq.read_table(path, columns=["kind", "time", "direction", "f_sigma_widths"])
    rows: dict[tuple[int, str], float | None] = {}
    for r in table.to_pylist():
        if r["kind"] != di.DECISION:
            continue
        t = r["time"]
        when = t if isinstance(t, datetime) else datetime.fromisoformat(str(t))
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        rows[(int(when.timestamp()), str(r["direction"]))] = r["f_sigma_widths"]
    out: list[bool | None] = []
    for d in decisions:
        w = rows.get((int(d.time.timestamp()), d.direction))
        if w is None:
            out.append(None)
            continue
        defence = (d.wall_side == "put" and d.direction == "buy") or (
            d.wall_side == "call" and d.direction == "sell"
        )
        out.append(bool(w < 1.0 and defence))
    return out


# --------------------------------------------------------------------------- part 1: timing


@dataclass(frozen=True)
class SliceTiming:
    source: str  # "live" or "replay"
    trade: str
    label: str  # "E1".."E5"; the replay's other entries: "pullback", "re-entry", "add"...
    side: str
    fill: float  # epoch s
    price: float
    range_low: float
    range_high: float
    decided: float  # the trade's 5-minute decision, epoch s
    governing: float | None  # the 5-minute decision the slice was placed under (live)
    entry_early: float | None  # the price's entry into the range: the earliest reading
    entry_late: float | None  # and the latest (equal when read to the second)
    session: str

    @property
    def depth(self) -> float:
        w = self.range_high - self.range_low
        if w <= 0:
            return math.nan
        if self.side == "buy":
            return (self.range_high - self.price) / w
        return (self.price - self.range_low) / w

    @property
    def from_decision(self) -> float:
        return self.fill - self.decided

    @property
    def from_governing(self) -> float | None:
        """From the 5-minute decision the slice was placed under (live: its journaled candle;
        the replay: the last 5-minute close before the fill, which renews the decision)."""
        if self.governing is not None:
            return self.fill - self.governing
        if self.source == "replay":
            return self.fill - (self.fill - 1) // 300 * 300
        return None

    @property
    def from_entry_long(self) -> float | None:
        return None if self.entry_early is None else self.fill - self.entry_early

    @property
    def from_entry_short(self) -> float | None:
        return None if self.entry_late is None else self.fill - self.entry_late


def entry_bar(t: Sequence[int] | np.ndarray, h: Sequence[float] | np.ndarray,
              lo: Sequence[float] | np.ndarray, k: int, low: float, high: float,
              lookback: int = ENTRY_LOOKBACK) -> int | None:  # fmt: skip
    """The first 30 s bar touching [low, high] after the last bar entirely outside it, looking
    back from bar k (None: no bar outside it within `lookback`, or a gap in the bars)."""
    j = k
    while j >= 0 and k - j <= lookback:
        if h[j] < low or lo[j] > high:
            return j + 1 if j < k else None
        if j > 0 and int(t[j]) - int(t[j - 1]) != 30:
            return None  # a gap: the entry is not known
        j -= 1
    return None


def _session(epoch: float) -> str:
    h = datetime.fromtimestamp(epoch, tz=UTC).hour
    return SESSIONS[0] if h < 8 else SESSIONS[1] if h < 13 else SESSIONS[2]


def live_timing(journals: Sequence[dict[str, Any]], t: np.ndarray, h: np.ndarray,
                lo: np.ndarray) -> list[SliceTiming]:  # fmt: skip
    """Each live entry slice (E1-E5) of the journal's trades, with its timing on the 30 s bars
    (`t` the bar starts): the entry is read to its bar (its start and its end)."""
    trades: dict[str, dict[str, Any]] = {}
    for j in journals:
        for tr in j.get("trades") or []:
            trades[str(tr["trade_id"])] = tr
    out = []
    for tr in trades.values():
        if tr.get("range_low") is None or tr.get("range_high") is None or not tr.get("decided_at"):
            continue
        lo_r, hi_r = float(tr["range_low"]), float(tr["range_high"])
        decided = di._iso(tr["decided_at"]).timestamp()
        for e in tr.get("events") or []:
            if e.get("kind") != "entry" or not e.get("price"):
                continue
            fill = di._iso(e["time"]).timestamp()
            ev = e.get("evidence") or {}
            gov = di._iso(ev["candle_time"]).timestamp() if ev.get("candle_time") else None
            k = bisect.bisect_right(t, fill) - 1
            early = late = None
            if k >= 0 and fill - float(t[k]) <= 30:
                b = entry_bar(t, h, lo, k, lo_r, hi_r)
                if b is not None:
                    early, late = float(t[b]), min(float(t[b]) + 30, fill)
            out.append(SliceTiming("live", str(tr["trade_id"]), str(e.get("label") or ""),
                                   str(tr.get("side")), fill, float(e["price"]), lo_r, hi_r,
                                   decided, gov, early, late, _session(fill)))  # fmt: skip
    return out


def _label(fill_label: str) -> str:
    tail = fill_label.split("-", 1)[1] if "-" in fill_label else fill_label
    if tail.isdigit():
        return f"E{tail}"
    for prefix, name in (("pb", "pullback"), ("re", "re-entry"), ("fa", "favour add"),
                         ("add", "breakout add"), ("s", "setup")):  # fmt: skip
        if tail.startswith(prefix):
            return name
    return tail


def replay_timing(trades: Sequence[ReplayTrade], t: np.ndarray, h: np.ndarray, lo: np.ndarray,
                  seconds: Callable[[int], tuple[list[float], ...] | None]
                  ) -> list[SliceTiming]:  # fmt: skip
    """Each replay entry fill, its second read from the 1 s bars where they exist (`seconds`:
    the 30 one-second bars of the 30 s bar starting at an epoch second); else the 30 s bar's
    end (the fill) and start (the entry)."""
    out = []
    for tr in trades:
        side = tr.side
        lo_r, hi_r = tr.range_low, tr.range_high
        decided = tr.decided_at.timestamp()
        for f in tr.fills:
            if f.kind != "entry":
                continue
            stamp = f.time.timestamp()
            k = bisect.bisect_right(t, stamp - 1) - 1
            if k < 0:
                continue
            fill = stamp
            secs = seconds(int(t[k]))
            if secs is not None:
                for s in range(30):
                    hit = (
                        secs[1][s] >= f.price - TICK if side == 1 else secs[2][s] <= f.price + TICK
                    )
                    if hit:
                        fill = min(stamp, float(t[k]) + s + 1)
                        break
            early = late = None
            b = entry_bar(t, h, lo, k, lo_r, hi_r)
            if b is not None:
                early, late = float(t[b]), float(t[b]) + 30
                sb = seconds(int(t[b]))
                if sb is not None:
                    for s in range(30):
                        if sb[2][s] <= hi_r and sb[1][s] >= lo_r:
                            early = late = float(t[b]) + s
                            break
                late = min(late, fill)
                early = min(early, fill)
            out.append(SliceTiming("replay", str(tr.number), _label(f.label), tr.direction,
                                   fill, f.price, lo_r, hi_r, decided, None, early, late,
                                   _session(fill)))  # fmt: skip
    return out


def _q(xs: Sequence[float], q: float) -> float:
    ys = sorted(x for x in xs if math.isfinite(x))
    if not ys:
        return math.nan
    i = q * (len(ys) - 1)
    a, b = math.floor(i), math.ceil(i)
    return ys[a] + (ys[b] - ys[a]) * (i - a)


def _share(xs: Sequence[float | None], limit: float) -> tuple[float, int]:
    ok = [x for x in xs if x is not None and math.isfinite(x)]
    return (sum(x <= limit for x in ok) / len(ok) if ok else math.nan, len(ok))


BUILD = frozenset(f"E{i}" for i in range(1, SLICES + 1))


def renumber(rows: Sequence[SliceTiming]) -> list[SliceTiming]:
    """The replay's build slices as E1, E2... in their fill order within the trade (the replay
    numbers its orders, filled or not: E1, E2, E4 when order 3 did not fill)."""
    seen: dict[tuple[str, str], int] = {}
    out = []
    for r in sorted(rows, key=lambda r: (r.source, r.trade, r.fill)):
        if r.source == "replay" and r.label.startswith("E") and r.label[1:].isdigit():
            n = seen.get((r.source, r.trade), 0) + 1
            seen[(r.source, r.trade)] = n
            r = replace(r, label=f"E{n}")
        out.append(r)
    return out


def timing_summary(rows: Sequence[SliceTiming]) -> dict[str, Any]:
    """Per slice label and all E1-E5: the medians and quartiles of the delays, the shares within
    60 and 90 s, and the depth."""
    groups: dict[str, list[SliceTiming]] = {}
    for r in rows:
        groups.setdefault(r.label, []).append(r)
    build = [r for r in rows if r.label in BUILD]
    out: dict[str, Any] = {}
    for name, rs in [("E1-E5", build), *sorted(groups.items())]:
        if not rs:
            continue
        fd = [r.from_decision for r in rs]
        fg = [x for x in (r.from_governing for r in rs) if x is not None]
        el = [r.from_entry_long for r in rs]
        es = [r.from_entry_short for r in rs]
        dp = [r.depth for r in rs]
        out[name] = {
            "n": len(rs),
            "decision_median_s": _q(fd, 0.5),
            "decision_q25_s": _q(fd, 0.25),
            "decision_q75_s": _q(fd, 0.75),
            "decision_60": _share(fd, 60)[0],
            "decision_90": _share(fd, 90)[0],
            "governing_median_s": _q(fg, 0.5),
            "governing_60": _share(fg, 60)[0],
            "governing_90": _share(fg, 90)[0],
            "governing_n": len(fg),
            "entry_n": _share(el, 60)[1],
            "entry_median_long_s": _q([x for x in el if x is not None], 0.5),
            "entry_median_short_s": _q([x for x in es if x is not None], 0.5),
            "entry_60_long": _share(el, 60)[0],
            "entry_60_short": _share(es, 60)[0],
            "entry_90_long": _share(el, 90)[0],
            "entry_90_short": _share(es, 90)[0],
            "depth_median": _q(dp, 0.5),
            "depth_q25": _q(dp, 0.25),
            "depth_q75": _q(dp, 0.75),
            "depth_beyond": sum(x < 0 for x in dp) / len(dp),
            "depth_0_25": sum(0 <= x < 0.25 for x in dp) / len(dp),
            "depth_25_50": sum(0.25 <= x < 0.5 for x in dp) / len(dp),
            "depth_50_plus": sum(x >= 0.5 for x in dp) / len(dp),
        }
    return out


# --------------------------------------------------------------------------- the results


@dataclass
class Results:
    decisions: list[Decision]
    outcomes: dict[str, list[TOutcome]]
    sigma: list[bool | None]
    first: date
    last: date
    seconds: float = math.nan

    def pairs(self, vid: str, sample: str = "all", cond: str = "a",
              key: Callable[[Decision, TOutcome], bool] | None = None,
              ) -> list[tuple[Decision, TOutcome]]:  # fmt: skip
        out = []
        for d, o, s in zip(self.decisions, self.outcomes[vid], self.sigma, strict=True):
            if (sample == "in" and d.time.date() >= OOS_FROM) or (
                sample == "out" and d.time.date() < OOS_FROM
            ):
                continue
            if cond == "b" and d.right != "right":
                continue
            if cond == "c" and not s:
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
        "sigma": res.sigma,
        "decisions": [
            {**{k: v for k, v in asdict(d).items() if k != "time"}, "time": d.time.isoformat()}
            for d in res.decisions
        ],
        "outcomes": {
            vid: [ep._finite(asdict(o)) for o in os_] for vid, os_ in res.outcomes.items()
        },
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
    outcomes: dict[str, list[TOutcome]] = {}
    for vid, os_ in body["outcomes"].items():
        outcomes[vid] = []
        for row in os_:
            clean: dict[str, Any] = {k: math.nan if v is None else v for k, v in row.items()}
            outcomes[vid].append(TOutcome(**clean))
    return Results(
        decisions,
        outcomes,
        body["sigma"],
        date.fromisoformat(body["first"]),
        date.fromisoformat(body["last"]),
        float(body.get("seconds") or math.nan),
    )


# --------------------------------------------------------------------------- the figures


@dataclass(frozen=True)
class VRow:
    base: ep.Row
    slices: float
    depth_first: float
    depth_avg: float
    first_secs: float  # median seconds from the decision's close to the first fill's bar
    delta: tuple[float, float, float]  # vs TODAY: point, low, high


def vrow(res: Results, vid: str, sample: str, cond: str) -> VRow:
    pairs: list[Any] = res.pairs(vid, sample, cond)
    row = ep.row_of(pairs, res.days(sample))
    done = [o for _, o in pairs if o.filled]
    delta: tuple[float, float, float] = (math.nan, math.nan, math.nan)
    if vid != BASE:
        base: list[Any] = res.pairs(BASE, sample, cond)
        delta = ep.diff_boot(pairs, base)
    return VRow(
        row,
        ep._mean([o.slices for o in done]),
        _q([o.depth_first for o in done], 0.5),
        _q([o.depth_avg for o in done], 0.5),
        _q([o.first_secs for o in done], 0.5),
        delta,
    )


def verdict(vid: str, res: Results) -> str:
    """The pre-registered rule, out of sample, every decision: CHALLENGER IN PAPER when it beats
    TODAY with the by-day interval of the difference above 0, n >= 30, and a better mean in at
    least two of the three sessions; ITERATE on a better point estimate; else REJECT. A
    diagnostic (T3b/ANYb) is not judged."""
    v = BY_ID[vid]
    oos: list[Any] = res.pairs(vid, "out", "a")
    base: list[Any] = res.pairs(BASE, "out", "a")
    n = sum(o.filled for _, o in oos)
    point, lo, _ = ep.diff_boot(oos, base)
    if not v.gated:
        return f"post-hoc diagnostic (no gate): not judged (Δ {_f(point)} bp, n {n})"
    if v.diagnostic:
        return f"diagnostic, not the owner's rule: not judged (Δ {_f(point)} bp, n {n})"
    if v.kind == "place":
        return f"reference (study 2's place, one price): Δ {_f(point)} bp, n {n}"
    if n < MIN_BUCKET:
        return f"REJECT: {n} trades out of sample, under {MIN_BUCKET}"
    if not math.isfinite(point) or point <= 0:
        return f"REJECT: no better than today's entry out of sample (Δ {_f(point)} bp)"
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
    return (f"ITERATE: a better point estimate out of sample (Δ {_f(point)} bp), the interval "
            f"includes 0; better in {better} of 3 sessions")  # fmt: skip


_f, _u, _pct, _ci = ep._f, ep._u, ep._pct, ep._ci

HEAD = [
    "| variant | decisions | filled | right moves missed | slices | depth 1st / avg | 1st fill s | "
    "MAE | MFE | stop bp | 1st target before stop | net bp/trade (95 % CI, by day) | "
    "Δ vs TODAY (95 % CI) | gross bp | fees bp | weekly B (95 % CI) | max DD B |",
    "|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|---:|---:|---|---:|",
]


def table(res: Results, sample: str, cond: str,
          variants: Sequence[Variant] = VARIANTS) -> tuple[list[str], dict[str, Any]]:  # fmt: skip
    lines = list(HEAD)
    side: dict[str, Any] = {}
    for v in variants:
        r = vrow(res, v.vid, sample, cond)
        b = r.base
        flag = " ⚠" if b.filled < MIN_BUCKET else ""
        tag = " (post hoc)" if not v.gated else " (diagnostic)" if v.diagnostic else ""
        delta = "—" if v.vid == BASE else f"{_f(r.delta[0])} {_ci((r.delta[1], r.delta[2]))}"
        lines.append(
            f"| {v.vid}{tag}{flag} | {b.decisions:,} | {b.filled:,} {_pct(b.fill_rate)} | "
            f"{_pct(b.missed_right)} | {_u(r.slices, 1)} | "
            f"{_pct(r.depth_first)} / {_pct(r.depth_avg)} | {_u(r.first_secs)} | "
            f"{_u(b.mae_bp)} | {_u(b.mfe_bp)} | {_u(b.stop_bp)} | {_pct(b.first_exit)} | "
            f"{_f(b.bp)} {_ci(b.bp_ci)} | {delta} | {_f(b.gross_bp)} | {_u(b.fee_bp, 1)} | "
            f"{_f(b.week_b, 3)} {_ci(b.week_ci, 3)} | {b.dd_b:.2f} |"
        )
        side[v.vid] = ep._finite({**asdict(b), "slices": r.slices, "depth_first": r.depth_first,
                                  "depth_avg": r.depth_avg, "first_secs": r.first_secs,
                                  "delta_bp": r.delta[0], "delta_ci": r.delta[1:]})  # fmt: skip
    return lines, side


SPLITS: tuple[tuple[str, Callable[[Decision, TOutcome], str]], ...] = (
    ("Session (UTC)", lambda d, o: d.session),
    ("Wall side", lambda d, o: d.wall_side),
    ("Gamma regime", lambda d, o: d.regime),
)


def split_table(res: Results, title: str, key: Callable[[Decision, TOutcome], str], sample: str,
                variants: Sequence[Variant]) -> list[str]:  # fmt: skip
    """One row a variant, one cell a bucket: trades / net bp (Δ vs TODAY's mean in the bucket)."""
    groups = sorted({key(d, o) for d, o in res.pairs(BASE, sample, "a")})
    lines = [f"| {title}: trades / net bp (Δ vs TODAY) | " + " | ".join(groups) + " |",
             "|---|" + "---:|" * len(groups)]  # fmt: skip
    base = {g: [o.bp for d, o in res.pairs(BASE, sample, "a") if o.filled and key(d, o) == g]
            for g in groups}  # fmt: skip
    for v in variants:
        cells = []
        for g in groups:
            bps = [o.bp for d, o in res.pairs(v.vid, sample, "a") if o.filled and key(d, o) == g]
            if not bps:
                cells.append("0")
                continue
            flag = "⚠" if len(bps) < MIN_BUCKET else ""
            dd = "" if v.vid == BASE or not base[g] else (
                f" ({_f(statistics.fmean(bps) - statistics.fmean(base[g]))})")  # fmt: skip
            cells.append(f"{len(bps)}{flag} / {_f(statistics.fmean(bps))}{dd}")
        lines.append(f"| {v.vid} | " + " | ".join(cells) + " |")
    return lines


def why_not(res: Results, variants: Sequence[Variant]) -> list[str]:
    lines = ["| variant | not filled: why (every decision, the whole period) | the first slice's "
             "trigger |", "|---|---|---|"]  # fmt: skip
    for v in variants:
        counts: dict[str, int] = {}
        kinds: dict[str, int] = {}
        for _, o in res.pairs(v.vid, "all", "a"):
            if not o.filled:
                counts[o.why] = counts.get(o.why, 0) + 1
            elif v.kind == "trigger":
                kinds[o.kind] = kinds.get(o.kind, 0) + 1
        text = "; ".join(f"{k} {n:,}" for k, n in sorted(counts.items(), key=lambda x: -x[1]))
        kt = "; ".join(f"{k} {n:,}" for k, n in sorted(kinds.items()))
        lines.append(f"| {v.vid} | {text or '—'} | {kt or '—'} |")
    return lines


def _two(a: str, b: str) -> str:
    return a if a == b else f"{a}-{b}"


def timing_lines(name: str, summary: dict[str, Any] | None, note: str) -> list[str]:
    if not summary:
        return [f"**{name}:** no slices (or the source was not reachable).", ""]
    lines = [
        f"**{name}.** {note}",
        "",
        "| slice | n | from the trade's decision: median s (IQR) | ≤ 60 s | ≤ 90 s | from the "
        "5-min decision it was placed under: median s, ≤ 60 / ≤ 90 s | from the price's entry "
        "into the range: median s (n) | ≤ 60 s | ≤ 90 s | depth: median (IQR) | beyond / 0-25 / "
        "25-50 / ≥ 50 % |",
        "|---|---:|---|---:|---:|---|---|---|---|---|---|",
    ]
    for label, s in summary.items():
        gov = ("—" if not s["governing_n"] else
               f"{_u(s['governing_median_s'])}, {_pct(s['governing_60'])} / "
               f"{_pct(s['governing_90'])}")  # fmt: skip
        lines.append(
            f"| {label} | {s['n']} | {_u(s['decision_median_s'])} ({_u(s['decision_q25_s'])}-"
            f"{_u(s['decision_q75_s'])}) | {_pct(s['decision_60'])} | {_pct(s['decision_90'])} | "
            f"{gov} | {_two(_u(s['entry_median_short_s']), _u(s['entry_median_long_s']))} "
            f"(n {s['entry_n']}) | {_two(_pct(s['entry_60_long']), _pct(s['entry_60_short']))} | "
            f"{_two(_pct(s['entry_90_long']), _pct(s['entry_90_short']))} | "
            f"{_pct(s['depth_median'])} ({_pct(s['depth_q25'])}-{_pct(s['depth_q75'])}) | "
            f"{_pct(s['depth_beyond'])} / {_pct(s['depth_0_25'])} / {_pct(s['depth_25_50'])} / "
            f"{_pct(s['depth_50_plus'])} |"
        )
    return [*lines, ""]


def render(res: Results, live: dict[str, Any] | None, replay: dict[str, Any] | None,
           live_span: tuple[date, date]) -> tuple[str, dict[str, Any]]:  # fmt: skip
    n = len(res.decisions)
    oos_n = sum(d.time.date() >= OOS_FROM for d in res.decisions)
    right = sum(d.right == "right" for d in res.decisions)
    sig = sum(bool(s) for s in res.sigma)
    sig_known = sum(s is not None for s in res.sigma)
    main = [v for v in VARIANTS if v.stop == "swing"]
    tight = [BY_ID[BASE], *(v for v in VARIANTS if v.stop == "tight")]
    diag = sum(v.diagnostic and v.gated for v in VARIANTS)
    post = sum(not v.gated for v in VARIANTS)
    lines = [
        f"### Results, {res.first} → {res.last} (backtest: study 2's decisions on rebuilt walls; "
        "each variant on every decision alone)",
        "",
        f"**{n:,} decisions** ({n - oos_n:,} in sample to {OOS_FROM - timedelta(days=1)}, "
        f"{oos_n:,} out of sample from {OOS_FROM}); right direction {right:,} ({right / n:.0%}); "
        f"sigma-defence {sig:,} (matched to study 3's rows: {sig_known:,} of {n:,}). "
        f"**Variants judged: {len(TESTED)}**; {diag} diagnostics (T3b, ANYb: not the owner's "
        f"rule), {post} post-hoc diagnostics (ANYa without the gate, added after the first run) "
        f"and {len(VARIANTS) - len(TESTED) - diag - post} baselines; none tuned.",
        "",
        "Net of fees, bp of the filled notional. depth: 0 % the border the price enters "
        "through, 50 % the wall, 100 % the far border; the first slice's and the average "
        "entry's, medians. 1st fill s: median seconds from the decision's close to the close of "
        "the first slice's bar. The intervals resample whole days. Weekly B and the drawdown: "
        "one trade at a time, in decision order. ⚠: under 30 trades.",
        "",
        "#### Part 1: when and where the slices fill",
        "",
        *timing_lines(
            f"Live (testnet, the journal, {live_span[0]} → {live_span[1]})",
            live,
            "The entry into the range is read on the monitor's 30 s candles: where two values "
            "are given, the first counts from the end of the 30 s bar the price entered in, "
            "the second from its start. A slice with no candles around it has no entry time.",
        ),
        *timing_lines(
            f"Backtest replay (the live rules, {res.first} → {res.last})",
            replay,
            "Fill and entry read to the second on the perpetual's 1 s bars (the spot days: the "
            "30 s bars). E1-E5 are the build's slices; the other rows are the replay's other "
            "entries.",
        ),
        "#### Part 2: the triggers",
    ]
    side: dict[str, Any] = {"first": str(res.first), "last": str(res.last), "decisions": n,
                            "oos_from": str(OOS_FROM), "right": right, "sigma_defence": sig,
                            "variants": {v.vid: v.name for v in VARIANTS},
                            "judged": [v.vid for v in TESTED],
                            "timing": {"live": live, "replay": replay}, "tables": {}}  # fmt: skip
    conds = (("a", "(a) every decision"),
             ("b", "(b) only decisions whose direction proved right: an oracle, an upper bound "
                   "that cannot be traded alone"),
             ("c", "(c) the sigma-defence decisions (study 3: the wall within one width of "
                   "±1/±2 sigma, in the defence direction)"))  # fmt: skip
    for cond, title in conds:
        for sample, sname in (("in", "in sample"), ("out", "out of sample")):
            t, s = table(res, sample, cond, main)
            lines += ["", f"##### {title}, {sname}: the PRD's stop", "", *t]
            side["tables"][f"{cond}-{sample}"] = s
    for sample, sname in (("in", "in sample"), ("out", "out of sample")):
        t, s = table(res, sample, "a", tight)
        lines += ["", f"##### The tighter stop (the trigger candle's), every decision, {sname}",
                  "", *t]  # fmt: skip
        side["tables"][f"tight-a-{sample}"] = s
    verdicts = {v.vid: verdict(v.vid, res) for v in VARIANTS if v.vid != BASE}
    side["verdicts"] = verdicts
    lines += ["", "##### Verdicts (the pre-registered rule: out of sample, every decision, "
              "against TODAY)", "", "| variant | verdict |", "|---|---|"]  # fmt: skip
    lines += [f"| {vid} | {v} |" for vid, v in verdicts.items()]
    for sample, sname in (("in", "in sample"), ("out", "out of sample")):
        lines += ["", f"##### Splits, every decision, the PRD's stop, {sname}"]
        for title, key in SPLITS:
            lines += ["", *split_table(res, title, key, sample, main)]
    lines += ["", "##### Why a variant did not fill, and what triggered its first slice", "",
              *why_not(res, main)]  # fmt: skip
    if math.isfinite(res.seconds):
        lines += ["", f"Capture and simulation: {res.seconds / 60:.0f} min."]
    return "\n".join(lines), ep._finite(side)


# --------------------------------------------------------------------------- the study


def cache_path(cache: Path, first: date, last: date) -> Path:
    return cache / f"{KEY}-{first}-{last}.json"


def timing_path(cache: Path, first: date, last: date) -> Path:
    return cache / f"timing-replay-{first}-{last}.json"


def _timing_rows(path: Path) -> list[SliceTiming]:
    return renumber([SliceTiming(**x) for x in json.loads(path.read_text())])


def write_block(report: Path, text: str, key: str) -> None:
    """`text` between `<!-- key:start -->` and `<!-- key:end -->` in `report` (the prose kept)."""
    start, end = f"<!-- {key}:start -->", f"<!-- {key}:end -->"
    body = report.read_text() if report.exists() else ""
    block = f"{start}\n{text}\n{end}"
    if start in body and end in body:
        a = body.index(start)
        b = body.index(end) + len(end)
        body = body[:a] + block + body[b:]
    else:
        body = body.rstrip("\n") + "\n\n" + block + "\n"
    write_text(report, body)


def study(
    store: ResearchStore,
    first: date,
    last: date,
    report: Path | None,
    cache: Path,
    report_only: bool = False,
    live_first: date = LIVE_FIRST,
    live_last: date | None = None,
    sigma_rows: Path | None = None,
    say: Callable[[str], None] = print,
) -> int:
    """Time the replay's slices and simulate every variant (once, cached), read the live
    journal (GET, cached), then write the report."""
    path = cache_path(cache, first, last)
    tpath = timing_path(cache, first, last)
    if not path.exists() or not tpath.exists():
        if report_only:
            say(f"nothing cached for {first} → {last} at {path}: run without --report-only")
            return 1
        t0 = time.monotonic()
        inputs = ps.load(store, first, last, seconds=True)
        if not inputs.chains:
            say("no option chains: run `adl-history import` first")
            return 1
        say(f"loaded in {time.monotonic() - t0:.0f} s")
        if not tpath.exists():
            rows = _replay_timing(inputs, first, last)
            write_text(tpath, json.dumps([asdict(r) for r in rows]))
            say(f"replay timed in {time.monotonic() - t0:.0f} s ({len(rows):,} entry fills)")
        if not path.exists():
            decisions, tape = ep.capture(inputs, first, last)
            say(f"{len(decisions):,} decisions in {time.monotonic() - t0:.0f} s; simulating "
                f"{len(VARIANTS)} variants")  # fmt: skip
            outcomes = simulate_all(tape, decisions, say=say)
            srows = sigma_rows or store.root / "direction-filters" / (
                f"rows-backtest-{first}-{last}.parquet")  # fmt: skip
            if srows.exists():
                sigma = sigma_defence(srows, decisions)
            else:
                say(f"no sigma rows at {srows}: condition (c) is empty")
                sigma = [None] * len(decisions)
            res = Results(decisions, outcomes, sigma, first, last, time.monotonic() - t0)
            save(path, res)
            say(f"done in {res.seconds / 60:.1f} min; cached at {path}")
    res = load(path)
    replay = timing_summary(_timing_rows(tpath))
    live_last = live_last or date.today()
    if report_only:
        lpath = cache / "timing-live.json"
        live = timing_summary(_timing_rows(lpath)) if lpath.exists() else None
    else:
        live = _live_summary(store, cache, live_first, live_last, say)
    text, side = render(res, live, replay, (live_first, live_last))
    say(text)
    if report is not None:
        write_block(report, text, f"{KEY}:results")
        body = {"updated": date.today().isoformat(), "doc": str(report), **side}
        sidecar = report.with_name(f"{KEY}.json")
        write_text(sidecar, json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


def _replay_timing(inputs: ps.Inputs, first: date, last: date) -> list[SliceTiming]:
    series, used = inputs.series(True)
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s != "deribit-perp"}
    walls = RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE)
    rep = Replay(series, walls, inputs.dvol_t, inputs.dvol, LIVE, ps.NO_LIMITS)
    start = first_bar_at(series, ps._midnight(first))
    end = first_bar_at(series, ps._midnight(last) + timedelta(days=1))
    run = rep.run(start, end)
    b = series.bars
    sec = inputs.sec

    def seconds(at: int) -> tuple[list[float], ...] | None:
        return None if sec is None else sec.candle(at)

    return replay_timing(run.filled, b.t, b.h, b.low, seconds)


def _live_summary(store: ResearchStore, cache: Path, first: date, last: date,
                  say: Callable[[str], None]) -> dict[str, Any] | None:  # fmt: skip
    """The live slices' timing: the journal and the monitor's 30 s candles (GET, cached a day at
    a time), and the research store's perpetual 30 s bars where the monitor has none."""
    got = di.fetch_live(cache, first, last, say=say)
    if got is None:
        return None
    journals, bars = got
    a = ps._midnight(first - timedelta(days=1))
    stored = store.load(DERIBIT_PERP, ps.THIRTY, a, ps._midnight(last + timedelta(days=1)))
    by: dict[int, tuple[float, float]] = {}
    for i in range(len(stored.t)):
        by[int(stored.t[i])] = (float(stored.h[i]), float(stored.low[i]))
    for i in range(len(bars.t)):
        by[int(bars.t[i])] = (float(bars.h[i]), float(bars.low[i]))  # the monitor's first
    ts = np.array(sorted(by), dtype=np.int64)
    h = np.array([by[int(x)][0] for x in ts])
    lo = np.array([by[int(x)][1] for x in ts])
    rows = live_timing(journals, ts, h, lo)
    write_text(cache / "timing-live.json", json.dumps([asdict(r) for r in rows]))
    return timing_summary(rows)
