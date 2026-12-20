"""The sweep reclaim (#204, E4 §8 shadow mode): a sweep beyond an extreme, reclaimed at once.

Pure: no clock, no I/O, closed data only. Long side described; a short mirrors every rule.

**The extremes** (`extreme_levels`), each known before the sweep candle opened:
- *day extreme*: the day's low so far, once it is at least `sweep_extreme_sigma` sigma or
  `sweep_extreme_pct` % below the open (the day is at an extreme, the owner's "day already -2 %");
- *open %*: the open's % levels at least `sweep_level_min_pct` % below it (-1, -1.5, -2 %);
- *sigma*: the day's -1 and -2 sigma levels (once its sigma is known);
- *wall edge*: the lower edge of each ranked put wall's range (a short: each call wall's upper);
- *previous day*: the previous UTC day's low.

**The sweep**: a 30 s candle whose low trades below a level by at least `sweep_min_bp` basis points,
when the candle before it closed above the level (the level was intact).

**The reclaim**: a 30 s close back above the level, on the sweep candle itself or within the next
`sweep_reclaim_candles` candles (none of the candles between closed above it), and that candle:
- closes in the upper part of its range: (close - low) / (high - low) >= `sweep_close_fraction`;
- had the aggression on our side: buys >= `sweep_aggression_ratio` x sells in its seconds (the
  recorded per-second flow), else in the candle's own buy/sell volume;
- and the sweep went no deeper than `sweep_max_bp` below the level (deeper is a breakdown).

Where the per-second flow exists, the reclaim candle's flow signs (`defended.flow_signs`:
absorption at the low, delta turning) are read too; they add to the score and the reason, they are
not required (the research store has no per-second flow).

**The signal** is known at the reclaim candle's close. Several levels swept and reclaimed by the
same candles are one signal: its level the most extreme of them (the nearest to the sweep's
extreme), every name and type kept. The score (0-100): 50, plus 10 per other level (at most 20),
plus the flow signs' weights.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.sigma import open_pct_levels, pct_key
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.shadow.defended import FlowSign, Kind, Level, Side, flow_signs
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.shadow.simulator import Pending
from agentic_daytrade_lab.trading.playbook import ranked_walls

SETUP = "sweep reclaim"
"""The setup's name as the analyst (#180, `analyst/trades.py`) reads it."""
ExtremeType = Literal["day extreme", "open %", "sigma", "wall edge", "previous day"]
EXTREME_TYPES: tuple[ExtremeType, ...] = (
    "day extreme",
    "open %",
    "sigma",
    "wall edge",
    "previous day",
)
FlowSource = Literal["seconds", "candle"]
BASE_SCORE = 50.0
CONFLUENCE_POINTS = 10.0
CONFLUENCE_MAX = 20.0


@dataclass(frozen=True)
class SweepLevel:
    price: float
    kind: Kind
    """support: a sweep below it, a long; resistance: a sweep above it, a short."""
    name: str
    type: ExtremeType


@dataclass(frozen=True)
class DayContext:
    """What the detector knows of the day, from closed data only.

    `low` and `high` are the UTC day's extremes over its candles that ended by `until`; the
    detector extends them with the window's candles of the same day from `until` on. `sd` is the
    day's sigma in USD (None: not known); `walls` the walls row known then (its ranked ranges, the
    gamma regime)."""

    day_open: float | None
    sd: float | None
    prev_high: float | None
    prev_low: float | None
    low: float | None
    high: float | None
    until: datetime | None
    walls: WallRow | None = None


