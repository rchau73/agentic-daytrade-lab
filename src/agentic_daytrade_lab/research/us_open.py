"""#313 B: the first 15 minutes after the NYSE cash open, an event study.

**The owner (27/12):** "My best trades happen in the first 5-10 minutes of the US open, because of
the checkout that usually seeks one of the walls and reverses with volume and flow."

**The anchors**, on every US trading day (a weekday, not an NYSE holiday) of the window, each
from its own exchange clock (`zoneinfo`, never a fixed UTC hour):

- the US open: 09:30 New York (14:30 UTC in the US winter, 13:30 UTC in US daylight time);
- the Asia open: 09:00 Tokyo (00:00 UTC; Japan has no daylight time);
- the Europe open: 08:00 London (08:00 UTC in winter, 07:00 UTC in British summer time);
- mid-session: 12:00 New York (the US lunch hour, no open).

**For each anchor A, all known at the time they are read (no look-ahead):**

- *the range:* the mean range of the three 5-minute candles of [A, A + 15 min) and the 15
  minutes' high - low, each in multiples of the median range of the 24 five-minute candles of the
  2 hours before A (complete windows only: 30 bars of 30 s, at least 20 candles before);
- *the walls:* the ranked wall ranges (ranks 1-3) of the hourly option chains repriced at the
  5-minute close A (`RepricedWalls`, as #280 and #296 did; the recorder's minute walls do not
  cover 07/10-19/12), fresh only (the chain at most 90 minutes old);
- *the reach:* the first 30 s bar of the window that reaches a range from outside (a call range's
  low from below, a put range's high from above), and which (side and rank); a price already
  inside a range at A is "inside at A";
- *the reversal:* the 5-minute candle of that bar is the touch candle, its range R. A reversal
  is a 5-minute close back on the side the price came from (below the call range's low, above
  the put range's high) at the touch candle's close or a later one starting within 30 minutes of
  the touch candle's start, then a move of at least 1 R (2 R) away from that border, on 30 s
  bars, before the touch candle's start + 30 minutes;
- *the flow at the touch:* the flow gate's decayed net in the reversal's direction at the close
  of the touching bar, in the meter's scale (`htf_confluence.gate_net`), and its persistence:
  the share of the 10 bars of 30 s after it whose own net aggression (buy - sell) is in the
  reversal's direction. Known on the perpetual's days only (the aggressor side); and the touch
  candle's volume over the median 5-minute volume of the 2 hours before A.

The study reads the same 30 s series and walls the replay does (`playbook_study.load`).
"""

import bisect
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.htf_confluence import gate_net
from agentic_daytrade_lab.research.market_hours import NEW_YORK, brt, is_us_trading_day
from agentic_daytrade_lab.research.playbook_replay import RepricedWalls, Series
from agentic_daytrade_lab.research.stable_walls_study import check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT
from agentic_daytrade_lab.research.wall_magnet import wilson
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.playbook import SelectedWall, ranked_walls

WINDOW = timedelta(minutes=15)
BEFORE = timedelta(hours=2)
HORIZON = timedelta(minutes=30)
FIVE = timedelta(minutes=5)
BAR_S = 30
PERSIST_BARS = 10
LOAD = 8.0
MIN_BEFORE = 20

US_OPEN, ASIA_OPEN, EUROPE_OPEN, MID_SESSION = (
    "US open (09:30 New York: 10:30 BRT to 01/11, 11:30 BRT after)",
    "Asia open (09:00 Tokyo: 21:00 BRT the day before)",
    "Europe open (08:00 London: 04:00 BRT to 25/10, 05:00 BRT after)",
    "mid-session (12:00 New York: 13:00 BRT to 01/11, 14:00 BRT after)",
)
ANCHORS: dict[str, tuple[ZoneInfo, time]] = {
    US_OPEN: (NEW_YORK, time(9, 30)),
    ASIA_OPEN: (ZoneInfo("Asia/Tokyo"), time(9, 0)),
    EUROPE_OPEN: (ZoneInfo("Europe/London"), time(8, 0)),
    MID_SESSION: (NEW_YORK, time(12, 0)),
}
"""The anchors: a name -> its exchange's zone and local time."""


def anchor_time(name: str, day: date) -> datetime:
    """The anchor `name` on the local date `day`, as an aware UTC datetime."""
    zone, local = ANCHORS[name]
    return datetime.combine(day, local, tzinfo=zone).astimezone(UTC)


@dataclass(frozen=True)
class Touch:
    side: str  # "call" or "put"
    rank: int
    border: float  # the near border reached
    time: datetime  # the touching 30 s bar's close
    candle_range: float  # R, the touch candle's high - low
    reversal_1r: bool
    reversal_2r: bool
    back_bp: float | None  # the move away after the close back, bp of the border (None: none)
    net_usd: float | None  # the gate's net in the reversal's direction (meter scale)
    persistence: float | None  # share of the next 10 bars with net in the reversal's direction
    volume_ratio: float | None


