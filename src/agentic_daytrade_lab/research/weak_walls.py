"""#280: a weak wall range with a much larger wall beyond it, a pass-through rather than a
reversal? An event study of every touch of a ranked range, by the ratio of the next wall beyond.

**The owner, 2026-12-24:** no trade inside the 48,000 call range (GEX 181M) with Call 2 at
50,000 (GEX 1,849M) above it: "the price would seek it", most of all at the monthly close. The
hypothesis (tier 2, E4): when the next wall beyond the range, in the direction of a
pass-through, is k x the range's, a reversal at that range fails more often and the price
reaches the big wall more often.

**The walls** are the #198 walls repriced at each 5-minute close (`playbook_replay.RepricedWalls`:
the last hourly snapshot's 0DTE chain read at the price of the close, in the bars' terms), so a
range's GEX is the one the monitor showed at that minute and moves with the price; its OI is the
snapshot's. The row known at a touch candle's open is the one repriced at the previous close
(fresh while its snapshot is at most 90 minutes old, the replay's limit).

**A touch** is #145's (`wall_magnet.touched`): a 5-minute candle reaches the near border of a
ranked range (ranks 1-3) from outside it, the close before it outside the range. The next touch
of the same strike is looked for after the outcome.

**The next wall beyond** is the nearest ranked wall of the same side further out, in the
direction of a pass-through (a call range: the next call wall above it; a put range: the next
put wall below it). Its ratio to the range, by GEX and by OI, each read in the same row. A
range with no ranked wall beyond it is in the bucket "none".

**Outcomes** (a 4-hour horizon from the touch candle):
- *pass-through*: a 5-minute close beyond the range's far border (a call range's high); the
  touch candle's own close counts;
- *reversal to X1 / X2*: the bot's X1 (EMA 9) or X2 (SMA 20) of the 5-minute close before a
  candle is reached by that candle, as a target of a reversal trade by the bot's rules: beyond
  the range's other edge (#246: a call range's low, for the short) and on the target side of
  the close (#262), before any pass-through. A candle's high and low come before its close (as
  #145), so a candle that reaches X1 and closes beyond the far border counts as X1 reached;
- *unresolved*: neither X1 nor a pass-through in 4 h.
- *the big wall reached*: a candle from the touch on reaches the next wall's range (its near
  border) within 4 h, and before the walls' expiry.

**Splits:** the monthly's expiry day (Deribit's last-Friday contract: 30/10, 27/11; the day the
0DTE walls are the monthly's) vs the other days; days from the walls' expiry to the monthly's;
the kind of expiry (monthly, weekly Friday, daily); the gamma regime. Days before the monthly's,
its own walls are measured as targets too (the monthly's chain as of the last hourly snapshot,
ranked by the bot's code, in the bars' terms by the 0DTE's basis), and the monthly's open
interest is reported as a multiple of the median daily expiry's.

**Walk-forward:** in sample 2026-10-07 -> 2026-11-25, out of sample 2026-11-26 -> 2026-12-19
(#198's split): k and the ratio are chosen in sample and read once out of sample.

**Load:** the live bot runs on this machine. One process; the study stops (exit 3) when the
1-minute load average passes 10 (checked each day of candles).

**#287, the per-minute walls** (`--walls minute`, `run_minute`): the same touches and outcomes
on the live recorder's walls rows (one a minute; a touch candle uses the last row of a minute
before its open, at most 30 minutes old, never one whose expiry has settled) and its 5-minute
perpetual candles, whose no-trade filler candles (its outages) are dropped or patched from the
exchange's. It covers the last hours before the Friday settlement that the rebuilt chains miss,
splits the monthly day from its controls, and measures the candidate rule's case: the row's
largest-GEX wall beyond the touched range on its side (`Touch.toward_big`). The load limit is 8.
"""

import bisect
import json
import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from agentic_daytrade_lab.data.atomic import write_text
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import WallRow, snapshot
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research import walls_history
from agentic_daytrade_lab.research.playbook_replay import RepricedWalls
from agentic_daytrade_lab.research.stable_walls_study import TooBusy, check_load
from agentic_daytrade_lab.research.store import BINANCE_SPOT, ResearchStore
from agentic_daytrade_lab.research.wall_magnet import WallAt, side_walls, touched, wilson
from agentic_daytrade_lab.research.walls_history import shifted

FIVE = timedelta(minutes=5)
HORIZON = timedelta(hours=4)
EXPIRY_HOUR = 8  # Deribit's expiries settle at 08:00 UTC
FRIDAY = 4
MAX_AGE = timedelta(minutes=90)
PASS, REVERSAL, UNRESOLVED = "pass-through", "reversal", "unresolved"
NONE = "none"
BUCKETS = (NONE, "< 1", "1-2", "2-5", "> 5")
KS = (1.5, 2.0, 3.0, 5.0)
MIN_CASES = 30
BOOT = 2000
SEED = 280
SIDECAR = "weak-vs-strong-walls.json"
MARK_START, MARK_END = "<!-- weak-walls:start -->", "<!-- weak-walls:end -->"


# --------------------------------------------------------------------------- the monthly


def last_friday(year: int, month: int) -> date:
    """The month's last Friday: Deribit's monthly expiry."""
    nxt = date(year + month // 12, month % 12 + 1, 1)
    d = nxt - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - FRIDAY) % 7)


def _at_expiry(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, EXPIRY_HOUR, tzinfo=UTC)


def monthly_after(now: datetime) -> datetime:
    """The first monthly expiry (last Friday, 08:00 UTC) strictly after `now`. The dailies and
    weeklies listed after it in the month never count: it is the contract, not the calendar's
    last expiry."""
    now = now.astimezone(UTC)
    e = _at_expiry(last_friday(now.year, now.month))
    if e > now:
        return e
    y, m = (now.year + 1, 1) if now.month == 12 else (now.year, now.month + 1)
    return _at_expiry(last_friday(y, m))


def is_monthly(expiry: datetime) -> bool:
    e = expiry.astimezone(UTC)
    return e == _at_expiry(last_friday(e.year, e.month))


def expiry_kind(expiry: datetime) -> str:
    """monthly (last Friday), weekly (another Friday) or daily."""
    if is_monthly(expiry):
        return "monthly"
    return "weekly" if expiry.astimezone(UTC).weekday() == FRIDAY else "daily"


def days_to_monthly(expiry: datetime) -> int:
    """Days from the walls' expiry to the monthly's: 0 when the 0DTE walls are the monthly's."""
    m = monthly_after(expiry - timedelta(seconds=1))
    return (m.date() - expiry.astimezone(UTC).date()).days


def dte_bucket(n: int) -> str:
    return "0 (expiry day)" if n == 0 else "1-2" if n <= 2 else "3-7" if n <= 7 else "8+"


def ratio_bucket(r: float | None) -> str:
    if r is None:
        return NONE
    return "< 1" if r < 1 else "1-2" if r < 2 else "2-5" if r <= 5 else "> 5"


# --------------------------------------------------------------------------- the touches


@dataclass(frozen=True)
class Target:
    """A wall beyond the touched range, and whether the price reached its range."""

    wall: WallAt
    in_4h: bool | None  # None: not reached, and the candles end before the 4 h do
    by_expiry: bool | None  # None: not reached, and the candles end before the expiry