@dataclass(frozen=True)
class SweepSignal:
    """A sweep reclaimed on a 30 s close: what the shadow trade starts from."""

    time: datetime
    """The reclaim candle's end: when the signal was known."""
    kind: Kind
    level: Level
    types: tuple[ExtremeType, ...]
    sweep: Candle
    reclaim: Candle
    after: int
    """How many candles after the sweep candle the reclaim closed (0: the same candle)."""
    extreme: float
    """The sweep's extreme: the lowest low from the sweep candle to the reclaim (a short: the
    highest high)."""
    beyond_bp: float
    """How far beyond the level the sweep's extreme went, in basis points of the level."""
    close_fraction: float
    ours: float
    """The aggression on our side in the reclaim candle (USD: buys for a long)."""
    theirs: float
    flow: FlowSource
    signs: tuple[FlowSign, ...]
    score: float
    reason: str
    day_pct: float | None
    """The sweep's extreme from the open, in % (signed)."""
    day_sigma: float | None
    """The same in the day's sigma (None: not known)."""
    inside_wall_range: bool
    against_gamma: bool
    regime: str | None

    @property
    def side(self) -> Side:
        return "buy" if self.kind == "support" else "sell"

    @property
    def beyond_one_sigma(self) -> bool | None:
        """The day was beyond ±1 sigma at the sweep's extreme (None: no sigma known)."""
        return None if self.day_sigma is None else abs(self.day_sigma) >= 1

    @property
    def id(self) -> str:
        """Unique per close and level: `W-<close, s since 1970>-<level x 10>` (S- is a defended
        level's)."""
        return f"W-{int(self.time.timestamp())}-{round(self.level.price * 10)}"


# --- the extremes -------------------------------------------------------------------------------


def _day(time: datetime) -> datetime:
    return time.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def extreme_levels(
    ctx: DayContext, low: float | None, high: float | None, settings: DefendedSettings
) -> list[SweepLevel]:
    """The levels a sweep may take, with the day's extremes `low` and `high` so far."""
    out: list[SweepLevel] = []
    s = settings
    if ctx.day_open is not None:
        o = ctx.day_open
        for pct, price in open_pct_levels(o).items():
            if abs(pct) >= s.sweep_level_min_pct - 1e-9:
                kind: Kind = "support" if pct < 0 else "resistance"
                out.append(SweepLevel(price, kind, f"open {pct_key(pct)} %", "open %"))
        if ctx.sd is not None and ctx.sd > 0:
            for k in (-2, -1, 1, 2):
                kind = "support" if k < 0 else "resistance"
                out.append(SweepLevel(o + k * ctx.sd, kind, f"sigma {k:+d}", "sigma"))
        far = o * s.sweep_extreme_pct / 100
        sigma_far = s.sweep_extreme_sigma * ctx.sd if ctx.sd else None
        if low is not None and (o - low >= far or (sigma_far is not None and o - low >= sigma_far)):
            out.append(SweepLevel(low, "support", f"day low {_pct(low, o)}", "day extreme"))
        if high is not None and (
            high - o >= far or (sigma_far is not None and high - o >= sigma_far)
        ):
            out.append(SweepLevel(high, "resistance", f"day high {_pct(high, o)}", "day extreme"))
    if ctx.prev_low is not None:
        out.append(SweepLevel(ctx.prev_low, "support", "previous day low", "previous day"))
    if ctx.prev_high is not None:
        out.append(SweepLevel(ctx.prev_high, "resistance", "previous day high", "previous day"))
    for w in ranked_walls(ctx.walls, "put"):
        out.append(SweepLevel(w.low, "support", f"put wall {w.strike:,.0f} edge", "wall edge"))
    for w in ranked_walls(ctx.walls, "call"):
        out.append(SweepLevel(w.high, "resistance", f"call wall {w.strike:,.0f} edge", "wall edge"))
    return out


def _pct(price: float, day_open: float) -> str:
    return f"{(price - day_open) / day_open * 100:+.2f} %"


# --- the sweep and the reclaim ------------------------------------------------------------------


def _bp(a: float, b: float, level: float) -> float:
    return (a - b) / level * 10_000


def _beyond(c: Candle, lv: SweepLevel) -> float:
    """How far the candle traded beyond the level, in bp (negative: it did not reach it)."""
    if lv.kind == "support":
        return _bp(lv.price, c.low, lv.price)
    return _bp(c.high, lv.price, lv.price)


def _inside(close: float, lv: SweepLevel) -> bool:
    return close > lv.price if lv.kind == "support" else close < lv.price


def close_fraction(c: Candle, kind: Kind) -> float:
    """Where the candle closed in its range, from our side: 1 at the high for a long."""
    span = c.high - c.low
    if span <= 0:
        return 0.0
    return (c.close - c.low) / span if kind == "support" else (c.high - c.close) / span


