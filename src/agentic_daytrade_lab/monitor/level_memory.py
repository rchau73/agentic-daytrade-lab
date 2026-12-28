"""`GET /api/level-memory` (#348): each flow event kept at its price, and what the price did there
since, so the DOM can show what a level did before when it is revisited.

The owner: "so when and if it is revisited we know what to expect from it". The events are the
ones the monitor already has; nothing is detected here (ADR 0008):

- **absorbed** and **iceberg?**: the shadow detector's live marks (#197, `shadow_live.py`), as
  the flow stream sends them about once a second. Not journaled, so they are kept from when this
  monitor started (`live_since`); a restart forgets them.
- **pulled**: the book's own "pulled" flag (`flow.py`: at least 5 BTC left a level without
  trading there), near the price only (`PULL_NEAR_BP`); pulls at one level within `PULL_MERGE`
  are one event, with the sum.
- **defended**, **absorbed** and **delta turned**: the defended-level signals the bot's shadow
  runner journals (`shadow signal`, #178), with their flow signs. Read from the journal of today
  and yesterday when one of the two files changed.

**Revisits.** Read from the 30 s candles the recorder writes (`Stores`), never from a guess. For
an event at price P on the support side (the bids: a long would bounce; a resistance is
mirrored), after the price first left P by `AWAY_BP`:
- a revisit starts at the first candle that trades within `NEAR_BP` of P;
- it *broke* when a candle trades `BREAK_BP` through P (a broken level then counts as the other
  side: a broken support is a resistance from below), it *held* when the price leaves P again by
  `AWAY_BP` on the event's side; until one of the two, it is *testing*.
These bands are the display's, not a trading rule: the bot reads none of this.

**Bounds** (no growth per tick): the UTC day and the day before; at most `MAX_PER_LEVEL` events
per `LEVEL_USD` level (the newest) and `MAX_LEVELS` levels (the ones whose newest event is the
oldest go first); `MAX_REVISITS` revisits per event, with their count. Each read steps every
event only through the candles it has not seen; the candles are cached (two days of 30 s at most)
and read only from the last one on.
"""

import logging
import os
import threading
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.journal import BotJournal, parse_time
from agentic_daytrade_lab.bot.stores import THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.monitor.schema import (
    Level,
    LevelKind,
    LevelMemoryData,
    LevelMemoryEvent,
    LevelMemoryKind,
    LevelMemoryLevel,
    LevelMemorySource,
    LevelOutcome,
    LevelRevisit,
    ShadowLiveMark,
)
from agentic_daytrade_lab.shadow.runner import SIGNAL, SWEEP, setup_of, shadow_lines

log = logging.getLogger(__name__)

LEVEL_USD = 5.0
"""Events are grouped in levels this wide (the DOM's default group): the bound per level."""
MAX_PER_LEVEL = 4
MAX_LEVELS = 300
MAX_REVISITS = 10
NEAR_BP = 3.0
"""A candle within this many basis points of the level touches it (about 15 USD at 48,700)."""
AWAY_BP = 12.0
"""The price has left the level when a whole candle is this far from it (about 60 USD)."""
BREAK_BP = 6.0
"""A candle this far through the level broke it (about 30 USD)."""
PULL_NEAR_BP = 20.0
"""Pulled liquidity is kept within this distance of the mid (about 100 USD)."""
PULL_MERGE = timedelta(seconds=60)
ENDED = ("expired", "invalidated")
SIGNS: dict[str, LevelMemoryKind] = {"absorption": "absorbed", "delta turning": "delta turned"}


def _bp(price: float, bp: float) -> float:
    return price * bp / 10_000