@dataclass(frozen=True)
class Touch:
    time: datetime  # the touch candle's start, UTC
    side: str  # "call" or "put"
    wall: WallAt
    next: Target | None  # the next ranked wall beyond, in the same row
    regime: str | None
    expiry: datetime
    outcome: str  # PASS, REVERSAL (X1 before a pass-through) or UNRESOLVED
    x1: bool  # X1 reached before a pass-through, within the horizon
    x2: bool
    monthly: Target | None = None  # the monthly's nearest ranked wall beyond (days before it)
    big: Target | None = None  # the row's largest-GEX ranked wall, either side (#287)
    big_side: str | None = None

    @property
    def day(self) -> date:
        return self.time.date()

    @property
    def gex_ratio(self) -> float | None:
        return _ratio(self.next.wall.gex if self.next else None, self.wall.gex)

    @property
    def oi_ratio(self) -> float | None:
        return _ratio(self.next.wall.oi_btc if self.next else None, self.wall.oi_btc)

    @property
    def monthly_oi_ratio(self) -> float | None:
        return _ratio(self.monthly.wall.oi_btc if self.monthly else None, self.wall.oi_btc)

    @property
    def days_to_monthly(self) -> int:
        return days_to_monthly(self.expiry)

    @property
    def toward_big(self) -> bool:
        """The #287 rule's case: the big wall lies beyond the touched range on its own side (a
        call range below a big call wall, a put range above a big put wall), so the range sits
        between the price and the big wall and a reversal there trades away from it."""
        if self.big is None or self.big_side != self.side:
            return False
        s = self.big.wall.strike
        return s > self.wall.strike if self.side == "call" else s < self.wall.strike

    @property
    def kind(self) -> str:
        return expiry_kind(self.expiry)


def _ratio(a: float | None, b: float | None) -> float | None:
    return None if a is None or b is None or b <= 0 else a / b


def beyond(walls: Sequence[WallAt], wall: WallAt, side: str) -> WallAt | None:
    """The nearest wall of `walls` (one side, as `side_walls` gives them) further out than
    `wall` in the direction of a pass-through."""
    out = [
        w for w in walls if (w.strike > wall.strike if side == "call" else w.strike < wall.strike)
    ]
    return min(out, key=lambda w: abs(w.strike - wall.strike)) if out else None


def big_wall(row: WallRow) -> tuple[str, WallAt] | None:
    """(side, wall): the row's ranked wall with the largest GEX, either side. On the monthly's
    expiry day the 0DTE walls are the monthly's, so this is the monthly's big wall (#287)."""
    walls = [(s, w) for s in ("call", "put") for w in side_walls(row, s) if w.gex is not None]
    return max(walls, key=lambda x: x[1].gex or 0.0) if walls else None


def resolve(
    candles: Sequence[Candle],
    i: int,
    side: str,
    wall: WallAt,
    ema9: Sequence[float | None],
    sma20: Sequence[float | None],
    horizon: timedelta = HORIZON,
) -> tuple[str, bool, bool, int]:
    """(outcome, X1 reached, X2 reached, the index the touch ends at) for a touch at candle i.

    `ema9[j]`/`sma20[j]` are the levels at candle j's close: candle j + 1 may reach them."""
    call = side == "call"
    far = wall.high if call else wall.low  # a close past it is a pass-through
    edge = wall.low if call else wall.high  # a reversal's target lies past it (#246)
    end = candles[i].start + horizon

    def passed(x: float) -> bool:
        return x > far if call else x < far

    if passed(candles[i].close):
        return PASS, False, False, i
    hit = [False, False]
    last = i
    for j in range(i + 1, len(candles)):
        c = candles[j]
        if c.start >= end or c.start - candles[j - 1].start != FIVE:
            break
        last = j
        prev = candles[j - 1].close
        for k, lv in enumerate((ema9[j - 1], sma20[j - 1])):
            if hit[k] or lv is None:
                continue
            target = lv < edge and lv < prev if call else lv > edge and lv > prev
            if target and (c.low <= lv if call else c.high >= lv):
                hit[k] = True
        if passed(c.close):
            return (REVERSAL if hit[0] else PASS), hit[0], hit[1], j
        if all(hit):
            return REVERSAL, True, True, j
    return (REVERSAL if hit[0] else UNRESOLVED), hit[0], hit[1], last


def reached(
    candles: Sequence[Candle], i: int, side: str, wall: WallAt, until: datetime
) -> bool | None:
    """A candle from i on, starting before `until` (contiguous), reaches `wall`'s range; None
    when it does not and the candles stop (the data's end, a gap) before `until`."""
    for j in range(i, len(candles)):
        c = candles[j]
        if c.start >= until:
            return False
        if j > i and c.start - candles[j - 1].start != FIVE:
            return None
        if (c.high >= wall.low) if side == "call" else (c.low <= wall.high):
            return True
    return None if candles[-1].end < until else False


def target(
    candles: Sequence[Candle], i: int, side: str, wall: WallAt | None, expiry: datetime
) -> Target | None:
    if wall is None:
        return None
    start = candles[i].start
    return Target(
        wall,
        reached(candles, i, side, wall, start + HORIZON),
        reached(candles, i, side, wall, expiry),
    )


def touches(
    candles: Sequence[Candle],
    rows: Sequence[WallRow | None],
    ema9: Sequence[float | None],
    sma20: Sequence[float | None],
    monthly: Sequence[WallRow | None] | None = None,
) -> list[Touch]:
    """Every touch of a ranked range. `rows[i]` is the walls row known at candle i's open (None:
    none fresh); `monthly[i]` the monthly's walls then (None: the walls are the monthly's, or
    no snapshot)."""
    busy: dict[tuple[str, float], int] = {}
    out: list[Touch] = []
    for i in range(1, len(candles)):
        row = rows[i]
        if row is None or row.reason is not None or row.expiry is None:
            continue
        mrow = monthly[i] if monthly is not None else None
        big = big_wall(row)
        for side in ("call", "put"):
            walls = side_walls(row, side)
            for w in walls:
                key = (side, w.strike)
                if i <= busy.get(key, -1) or not touched(candles, i, side, w):
                    continue
                outcome, x1, x2, j = resolve(candles, i, side, w, ema9, sma20)
                busy[key] = j
                m = None
                if mrow is not None and mrow.expiry is not None:
                    m = target(
                        candles, i, side, beyond(side_walls(mrow, side), w, side), mrow.expiry
                    )
                out.append(
                    Touch(
                        time=candles[i].start,
                        side=side,
                        wall=w,
                        next=target(candles, i, side, beyond(walls, w, side), row.expiry),
                        regime=row.regime,
                        expiry=row.expiry,
                        outcome=outcome,
                        x1=x1,
                        x2=x2,
                        monthly=m,
                        big=None if big is None else target(candles, i, big[0], big[1], row.expiry),
                        big_side=None if big is None else big[0],
                    )
                )
    return out


# --------------------------------------------------------------------------- the data


@dataclass(frozen=True)
class Monthly:
    """Per hourly snapshot: the monthly's walls (as of the snapshot) and the open interest of
    each listed expiry."""

    times: list[datetime]
    rows: list[WallRow]
    oi: list[dict[datetime, float]]