def aggression(
    candle: Candle, rows: Sequence[FlowRow], kind: Kind
) -> tuple[float, float, FlowSource]:
    """(ours, theirs, where from): the candle's seconds when the flow recorded them, else its
    own buy/sell volume."""
    seconds = [r for r in rows if candle.start <= r.time < candle.end]
    if seconds:
        buy = sum(r.buy_volume for r in seconds)
        sell = sum(r.sell_volume for r in seconds)
        source: FlowSource = "seconds"
    else:
        buy, sell, source = candle.buy_volume, candle.sell_volume, "candle"
    return (buy, sell, source) if kind == "support" else (sell, buy, source)


def _aggression_ok(ours: float, theirs: float, ratio: float) -> bool:
    if ratio <= 0:
        return True
    if ours <= 0:
        return False
    return ours >= ratio * theirs


@dataclass(frozen=True)
class _Found:
    level: SweepLevel
    at: int
    """The sweep candle's index in the window."""
    extreme: float
    beyond_bp: float


def _extremes_before(
    ctx: DayContext, window: Sequence[Candle], index: int
) -> tuple[float | None, float | None]:
    """The day's low and high before the window's candle `index` opened."""
    day = _day(window[index].start)
    low, high = ctx.low, ctx.high
    for c in window[:index]:
        if c.start < day or (ctx.until is not None and c.end <= ctx.until):
            continue
        low = c.low if low is None else min(low, c.low)
        high = c.high if high is None else max(high, c.high)
    return low, high


def candidates(
    window: Sequence[Candle], ctx: DayContext, settings: DefendedSettings
) -> list[_Found]:
    """The levels swept and reclaimed by the last candle's close, before the flow is read."""
    if len(window) < 2:
        return []
    s = settings
    last = len(window) - 1
    reclaim = window[last]
    if _day(reclaim.start) != _day(reclaim.end - timedelta(microseconds=1)):
        return []
    found: list[_Found] = []
    for after in range(min(s.sweep_reclaim_candles, last - 1) + 1):
        at = last - after
        sweep, before = window[at], window[at - 1]
        if _day(sweep.start) != _day(reclaim.start):
            continue
        low, high = _extremes_before(ctx, window, at)
        for lv in extreme_levels(ctx, low, high, s):
            if _beyond(sweep, lv) < s.sweep_min_bp - 1e-9 or not _inside(before.close, lv):
                continue
            if any(_inside(c.close, lv) for c in window[at:last]):
                continue  # reclaimed earlier: that close was the signal's
            if not _inside(reclaim.close, lv):
                continue
            span = window[at:]
            support = lv.kind == "support"
            extreme = min(c.low for c in span) if support else max(c.high for c in span)
            beyond = (
                _bp(lv.price, extreme, lv.price) if support else _bp(extreme, lv.price, lv.price)
            )
            if beyond > s.sweep_max_bp:
                continue
            found.append(_Found(lv, at, extreme, beyond))
    return found