def level_of(price: float) -> float:
    """The `LEVEL_USD` level a price is kept in (its lower edge)."""
    return (round(price * 100) // round(LEVEL_USD * 100)) * LEVEL_USD


def usd_short(value: float) -> str:
    """USD the detector's way: "1.21M", "182k", "640" (as the page's `usdShort`)."""
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    if abs(value) >= 1_000:
        return f"{round(value / 1_000)}k"
    return f"{round(value)}"


@dataclass
class _Event:
    """One event at its price, and the revisit tracker stepped through the candles after it."""

    id: str
    kind: LevelMemoryKind
    source: LevelMemorySource
    time: datetime
    last: datetime
    """The latest moment it describes: the revisits are read from the candles after it."""
    price: float
    side: LevelKind
    text: str
    btc: float = 0.0
    pulls: int = 0
    role: LevelKind = "support"
    """The side it is read as now: a broken level turns (support to resistance)."""
    phase: str = "at"
    """"at" (the price has not left yet), "away", or "revisit" (testing it)."""
    revisits: list[tuple[datetime, LevelOutcome]] = field(default_factory=list)
    count: int = 0
    checked: datetime | None = None
    """The end of the last candle read."""

    def __post_init__(self) -> None:
        self.role = self.side

    def step(self, c: Candle) -> None:
        """One closed 30 s candle after the event."""
        self.checked = c.end
        p = self.price
        near, away, brk = _bp(p, NEAR_BP), _bp(p, AWAY_BP), _bp(p, BREAK_BP)
        support = self.role == "support"
        if self.phase == "at":
            if c.low > p + away or c.high < p - away:
                self.phase = "away"
            return
        if self.phase == "away":
            if c.low > p + near or c.high < p - near:
                return
            self.phase = "revisit"
            self.count += 1
            self.revisits.append((c.start, "testing"))
            del self.revisits[:-MAX_REVISITS]
        broke = c.low < p - brk if support else c.high > p + brk
        held = c.low > p + away if support else c.high < p - away
        if broke:
            self._outcome("broke")
            self.role = "resistance" if support else "support"
            self.phase = "at"
        elif held:
            self._outcome("held")
            self.phase = "away"

    def _outcome(self, outcome: LevelOutcome) -> None:
        at, _ = self.revisits[-1]
        self.revisits[-1] = (at, outcome)

    def data(self) -> LevelMemoryEvent:
        return LevelMemoryEvent(
            id=self.id,
            kind=self.kind,
            source=self.source,
            time=self.time,
            last=self.last,
            price=self.price,
            side=self.side,
            text=self.text,
            revisits=[LevelRevisit(at=at, outcome=o) for at, o in self.revisits],
            revisit_count=self.count,
            checked_until=self.checked,
        )


def _day_start(now: datetime) -> datetime:
    return now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)


def memory_since(now: datetime) -> datetime:
    """00:00 UTC of the day before `now`'s: what the memory keeps."""
    return _day_start(now) - timedelta(days=1)