def load_monthly(root: Path, first: datetime, last: datetime, asset: str = "BTC") -> Monthly:
    times: list[datetime] = []
    rows: list[WallRow] = []
    ois: list[dict[datetime, float]] = []
    for day in walls_history.chain_days(root, asset):
        if not first.date() - timedelta(days=1) <= day <= last.date():
            continue
        check_load()
        raw = walls_history.read_chain(walls_history.chain_path(root, asset, day))
        for at, snap in walls_history.snapshots(raw).items():
            oi: dict[datetime, float] = {}
            for r in snap:
                if r.get("open_interest") is not None:
                    oi[r["expiry"]] = oi.get(r["expiry"], 0.0) + float(r["open_interest"])
            m = monthly_after(at)
            payload = walls_history.book_summary([r for r in snap if r["expiry"] == m])
            if not payload["result"]:
                continue
            times.append(at)
            rows.append(_snapshot_of(asset, at, payload))
            ois.append(oi)
    return Monthly(times, rows, ois)


def _snapshot_of(asset: str, at: datetime, payload: dict[str, Any]) -> WallRow:
    """The walls of `payload` (one expiry's rows) at `at`, by the recorder's code."""

    def get(_url: str) -> dict[str, Any]:
        return payload

    return snapshot(asset, at, get)


def study(store: ResearchStore, first: date, last: date) -> tuple[list[Touch], Monthly, int]:
    """(touches, the monthly's snapshots, 5-minute candles read)."""
    inputs = ps.load(store, first, last)
    series, used = inputs.series()
    spot_days = {ps._epoch_day(d) for d, s in used.items() if s == BINANCE_SPOT}
    rw = RepricedWalls(inputs.chains, series, spot_days, MAX_AGE)
    a = ps._midnight(first)
    b = ps._midnight(last) + timedelta(days=1)
    monthly = load_monthly(store.root, a, b)
    c5 = series.c5
    ind = indicator_set(c5)
    lo = bisect.bisect_left([c.start for c in c5], a)
    hi = bisect.bisect_left([c.start for c in c5], b)
    rows: list[WallRow | None] = [None] * len(c5)
    mrows: list[WallRow | None] = [None] * len(c5)
    day = None
    for j in range(max(lo - 1, 0), hi - 1):
        c = c5[j]
        if c.start.date() != day:
            day = c.start.date()
            check_load()
        if c5[j + 1].start != c.end:
            continue
        row, fresh = rw.row(series.five_last[j], c.end, c.close, True)
        if row is None or not fresh:
            continue
        rows[j + 1] = row
        mrows[j + 1] = monthly_row(rw, monthly, row, c.end, spot_days)
    found = touches(c5[lo:hi], rows[lo:hi], ind.ema9[lo:hi], ind.sma20[lo:hi], mrows[lo:hi])
    return found, monthly, hi - lo


def monthly_row(
    rw: RepricedWalls, monthly: Monthly, row: WallRow, now: datetime, spot_days: set[int]
) -> WallRow | None:
    """The monthly's walls known at `now` in the bars' terms (the 0DTE chain's basis on a spot
    day), unless the 0DTE walls are the monthly's."""
    if row.expiry is None or is_monthly(row.expiry):
        return None
    k = bisect.bisect_right(monthly.times, now) - 1
    if k < 0 or now - monthly.times[k] > MAX_AGE:
        return None
    m = monthly.rows[k]
    if m.reason is not None:
        return None
    if (int(now.timestamp()) - 1) // 86400 in spot_days:
        i = bisect.bisect_right(rw.times, now) - 1
        basis = rw.basis(rw.chains[i]) if i >= 0 else None
        if basis is None:
            return None
        m = shifted(m, -basis)
    return m


# --------------------------------------------------------------------------- per-minute walls


MINUTE_MAX_AGE = timedelta(minutes=30)
PERP = "BTC-PERPETUAL"
MINUTE_LOAD = 8.0  # #287's limit: the live testnet bot runs on this machine


def minute_rows(
    walls: Sequence[WallRow], starts: Sequence[datetime], max_age: timedelta = MINUTE_MAX_AGE
) -> list[WallRow | None]:
    """For each candle start: the walls row known at the candle's open, from the recorder's
    per-minute walls (`walls` sorted by time). That is the last row of a minute before the
    start (the row of minute t is complete at t + 1 min at the latest), None when it is older
    than `max_age` (the recorder skipped minutes) or its expiry has already settled."""
    times = [r.time for r in walls]
    out: list[WallRow | None] = []
    for s in starts:
        k = bisect.bisect_left(times, s) - 1
        r = walls[k] if k >= 0 else None
        fresh = r is not None and s - r.time <= max_age and (r.expiry is None or r.expiry > s)
        out.append(r if fresh else None)
    return out


Chart = Callable[[datetime, datetime], list[Candle]]
"""The exchange's 5-minute candles in [start, end): `DeribitPublic().chart` for the perpetual."""


@dataclass(frozen=True)
class MinuteStudy:
    """#287: the touches read on the recorder's per-minute walls and 5-minute perpetual candles."""

    touches: list[Touch]
    candles: list[Candle]  # every 5-minute candle used (the warm-up and the horizon included)
    walls: list[WallRow]
    window: int  # 5-minute candles in [first, last]
    covered: int  # of those, with a fresh walls row
    fillers: int  # the recorder's flat no-trade candles (its outages) in the span read
    patched: int  # of those (and of the missing slots), replaced by the exchange's candles


def is_filler(c: Candle) -> bool:
    """A candle the recorder wrote while it saw no trade (an outage): flat at the last price,
    no trades. A real five minutes of the perpetual always has trades."""
    return c.trades == 0 and c.high == c.low


def patch(candles: Sequence[Candle], exchange: Sequence[Candle]) -> tuple[list[Candle], int, int]:
    """(candles, fillers, patched): the recorder's filler candles dropped, and every slot they
    or a missing candle leave inside the span replaced by the exchange's candle of that start,
    when it has one. A slot with neither stays a gap (the study's contiguity checks see it)."""
    real = {c.start: c for c in candles if not is_filler(c)}
    fillers = len(candles) - len(real)
    if not candles:
        return [], 0, 0
    first, last = candles[0].start, candles[-1].start
    added = 0
    for c in exchange:
        if first <= c.start <= last and c.start not in real and c.interval == FIVE:
            real[c.start] = c
            added += 1
    return [real[t] for t in sorted(real)], fillers, added


def load_minute(
    data_root: Path, first: date, last: date, asset: str = "BTC", chart: Chart | None = None
) -> tuple[list[Candle], list[WallRow], int, int]:
    """(candles, walls rows, fillers, patched): the recorder's 5-minute perpetual candles (from
    two days before `first`, the indicators' warm-up, to the data's end), its filler candles
    dropped and, with `chart`, patched from the exchange; its walls rows from the day before
    `first` to `last`."""
    a = ps._midnight(first)
    raw = CandleStore(data_root).read(
        PERP, FIVE, a - timedelta(days=2), ps._midnight(last) + timedelta(days=2)
    )
    exchange = chart(raw[0].start, raw[-1].end) if chart is not None and raw else []
    candles, fillers, patched = patch(raw, exchange)
    store = WallStore(data_root)
    walls: list[WallRow] = []
    d = first - timedelta(days=1)
    while d <= last:
        check_load(MINUTE_LOAD)
        walls += store.read(asset, d)
        d += timedelta(days=1)
    walls.sort(key=lambda r: r.time)
    return candles, walls, fillers, patched


