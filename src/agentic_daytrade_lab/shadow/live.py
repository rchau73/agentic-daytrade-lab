"""The shadow's marks every second (#197): what the detector sees, as it happens, for the monitor.

The 30 s decisions (signals, entries, exits: `defended.py`, `simulator.py`, `runner.py`) do not
change and read nothing from here. `LiveShadow` is a pure reader beside them: it is fed each
closed flow second (the recorder's `FlowRow`s: aggression, `bid_absorption`/`ask_absorption`,
the DOM's best 10 levels), each 30 s close with the candidate levels, and the open shadow trade
or waiting signal (the runner's journal lines), and keeps the marks the monitor streams on
`/ws/flow` (a `shadow` message, `monitor/shadow_live.py`). No clock and no I/O: the same inputs
give the same marks. Nothing here is journaled; the analyst reads the runner's lines as before.

Every threshold is in `DefendedSettings` (reread once a minute, no restart). A *support* is the
bids' side (sells hit it; a long would bounce from it), a *resistance* the asks', mirrored.

- **Iceberg** (`iceberg`): at a price of the DOM's best 10 within `live_near_pct` of the mid,
  resting size of at least `dom_min_size` USD is *hit* (it drops by `dom_hit_fraction` while that
  second's aggression into its side is at least `iceberg_traded_share` of the drop: traded, not
  pulled) and then *refilled* (back to at least `dom_refill_fraction` of its size before the
  hit). A second in which the price stays the best, the aggression into it is at least
  `dom_hit_fraction` of its size and at least `absorption_min_share` of that aggression was
  absorbed (traded without the size dropping) is a hit and a refill within the second. From
  `iceberg_min_refills` refills the mark gives the count and the sizes (before each hit, at the
  hit, after the refill). A price traded through, gone from the best 10, or without a refill for
  `iceberg_memory_seconds` starts counting again.
- **Absorption anywhere** (`absorption`): over the last `live_absorption_seconds`, the
  aggression into one side is at least `live_absorption_min_usd` and `absorption_volume_ratio`
  times the average of as many seconds in the `live_baseline_seconds` before; at least
  `absorption_min_share` of it was absorbed; and the touch (the best bid, for sells) went no
  further than the tolerance (`touch_pct`) through the price where the window started.
- **Level test** (`level test`): a candidate level's rejected test at a 30 s close, counted as
  the detector counts them (`defended.new_rejection`), from the first one ("S? 46,344 · 1 test").
  At `min_tests` with a flow sign the runner's defended signal follows, as before. The mark stays
  `live_mark_seconds` after the close, and as long as the mid is within `live_near_pct` of the
  level; a close beyond the level ends it.
- **Breakout area** (`breakout area`): while a shadow trade is open before its partial, a signal
  waits for its entry, or the touch is at a level with a rejected test: from the partial's price
  (+`partial_r` R, where the simulator checks the breakout) to that price plus the range a
  breakout candle needs (`breakout_range_ratio` times the average range of the last
  `breakout_lookback_candles` closed 30 s candles), in the trade's direction; the text gives the
  volume it needs (`breakout_volume_ratio` times their average) and the forming candle's volume
  and delta so far. For a level not traded yet the entry is the mid and the stop `stop_ticks`
  beyond the level's tolerance: an estimate until a rejection candle closes.
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.flow import SECOND, FlowRow
from agentic_daytrade_lab.shadow.defended import Kind, Level, broke, new_rejection, tolerance
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.shadow.simulator import Pending, ShadowTrade

MarkKind = Literal["iceberg", "absorption", "breakout area", "level test"]
Direction = Literal["up", "down"]
KINDS: tuple[Kind, Kind] = ("support", "resistance")
THIRTY_S = timedelta(seconds=30)


@dataclass(frozen=True)
class Mark:
    """One thing the shadow sees: where (`price`, the zone `low`-`high`), when (`time`, the
    start of the second or the close it last describes; `since`, its first), its numbers and a
    short reason (`text`). `id` stays the same while the mark goes on (a page updates it)."""

    id: str
    mark: MarkKind
    time: datetime
    since: datetime
    kind: Kind
    price: float
    low: float
    high: float
    text: str
    direction: Direction | None = None
    refills: int | None = None
    tests: int | None = None
    sizes: tuple[float, ...] = ()
    volume: float | None = None
    absorbed: float | None = None
    ratio: float | None = None
    level_names: tuple[str, ...] = ()


@dataclass
class _Track:
    """One price's resting size on one side, followed for hits and refills."""

    since: datetime
    before: float
    """The size before the current hit (while not hit: its peak)."""
    sizes: list[float]
    hit: bool = False
    refills: int = 0
    hidden: int = 0
    last_refill: datetime | None = None


