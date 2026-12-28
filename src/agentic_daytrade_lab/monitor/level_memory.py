"""`GET /api/level-memory` (#348): each flow event kept at its price, and what the price did there
since, so the DOM can show what a level did before when it is revisited.

The owner: "so when and if it is revisited we know what to expect from it". The events are the
ones the monitor already has; nothing is detected here (ADR 0008):

- **absorbed** and **iceberg?**: the shadow detector's live marks (#197, `shadow_live.py`), as
  the flow stream sends them about once a second. Not journaled: the memory keeps them in its own
  day files (`level_memory_files.py`, owner 2026-12-28), so a restart keeps them; while the
  monitor was down nothing was seen, and those gaps stay gaps.
- **pulled**: the book's own "pulled" flag (`flow.py`: at least 5 BTC left a level without
  trading there), near the price only (`PULL_NEAR_BP`); pulls at one level within `PULL_MERGE`
  are one event, with the sum. Kept in the day files too.
- **defended**, **absorbed** and **delta turned**: the defended-level signals the bot's shadow
  runner journals (`shadow signal`, #178), with their flow signs. Read from the journal's 5
  UTC days, each day file again only when it changed (a change to today's re-reads only today).

**Revisits.** Read from the 30 s candles the recorder writes (`Stores`), never from a guess. For
an event at price P on the support side (the bids: a long would bounce; a resistance is
mirrored), after the price first left P by `AWAY_BP`:
- a revisit starts at the first candle that trades within `NEAR_BP` of P;
- it *broke* when a candle trades `BREAK_BP` through P (a broken level then counts as the other
  side: a broken support is a resistance from below), it *held* when the price leaves P again by
  `AWAY_BP` on the event's side; until one of the two, it is *testing*.
These bands are the display's, not a trading rule: the bot reads none of this.

**Bounds** (no growth per tick): 5 UTC days (`KEEP_DAYS`: today and the four before, owner
2026-12-28); at most `MAX_PER_LEVEL` events per `LEVEL_USD` level (the newest) and `MAX_LEVELS`
levels (the ones whose newest event is the oldest go first); `MAX_REVISITS` revisits per event,
with their count. Each read steps every event only through the candles it has not seen; the
candles are cached (5 days of 30 s at most, about 14,400) and read only from the last one on.

**Persistence.** The event loop's calls (`on_live`, `on_pulled`) only mark an event changed; the
flow service calls `flush` from a thread every few seconds, which appends one line per changed
event (with its revisit tracker, so after a restart only the candles after `checked` are read)
and, once per UTC day, deletes the day files older than 5 days. `load` reads the 5 day files
once, at start. A tracker is written when it changes (phase, role, a revisit), not on every
candle it reads: after a restart an event reads again from its last written `checked`, the same
candles giving the same outcome.
"""

import logging
import os
import threading
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from agentic_daytrade_lab.bot.journal import BotJournal, parse_time
from agentic_daytrade_lab.bot.stores import THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.monitor.level_memory_files import (
    LevelMemoryFiles,
    Stored,
    StoredEvent,
    StoredGone,
)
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

Phase = Literal["at", "away", "revisit"]

LEVEL_USD = 5.0
"""Events are grouped in levels this wide (the DOM's default group): the bound per level."""
MAX_PER_LEVEL = 4
MAX_LEVELS = 600
MAX_REVISITS = 10
KEEP_DAYS = 5
"""The UTC days the memory keeps (owner, 2026-12-28): today and the four before."""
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
KEPT: tuple[LevelMemorySource, ...] = ("live", "book")
"""The sources only the memory has, so it keeps them on disk; the journal's are read again."""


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
    phase: Phase = "at"
    """"at" (the price has not left yet), "away", or "revisit" (testing it)."""
    revisits: list[tuple[datetime, LevelOutcome]] = field(default_factory=list)
    count: int = 0
    checked: datetime | None = None
    """The end of the last candle read."""

    def __post_init__(self) -> None:
        self.role = self.side

    def step(self, c: Candle) -> bool:
        """One closed 30 s candle after the event; True when the tracker changed (its phase,
        role or revisits), not only its `checked`."""
        self.checked = c.end
        p = self.price
        near, away, brk = _bp(p, NEAR_BP), _bp(p, AWAY_BP), _bp(p, BREAK_BP)
        support = self.role == "support"
        if self.phase == "at":
            if c.low > p + away or c.high < p - away:
                self.phase = "away"
                return True
            return False
        changed = False
        if self.phase == "away":
            if c.low > p + near or c.high < p - near:
                return False
            changed = True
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
        return changed or broke or held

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
    """00:00 UTC four days before `now`'s: the 5 UTC days the memory keeps."""
    return _day_start(now) - timedelta(days=KEEP_DAYS - 1)