def study_minute(
    data_root: Path, first: date, last: date, chart: Chart | None = None
) -> MinuteStudy:
    """The touches of `first` -> `last` (UTC days) on the per-minute walls. The candles after
    `last` are read too, so a touch late on `last` is still resolved within its 4 hours."""
    c5, walls, fillers, patched = load_minute(data_root, first, last, chart=chart)
    ind = indicator_set(c5)
    a, b = ps._midnight(first), ps._midnight(last) + timedelta(days=1)
    rows = minute_rows(walls, [c.start for c in c5])
    rows = [r if a <= c.start < b else None for r, c in zip(rows, c5, strict=True)]
    found = touches(c5, rows, ind.ema9, ind.sma20)
    window = sum(a <= c.start < b for c in c5)
    covered = sum(r is not None for r in rows)
    return MinuteStudy(found, c5, walls, window, covered, fillers, patched)


# --------------------------------------------------------------------------- the numbers


@dataclass(frozen=True)
class Share:
    k: int
    n: int

    @property
    def p(self) -> float | None:
        return self.k / self.n if self.n else None

    def text(self) -> str:
        if not self.n:
            return "-"
        ci = wilson(self.k, self.n)
        assert ci is not None
        return f"{self.k / self.n * 100:.0f} % [{ci[0] * 100:.0f}, {ci[1] * 100:.0f}]"

    def json(self) -> dict[str, Any]:
        ci = wilson(self.k, self.n)
        return {"k": self.k, "n": self.n, "p": self.p, "ci95": list(ci) if ci else None}


@dataclass(frozen=True)
class Outcomes:
    n: int
    passed: Share  # pass-throughs / resolved
    x1: Share  # X1 reached / all touches
    x2: Share
    unresolved: int
    next_4h: Share  # of the touches with a next wall
    next_expiry: Share


def known(xs: Iterable[bool | None]) -> Share:
    """The share of True among the known (not None)."""
    ys = [x for x in xs if x is not None]
    return Share(sum(ys), len(ys))


def outcomes(ts: Sequence[Touch]) -> Outcomes:
    resolved = [t for t in ts if t.outcome != UNRESOLVED]
    nexts = [t.next for t in ts if t.next is not None]
    return Outcomes(
        n=len(ts),
        passed=Share(sum(t.outcome == PASS for t in resolved), len(resolved)),
        x1=Share(sum(t.x1 for t in ts), len(ts)),
        x2=Share(sum(t.x2 for t in ts), len(ts)),
        unresolved=len(ts) - len(resolved),
        next_4h=known(x.in_4h for x in nexts),
        next_expiry=known(x.by_expiry for x in nexts),
    )


HEADER = [
    "| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved "
    "| next wall in 4 h | next wall by expiry |",
    "|---|---|---|---|---|---|---|---|",
]


def row_text(name: str, ts: Sequence[Touch]) -> str:
    o = outcomes(ts)
    flag = " ⚠ small" if 0 < o.passed.n < MIN_CASES else ""
    return (
        f"| {name}{flag} | {o.n} | {o.passed.text()} | {o.x1.text()} | {o.x2.text()} "
        f"| {o.unresolved} | {o.next_4h.text()} | {o.next_expiry.text()} |"
    )


def grouped(
    ts: Sequence[Touch], key: Callable[[Touch], str], order: Sequence[str] | None = None
) -> list[tuple[str, list[Touch]]]:
    groups: dict[str, list[Touch]] = {}
    for t in ts:
        groups.setdefault(key(t), []).append(t)
    names = [n for n in order if n in groups] if order else sorted(groups)
    return [(n, groups[n]) for n in names]


def table(ts: Sequence[Touch], key: Callable[[Touch], str], order: Sequence[str] | None = None,
          total: bool = True) -> list[str]:  # fmt: skip
    lines = [*HEADER, *(row_text(n, g) for n, g in grouped(ts, key, order))]
    return [*lines, row_text("**all (today's ranking)**", ts)] if total else lines


def ratio_of(t: Touch, ratio: str) -> float | None:
    """The touch's GEX or OI ratio of the next wall beyond."""
    return t.gex_ratio if ratio == "GEX" else t.oi_ratio


def regime_of(t: Touch) -> str:
    return {"POSITIVE/PINNING": "positive", "NEGATIVE/ACCELERATION": "negative"}.get(
        t.regime or "", (t.regime or "unknown").lower()
    )


# --- the decision: no reversal entry at a ratio >= k


def _day_index(ts: Sequence[Touch]) -> tuple[list[date], np.ndarray]:
    days = sorted({t.day for t in ts})
    pos = {d: i for i, d in enumerate(days)}
    return days, np.array([pos[t.day] for t in ts], dtype=np.int64)


def _boot_days(n_days: int, rng: np.random.Generator) -> np.ndarray:
    """BOOT x n_days: how many times each day is drawn (a day-clustered bootstrap)."""
    draws = rng.integers(0, n_days, size=(BOOT, n_days))
    out = np.zeros((BOOT, n_days), dtype=np.int64)
    np.add.at(out, (np.repeat(np.arange(BOOT), n_days), draws.ravel()), 1)
    return out


@dataclass(frozen=True)
class Split:
    ratio: str
    k: float
    hi: Share  # pass-throughs / resolved at a ratio >= k
    lo: Share  # the touches with a next wall below k
    diff: float | None
    ci: tuple[float, float] | None  # day-clustered bootstrap, 95 %
    lost_x1: int  # reversals to X1 the rule would skip


def split(ts: Sequence[Touch], ratio: str, k: float, seed: int = SEED) -> Split:
    def get(t: Touch) -> float | None:
        return ratio_of(t, ratio)

    res = [t for t in ts if t.outcome != UNRESOLVED and get(t) is not None]
    hi_m = np.array([(get(t) or 0.0) >= k for t in res], dtype=bool)
    passed = np.array([t.outcome == PASS for t in res], dtype=bool)
    hi = Share(int((hi_m & passed).sum()), int(hi_m.sum()))
    lo = Share(int((~hi_m & passed).sum()), int((~hi_m).sum()))
    lost = sum(t.x1 for t in ts if (get(t) or 0.0) >= k and get(t) is not None)
    if hi.p is None or lo.p is None:
        return Split(ratio, k, hi, lo, None, None, lost)
    days, idx = _day_index(res)
    per = np.zeros((4, len(days)))
    for m, row in ((hi_m & passed, 0), (hi_m, 1), (~hi_m & passed, 2), (~hi_m, 3)):
        np.add.at(per[row], idx[m], 1)
    w = _boot_days(len(days), np.random.default_rng(seed))
    s = w @ per.T  # BOOT x 4
    ok = (s[:, 1] > 0) & (s[:, 3] > 0)
    d = s[ok, 0] / s[ok, 1] - s[ok, 2] / s[ok, 3]
    ci = (float(np.quantile(d, 0.025)), float(np.quantile(d, 0.975))) if len(d) else None
    return Split(ratio, k, hi, lo, hi.p - lo.p, ci, lost)