def detect(
    window: Sequence[Candle],
    ctx: DayContext,
    rows: Callable[[], Sequence[FlowRow]],
    settings: DefendedSettings,
) -> SweepSignal | None:
    """The sweep reclaimed by the last closed candle of `window`, or None.

    `window` is the 30 s candles closed so far (the last `test_window_minutes`), oldest first;
    `rows` gives the flow seconds closed by then (read only when a sweep is there); `ctx` the
    day as known at the close."""
    found = candidates(window, ctx, settings)
    if not found:
        return None
    reclaim = window[-1]
    kinds = {f.level.kind for f in found}
    kind: Kind = (
        found[0].level.kind
        if len(kinds) == 1
        else max(found, key=lambda f: f.beyond_bp).level.kind  # both sides: the deeper sweep
    )
    mine = [f for f in found if f.level.kind == kind]
    support = kind == "support"
    fraction = close_fraction(reclaim, kind)
    if fraction < settings.sweep_close_fraction:
        return None
    flow_rows = rows()
    ours, theirs, source = aggression(reclaim, flow_rows, kind)
    if not _aggression_ok(ours, theirs, settings.sweep_aggression_ratio):
        return None
    # the most extreme level swept: the nearest to the sweep's extreme
    main = (
        min(mine, key=lambda f: f.level.price)
        if support
        else max(mine, key=lambda f: f.level.price)
    )
    names = tuple(dict.fromkeys(f.level.name for f in sorted(mine, key=lambda f: f.level.price)))
    types = tuple(t for t in EXTREME_TYPES if any(f.level.type == t for f in mine))
    level = Level(main.level.price, names)
    start = main.at
    sweep = window[start]
    signs = flow_signs(kind, main.level.price, reclaim, flow_rows, window, [], settings)
    others = len(names) - 1
    points = round(
        min(
            100.0,
            BASE_SCORE
            + min(CONFLUENCE_MAX, CONFLUENCE_POINTS * others)
            + sum(s.points for s in signs),
        ),
        1,
    )
    day_pct = day_sigma = None
    if ctx.day_open:
        day_pct = round((main.extreme - ctx.day_open) / ctx.day_open * 100, 4)
        if ctx.sd:
            day_sigma = round((main.extreme - ctx.day_open) / ctx.sd, 4)
    walls = ctx.walls
    regime = walls.regime if walls is not None else None
    inside = any(
        w.low <= main.level.price <= w.high
        for side in ("call", "put")
        for w in ranked_walls(walls, side)
    )
    against = support and regime == NEGATIVE
    after = len(window) - 1 - start
    side_word = ("buys", "sells") if support else ("sells", "buys")
    where = "below" if support else "above"
    reason = (
        f"sweep {where} {main.level.price:,.1f} ({level.label}) by {main.beyond_bp:.1f} bp "
        f"at {sweep.start:%H:%M:%S}, extreme {main.extreme:,.1f}"
        + (f" ({day_pct:+.2f} % from the open" if day_pct is not None else "")
        + (f", {day_sigma:+.2f} sigma" if day_sigma is not None else "")
        + (")" if day_pct is not None else "")
        + f"; reclaimed {'by the same candle' if after == 0 else f'{after} candle(s) later'}, "
        f"close {reclaim.close:,.1f} at {fraction * 100:.0f} % of its range; "
        f"{side_word[0]} {_usd(ours)} vs {side_word[1]} {_usd(theirs)} USD "
        f"({'its seconds' if source == 'seconds' else 'the candle'})"
        + "".join(f"; {sign.text}" for sign in signs)
        + f"; {'inside a wall range' if inside else 'outside the wall ranges'}"
        + (f"; regime {regime}" if regime else "")
        + f"; score {points:.0f}"
    )
    return SweepSignal(
        time=reclaim.end,
        kind=kind,
        level=level,
        types=types,
        sweep=sweep,
        reclaim=reclaim,
        after=after,
        extreme=main.extreme,
        beyond_bp=round(main.beyond_bp, 2),
        close_fraction=round(fraction, 4),
        ours=ours,
        theirs=theirs,
        flow=source,
        signs=tuple(signs),
        score=points,
        reason=reason,
        day_pct=day_pct,
        day_sigma=day_sigma,
        inside_wall_range=inside,
        against_gamma=against,
        regime=regime,
    )


def _usd(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.0f}k"
    return f"{value:.0f}"


# --- the entry ----------------------------------------------------------------------------------


def pending(signal: SweepSignal, settings: DefendedSettings) -> Pending:
    """The entry stop beyond the reclaim candle; the stop beyond the sweep's extreme, at least
    `sweep_min_stop_bp` from the trigger (widened, never narrowed)."""
    s = settings
    tick = s.tick
    if signal.side == "buy":
        trigger = signal.reclaim.high + s.entry_ticks * tick
        stop = signal.extreme - s.sweep_stop_ticks * tick
    else:
        trigger = signal.reclaim.low - s.entry_ticks * tick
        stop = signal.extreme + s.sweep_stop_ticks * tick
    floor = trigger * s.sweep_min_stop_bp / 10_000
    if abs(trigger - stop) < floor:
        stop = trigger - floor if signal.side == "buy" else trigger + floor
    return Pending(
        id=signal.id,
        side=signal.side,
        signal_time=signal.time,
        level=signal.level.price,
        trigger=trigger,
        stop=stop,
        extreme=signal.extreme,
        score=signal.score,
        inside_wall_range=signal.inside_wall_range,
        against_gamma=signal.against_gamma,
        target=None,
        setup=SETUP,
    )


def day_extremes(
    candles: Iterable[Candle], day_start: datetime
) -> tuple[float | None, float | None]:
    """The low and high of the candles that start on or after `day_start` (one UTC day)."""
    lows = [c.low for c in candles if c.start >= day_start]
    highs = [c.high for c in candles if c.start >= day_start]
    return (min(lows) if lows else None, max(highs) if highs else None)