@dataclass(frozen=True)
class Window:
    """One anchor on one day."""

    anchor: str
    day: date
    start: datetime
    mean_range_ratio: float  # the window's mean 5 m range / the 2 h median 5 m range
    range_ratio: float  # the window's high - low / the 2 h median 5 m range
    walls: bool  # a fresh walls row at the anchor
    inside: bool  # the price at the anchor inside a ranked range
    nearest_bp: float | None  # bp from the price at the anchor to the nearest range border
    touch: Touch | None
    flow: bool  # the bars have the aggressor side

    @property
    def oos(self) -> bool:
        return self.day >= ps.OOS_FROM


def _index(t: np.ndarray, ts: int) -> int:
    return int(np.searchsorted(t, ts))


def _ranges(walls: WallRow) -> list[SelectedWall]:
    return [*ranked_walls(walls, "call"), *ranked_walls(walls, "put")]


def nearest_bp(price: float, walls: Sequence[SelectedWall]) -> float | None:
    """bp from `price` to the nearest border of a range it is not inside (0 inside one)."""
    best: float | None = None
    for w in walls:
        if w.low <= price <= w.high:
            return 0.0
        d = (w.low - price) if price < w.low else (price - w.high)
        best = d if best is None else min(best, d)
    return None if best is None else best / price * 1e4


def first_reach(
    price: float, walls: Sequence[SelectedWall], h: np.ndarray, lo: np.ndarray, a: int, b: int
) -> tuple[int, SelectedWall] | None:
    """The first bar in [a, b) reaching a range from outside, and the range (a call range above
    the price: its low; a put range below: its high). Ties in one bar: the nearer border."""
    for j in range(a, b):
        hits = []
        for w in walls:
            if w.side == "call" and w.low > price and h[j] >= w.low:
                hits.append((w.low - price, w))
            elif w.side == "put" and w.high < price and lo[j] <= w.high:
                hits.append((price - w.high, w))
        if hits:
            return j, min(hits, key=lambda x: x[0])[1]
    return None


def move_back(series: Series, wall: SelectedWall, candle: int) -> float | None:
    """From the touch candle `candle`: the farthest move away from the border (USD, on 30 s
    bars) after the first 5 m close back on the side the price came from, until the touch
    candle's start + 30 minutes; None when no close came back by then."""
    c5 = series.c5
    touch = c5[candle]
    call = wall.side == "call"
    border = wall.low if call else wall.high
    end = touch.start + HORIZON
    b = series.bars
    for i in range(candle, len(c5)):
        c = c5[i]
        if c.start >= end:
            return None
        if (c.close < border) if call else (c.close > border):
            first = _index(b.t, int(c.end.timestamp()))
            last = _index(b.t, int(end.timestamp()))
            if first >= last:
                return 0.0
            if call:
                return border - float(np.min(b.low[first:last]))
            return float(np.max(b.h[first:last])) - border
    return None


def reversal(series: Series, wall: SelectedWall, candle: int, multiple: float) -> bool:
    """A 5 m close back on the side the price came from, then a move of `multiple` x the
    touch candle's range away from the border, before the touch candle's start + 30 minutes."""
    touch = series.c5[candle]
    r = touch.high - touch.low
    moved = move_back(series, wall, candle)
    return r > 0 and moved is not None and moved >= multiple * r


def _bp(moved: float | None, wall: SelectedWall) -> float | None:
    if moved is None:
        return None
    border = wall.low if wall.side == "call" else wall.high
    return moved / border * 1e4


def persistence(series: Series, j: int, move: Direction) -> float | None:
    """The share of the 10 bars after bar j whose net aggression is in `move` (None: no
    aggressor side)."""
    b = series.bars
    js = [i for i in range(j + 1, min(j + 1 + PERSIST_BARS, len(b))) if series.aggressor[i]]
    if len(js) < PERSIST_BARS:
        return None
    sign = 1 if move == "buy" else -1
    net = np.nan_to_num(b.buy[js]) - np.nan_to_num(b.sell[js])
    return float(np.mean(sign * net > 0))