def auc(xs: Sequence[float], ys: Sequence[bool]) -> float | None:
    """P(the ratio of a pass-through > that of a reversal), ties half (Mann-Whitney)."""
    x = np.asarray(xs, dtype=float)
    y = np.asarray(ys, dtype=bool)
    n1, n0 = int(y.sum()), int((~y).sum())
    if n1 == 0 or n0 == 0:
        return None
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(len(x))
    sx = x[order]
    i = 0
    while i < len(sx):  # average ranks for ties
        j = i
        while j + 1 < len(sx) and sx[j + 1] == sx[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


@dataclass(frozen=True)
class Auc:
    ratio: str
    n: int
    value: float | None
    ci: tuple[float, float] | None


def ratio_auc(ts: Sequence[Touch], ratio: str, seed: int = SEED) -> Auc:
    def get(t: Touch) -> float | None:
        return ratio_of(t, ratio)

    res = [t for t in ts if t.outcome != UNRESOLVED and get(t) is not None]
    xs = [float(get(t) or 0.0) for t in res]
    ys = [t.outcome == PASS for t in res]
    value = auc(xs, ys)
    if value is None:
        return Auc(ratio, len(res), None, None)
    days, idx = _day_index(res)
    by_day = [np.flatnonzero(idx == d) for d in range(len(days))]
    rng = np.random.default_rng(seed)
    x, y = np.asarray(xs), np.asarray(ys)
    vals = []
    for _ in range(BOOT // 4):
        pick = np.concatenate([by_day[d] for d in rng.integers(0, len(days), len(days))])
        v = auc(list(x[pick]), list(y[pick]))
        if v is not None:
            vals.append(v)
    ci = (float(np.quantile(vals, 0.025)), float(np.quantile(vals, 0.975))) if vals else None
    return Auc(ratio, len(res), value, ci)


# --- the monthly's open interest


def oi_multiple(monthly: Monthly) -> list[dict[str, Any]]:
    """Per monthly: its OI over the median daily expiry's (the non-Friday expiries listed in the
    same snapshot), as the median over its snapshots, by days to it."""
    out: dict[datetime, dict[str, list[float]]] = {}
    for at, oi in zip(monthly.times, monthly.oi, strict=True):
        m = monthly_after(at)
        dailies = [v for e, v in oi.items() if expiry_kind(e) == "daily" and v > 0]
        if m not in oi or not dailies:
            continue
        days = (m.date() - at.date()).days
        b = "0-1" if days <= 1 else "2-7" if days <= 7 else "8+"
        mult = oi[m] / statistics.median(dailies)
        g = out.setdefault(m, {})
        g.setdefault(b, []).append(mult)
        g.setdefault("all", []).append(mult)
        g.setdefault("oi", []).append(oi[m])
        g.setdefault("daily", []).append(statistics.median(dailies))
    return [
        {
            "monthly": m.date().isoformat(),
            "snapshots": len(g["all"]),
            "monthly_oi_btc": statistics.median(g["oi"]),
            "median_daily_oi_btc": statistics.median(g["daily"]),
            **{
                f"multiple_{b}": statistics.median(g[b]) if b in g else None
                for b in ("all", "8+", "2-7", "0-1")
            },
        }
        for m, g in sorted(out.items())
    ]


# --------------------------------------------------------------------------- the report


def _pp(x: float | None) -> str:
    return "-" if x is None or not math.isfinite(x) else f"{x * 100:+.0f} pp"


def split_rows(ts: Sequence[Touch]) -> list[str]:
    lines = [
        "| ratio | k | touches ≥ k (resolved) | pass-through ≥ k | pass-through < k "
        "| difference [95 % CI, by day] | X1 reversals skipped |",
        "|---|---|---|---|---|---|---|",
    ]
    for ratio in ("GEX", "OI"):
        for k in KS:
            s = split(ts, ratio, k)
            ci = "-" if s.ci is None else f"[{_pp(s.ci[0])}, {_pp(s.ci[1])}]"
            flag = " ⚠" if s.hi.n < MIN_CASES else ""
            lines.append(
                f"| {ratio} | {k:g} | {s.hi.n}{flag} | {s.hi.text()} | {s.lo.text()} "
                f"| {_pp(s.diff)} {ci} | {s.lost_x1} |"
            )
    return lines


def auc_rows(samples: Sequence[tuple[str, Sequence[Touch]]]) -> list[str]:
    lines = [
        "| sample | ratio | resolved touches with a next wall | AUC (pass-through vs reversal) "
        "[95 % CI, by day] |",
        "|---|---|---|---|",
    ]
    for name, ts in samples:
        for ratio in ("GEX", "OI"):
            a = ratio_auc(ts, ratio)
            v = "-" if a.value is None else f"{a.value:.2f}"
            ci = "" if a.ci is None else f" [{a.ci[0]:.2f}, {a.ci[1]:.2f}]"
            lines.append(f"| {name} | {ratio} | {a.n} | {v}{ci} |")
    return lines


def monthly_target_rows(ts: Sequence[Touch]) -> list[str]:
    lines = [
        "| monthly OI / range OI | touches | monthly wall in 4 h | monthly wall by its expiry "
        "| pass-through (of resolved) |",
        "|---|---|---|---|---|",
    ]
    with_m = [t for t in ts if t.days_to_monthly > 0]
    for name, g in grouped(with_m, lambda t: ratio_bucket(t.monthly_oi_ratio), BUCKETS):
        ms = [t.monthly for t in g if t.monthly is not None]
        o = outcomes(g)
        lines.append(
            f"| {name} | {len(g)} | {known(m.in_4h for m in ms).text()} "
            f"| {known(m.by_expiry for m in ms).text()} | {o.passed.text()} |"
        )
    return lines


def oi_rows(mult: Sequence[Mapping[str, Any]]) -> list[str]:
    def x(v: Any) -> str:
        return "-" if v is None else f"{v:.0f}\u00d7"

    lines = [
        "| monthly | snapshots | its OI (BTC, median) | median daily expiry's OI (BTC) "
        "| multiple | 8+ days before | 2-7 days | 0-1 day |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for m in mult:
        lines.append(
            f"| {m['monthly']} | {m['snapshots']} | {m['monthly_oi_btc']:,.0f} "
            f"| {m['median_daily_oi_btc']:,.0f} | {x(m['multiple_all'])} | {x(m['multiple_8+'])} "
            f"| {x(m['multiple_2-7'])} | {x(m['multiple_0-1'])} |"
        )
    return lines


def main_rows(samples: Sequence[tuple[str, Sequence[Touch]]]) -> list[str]:
    """Pass-through share (of resolved) per ratio bucket: GEX and OI, in and out of sample."""
    cols = [(r, name) for r in ("GEX", "OI") for name, _ in samples]
    lines = [
        "| next wall / range | " + " | ".join(f"{r}, {n.split(' (')[0]}" for r, n in cols) + " |",
        "|---|" + "---|" * len(cols),
    ]
    for b in BUCKETS:
        cells = []
        for r, name in cols:
            g = dict(samples)[name]
            o = outcomes([t for t in g if ratio_bucket(ratio_of(t, r)) == b])
            flag = " ⚠" if 0 < o.passed.n < MIN_CASES else ""
            cells.append(f"{o.passed.text()} (n {o.passed.n}){flag}" if o.passed.n else "-")
        lines.append(f"| {b} | " + " | ".join(cells) + " |")
    total = [outcomes(dict(samples)[name]).passed for _, name in cols]
    lines.append("| **all** | " + " | ".join(f"{x.text()} (n {x.n})" for x in total) + " |")
    return lines


def samples_of(ts: Sequence[Touch]) -> list[tuple[str, list[Touch]]]:
    return [
        ("in sample (10-07 → 11-25)", [t for t in ts if t.day < ps.OOS_FROM]),
        ("out of sample (11-26 → 12-19)", [t for t in ts if t.day >= ps.OOS_FROM]),
    ]


def render(
    ts: Sequence[Touch], monthly: Monthly, first: date, last: date, candles: int
) -> tuple[str, dict[str, Any]]:
    samples = samples_of(ts)
    mult = oi_multiple(monthly)
    lines = [
        f"_Generated by `adl-research weak-walls`, {first} → {last}: {candles:,} 5-minute "
        f"candles, {len(ts):,} touches of ranked ranges._",
        "",
        "Pass-through = a 5-minute close past the range's far border before X1, of the resolved "
        "touches (pass-through or X1 within 4 h). Reversal to X1 / X2 = the bot's EMA 9 / SMA 20, "
        "as a reversal's target (beyond the range's other edge, #246, on the target side, #262), "
        "reached before a pass-through, of all touches. Next wall = the next ranked wall beyond "
        "the range in the pass-through's direction (of the touches that have one). 95 % Wilson "
        f"intervals; ⚠ small = fewer than {MIN_CASES} resolved touches.",
        "",
    ]
    lines += [
        "#### Main table: pass-through share of the resolved touches, by the ratio of the next "
        "wall beyond",
        "",
        *main_rows(samples),
        "",
    ]
    for name, g in samples:
        for ratio, get in (
            ("GEX", lambda t: ratio_bucket(t.gex_ratio)),
            ("OI", lambda t: ratio_bucket(t.oi_ratio)),
        ):
            lines += [f"#### By the {ratio} ratio of the next wall beyond, {name}", ""]
            lines += [*table(g, get, BUCKETS), ""]
    lines += ["#### The rule's split: ratio ≥ k against < k (touches with a next wall)", ""]
    for name, g in samples:
        lines += [f"**{name}**", "", *split_rows(g), ""]
    lines += ["#### Which ratio separates the pass-throughs better", "", *auc_rows(samples), ""]
    for name, g in samples:
        lines += [f"#### Splits, {name}", "", "The monthly's expiry day (the 0DTE walls are the "
                  "monthly's) against the other days:", ""]  # fmt: skip
        lines += table(
            g,
            lambda t: "monthly expiry day" if t.days_to_monthly == 0 else "other days",
            ["monthly expiry day", "other days"],
            total=False,
        )
        lines += ["", "The kind of the walls' expiry:", ""]
        lines += table(g, lambda t: t.kind, ["monthly", "weekly", "daily"], total=False)
        lines += ["", "Days from the walls' expiry to the monthly's:", ""]
        lines += table(g, lambda t: dte_bucket(t.days_to_monthly),
                       ["0 (expiry day)", "1-2", "3-7", "8+"], total=False)  # fmt: skip
        lines += ["", "The gamma regime:", ""]
        lines += table(g, regime_of, ["positive", "negative"], total=False)
        lines += ["", "The gamma regime x the GEX ratio ≥ 2:", ""]
        lines += table(
            g,
            lambda t: f"{regime_of(t)}, GEX ratio {'≥ 2' if (t.gex_ratio or 0) >= 2 else '< 2'}",
            [f"{r}, GEX ratio {b}" for r in ("positive", "negative") for b in ("≥ 2", "< 2")],
            total=False,
        )
        lines += [""]
    lines += [
        "#### The monthly's own walls as targets, the days before its expiry",
        "",
        "The monthly's nearest ranked wall beyond the touched range (its chain as of the last "
        "hourly snapshot), by its OI over the range's OI; both samples.",
        "",
        *monthly_target_rows(ts),
        "",
        "#### The monthly's open interest against the daily expiries'",
        "",
        "Per snapshot: the monthly's OI over the median OI of the daily (non-Friday) expiries "
        "listed then; the median over the snapshots.",
        "",
        *oi_rows(mult),
    ]
    sidecar = {
        "window": [first.isoformat(), last.isoformat()],
        "oos_from": ps.OOS_FROM.isoformat(),
        "candles_5m": candles,
        "touches": len(ts),
        "samples": {
            name: {
                "all": _outcomes_json(outcomes(g)),
                "by_gex_ratio": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: ratio_bucket(t.gex_ratio), BUCKETS)
                },
                "by_oi_ratio": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: ratio_bucket(t.oi_ratio), BUCKETS)
                },
                "monthly_expiry_day": _outcomes_json(
                    outcomes([t for t in g if t.days_to_monthly == 0])
                ),
                "other_days": _outcomes_json(outcomes([t for t in g if t.days_to_monthly > 0])),
                "by_days_to_monthly": {
                    n: _outcomes_json(outcomes(x))
                    for n, x in grouped(g, lambda t: dte_bucket(t.days_to_monthly))
                },
                "by_kind": {
                    n: _outcomes_json(outcomes(x)) for n, x in grouped(g, lambda t: t.kind)
                },
                "by_regime": {n: _outcomes_json(outcomes(x)) for n, x in grouped(g, regime_of)},
                "splits": [_split_json(split(g, r, k)) for r in ("GEX", "OI") for k in KS],
                "auc": [_auc_json(ratio_auc(g, r)) for r in ("GEX", "OI")],
            }
            for name, g in samples
        },
        "oi_multiple": mult,
    }
    return "\n".join(lines), sidecar


