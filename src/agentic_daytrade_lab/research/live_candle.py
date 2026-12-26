"""The owner's 30-second entry, read on 1-second bars (research, `ReplayConfig.entry_model`).

The owner, 2026-12-26: "When we enter on a closed 30 s candle, in truth we enter on the next
candle: I wait for it to go against my trade, then I open a stop-buy or stop-sell, with this
candle running. You can only see the candle already closed."

**The model** (a long; a short is the mirror image), inside the candle after the signal, second by
second, each second known only once it has closed:

- **The move against** ("no tick counting, by feeling, big enough not to be picked up by the
  volatility; usually about 1/4 of the previous candle, but if the previous candle is too small
  it can be even bigger than the previous candle"): the candle's running low at least `adverse`
  under its open, `adverse = max(adverse_frac x the previous candle's range, adverse_vol_frac x
  the median range of the last 20 closed 30 s candles)` (the caller computes it).
- **The stop order** (the owner's correction: "Regardless of long or short, the stop order always
  goes on the close of the entry candle, but it does wait for the pullback on the next 30 s
  candle"): a buy-stop (a sell-stop) at the close of the closed 30 s candle that gave the signal,
  no tick added, placed once the move against has happened and a second has closed on the far
  side of it (so it rests above the price for a buy). Fixed: it never moves.
- **The fill:** a later second whose high reaches it fills at it + one tick (at the second's open
  + one tick when it opens past it), never past its limit (`limit_ticks` above it): the replay's
  stop-limit rule (one tick of slippage), on one second.
- **The protective stop:** one tick under the candle's running low as of the fill (the low of the
  seconds before the fill's second), the owner's earlier answer.
- **Worst order inside one second only:** a second that reaches the trigger and also prints a new
  low fills first, then reaches the stop; between seconds the order is known.
- **Delay:** the seconds from the arming to the fill ("the good ones take at least 2-3 seconds to
  trigger after the order is placed"): `LiveFill.delay`.

No move against in the candle: no entry, the signal lapses (the caller's `arm_candles`, 1 by
default; `live_candle_breakout_market` is the owner's breakout exception).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

EPS = 1e-9
SECONDS = 30  # one 30 s candle in 1 s bars


@dataclass(frozen=True)
class LiveFill:
    offset: int
    """The second of the candle (0-29) the fill is in."""
    trigger: float
    price: float
    stop: float
    """One tick beyond the candle's running extreme as of the fill (the low for a long)."""
    delay: int
    """Seconds from the arming (the close of its second) to the fill's second's close."""


@dataclass(frozen=True)
class LiveCandle:
    fill: LiveFill | None
    armed: bool
    """The move against came and the order was placed in this candle."""
    moved_against: bool = False
    """The move against came (armed or not)."""


def adverse_distance(
    prev_range: float, recent_ranges: Sequence[float], frac: float, vol_frac: float
) -> float:
    """max(frac x the previous candle's range, vol_frac x the median of the recent ranges)."""
    vol = float(np.median(recent_ranges)) if len(recent_ranges) else 0.0
    return max(frac * prev_range, vol_frac * vol)


def live_candle_entry(
    o: Sequence[float],
    h: Sequence[float],
    low: Sequence[float],
    c: Sequence[float],
    side: int,
    tick: float,
    adverse: float,
    trigger: float,
    limit_ticks: int = 4,
) -> LiveCandle:
    """The owner's entry in one candle's 1 s bars (`side` 1 a buy, -1 a sell): `adverse` the
    move against (a distance), `trigger` the signal candle's close."""
    if side == 1:
        return _long(o, h, low, c, tick, adverse, trigger, limit_ticks)
    # a sell is a buy on the negated prices: the high becomes the low
    no, nh, nl, nc = ([-x for x in xs] for xs in (o, low, h, c))
    out = _long(no, nh, nl, nc, tick, adverse, -trigger, limit_ticks)
    if out.fill is None:
        return out
    f = out.fill
    return LiveCandle(
        LiveFill(f.offset, -f.trigger, -f.price, -f.stop, f.delay), out.armed, out.moved_against
    )


def _long(
    o: Sequence[float],
    h: Sequence[float],
    low: Sequence[float],
    c: Sequence[float],
    tick: float,
    adverse: float,
    trigger: float,
    limit_ticks: int,
) -> LiveCandle:
    if not len(o):
        return LiveCandle(None, False)
    threshold = o[0] - adverse
    limit = trigger + limit_ticks * tick
    running = math.inf
    armed_at: int | None = None
    moved = False
    for j in range(len(o)):
        if armed_at is not None and h[j] >= trigger - EPS:
            price = max(o[j], trigger) + tick
            if price > limit + EPS:
                price = limit if low[j] <= limit + EPS else math.nan
            if math.isfinite(price):
                fill = LiveFill(j, trigger, price, running - tick, j - armed_at)
                return LiveCandle(fill, True, True)
        running = min(running, low[j])
        moved = moved or running <= threshold + EPS
        if armed_at is None and moved and c[j] < trigger - EPS:
            armed_at = j  # placed at the close of second j, above the price
    return LiveCandle(None, armed_at is not None, moved)


def first_stop(
    o: Sequence[float],
    h: Sequence[float],
    low: Sequence[float],
    side: int,
    stop: float,
    start: int,
    tick: float,
) -> tuple[int, float] | None:
    """The first second from `start` (the fill's) whose adverse extreme reaches `stop`, and the
    exit: in the fill's second at the stop less a tick (the worst order inside it); later, at the
    stop or the open past it, less a tick. None: not reached in these seconds."""
    for j in range(start, len(o)):
        adverse = low[j] if side == 1 else h[j]
        if side * (adverse - stop) > EPS:
            continue
        gapped = j > start and side * (o[j] - stop) <= 0
        return j, (o[j] if gapped else stop) - side * tick
    return None


@dataclass(frozen=True)
class SecondBars:
    """1-second bars as arrays (the start in epoch seconds): the replay reads one 30 s candle's
    seconds at a time (`candle`)."""

    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    low: np.ndarray
    c: np.ndarray

    def __len__(self) -> int:
        return len(self.t)

    def candle(
        self, start: int
    ) -> tuple[list[float], list[float], list[float], list[float]] | None:
        """The 30 seconds of the candle starting at `start` (epoch s), or None unless all 30 are
        there."""
        if start % SECONDS:
            return None
        a = int(np.searchsorted(self.t, start))
        b = a + SECONDS
        if b > len(self.t) or int(self.t[a]) != start or int(self.t[b - 1]) != start + SECONDS - 1:
            return None
        return (self.o[a:b].tolist(), self.h[a:b].tolist(), self.low[a:b].tolist(),
                self.c[a:b].tolist())  # fmt: skip

    @staticmethod
    def empty() -> "SecondBars":
        z = np.zeros(0, np.float64)
        return SecondBars(np.zeros(0, np.int64), z, z, z, z)