def memory_days(now: datetime) -> list[date]:
    """The memory's UTC days, oldest first: the day files it reads."""
    first = memory_since(now).date()
    return [first + timedelta(days=i) for i in range(KEEP_DAYS)]


def stored(e: _Event) -> StoredEvent:
    """An event as its day file keeps it (`level_memory_files.py`)."""
    return StoredEvent(
        id=e.id,
        kind=e.kind,
        source=e.source,
        time=e.time,
        last=e.last,
        price=e.price,
        side=e.side,
        text=e.text,
        btc=e.btc,
        pulls=e.pulls,
        role=e.role,
        phase=e.phase,
        revisits=list(e.revisits),
        count=e.count,
        checked=e.checked,
    )


def from_stored(r: StoredEvent) -> _Event:
    """An event back from its latest line, its tracker where it was written."""
    time, last = r.time.astimezone(UTC), r.last.astimezone(UTC)
    e = _Event(r.id, r.kind, r.source, time, last, r.price, r.side, r.text)
    e.btc, e.pulls, e.role, e.phase, e.count = r.btc, r.pulls, r.role, r.phase, r.count
    e.revisits = [(at.astimezone(UTC), o) for at, o in r.revisits][-MAX_REVISITS:]
    e.checked = None if r.checked is None else r.checked.astimezone(UTC)
    return e