def _outcomes_json(o: Outcomes) -> dict[str, Any]:
    return {
        "n": o.n,
        "pass_through_of_resolved": o.passed.json(),
        "x1": o.x1.json(),
        "x2": o.x2.json(),
        "unresolved": o.unresolved,
        "next_wall_4h": o.next_4h.json(),
        "next_wall_by_expiry": o.next_expiry.json(),
        "small": 0 < o.passed.n < MIN_CASES,
    }


def _split_json(s: Split) -> dict[str, Any]:
    return {
        "ratio": s.ratio,
        "k": s.k,
        "at_or_above": s.hi.json(),
        "below": s.lo.json(),
        "difference": s.diff,
        "ci95_by_day": list(s.ci) if s.ci else None,
        "x1_reversals_skipped": s.lost_x1,
    }


def _auc_json(a: Auc) -> dict[str, Any]:
    return {"ratio": a.ratio, "n": a.n, "auc": a.value, "ci95_by_day": list(a.ci) if a.ci else None}


def write_block(report: Path, text: str, marks: tuple[str, str] = (MARK_START, MARK_END)) -> None:
    """The results between their markers in `report` (added at the end the first time)."""
    start, end = marks
    doc = report.read_text() if report.exists() else ""
    if start not in doc:
        doc = f"{doc.rstrip()}\n\n{start}\n{end}\n".lstrip()
    head, rest = doc.split(start, 1)
    tail = rest.split(end, 1)[1]
    write_text(report, f"{head}{start}\n{text}\n{end}{tail}")


def run(store: ResearchStore, report: Path | None, first: date, last: date) -> int:
    try:
        found, monthly, candles = study(store, first, last)
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render(found, monthly, first, last, candles)
    print(text)
    if report is not None:
        write_block(report, text)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(report.with_name(SIDECAR), json.dumps(body, indent=2, ensure_ascii=False) + "\n")
    return 0


# --------------------------------------------------------------------------- #287: the monthly day