def window_at(
    series: Series, walls: RepricedWalls, name: str, day: date, starts: Sequence[int]
) -> Window | None:
    """The anchor `name` on `day`, or None where the bars are not complete around it."""
    start = anchor_time(name, day)
    a_ts = int(start.timestamp())
    b = series.bars
    a = _index(b.t, a_ts)
    z = _index(b.t, a_ts + int(WINDOW.total_seconds()))
    if z - a != WINDOW.total_seconds() // BAR_S or a == 0 or int(b.t[a - 1]) != a_ts - BAR_S:
        return None
    c5 = series.c5
    i0 = bisect.bisect_left(starts, a_ts)
    i_before = bisect.bisect_left(starts, a_ts - int(BEFORE.total_seconds()))
    before = c5[i_before:i0]
    inside_w = c5[i0 : i0 + 3]
    if len(before) < MIN_BEFORE or len(inside_w) < 3 or inside_w[0].start != start:
        return None
    median = statistics.median(c.high - c.low for c in before)
    if median <= 0:
        return None
    mean_ratio = statistics.fmean(c.high - c.low for c in inside_w) / median
    span = (float(np.max(b.h[a:z])) - float(np.min(b.low[a:z]))) / median
    price = float(b.c[a - 1])
    row, fresh = walls.row(a - 1, start, price, True)
    flow = bool(series.aggressor[a])
    if row is None or not fresh:
        return Window(name, day, start, mean_ratio, span, False, False, None, None, flow)
    ws = _ranges(row)
    near = nearest_bp(price, ws)
    inside = near == 0.0
    hit = None if inside else first_reach(price, ws, b.h, b.low, a, z)
    touch = None
    if hit is not None:
        j, wall = hit
        k5 = bisect.bisect_right(starts, int(b.t[j])) - 1
        tc = c5[k5]
        move: Direction = "sell" if wall.side == "call" else "buy"
        vol_before = statistics.median(c.volume for c in before)
        touch = Touch(
            side=wall.side,
            rank=wall.rank,
            border=wall.low if wall.side == "call" else wall.high,
            time=datetime.fromtimestamp(int(b.t[j]) + BAR_S, tz=UTC),
            candle_range=tc.high - tc.low,
            reversal_1r=reversal(series, wall, k5, 1.0),
            reversal_2r=reversal(series, wall, k5, 2.0),
            back_bp=_bp(move_back(series, wall, k5), wall),
            net_usd=gate_net(b.t, b.buy, b.sell, series.aggressor, j, move),
            persistence=persistence(series, j, move),
            volume_ratio=tc.volume / vol_before if vol_before > 0 else None,
        )
    return Window(name, day, start, mean_ratio, span, True, inside, near, touch, flow)


def study(inputs: ps.Inputs, first: date, last: date) -> list[Window]:
    """Every anchor on every US trading day from `first` to `last` (New York dates)."""
    series, used = inputs.series()
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    walls = RepricedWalls(inputs.chains, series, spot_days, ps.MAX_AGE)
    starts = series.c5_start
    out: list[Window] = []
    day = first
    while day <= last:
        check_load(LOAD)
        if is_us_trading_day(day):
            for name in ANCHORS:
                w = window_at(series, walls, name, day, starts)
                if w is not None:
                    out.append(w)
        day += timedelta(days=1)
    return out


# --------------------------------------------------------------------------- the report


def _pct(k: int, n: int) -> str:
    ci = wilson(k, n)
    if ci is None:
        return "-"
    lo, hi = max(ci[0], 0.0) * 100, min(ci[1], 1.0) * 100
    return f"{k / n * 100:.0f} % [{lo:.0f}, {hi:.0f}] ({k}/{n})"


def _mean_ci(xs: Sequence[float]) -> str:
    if len(xs) < 2:
        return "-"
    lo, hi = ps.ci95(xs)
    return f"{statistics.fmean(xs):.2f} [{lo:.2f}, {hi:.2f}]"


def _median(xs: Sequence[float]) -> str:
    if not xs:
        return "-"
    m = statistics.median(xs)
    return f"{m:,.0f}" if abs(m) >= 1000 else f"{m:,.2f}"


