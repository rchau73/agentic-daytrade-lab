"""The anchored volume profile (VPVR, #247): where the volume traded since the move started.

The owner (decision 2026-12-23, PRD v3.28 E4 §5): *"from the top or bottom where the big move
started, i.e. outside the current range (potentially 1-3 ranges back, depending on the strength of
the flow). The VPVR tends to centre the node inside the range, but that is not a rule; sometimes
the node is a little outside the range. It is the node that rules the breakout."*

Recorded and drawn only: no entry or exit rule reads it. The node becomes a rule only through the
E5 study and a later owner decision.

**The anchor** (`anchor`): the confirmed 5-minute swing (5/5) where the current move started.

- A swing high is a candidate when the price has fallen from it through at least one wall range
  (the range lies wholly between the swing and the last close) and through at most 3, and no
  closed candle since traded above it (it is still the move's top). A swing low mirrors it.
- On each side the farthest candidate wins: the move's own start, not a pause on the way (a
  lower high made after the top is still inside the same fall).
- Of the two sides, the one whose start is newer is the current move (a fall from a high made
  after a low is a fall).
- No candidate: the UTC day's open (00:00 UTC, the first 5-minute candle's open).

**The profile** (`profile`): the 30-second candles closed by `now` from the anchor on, each
candle's buy and sell volume spread evenly across its high-low into bins of equal width (0.02 %
of the price by default, a tier 3 parameter: `BIN_PCT`). A candle still forming is never read:
no look-ahead.

**What it gives** (`summarize`): the point of control (POC, the bin with the most volume, its
middle), the value area (70 % of the volume around the POC, `value_area`), the high-volume node
nearest the entry range (`node`: a run of bins whose smoothed volume is at least half the
smoothed peak's), and buy minus sell per bin. `position` says where a price is against the node:
inside, above or below.

Pure: no clock, no I/O. The bot (`bot/trader.py`) journals the summary with each 5-minute
decision and on its marks' evidence; the monitor (`monitor/volume_profile.py`) draws it.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import Swing, SwingKind, known_swings
from agentic_daytrade_lab.data.walls import WallRow

BIN_PCT = 0.02
"""A bin's width in percent of the price (tier 3: a parameter, not a rule)."""
VALUE_AREA = 0.70
"""The share of the volume the value area holds."""
NODE_SHARE = 0.5
"""A bin belongs to a node when its smoothed volume is at least this share of the peak's."""
NODE_SMOOTH = 2
"""Bins on each side of the moving average that smooths the profile before the node is found."""
MAX_RANGES = 3
"""The farthest anchor: at most this many wall ranges back."""
TICK = 0.5
"""Deribit's BTC perpetual tick: a bin is a whole number of ticks wide."""
HISTORY = timedelta(days=2)
"""How far back the callers read: an anchor is at most this old (the bot's indicators' window)."""

AnchorKind = Literal["swing high", "swing low", "day open"]
Position = Literal["inside", "above", "below"]


@dataclass(frozen=True)
class Anchor:
    time: datetime
    """A swing's pivot candle start (as the chart draws it), or 00:00 UTC for the day's open."""
    price: float
    kind: AnchorKind
    ranges_crossed: int
    """The wall ranges the price crossed from the anchor to the last close (0 for the open)."""


@dataclass(frozen=True)
class Bin:
    low: float
    high: float
    buy: float
    sell: float

    @property
    def volume(self) -> float:
        return self.buy + self.sell

    @property
    def delta(self) -> float:
        return self.buy - self.sell

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2


@dataclass(frozen=True)
class Profile:
    start: datetime
    end: datetime
    """The last candle's end read (≤ now); `start` when none was."""
    width: float
    bins: tuple[Bin, ...]
    """Ascending by price, contiguous: a bin with no volume between two traded ones is kept."""

    @property
    def total(self) -> float:
        return sum(b.volume for b in self.bins)


@dataclass(frozen=True)
class VolumeProfile:
    anchor: Anchor
    profile: Profile
    poc: float | None
    value_area: tuple[float, float] | None
    node: tuple[float, float] | None


def bin_width(price: float, pct: float = BIN_PCT) -> float:
    """`pct` percent of `price`, rounded to whole ticks (at least one): 47,500 → 9.5."""
    return max(TICK, round(price * pct / 100 / TICK) * TICK)


def wall_ranges(walls: WallRow | None) -> list[tuple[float, float]]:
    """Every wall range of the row (the ranked walls, else the rank-1 fields), low first."""
    if walls is None:
        return []
    found = {(w.low, w.high) for w in (*walls.call_walls, *walls.put_walls)}
    for low, high in ((walls.call_low, walls.call_high), (walls.put_low, walls.put_high)):
        if low is not None and high is not None:
            found.add((low, high))
    return sorted(found)