BRT = timezone(timedelta(hours=-3))
MONTHLY_MARKS = ("<!-- weak-walls-monthly:start -->", "<!-- weak-walls-monthly:end -->")
MONTHLY_SIDECAR = "weak-vs-strong-walls-monthly.json"
W_DAILY = "Thu, its own daily's walls (21:00 Wed → 05:00 Thu BRT)"
W_DAY = "monthly walls, 05:00 → 21:00 Thu BRT"
W_LAST = "monthly walls, 21:00 Thu → 05:00 Fri BRT (missing from the hourly chains)"
W_AFTER = "after: the next day's walls (05:00 Fri → 05:00 Sat BRT)"
W_LATER = "later (the day after's walls, partial)"


def brt(t: datetime) -> str:
    return t.astimezone(BRT).strftime("%d/%m %H:%M")


def window_of(t: Touch, settle: datetime) -> str:
    """The touch's part of the monthly study, around the monthly's settlement `settle`."""
    if t.expiry == settle:
        return W_LAST if t.time >= settle - timedelta(hours=8) else W_DAY
    if settle - timedelta(hours=32) <= t.time < settle - timedelta(hours=24):
        return W_DAILY
    if t.expiry == settle + timedelta(days=1):
        return W_AFTER
    if t.time < settle - timedelta(hours=32):
        return f"ordinary: {t.time:%a %d/%m} (UTC day)"
    return W_LATER


def first_reach(
    candles: Sequence[Candle], start: datetime, until: datetime, side: str, wall: WallAt
) -> datetime | None:
    """The start of the first 5-minute candle in [start, until) that reaches `wall`'s range."""
    for c in candles:
        if c.start < start:
            continue
        if c.start >= until:
            break
        if (c.high >= wall.low) if side == "call" else (c.low <= wall.high):
            return c.start
    return None


@dataclass(frozen=True)
class RuleStats:
    """The candidate rule's case (`Touch.toward_big`) within a group of touches."""

    n: int
    passed: Share  # pass-throughs / resolved
    x1: int  # reversals to X1 the rule would skip
    big_by_expiry: Share  # the big wall reached by the walls' expiry


def rule_stats(ts: Sequence[Touch]) -> RuleStats:
    g = [t for t in ts if t.toward_big]
    o = outcomes(g)
    return RuleStats(len(g), o.passed, sum(t.x1 for t in g), _big_reached(g))


def _big_reached(ts: Sequence[Touch]) -> Share:
    """The big wall reached by the walls' expiry, of the touches of another range."""
    return known(
        t.big.by_expiry
        for t in ts
        if t.big is not None and not (t.big_side == t.side and t.big.wall.strike == t.wall.strike)
    )


MONTHLY_HEADER = [
    "| | touches | pass-through (of resolved) | reversal to X1 | reversal to X2 | unresolved "
    "| big wall by expiry | rule's case: touches | rule's case: pass-through | rule's case: "
    "X1 reversals |",
    "|---|---|---|---|---|---|---|---|---|---|",
]


def monthly_row_text(name: str, ts: Sequence[Touch]) -> str:
    o = outcomes(ts)
    r = rule_stats(ts)
    flag = " ⚠" if 0 < o.passed.n < MIN_CASES else ""
    return (
        f"| {name}{flag} | {o.n} | {o.passed.text()} | {o.x1.text()} | {o.x2.text()} "
        f"| {o.unresolved} | {_big_reached(ts).text()} | {r.n} | {r.passed.text()} | {r.x1} |"
    )


def _m(x: float | None) -> str:
    return "-" if x is None else f"{x / 1e6:,.0f}M"


def _x(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f}"