def table(windows: Sequence[Window]) -> list[str]:
    """One row per anchor: the range, the reach, the reversal, the flow."""
    lines = [
        "| anchor | days | 5 m range vs 2 h median: mean [95 % CI] | median | ≥ 2x | 15 min "
        "high-low vs median | walls known | inside at A | reached a range | reversal ≥ 1 R "
        "| reversal ≥ 2 R |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name in ANCHORS:
        ws = [w for w in windows if w.anchor == name]
        if not ws:
            lines.append(f"| {name} | 0 | | | | | | | | | |")
            continue
        ratios = [w.mean_range_ratio for w in ws]
        spans = [w.range_ratio for w in ws]
        known = [w for w in ws if w.walls]
        outside = [w for w in known if not w.inside]
        touches = [w.touch for w in outside if w.touch is not None]
        lines.append(
            f"| {name} | {len(ws)} | {_mean_ci(ratios)} | {_median(ratios)} "
            f"| {_pct(sum(r >= 2 for r in ratios), len(ratios))} | {_median(spans)} "
            f"| {len(known)} | {_pct(sum(w.inside for w in known), len(known))} "
            f"| {_pct(len(touches), len(outside))} "
            f"| {_pct(sum(t.reversal_1r for t in touches), len(touches))} "
            f"| {_pct(sum(t.reversal_2r for t in touches), len(touches))} |"
        )
    return lines


def move_table(windows: Sequence[Window]) -> list[str]:
    """The reversal without the touch candle's yardstick: the touch candle's range in bp, the
    share of touches that closed back within 30 minutes, and how far the price then went, bp."""
    lines = [
        "| anchor | touches | touch candle R: median bp | closed back within 30 min | move "
        "away after it: median bp | ≥ 25 bp | ≥ 50 bp |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ANCHORS:
        ts = [w.touch for w in windows if w.anchor == name and w.touch is not None]
        r_bp = [t.candle_range / t.border * 1e4 for t in ts]
        back = [t.back_bp for t in ts if t.back_bp is not None]
        lines.append(
            f"| {name} | {len(ts)} | {_median(r_bp)} | {_pct(len(back), len(ts))} "
            f"| {_median(back)} | {_pct(sum(x >= 25 for x in back), len(ts))} "
            f"| {_pct(sum(x >= 50 for x in back), len(ts))} |"
        )
    return lines


def which_table(windows: Sequence[Window]) -> list[str]:
    """The ranges reached, by side and rank, per anchor."""
    lines = [
        "| anchor | call 1 | call 2 | call 3 | put 1 | put 2 | put 3 |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ANCHORS:
        ts = [w.touch for w in windows if w.anchor == name and w.touch is not None]
        cells = [
            str(sum(t.side == side and t.rank == rank for t in ts))
            for side in ("call", "put")
            for rank in (1, 2, 3)
        ]
        lines.append(f"| {name} | {' | '.join(cells)} |")
    return lines


def flow_table(windows: Sequence[Window]) -> list[str]:
    """The flow at the touch (the perpetual's days), reversals (1 R) against the rest."""
    lines = [
        "| anchor | touches with flow | net at the touch, reversals: median USD | the rest: "
        "median USD | persistence, reversals: mean | the rest: mean | touch volume vs 2 h "
        "median: median |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in ANCHORS:
        ts = [w.touch for w in windows if w.anchor == name and w.touch is not None]
        tf = [t for t in ts if t.net_usd is not None]
        rev = [t for t in tf if t.reversal_1r]
        rest = [t for t in tf if not t.reversal_1r]

        def nets(xs: Sequence[Touch]) -> list[float]:
            return [t.net_usd for t in xs if t.net_usd is not None]

        def pers(xs: Sequence[Touch]) -> str:
            v = [t.persistence for t in xs if t.persistence is not None]
            return "-" if not v else f"{statistics.fmean(v) * 100:.0f} % (n {len(v)})"

        vols = [t.volume_ratio for t in ts if t.volume_ratio is not None]
        lines.append(
            f"| {name} | {len(tf)} | {_median(nets(rev))} (n {len(rev)}) "
            f"| {_median(nets(rest))} (n {len(rest)}) | {pers(rev)} | {pers(rest)} "
            f"| {_median(vols)} |"
        )
    return lines


def us_open_cases(windows: Sequence[Window]) -> list[str]:
    """Every US-open touch, the time in BRT (the owner's clock)."""
    lines = [
        "| day | open | touch | range | border | R (USD) | reversal 1 R / 2 R | net USD | "
        "persistence |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for w in windows:
        t = w.touch
        if w.anchor != US_OPEN or t is None:
            continue
        net = "-" if t.net_usd is None else f"{t.net_usd:+,.0f}"
        per = "-" if t.persistence is None else f"{t.persistence * 100:.0f} %"
        lines.append(
            f"| {w.day:%d/%m} | {brt(w.start)} | {brt(t.time)} | {t.side} {t.rank} "
            f"| {t.border:,.0f} | {t.candle_range:,.0f} "
            f"| {'yes' if t.reversal_1r else 'no'} / {'yes' if t.reversal_2r else 'no'} "
            f"| {net} | {per} |"
        )
    return lines


def sidecar(windows: Sequence[Window]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name in ANCHORS:
        ws = [w for w in windows if w.anchor == name]
        known = [w for w in ws if w.walls and not w.inside]
        ts = [w.touch for w in known if w.touch is not None]
        out[name] = {
            "days": len(ws),
            "mean_range_ratio": statistics.fmean(w.mean_range_ratio for w in ws) if ws else None,
            "walls_known_outside": len(known),
            "reached": len(ts),
            "reversal_1r": sum(t.reversal_1r for t in ts),
            "reversal_2r": sum(t.reversal_2r for t in ts),
        }
    return out