def _crossed(ranges: Sequence[tuple[float, float]], a: float, b: float) -> int:
    """How many ranges lie wholly between the prices `a` and `b`."""
    low, high = min(a, b), max(a, b)
    return sum(1 for r_low, r_high in ranges if r_low >= low and r_high <= high)


def _day_open(candles_5m: Sequence[Candle], now: datetime) -> Anchor:
    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    first = next((c for c in candles_5m if c.start >= midnight and c.end <= now), None)
    if first is None:  # nothing closed today yet: the last close before it
        before = [c for c in candles_5m if c.end <= now]
        price = before[-1].close if before else math.nan
    else:
        price = first.open
    return Anchor(midnight, price, "day open", 0)


def day_open(candles_5m: Sequence[Candle], now: datetime) -> Anchor:
    """The UTC day's open (00:00 UTC) as the anchor, whatever the swings: the DOM's day profile
    (#390, the day's aggression delta per price, the same day as the books and VWAP)."""
    return _day_open(candles_5m, now)


def anchor(
    candles_5m: Sequence[Candle], swings: Sequence[Swing], walls: WallRow | None, now: datetime
) -> Anchor:
    """The swing where the current move started (the module's rule), else the day's open.

    `candles_5m` and `swings` may hold the future: only candles closed and swings known by `now`
    are read."""
    closed = [c for c in candles_5m if c.end <= now]
    if not closed:
        return _day_open(candles_5m, now)
    last = closed[-1].close
    ranges = wall_ranges(walls)
    best: dict[SwingKind, tuple[Swing, int]] = {}
    for swing in known_swings(swings, now):
        after = [c for c in closed if c.start > swing.time]
        if swing.kind == SwingKind.HIGH:
            if swing.price <= last or any(c.high > swing.price for c in after):
                continue
        elif swing.price >= last or any(c.low < swing.price for c in after):
            continue
        count = _crossed(ranges, swing.price, last)
        if not 1 <= count <= MAX_RANGES:
            continue
        held = best.get(swing.kind)
        farther = held is None or (
            swing.price > held[0].price
            if swing.kind == SwingKind.HIGH
            else swing.price < held[0].price
        )
        if farther:
            best[swing.kind] = (swing, count)
    if not best:
        return _day_open(candles_5m, now)
    swing, count = max(best.values(), key=lambda found: found[0].time)
    kind: AnchorKind = "swing high" if swing.kind == SwingKind.HIGH else "swing low"
    return Anchor(swing.time, swing.price, kind, count)


def profile(candles_30s: Sequence[Candle], start: datetime, now: datetime, width: float) -> Profile:
    """The volume per price bin of the 30 s candles that started at or after `start` and closed
    by `now`; each candle's buy and sell volume spread evenly across its high-low."""
    if width <= 0:
        raise ValueError("the bin width must be positive")
    used = [c for c in candles_30s if c.start >= start and c.end <= now and c.volume > 0]
    if not used:
        return Profile(start, start, width, ())
    first = math.floor(min(c.low for c in used) / width)
    last = math.floor(max(c.high for c in used) / width)
    buy = [0.0] * (last - first + 1)
    sell = [0.0] * (last - first + 1)
    for c in used:
        lo, hi = math.floor(c.low / width), math.floor(c.high / width)
        span = c.high - c.low
        for i in range(lo, hi + 1):
            if span <= 0:
                share = 1.0
            else:
                overlap = min(c.high, (i + 1) * width) - max(c.low, i * width)
                share = max(0.0, overlap) / span
            buy[i - first] += c.buy_volume * share
            sell[i - first] += c.sell_volume * share
    bins = tuple(
        Bin((first + k) * width, (first + k + 1) * width, buy[k], sell[k]) for k in range(len(buy))
    )
    return Profile(start, max(c.end for c in used), width, bins)


def poc_index(p: Profile) -> int | None:
    if not p.bins or p.total <= 0:
        return None
    return max(range(len(p.bins)), key=lambda i: p.bins[i].volume)


def poc(p: Profile) -> float | None:
    """The middle of the bin with the most volume (the lowest of equal ones); None when empty."""
    i = poc_index(p)
    return None if i is None else p.bins[i].mid