def touch_rows(ts: Sequence[Touch]) -> list[str]:
    lines = [
        "| touch (BRT) | walls' expiry | range | GEX | OI (BTC) | next wall beyond | GEX ratio "
        "| OI ratio | big wall | rule's case | outcome | X1 / X2 | big wall by settlement |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for t in sorted(ts, key=lambda t: t.time):
        w = t.wall
        nxt = "none" if t.next is None else f"{t.next.wall.strike:,.0f}"
        big = "-" if t.big is None else f"{t.big_side} {t.big.wall.strike:,.0f}"
        own = t.big is not None and t.big_side == t.side and t.big.wall.strike == w.strike
        by = (
            "(it)"
            if own or t.big is None
            else {True: "yes", False: "no", None: "?"}[t.big.by_expiry]
        )
        lines.append(
            f"| {brt(t.time)} | {brt(t.expiry)} | {t.side} {w.strike:,.0f} "
            f"({w.low:,.0f}-{w.high:,.0f}) | {_m(w.gex)} | "
            f"{'-' if w.oi_btc is None else f'{w.oi_btc:,.0f}'} | {nxt} | {_x(t.gex_ratio)} "
            f"| {_x(t.oi_ratio)} | {big} | {'yes' if t.toward_big else ''} | {t.outcome} "
            f"| {'X1' if t.x1 else '-'} / {'X2' if t.x2 else '-'} | {by} |"
        )
    return lines


def big_wall_lines(ms: MinuteStudy, settle: datetime) -> tuple[list[str], dict[str, Any]]:
    """Was the monthly's big wall reached by the settlement: from the hour its walls became the
    0DTE's (24 h before) and from 21:00 BRT (8 h before)."""
    lines: list[str] = []
    out: dict[str, Any] = {}
    times = [r.time for r in ms.walls]
    monthly_rows = [r for r in ms.walls if r.expiry == settle and r.reason is None]
    for label, start in (("24 h before (05:00 BRT Thu)", settle - timedelta(hours=24)),
                         ("8 h before (21:00 BRT Thu)", settle - timedelta(hours=8))):  # fmt: skip
        k = bisect.bisect_left(times, start)
        row = next((r for r in ms.walls[k:] if r.expiry == settle and r.reason is None), None)
        b = big_wall(row) if row is not None else None
        if row is None or b is None:
            lines.append(f"- {label}: no monthly walls row.")
            continue
        side, w = b
        span = [c for c in ms.candles if start <= c.start < settle]
        hit = first_reach(ms.candles, start, settle, side, w)
        price = span[0].open if span else None
        last = span[-1].close if span else None
        hi = max((c.high for c in span), default=None)
        lo = min((c.low for c in span), default=None)
        lines.append(
            f"- **{label}**: the big wall was the **{side} {w.strike:,.0f}** (range "
            f"{w.low:,.0f}-{w.high:,.0f}, GEX {_m(w.gex)}, OI {w.oi_btc or 0:,.0f} BTC; row of "
            f"{brt(row.time)} BRT), the price {price:,.0f}. "
            + (
                f"Its range was **reached at {brt(hit)} BRT**"
                if hit is not None
                else "Its range was **not reached** before the settlement"
            )
            + f"; high {hi:,.0f}, low {lo:,.0f}, the last 5-minute close before 05:00 BRT "
            f"{last:,.0f}."
        )
        out[label] = {
            "row": row.time.isoformat(),
            "side": side,
            "strike": w.strike,
            "low": w.low,
            "high": w.high,
            "gex": w.gex,
            "oi_btc": w.oi_btc,
            "price": price,
            "reached_at": None if hit is None else hit.isoformat(),
            "high_until_settlement": hi,
            "low_until_settlement": lo,
            "last_close": last,
        }
    seen: dict[tuple[str, float], tuple[WallRow, WallAt]] = {}
    for r in monthly_rows:
        b = big_wall(r)
        if b is not None and (b[0], b[1].strike) not in seen:
            seen[(b[0], b[1].strike)] = (r, b[1])
    out["big_walls"] = []
    for (side, strike), (r, w) in seen.items():
        hit = first_reach(ms.candles, r.time, settle, side, w)
        lines.append(
            f"- The **{side} {strike:,.0f}** was first the monthly's largest-GEX wall at "
            f"{brt(r.time)} BRT (GEX {_m(w.gex)}, OI {w.oi_btc or 0:,.0f} BTC); from then its "
            + (
                f"range was first reached at {brt(hit)} BRT."
                if hit
                else "range was not reached by settlement."
            )
        )
        out["big_walls"].append(
            {
                "side": side,
                "strike": strike,
                "first_big": r.time.isoformat(),
                "reached_at": None if hit is None else hit.isoformat(),
            }
        )
    return lines, out


def _group_json(ts: Sequence[Touch]) -> dict[str, Any]:
    r = rule_stats(ts)
    return {
        **_outcomes_json(outcomes(ts)),
        "big_wall_by_expiry": _big_reached(ts).json(),
        "rule_case": {"n": r.n, "pass_through_of_resolved": r.passed.json(), "x1": r.x1},
    }


def _touch_json(t: Touch) -> dict[str, Any]:
    return {
        "time": t.time.isoformat(),
        "expiry": t.expiry.isoformat(),
        "side": t.side,
        "strike": t.wall.strike,
        "gex": t.wall.gex,
        "oi_btc": t.wall.oi_btc,
        "next": None if t.next is None else t.next.wall.strike,
        "gex_ratio": t.gex_ratio,
        "oi_ratio": t.oi_ratio,
        "big": None if t.big is None else [t.big_side, t.big.wall.strike],
        "big_by_expiry": None if t.big is None else t.big.by_expiry,
        "rule_case": t.toward_big,
        "outcome": t.outcome,
        "x1": t.x1,
        "x2": t.x2,
    }


def render_monthly(
    ms: MinuteStudy, settle: datetime, first: date, last: date, hourly: Sequence[Touch] | None
) -> tuple[str, dict[str, Any]]:
    """The #287 section: the monthly day on the per-minute walls, its controls, and the three
    monthly days pooled (`hourly`: the hourly path's touches, None to skip the pooling)."""
    ts = ms.touches
    groups = grouped(ts, lambda t: window_of(t, settle))
    by = dict(groups)
    order = sorted((n for n in by if n.startswith("ordinary")), key=lambda n: by[n][0].time)
    order += [W_DAILY, W_DAY, W_LAST, W_AFTER, W_LATER]
    ordinary = [t for n, g in groups if n.startswith("ordinary") for t in g]
    monthly24 = by.get(W_DAY, []) + by.get(W_LAST, [])
    day32 = by.get(W_DAILY, []) + monthly24
    lines = [
        f"_Generated by `adl-research weak-walls --walls minute`, {first} → {last} (UTC days): "
        f"{ms.window:,} 5-minute perpetual candles, {ms.covered:,} with a walls row at most "
        f"{MINUTE_MAX_AGE.seconds // 60} minutes old; {len(ts)} touches of ranked ranges. "
        f"The recorder's no-trade filler candles (its outages) in the span read: {ms.fillers}, "
        f"{ms.patched} slots patched from Deribit's own 5-minute candles. "
        f"Monthly settlement {brt(settle)} BRT._",
        "",
        "#### The monthly day and its controls (per-minute walls)",
        "",
        'Big wall = the row\'s largest-GEX ranked wall (either side); "big wall by expiry" is '
        "of the touches of another range. Rule's case = the big wall lies beyond the touched "
        "range on its side (a call range below a big call wall): the range is between the price "
        "and the big wall, and a reversal there trades away from it.",
        "",
        *MONTHLY_HEADER,
        *(monthly_row_text(n, by[n]) for n in order if n in by),
        monthly_row_text("**ordinary days, pooled**", ordinary),
        monthly_row_text("**monthly walls, 24 h (05:00 Thu → 05:00 Fri BRT)**", monthly24),
        monthly_row_text("**monthly day, 32 h (with the Thursday's daily)**", day32),
        "",
        "#### Every touch of the monthly day (32 h)",
        "",
        *touch_rows(day32),
        "",
        "#### The big wall by the settlement",
        "",
    ]
    big_lines, big_json = big_wall_lines(ms, settle)
    lines += [*big_lines, ""]
    sidecar: dict[str, Any] = {
        "window": [first.isoformat(), last.isoformat()],
        "settlement": settle.isoformat(),
        "walls": "minute",
        "candles_5m": ms.window,
        "covered": ms.covered,
        "filler_candles": ms.fillers,
        "patched_from_exchange": ms.patched,
        "touches": len(ts),
        "groups": {n: _group_json(by[n]) for n in order if n in by},
        "ordinary_pooled": _group_json(ordinary),
        "monthly_24h": _group_json(monthly24),
        "monthly_day_32h": _group_json(day32),
        "monthly_day_touches": [_touch_json(t) for t in sorted(day32, key=lambda t: t.time)],
        "big_wall": big_json,
    }
    if hourly is not None:
        past = [t for t in hourly if t.days_to_monthly == 0]
        others = [t for t in hourly if t.days_to_monthly > 0]
        comparable = [t for t in monthly24 if t.time < settle - timedelta(hours=8)]
        pool_rows: list[tuple[str, list[Touch]]] = [
            (f"monthly of {e:%d/%m} (hourly walls)", g)
            for e, g in sorted(
                {t.expiry: [x for x in past if x.expiry == t.expiry] for t in past}.items()
            )
        ]
        pool_rows += [
            (f"monthly of {settle:%d/%m}, the hours the hourly chains cover", comparable),
            (f"monthly of {settle:%d/%m}, 24 h (per-minute walls)", monthly24),
            ("**three monthly days pooled (25/12 at 24 h)**", past + monthly24),
            ("other days, hourly path (10-07 → 12-19)", others),
            ("ordinary days 20-23/12, per-minute walls", ordinary),
        ]
        lines += [
            "#### The three monthly days pooled",
            "",
            "29/10 and 26/11 from the hourly path (their walls known 08:00 → 24:00 UTC only), "
            "25/12 from the per-minute walls.",
            "",
            *MONTHLY_HEADER,
            *(monthly_row_text(n, g) for n, g in pool_rows),
            "",
        ]
        sidecar["pooled"] = {n: _group_json(g) for n, g in pool_rows}
    return "\n".join(lines), sidecar


def run_minute(
    data_root: Path,
    store: ResearchStore | None,
    report: Path | None,
    first: date,
    last: date,
    chart: Chart | None = None,
) -> int:
    """#287: the study on the recorder's per-minute walls (`data_root`: a read-only copy of the
    recorder's data), with the hourly path's monthly days pooled when `store` is given."""
    settle = monthly_after(ps._midnight(first))
    try:
        ms = study_minute(data_root, first, last, chart)
        check_load(MINUTE_LOAD)
        hourly = study(store, ps.FIRST, ps.LAST)[0] if store is not None else None
    except TooBusy as e:
        print(e)
        return 3
    text, sidecar = render_monthly(ms, settle, first, last, hourly)
    print(text)
    if report is not None:
        write_block(report, text, MONTHLY_MARKS)
        body = {"updated": date.today().isoformat(), "doc": str(report), **sidecar}
        write_text(
            report.with_name(MONTHLY_SIDECAR),
            json.dumps(body, indent=2, ensure_ascii=False) + "\n",
        )
    return 0
