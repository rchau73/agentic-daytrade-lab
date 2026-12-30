"""The Wyckoff phase of a range episode (study 3, B5; PRD v3.48): pure, causal, incremental.

One definition for the study (`research/direction_filters.py`) and the bot (the phase recorded
with every 5-minute decision, and the shadow "phase A", `shadow/direction_live.py`), decided
2026-12-30 (`docs/product/decisions/2026-12-30-sigma-and-phase-a-shadows.md`). Pure: no clock, no
I/O; the caller feeds the closed candles in order.

**The box** is the UTC day's volume profile's value area: each closed 30 s candle's volume
spread evenly over its high-low, in bins of `volume_profile.bin_width` of the day's first 30 s
close, 70 % around the POC (above on a tie), as `data/volume_profile.py`. It is rebuilt at each
5-minute close from the candles closed by then, from the day's 12th close (01:00 UTC). A close
at 00:00 UTC ends the day before.

**At each 5-minute close:**

- **D/E up** (markup) or **D/E down** (markdown): the last 3 closes all above the high (below
  the low) of the box as it stood at the close before the first of them (the day's profile
  follows a trend, so the box is frozen there); the range episode ends.
- Inside the box: an episode starts at the first close inside after a D/E or the day's first
  box.
  - **A** (stopping action): the first 12 closes (1 h) of an episode that began after a trend
    leg: the close moved at least half the box's width in the 12 closes before it began.
  - **C** (a spring or an upthrust): from 12 closes into the episode, a close inside after one
    of the last 3 candles traded more than 0.1 box width below the low (a spring) or above the
    high (an upthrust), not both.
  - **B**: the rest of the episode.
- **outside**: a close outside the box with fewer than 3 in a row.
- **none**: no box yet (before the day's 12th close, or no volume).

The study's labels do not tell D from E: both are "D/E", with the trend's side.

**Causal.** Each close reads only the candles fed before it. The profile spans the bins of the
candles seen so far (the study's earlier code sized it on the whole day; the two differ only
when the value area must cross empty bins on both sides, which the earlier one could fill from
bins the day had not reached yet). The work per close is the day's bins (one day's price range),
never the history: the profile starts again each UTC day.
"""

import math
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass

from agentic_daytrade_lab.data.volume_profile import VALUE_AREA, bin_width

BOX_MIN = 12
"""The day's closes before the first box (12: 01:00 UTC)."""
PHASE_A = 12
"""Phase A lasts the first 12 closes (1 h) of an episode; C starts after them."""
BEYOND = 0.1
"""A spring or upthrust trades more than this share of the box's width beyond its edge."""
TREND_CLOSES = 3
"""D/E: this many closes in a row beyond the frozen box."""
LEG = 0.5
"""An episode follows a trend leg when the close moved this share of the box's width in the
`PHASE_A` closes before it began."""
DAY = 86_400

A, B, C, UP, DOWN, OUTSIDE, NONE = "A", "B", "C", "D/E up", "D/E down", "outside", "none"
PHASES = (A, B, C, UP, DOWN, OUTSIDE, NONE)
SPRING, UPTHRUST = "spring", "upthrust"


@dataclass(frozen=True)
class WyState:
    """One 5-minute close's phase, its event (a C's spring or upthrust), the box (`val`, `vah`,
    `poc`) and the closes since its episode began (`age`; None outside an episode)."""

    phase: str  # "A", "B", "C", "D/E up", "D/E down", "outside", "none"
    event: str | None  # "spring", "upthrust"
    val: float | None
    vah: float | None
    poc: float | None
    age: int | None


NO_PHASE = WyState(NONE, None, None, None, None, None)


def value_area(vol: Sequence[float], share: float = VALUE_AREA) -> tuple[int, int, int] | None:
    """(low bin, high bin, POC bin) as `data/volume_profile.value_area`: from the POC, the next
    bin above or below, whichever traded more (above on a tie), until `share` of the volume."""
    total = float(sum(vol))
    if total <= 0:
        return None
    i = max(range(len(vol)), key=lambda j: (vol[j], -j))  # the first highest bin
    lo = hi = i
    held = float(vol[i])
    goal = share * total
    n = len(vol)
    while held < goal - 1e-12 and (lo > 0 or hi < n - 1):
        up = float(vol[hi + 1]) if hi < n - 1 else -1.0
        down = float(vol[lo - 1]) if lo > 0 else -1.0
        if up >= down:
            hi += 1
            held += up
        else:
            lo -= 1
            held += down
    return lo, hi, i


def day_of_close(end_s: int) -> int:
    """The UTC day (days since 1970) a 5-minute close ends: a close at 00:00 ends the day before."""
    return end_s // DAY - (1 if end_s % DAY == 0 else 0)