class LevelMemory:
    """The events by id, bounded. Fed by the flow service (the event loop: cheap calls only) and
    read by the endpoint (a thread), so every method takes the lock.

    With `files`, the live and book events are kept on disk (owner, 2026-12-28): `load` once at
    start, `flush` from a thread every few seconds. Two locks: `_lock` for the events and what
    changed, held only briefly, so the event loop never waits long; `_step_lock`, held while one
    event's tracker is stepped, so a flush never writes a tracker halfway through a step."""

    def __init__(self, started: datetime, files: LevelMemoryFiles | None = None) -> None:
        self.started = started
        self.files = files
        self._events: dict[str, _Event] = {}
        self._journal_ids: set[str] = set()
        self._dirty: set[str] = set()
        """Kept events changed since the last flush."""
        self._gone: set[str] = set()
        """Kept events the bounds dropped since the last flush: a `gone` line each."""
        self._swept: date | None = None
        self._lock = threading.Lock()
        self._step_lock = threading.Lock()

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
                    self._dirty.add(merged.id)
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

    # --- the day files ---------------------------------------------------------------------

    def load(self, now: datetime) -> int:
        """The kept events of the 5 day files (read once, at start; the latest line of an id
        wins), within the window and the bounds. Returns how many were kept."""
        if self.files is None:
            return 0
        since = memory_since(now)
        latest: dict[str, StoredEvent] = {}
        for record in self.files.read(memory_days(now)):
            if isinstance(record, StoredGone):
                latest.pop(record.id, None)
            else:
                latest[record.id] = record
        events = [from_stored(r) for r in latest.values() if r.source in KEPT]
        with self._lock:
            for e in sorted(events, key=lambda e: e.last):
                if e.last >= since:
                    self._events[e.id] = e
            self._bound({level_of(e.price) for e in self._events.values()})
            kept = len(self._events)
        log.info("level memory: %d kept event(s) read from the last %d days", kept, KEEP_DAYS)
        return kept

    def flush(self, now: datetime) -> int:
        """Append a line for each kept event changed since the last flush (from a thread, never
        the event loop) and, once per UTC day, delete the day files older than 5 days. Returns
        the lines written. A failed write marks them changed again and raises."""
        if self.files is None:
            return 0
        with self._step_lock, self._lock:
            dirty, gone = self._dirty, self._gone
            self._dirty, self._gone = set(), set()
            records: list[Stored] = [stored(self._events[i]) for i in dirty if i in self._events]
        records += [StoredGone(id=i, gone=True) for i in sorted(gone)]
        try:
            self.files.append(now.astimezone(UTC).date(), records)
        except Exception:
            with self._lock:
                self._dirty |= dirty
                self._gone |= gone
            raise
        today = now.astimezone(UTC).date()
        if self._swept != today:
            self.files.sweep(memory_since(now).date())
            self._swept = today
        return len(records)

    def live_since(self) -> datetime:
        """Since when the live events are known: this monitor's start, or the earliest kept
        event read back from the day files when it is earlier (owner, 2026-12-28)."""
        with self._lock:
            kept = [e.time for e in self._events.values() if e.source in KEPT]
        return min([self.started, *kept])

    # --- output --------------------------------------------------------------------------

    def read(self, now: datetime, candles: Sequence[Candle]) -> list[LevelMemoryLevel]:
        """Each event stepped through the candles after it it has not read (oldest first),
        then the levels, highest price first, each with its events newest first.

        Only the prune and the copy of the events hold the lock: the stepping (the first read
        after a start goes through up to 5 days of candles) runs outside it, so the flow
        service's calls on the event loop never wait for it. The two sides touch different
        fields: the feed `last`, `text` and the pulls' sums; the stepping the tracker's. Each
        event's stepping holds `_step_lock`, so a flush waits at most for one event."""
        starts = [c.start for c in candles]
        with self._lock:
            self._prune(memory_since(now))
            events = list(self._events.values())
        for e in events:
            with self._step_lock:
                after = e.last if e.checked is None else max(e.last, e.checked - THIRTY_S)
                changed = False
                for c in candles[bisect_right(starts, after) :]:
                    changed = e.step(c) or changed
                if changed and e.source in KEPT:
                    with self._lock:
                        if e.id in self._events:
                            self._dirty.add(e.id)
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
            if m.time > found.last or text != found.text:
                found.last = max(found.last, m.time)
                found.text = text
                self._dirty.add(key)
            return
        self._add(_Event(key, kind, "live", m.since, m.time, m.price, m.kind, text))

    def _add(self, event: _Event) -> None:
        self._events[event.id] = event
        if event.source in KEPT:
            self._dirty.add(event.id)
            self._gone.discard(event.id)
        self._bound({level_of(event.price)})

    def _bound(self, levels: set[float]) -> None:
        """At most `MAX_PER_LEVEL` events in each of `levels` (the newest), and `MAX_LEVELS`
        levels in all (the ones whose newest event is the oldest go)."""
        by_level: dict[float, list[_Event]] = {}
        for e in self._events.values():
            by_level.setdefault(level_of(e.price), []).append(e)
        for level in levels:
            same = sorted(by_level.get(level, []), key=_newest)
            for old in same[:-MAX_PER_LEVEL]:
                self._drop(old)
            by_level[level] = same[-MAX_PER_LEVEL:]
        if len(by_level) > MAX_LEVELS:
            newest = {k: max(e.last for e in found) for k, found in by_level.items() if found}
            for k in sorted(newest, key=lambda k: newest[k])[: len(newest) - MAX_LEVELS]:
                for e in by_level[k]:
                    self._drop(e)

    def _drop(self, e: _Event) -> None:
        self._events.pop(e.id, None)
        if e.source in KEPT:
            self._dirty.discard(e.id)
            self._gone.add(e.id)

    def _prune(self, since: datetime) -> None:
        for e in list(self._events.values()):
            if e.last < since:
                self._events.pop(e.id, None)
                self._dirty.discard(e.id)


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
    """The endpoint's side: the journal's events (each of its 5 day files read again only when
    it changed), the 30 s candles since `memory_since` (cached, read from the last one on), and
    the memory."""

    def __init__(self, stores: Stores, journal: BotJournal, memory: LevelMemory) -> None:
        self.stores = stores
        self.journal = journal
        self.memory = memory
        self._journal_days: dict[date, tuple[tuple[int, int] | None, list[dict[str, Any]]]] = {}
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
            live_since=self.memory.live_since(),
            candles_until=candles[-1].end if candles else None,
            level_usd=LEVEL_USD,
            near_bp=NEAR_BP,
            away_bp=AWAY_BP,
            break_bp=BREAK_BP,
            levels=levels,
        )

    def _read_journal(self, now: datetime) -> None:
        days = memory_days(now)
        changed = set(self._journal_days) != set(days)
        kept: dict[date, tuple[tuple[int, int] | None, list[dict[str, Any]]]] = {}
        for d in days:
            signature = _signature(self.journal.path(d))
            cached = self._journal_days.get(d)
            if cached is not None and cached[0] == signature:
                kept[d] = cached
                continue
            kept[d] = (signature, shadow_lines(self.journal, d) if signature else [])
            changed = True
        self._journal_days = kept
        if changed:
            records = [r for d in days for r in kept[d][1]]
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