def value_area(p: Profile, share: float = VALUE_AREA) -> tuple[float, float] | None:
    """The bins around the POC that hold `share` of the volume: from the POC, add the next bin
    above or below, whichever traded more (above on a tie), until the share is reached."""
    i = poc_index(p)
    if i is None:
        return None
    lo = hi = i
    held = p.bins[i].volume
    goal = share * p.total
    while held < goal - 1e-12 and (lo > 0 or hi < len(p.bins) - 1):
        up = p.bins[hi + 1].volume if hi < len(p.bins) - 1 else -1.0
        down = p.bins[lo - 1].volume if lo > 0 else -1.0
        if up >= down:
            hi += 1
            held += up
        else:
            lo -= 1
            held += down
    return p.bins[lo].low, p.bins[hi].high


def _smoothed(p: Profile) -> list[float]:
    volumes = [b.volume for b in p.bins]
    out = []
    for i in range(len(volumes)):
        window = volumes[max(0, i - NODE_SMOOTH) : i + NODE_SMOOTH + 1]
        out.append(sum(window) / len(window))
    return out


def nodes(p: Profile, share: float = NODE_SHARE) -> list[tuple[float, float]]:
    """The high-volume nodes, low first: each a run of bins whose smoothed volume is at least
    `share` of the smoothed peak's."""
    if poc_index(p) is None:
        return []
    smooth = _smoothed(p)
    floor = share * max(smooth)
    out: list[tuple[float, float]] = []
    start: int | None = None
    for i, value in enumerate([*smooth, -1.0]):
        if value >= floor and start is None:
            start = i
        elif value < floor and start is not None:
            out.append((p.bins[start].low, p.bins[i - 1].high))
            start = None
    return out


def node(p: Profile, near: tuple[float, float] | None) -> tuple[float, float] | None:
    """The node nearest the range `near` (low, high), 0 when they overlap; the one holding the
    POC without a range, or of two as near. None when the profile is empty."""
    found = nodes(p)
    if not found:
        return None
    centre = poc(p)
    assert centre is not None

    def distance(n: tuple[float, float]) -> tuple[float, float]:
        poc_gap = 0.0 if n[0] <= centre <= n[1] else 1.0
        if near is None:
            return (poc_gap, 0.0)
        gap = max(0.0, near[0] - n[1], n[0] - near[1])
        return (gap, poc_gap)

    return min(found, key=distance)


def position(price: float | None, band: tuple[float, float] | None) -> Position | None:
    """Where `price` is against the node: inside (edges included), above or below."""
    if price is None or band is None:
        return None
    if price > band[1]:
        return "above"
    if price < band[0]:
        return "below"
    return "inside"


def entry_range(
    walls: WallRow | None, price: float, trade_range: tuple[float, float] | None = None
) -> tuple[float, float] | None:
    """The range the node is measured from: the open trade's, else the wall range that holds the
    price or, outside every range, the nearest one."""
    if trade_range is not None:
        return trade_range
    ranges = wall_ranges(walls)
    if not ranges:
        return None
    return min(ranges, key=lambda r: max(0.0, r[0] - price, price - r[1]))


def summarize(
    candles_5m: Sequence[Candle],
    swings: Sequence[Swing],
    candles_30s: Sequence[Candle],
    walls: WallRow | None,
    now: datetime,
    trade_range: tuple[float, float] | None = None,
    pct: float = BIN_PCT,
    at: Anchor | None = None,
) -> VolumeProfile | None:
    """The anchor (`at` when the caller found it already, to read the 30 s candles from it), the
    profile from it to `now` and what it gives; None with no 5-minute close."""
    closed = [c for c in candles_5m if c.end <= now]
    if not closed:
        return None
    last = closed[-1].close
    found = at if at is not None else anchor(candles_5m, swings, walls, now)
    p = profile(candles_30s, found.time, now, bin_width(last, pct))
    near = entry_range(walls, last, trade_range)
    return VolumeProfile(found, p, poc(p), value_area(p), node(p, near))


def journal_fields(vp: VolumeProfile | None, price: float | None) -> dict[str, Any]:
    """The journal's flat fields (`vp_...`), and the price's position against the node. Empty
    when there is no profile."""
    if vp is None:
        return {}

    def r(value: float | None) -> float | None:
        return None if value is None else round(value, 2)

    va = vp.value_area
    band = vp.node
    return {
        "vp_anchor_time": vp.anchor.time,
        "vp_anchor_price": r(vp.anchor.price) if not math.isnan(vp.anchor.price) else None,
        "vp_anchor_kind": vp.anchor.kind,
        "vp_ranges_crossed": vp.anchor.ranges_crossed,
        "vp_poc": r(vp.poc),
        "vp_va_low": r(va[0]) if va else None,
        "vp_va_high": r(va[1]) if va else None,
        "vp_node_low": r(band[0]) if band else None,
        "vp_node_high": r(band[1]) if band else None,
        "vp_position": position(price, band),
        "vp_bin": vp.profile.width,
        "vp_volume": round(vp.profile.total, 2),
    }