@dataclass(frozen=True)
class _Close:
    close: float
    high: float
    low: float
    box: tuple[float, float] | None


class Labeller:
    """The phase at each 5-minute close, from the closed candles fed in order.

    Feed each closed 30 s candle (`bar`) before the 5-minute close it belongs to, then the close
    (`close`). The state is one day's profile and the last 13 closes: bounded."""

    def __init__(self) -> None:
        self.day: int | None = None
        self.width: float | None = None
        self.base: int | None = None  # the absolute bin of `vol[0]`
        self.vol: list[float] = []
        self.closes_today = 0
        self.episode: int | None = None  # the close count when the episode began
        self.has_a = False
        self.count = 0  # closes seen, over every day
        self.recent: deque[_Close] = deque(maxlen=PHASE_A + 1)

    def _new_day(self, day: int) -> None:
        self.day = day
        self.width = None
        self.base = None
        self.vol = []
        self.closes_today = 0
        self.episode = None
        self.has_a = False

    def _span(self, lo: int, hi: int) -> None:
        """Make the profile cover the absolute bins lo..hi."""
        if self.base is None:
            self.base = lo
            self.vol = [0.0] * (hi - lo + 1)
            return
        if lo < self.base:
            self.vol[:0] = [0.0] * (self.base - lo)
            self.base = lo
        top = self.base + len(self.vol) - 1
        if hi > top:
            self.vol.extend([0.0] * (hi - top))

    def bar(self, start_s: int, high: float, low: float, close: float, volume: float) -> None:
        """One closed 30 s candle (its start, epoch seconds) into the day's profile."""
        day = start_s // DAY
        if day != self.day:
            self._new_day(day)
        if self.width is None:
            self.width = bin_width(close)
        w = self.width
        lo, hi = math.floor(low / w), math.floor(high / w)
        self._span(lo, hi)
        if volume <= 0:
            return
        assert self.base is not None
        if lo == hi or high <= low:
            self.vol[lo - self.base] += volume
            return
        for b in range(lo, hi + 1):
            overlap = min(high, (b + 1) * w) - max(low, b * w)
            self.vol[b - self.base] += volume * max(overlap, 0.0) / (high - low)

    def skip(self, close: float, high: float, low: float) -> None:
        """A 5-minute close with no phase read (the study's days with too few candles): kept
        in the history, with no box."""
        self.count += 1
        self.recent.append(_Close(close, high, low, None))

    def close(self, end_s: int, close: float, high: float, low: float) -> WyState:
        """The phase at a 5-minute close (its end, epoch seconds), from the candles fed so far."""
        day = day_of_close(end_s)
        if day != self.day:
            self._new_day(day)
        k = self.count
        self.count += 1
        j = self.closes_today
        self.closes_today += 1
        before = list(self.recent)  # the closes before this one, oldest first
        va = (
            value_area(self.vol)
            if j + 1 >= BOX_MIN and self.width is not None and self.base is not None
            else None
        )
        if va is None:
            self.recent.append(_Close(close, high, low, None))
            return NO_PHASE
        assert self.width is not None and self.base is not None
        w = self.width
        val, vah = (self.base + va[0]) * w, (self.base + va[1] + 1) * w
        poc = (self.base + va[2] + 0.5) * w
        self.recent.append(_Close(close, high, low, (val, vah)))
        width = vah - val
        last = [*before, self.recent[-1]]
        last3 = [c.close for c in last[-TREND_CLOSES:]]
        frozen = before[-TREND_CLOSES].box if len(before) >= TREND_CLOSES else None
        event: str | None = None
        if frozen is not None and len(last3) == TREND_CLOSES and all(c > frozen[1] for c in last3):
            phase, self.episode = UP, None
        elif (
            frozen is not None and len(last3) == TREND_CLOSES and all(c < frozen[0] for c in last3)
        ):
            phase, self.episode = DOWN, None
        elif val <= close <= vah:
            if self.episode is None:
                self.episode = k
                leg = before[-PHASE_A].close if len(before) >= PHASE_A else None
                self.has_a = leg is not None and abs(close - leg) >= LEG * width
            age = k - self.episode
            three = last[-3:]
            below = any(c.low < val - BEYOND * width for c in three)
            above = any(c.high > vah + BEYOND * width for c in three)
            if age >= PHASE_A and below != above:
                phase, event = C, SPRING if below else UPTHRUST
            elif age < PHASE_A and self.has_a:
                phase = A
            else:
                phase = B
        else:
            phase = OUTSIDE
        age_now = None if self.episode is None else k - self.episode
        return WyState(phase, event, val, vah, poc, age_now)