class LevelMemory:
    """The events by id, bounded. Fed by the flow service (the event loop: cheap calls only) and
    read by the endpoint (a thread), so every method takes the lock."""

    def __init__(self, started: datetime) -> None:
        self.started = started
        self._events: dict[str, _Event] = {}
        self._journal_ids: set[str] = set()
        self._lock = threading.Lock()

    # --- input ---------------------------------------------------------------------------

    def on_live(self, marks: Sequence[ShadowLiveMark]) -> None:
        """A `shadow` message's marks: its absorptions and icebergs, kept by id (a mark that goes
        on updates its event)."""
        with self._lock:
            for m in marks:
                if m.mark == "absorption":
                    self._upsert(f"live:{m.id}", "absorbed", m, _absorption_text(m))
                elif m.mark == "iceberg":
                    self._upsert(f"live:{m.id}", "iceberg", m, _iceberg_text(m))

    def on_pulled(self, now: datetime, pulled: Sequence[Level], mid: float | None) -> None:
        """A book message's pulled levels ([price, BTC]) near `mid`: the bids below it, the asks
        above. Pulls at one level and side within `PULL_MERGE` add up into one event."""
        if mid is None or not pulled:
            return
        with self._lock:
            for price, btc in pulled:
                if abs(price - mid) > _bp(mid, PULL_NEAR_BP):
                    continue
                side: LevelKind = "support" if price < mid else "resistance"
                level = level_of(price)
                merged = next(
                    (
                        e
                        for e in self._events.values()
                        if e.kind == "pulled"
                        and e.side == side
                        and level_of(e.price) == level
                        and now - e.last <= PULL_MERGE
                    ),
                    None,
                )
                if merged is not None:
                    merged.btc += btc
                    merged.pulls += 1
                    merged.last = max(merged.last, now)
                    merged.text = _pulled_text(merged.btc, merged.pulls, side)
                    continue
                key = f"pull:{side[0]}:{price}:{now.timestamp():.3f}"
                event = _Event(key, "pulled", "book", now, now, price, side, "")
                event.btc, event.pulls = btc, 1
                event.text = _pulled_text(btc, 1, side)
                self._add(event)

    def set_journal(self, events: Sequence[_Event]) -> None:
        """The journal's events now: new ones are added, gone ones dropped, the others keep
        their trackers."""
        with self._lock:
            wanted = {e.id for e in events}
            for gone in self._journal_ids - wanted:
                self._events.pop(gone, None)
            for e in events:
                if e.id not in self._events:
                    self._add(e)
            self._journal_ids = {i for i in wanted if i in self._events}

    # --- output --------------------------------------------------------------------------

    def read(self, now: datetime, candles: Sequence[Candle]) -> list[LevelMemoryLevel]:
        """Each event stepped through the candles after it it has not read (oldest first),
        then the levels, highest price first, each with its events newest first.

        Only the prune and the copy of the events hold the lock: the stepping (the first read
        after a start goes through up to two days of candles) runs outside it, so the flow
        service's calls on the event loop never wait for it. The two sides touch different
        fields: the feed `last`, `text` and the pulls' sums; the stepping the tracker's."""
        starts = [c.start for c in candles]
        with self._lock:
            self._prune(memory_since(now))
            events = list(self._events.values())
        for e in events:
            after = e.last if e.checked is None else max(e.last, e.checked - THIRTY_S)
            for c in candles[bisect_right(starts, after) :]:
                e.step(c)
        levels: dict[float, list[_Event]] = {}
        for e in events:
            levels.setdefault(level_of(e.price), []).append(e)
        return [
            LevelMemoryLevel(
                price=price,
                events=[e.data() for e in sorted(found, key=_newest, reverse=True)],
            )
            for price, found in sorted(levels.items(), reverse=True)
        ]

    # --- inside --------------------------------------------------------------------------

    def _upsert(self, key: str, kind: LevelMemoryKind, m: ShadowLiveMark, text: str) -> None:
        found = self._events.get(key)
        if found is not None:
            found.last = max(found.last, m.time)
            found.text = text
            return
        self._add(_Event(key, kind, "live", m.since, m.time, m.price, m.kind, text))

    def _add(self, event: _Event) -> None:
        self._events[event.id] = event
        level = level_of(event.price)
        same = sorted((e for e in self._events.values() if level_of(e.price) == level), key=_newest)
        for old in same[:-MAX_PER_LEVEL]:
            self._events.pop(old.id, None)
        newest: dict[float, datetime] = {}
        for e in self._events.values():
            key = level_of(e.price)
            newest[key] = max(newest.get(key, e.last), e.last)
        if len(newest) > MAX_LEVELS:
            drop = set(sorted(newest, key=lambda k: newest[k])[: len(newest) - MAX_LEVELS])
            for e in list(self._events.values()):
                if level_of(e.price) in drop:
                    self._events.pop(e.id, None)

    def _prune(self, since: datetime) -> None:
        for e in list(self._events.values()):
            if e.last < since:
                self._events.pop(e.id, None)


PRIORITY: dict[LevelMemoryKind, int] = {
    "pulled": 0,
    "iceberg": 1,
    "delta turned": 2,
    "absorbed": 3,
    "defended": 4,
}
"""Of events at the same moment (a signal and its signs), the one the ladder shows first."""


def _newest(e: _Event) -> tuple[datetime, int, str]:
    return e.time, PRIORITY[e.kind], e.id


def _absorption_text(m: ShadowLiveMark) -> str:
    verb, held = ("sold", "bids held") if m.kind == "support" else ("bought", "asks held")
    parts = [
        f"{usd_short(m.volume)} USD {verb}" if m.volume is not None else None,
        f"{usd_short(m.absorbed)} absorbed" if m.absorbed is not None else None,
        f"{m.ratio:.1f}x the average" if m.ratio is not None else None,
        held,
    ]
    return ", ".join(p for p in parts if p)