@dataclass
class _LevelTest:
    id: str
    kind: Kind
    level: Level
    tests: int
    times: tuple[datetime, ...]
    since: datetime
    last: datetime
    """The end of the rejection candle: the close that counted the last test."""


@dataclass
class _Side:
    tracks: dict[float, _Track] = field(default_factory=dict)
    sizes: dict[float, float] = field(default_factory=dict)
    best: float | None = None


def _usd(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{value / 1_000:.0f}k"
    return f"{value:.0f}"


def _sides(row: FlowRow, kind: Kind) -> tuple[dict[float, float], float | None, float, float]:
    """(the side's levels, its best price, the aggression into it, the absorption on it)."""
    if kind == "support":
        book = dict(zip(row.bid_prices, row.bid_sizes, strict=False))
        return book, row.best_bid, row.sell_volume, row.bid_absorption
    book = dict(zip(row.ask_prices, row.ask_sizes, strict=False))
    return book, row.best_ask, row.buy_volume, row.ask_absorption


class LiveShadow:
    """The per-second marks of one asset (see the module). Feed `on_close`, `set_open` and
    `on_second` in time order; `marks(now)` is what to stream."""

    def __init__(self) -> None:
        self.last_second: datetime | None = None
        """The start of the newest flow second read."""
        self.mid: float | None = None
        self._side: dict[Kind, _Side] = {k: _Side() for k in KINDS}
        self._history: deque[FlowRow] = deque()
        self._absorbing: dict[Kind, Mark | None] = {k: None for k in KINDS}
        self._events: dict[str, Mark] = {}
        self._levels: dict[tuple[Kind, float], _LevelTest] = {}
        self._window: list[Candle] = []
        self._open: Pending | ShadowTrade | None = None
        self._area_since: dict[str, datetime] = {}

    # --- the inputs ---------------------------------------------------------------------------

    def set_open(self, state: Pending | ShadowTrade | None) -> None:
        """The runner's open shadow trade or waiting signal (from its journal), or None."""
        self._open = state

    def on_close(
        self, window: Sequence[Candle], levels: Sequence[Level], settings: DefendedSettings
    ) -> None:
        """A 30 s close: `window` the closed candles of the last `test_window_minutes` (the
        newest last), `levels` the candidate levels at that close."""
        if not window:
            return
        self._window = list(window)
        last = window[-1]
        oldest = last.end - timedelta(minutes=settings.test_window_minutes)
        for key, test in list(self._levels.items()):
            if broke(last, test.level.price, test.kind, settings) or test.last < oldest:
                del self._levels[key]
        for level in levels:
            for kind in KINDS:
                rejected = new_rejection(window, level.price, kind, settings)
                if rejected is None:
                    continue
                side = "S" if kind == "support" else "R"
                first = rejected[0].start
                self._levels[(kind, level.price)] = _LevelTest(
                    id=f"L-{side}-{int(first.timestamp())}-{round(level.price * 10)}",
                    kind=kind,
                    level=level,
                    tests=len(rejected),
                    times=tuple(t.start for t in rejected),
                    since=first,
                    last=last.end,
                )

    def on_second(self, row: FlowRow, settings: DefendedSettings) -> None:
        """One closed flow second, after the ones before it."""
        if self.last_second is not None and row.time <= self.last_second:
            return
        self.last_second = row.time
        self._history.append(row)
        keep = timedelta(seconds=settings.live_baseline_seconds + settings.live_absorption_seconds)
        while self._history and self._history[0].time <= row.time - keep:
            self._history.popleft()
        if row.best_bid is not None and row.best_ask is not None:
            self.mid = (row.best_bid + row.best_ask) / 2
        elif row.best_bid is not None or row.best_ask is not None:
            self.mid = row.best_bid if row.best_bid is not None else row.best_ask
        if not settings.live_marks:
            return
        for kind in KINDS:
            self._iceberg(row, kind, settings)
            self._absorption(row, kind, settings)

    # --- the output ---------------------------------------------------------------------------

    def marks(self, now: datetime, settings: DefendedSettings) -> list[Mark]:
        """The marks to show at `now`: the events of the last `live_mark_seconds`, the levels
        being tested and the breakout area; by time, newest last."""
        if not settings.live_marks:
            return []
        keep = timedelta(seconds=settings.live_mark_seconds)
        for key, mark in list(self._events.items()):
            if now - (mark.time + SECOND) > keep:
                del self._events[key]
        out = list(self._events.values())
        for test in self._levels.values():
            near = self.mid is not None and abs(self.mid - test.level.price) <= (
                test.level.price * settings.live_near_pct / 100
            )
            if near or now - test.last <= keep:
                out.append(self._level_mark(test, settings))
        area = self._breakout(settings)
        if area is not None:
            out.append(area)
        return sorted(out, key=lambda m: (m.time, m.id))

    # --- iceberg ------------------------------------------------------------------------------

    def _iceberg(self, row: FlowRow, kind: Kind, s: DefendedSettings) -> None:
        side = self._side[kind]
        if not row.book_ok or self.mid is None:
            side.tracks, side.sizes, side.best = {}, {}, None
            return
        book, best, into, absorbed = _sides(row, kind)
        support = kind == "support"
        near = self.mid * s.live_near_pct / 100
        memory = timedelta(seconds=s.iceberg_memory_seconds)
        for price, old in list(side.tracks.items()):
            through = best is None or (best < price if support else best > price)
            stale = row.time - (old.last_refill or old.since) > memory
            if price not in book or abs(price - self.mid) > near or through or stale:
                del side.tracks[price]
        for price, size in book.items():
            if abs(price - self.mid) > near:
                continue
            before = side.sizes.get(price)
            track = side.tracks.get(price)
            if track is None:
                track = side.tracks[price] = _Track(row.time, size, [size])
                if before is None:
                    continue
            if self._visible(track, size, before, into, s):
                refilled = track.last_refill == row.time
            else:
                refilled = self._hidden(
                    track, price, size, before, best, side.best, into, absorbed, s
                )
                if refilled:
                    track.last_refill = row.time
            if refilled and track.refills >= s.iceberg_min_refills:
                self._iceberg_mark(row.time, kind, price, track)
        side.sizes, side.best = book, best

    def _visible(
        self, t: _Track, size: float, before: float | None, into: float, s: DefendedSettings
    ) -> bool:
        """A hit or a refill seen in the DOM's sizes: True when one happened this second."""
        if not t.hit:
            if size >= t.before:
                t.before = size
                t.sizes[-1] = size
                return False
            drop = (before if before is not None else t.before) - size
            if (
                t.before >= s.dom_min_size
                and size <= (1 - s.dom_hit_fraction) * t.before
                and drop > 0
                and into >= s.iceberg_traded_share * drop
            ):
                t.hit = True
                t.sizes.append(size)
                return True
            return False
        if size < t.sizes[-1]:
            t.sizes[-1] = size
            return False
        if size >= s.dom_refill_fraction * t.before:
            t.hit = False
            t.refills += 1
            t.sizes.append(size)
            t.before = size
            t.last_refill = self.last_second
            return True
        return False

    def _hidden(
        self,
        t: _Track,
        price: float,
        size: float,
        before: float | None,
        best: float | None,
        best_before: float | None,
        into: float,
        absorbed: float,
        s: DefendedSettings,
    ) -> bool:
        """A hit and a refill within the second: the best price stayed, the aggression into it
        would have taken `dom_hit_fraction` of it, the size did not drop by it (absorbed)."""
        if t.hit or before is None or price != best or best_before != price:
            return False
        if (
            before >= s.dom_min_size
            and into >= s.dom_hit_fraction * before
            and absorbed >= s.absorption_min_share * into
            and size >= s.dom_refill_fraction * before
        ):
            t.refills += 1
            t.hidden += 1
            t.sizes.extend([max(0.0, before - into), size])
            t.before = size
            return True
        return False

    def _iceberg_mark(self, at: datetime, kind: Kind, price: float, t: _Track) -> None:
        letter, word = ("b", "bids") if kind == "support" else ("a", "asks")
        hidden = f"; {t.hidden} within a second (absorbed)" if t.hidden else ""
        mark = Mark(
            id=f"I-{letter}-{int(t.since.timestamp())}-{round(price * 10)}",
            mark="iceberg",
            time=at,
            since=t.since,
            kind=kind,
            price=price,
            low=price,
            high=price,
            text=(
                f"iceberg? {word} at {price:,.1f} hit and refilled {t.refills} times: "
                + " -> ".join(_usd(x) for x in t.sizes)
                + f" USD{hidden}"
            ),
            refills=t.refills,
            sizes=tuple(t.sizes),
        )
        self._events[mark.id] = mark

    # --- absorption anywhere --------------------------------------------------------------------

    def _absorption(self, row: FlowRow, kind: Kind, s: DefendedSettings) -> None:
        n = s.live_absorption_seconds
        cut = row.time - timedelta(seconds=n)
        window = [r for r in self._history if r.time > cut]
        base = [r for r in self._history if r.time <= cut]
        if len(window) < n or len(base) < n:
            return
        support = kind == "support"
        touches = [r.best_bid if support else r.best_ask for r in window]
        if not all(r.book_ok for r in window) or any(t is None for t in touches):
            return
        into = sum(r.sell_volume if support else r.buy_volume for r in window)
        absorbed = sum(r.bid_absorption if support else r.ask_absorption for r in window)
        average = sum(r.sell_volume if support else r.buy_volume for r in base) / len(base) * n
        if into <= 0 or into < s.live_absorption_min_usd:
            return
        if into < s.absorption_volume_ratio * average or absorbed < s.absorption_min_share * into:
            return
        start = touches[0]
        assert start is not None
        tol = tolerance(start, s)
        worst = (
            min(t for t in touches if t is not None)
            if support
            else max(t for t in touches if t is not None)
        )
        if (worst < start - tol) if support else (worst > start + tol):
            return
        last = self._absorbing[kind]
        if (
            last is not None
            and abs(last.price - start) <= tol
            and row.time - last.time <= timedelta(seconds=n)
        ):
            mark_id, since = last.id, last.since
        else:
            letter = "b" if support else "a"
            mark_id = f"A-{letter}-{int(window[0].time.timestamp())}-{round(start * 10)}"
            since = window[0].time
        word, held = ("sold into", "the bids held") if support else ("bought into", "the asks held")
        ratio = into / average if average > 0 else None
        times = f"{ratio:.1f}x the average" if ratio is not None else "no aggression before"
        mark = Mark(
            id=mark_id,
            mark="absorption",
            time=row.time,
            since=since,
            kind=kind,
            price=start,
            low=start - tol,
            high=start + tol,
            text=(
                f"absorption: {_usd(into)} USD {word} {start:,.1f} in {n} s ({times}), "
                f"{_usd(absorbed)} absorbed; {held} ({'lowest' if support else 'highest'} "
                f"{worst:,.1f})"
            ),
            volume=into,
            absorbed=absorbed,
            ratio=None if ratio is None else round(ratio, 2),
        )
        self._absorbing[kind] = mark
        self._events[mark.id] = mark

    # --- levels being tested --------------------------------------------------------------------

    def _level_mark(self, t: _LevelTest, s: DefendedSettings) -> Mark:
        tol = tolerance(t.level.price, s)
        times = ", ".join(f"{x:%H:%M:%S}" for x in t.times)
        plural = "test" if t.tests == 1 else "tests"
        return Mark(
            id=t.id,
            mark="level test",
            time=t.last,
            since=t.since,
            kind=t.kind,
            price=t.level.price,
            low=t.level.price - tol,
            high=t.level.price + tol,
            text=(
                f"{t.kind} {t.level.price:,.1f} ({t.level.label}): {t.tests} rejected {plural} "
                f"({times}); {s.min_tests} and a flow sign make a defended level"
            ),
            tests=t.tests,
            level_names=t.level.names,
        )

    # --- the breakout area ----------------------------------------------------------------------

    def _breakout(self, s: DefendedSettings) -> Mark | None:
        recent = self._window[-s.breakout_lookback_candles :]
        if not recent or self.mid is None or self.last_second is None:
            return None
        span = sum(c.high - c.low for c in recent) / len(recent)
        volume = sum(c.volume for c in recent) / len(recent)
        if span <= 0:
            return None
        found = self._source(s)
        if found is None:
            self._area_since = {}
            return None
        key, kind, partial, why = found
        up = kind == "support"
        need = s.breakout_range_ratio * span
        low, high = (partial, partial + need) if up else (partial - need, partial)
        since = self._area_since.setdefault(key, self.last_second)
        self._area_since = {key: since}
        forming = bucket_start(self.last_second, THIRTY_S)
        rows = [r for r in self._history if r.time >= forming]
        so_far = sum(r.buy_volume + r.sell_volume for r in rows)
        ours = (1 if up else -1) * sum(r.delta for r in rows)
        side = "buyers" if up else "sellers"
        return Mark(
            id=key,
            mark="breakout area",
            time=self.last_second,
            since=since,
            kind=kind,
            price=partial,
            low=round(low, 1),
            high=round(high, 1),
            text=(
                f"breakout area {low:,.1f}-{high:,.1f} {'up' if up else 'down'} ({why}): a 30 s "
                f"candle reaching {partial:,.1f} with a range of {need:,.0f} USD "
                f"({s.breakout_range_ratio:g}x the average {span:,.0f}), "
                f"{_usd(s.breakout_volume_ratio * volume)} USD volume "
                f"({s.breakout_volume_ratio:g}x) and {side} ahead confirms it; this candle so far "
                f"{_usd(so_far)} USD, delta {ours:+,.0f} USD on its side"
            ),
            direction="up" if up else "down",
            volume=so_far,
            ratio=round(so_far / volume, 2) if volume > 0 else None,
        )

    def _source(self, s: DefendedSettings) -> tuple[str, Kind, float, str] | None:
        """(id, kind, the partial's price, why) of what the area is for, or None."""
        state = self._open
        if isinstance(state, ShadowTrade) and not state.closed and not state.partial:
            kind: Kind = "support" if state.side == "buy" else "resistance"
            partial = state.entry + state.sign * s.partial_r * state.risk
            return f"B-{state.id}", kind, partial, f"shadow trade {state.id} open"
        if isinstance(state, Pending):
            kind = "support" if state.side == "buy" else "resistance"
            risk = abs(state.trigger - state.stop)
            partial = state.trigger + state.sign * s.partial_r * risk
            return f"B-{state.id}", kind, partial, f"signal {state.id} waiting for its entry"
        assert self.mid is not None
        mid = self.mid
        touching = [
            t
            for t in self._levels.values()
            if abs(mid - t.level.price) <= tolerance(t.level.price, s) + s.tick
        ]
        if not touching:
            return None
        test = min(touching, key=lambda t: abs(mid - t.level.price))
        sign = 1.0 if test.kind == "support" else -1.0
        stop = test.level.price - sign * (tolerance(test.level.price, s) + s.stop_ticks * s.tick)
        risk = abs(mid - stop)
        if risk <= 0:
            return None
        why = f"{test.kind} {test.level.price:,.1f} tested, {test.tests} rejected; estimated"
        return f"B-{test.id}", test.kind, mid + sign * s.partial_r * risk, why