def _iceberg_text(m: ShadowLiveMark) -> str:
    side = "bids" if m.kind == "support" else "asks"
    sizes = " -> ".join(usd_short(s) for s in m.sizes)
    refills = f"refilled {m.refills} times" if m.refills is not None else "refilled"
    return f"{side} hit and {refills}" + (f": {sizes} USD" if sizes else "")


def _pulled_text(btc: float, pulls: int, side: LevelKind) -> str:
    where = "bids" if side == "support" else "asks"
    times = "" if pulls == 1 else f" ({pulls} pulls)"
    return f"{btc:.1f} BTC pulled from the {where}{times}"


def journal_events(records: Sequence[dict[str, Any]]) -> list[_Event]:
    """The defended-level signals of the journal's `shadow signal` lines, each with its flow
    signs (absorption, delta turn) as events at the level. A sweep reclaim is not a level the
    owner asked to keep; an ended signal keeps what it saw."""
    out: dict[str, _Event] = {}
    for r in records:
        if r.get("event") != SIGNAL or r.get("status") in ENDED or setup_of(r) == SWEEP:
            continue
        try:
            key = f"journal:{r['id']}"
            if key in out:
                continue
            time = parse_time(r["time"])
            level = float(r["level"])
            side: LevelKind = "resistance" if r["kind"] == "resistance" else "support"
            tests = int(r["tests"])
            letter = "S" if side == "support" else "R"
            text = f"{letter} {level:,.1f}, {tests} tests, score {float(r['score']):.0f}"
            out[key] = _Event(key, "defended", "journal", time, time, level, side, text)
            for sign in r.get("signs") or []:
                kind = SIGNS.get(str(sign.get("name")))
                if kind is not None:
                    sign_key = f"{key}:{sign['name']}"
                    out[sign_key] = _Event(
                        sign_key, kind, "journal", time, time, level, side, str(sign["text"])
                    )
        except (KeyError, TypeError, ValueError) as error:
            log.warning("level memory: skipped a shadow line it cannot read (%s)", error)
    return list(out.values())


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


class LevelMemoryReader:
    """The endpoint's side: the journal's events (read again when today's or yesterday's file
    changed), the 30 s candles since 00:00 UTC yesterday (cached, read from the last one on),
    and the memory."""

    def __init__(self, stores: Stores, journal: BotJournal, memory: LevelMemory) -> None:
        self.stores = stores
        self.journal = journal
        self.memory = memory
        self._journal_key: tuple[object, ...] | None = None
        self._candles: list[Candle] = []
        self._lock = threading.Lock()

    def read(self, now: datetime) -> LevelMemoryData:
        with self._lock:
            since = memory_since(now)
            self._read_journal(now)
            candles = self._read_candles(since, now)
            levels = self.memory.read(now, candles)
        return LevelMemoryData(
            asset=self.stores.asset,
            as_of=now,
            since=since,
            live_since=self.memory.started,
            candles_until=candles[-1].end if candles else None,
            level_usd=LEVEL_USD,
            near_bp=NEAR_BP,
            away_bp=AWAY_BP,
            break_bp=BREAK_BP,
            levels=levels,
        )

    def _read_journal(self, now: datetime) -> None:
        days: list[date] = [(now - timedelta(days=1)).astimezone(UTC).date(), now.date()]
        key = tuple((d, _signature(self.journal.path(d))) for d in days)
        if key == self._journal_key:
            return
        self._journal_key = key
        records = [r for d in days for r in shadow_lines(self.journal, d)]
        self.memory.set_journal(journal_events(records))

    def _read_candles(self, since: datetime, now: datetime) -> list[Candle]:
        kept = [c for c in self._candles if c.start >= since]
        start = kept[-1].start + THIRTY_S if kept else since
        self._candles = kept + self.stores.closed(THIRTY_S, start, now)
        return self._candles


def empty_memory(asset: str, now: datetime) -> LevelMemoryData:
    """No reader (no stores): nothing kept, and it says so (`live_since` null)."""
    return LevelMemoryData(
        asset=asset,
        as_of=now,
        since=memory_since(now),
        live_since=None,
        candles_until=None,
        level_usd=LEVEL_USD,
        near_bp=NEAR_BP,
        away_bp=AWAY_BP,
        break_bp=BREAK_BP,
        levels=[],
    )
