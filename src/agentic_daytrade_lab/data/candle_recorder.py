"""The live candle recorder (`adl-candles record`): closed 30 s and 5 min candles of the day,
and the backfill of the trades a lost feed missed (#294).

**How an outage is seen.** Deribit numbers the trades of an instrument (`trade_seq`) with no
holes: on 19-20/12/2026, 1.35 million recorded trades jumped only 22 times, each at a reconnect.
So a trade whose sequence is more than one past the last one says, exactly, that trades were
missed between the two, whatever the cause (a lost WebSocket, a Mac asleep, a frozen process).
A quiet market is the opposite case: the sequence goes on with no hole, and only then may a
30 s bucket with no trade become a no-trade candle (at the previous close, `trades == 0`).

**What happens then.**
1. The window between the two trades is *missing* at once: no flat filler is ever written for
   it (`build_candles(..., missing=...)`); the candles after it are written as they close.
2. A backfill reads the window's trades from Deribit's public history
   (`get_last_trades_by_instrument_and_time`, the same trades the live candles are built from,
   so buy and sell volume match live), in a worker thread (`asyncio.to_thread`): the stream is
   never held up. One gap at a time, at most `MAX_BACKFILL` back (the rest stays missing).
3. The history host can lag the live feed: the trades are kept only when their sequence fills the
   hole completely; else it is asked again (`RETRIES`), and after the last try the gap stays
   (logged) and is never filled with flat candles.
4. A complete backfill merges the trades into the day's and rewrites the day: the window's
   no-trade buckets are then known to have had no trade.

**Bounded.** At most the current day's trades in memory (as before #294), and the previous day's
only while a gap touching it is still being backfilled.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from agentic_daytrade_lab.data.candles import Candle, Trade, Window, aggregate, bucket_start
from agentic_daytrade_lab.data.candles import build_candles as _build
from agentic_daytrade_lab.data.store import CandleStore

log = logging.getLogger(__name__)

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
MAX_BACKFILL = timedelta(hours=6)
"""The longest window one backfill reads (about 60-100 pages of 1,000 trades on BTC-PERPETUAL):
a longer outage gets its last 6 hours, and its start stays missing."""
SETTLE = timedelta(seconds=10)
"""How long after the gap's end the history is first asked: the history host lags a little."""
RETRIES = (30.0, 60.0, 120.0)
"""The waits (s) before each new ask when the history did not fill the hole yet."""

TradeStream = Callable[[], AsyncIterator[Trade]]
History = Callable[[datetime], Iterable[Trade]]
"""The trades from a time until now (the restart's catch-up)."""
Between = Callable[[datetime, datetime], Iterable[Trade]]
"""The trades in [start, end) (the gap's backfill)."""
Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class Gap:
    """Trades were missed between two known trades: the last one before the loss (`start`,
    `after_seq`) and the first one after it (`end`, `before_seq`)."""

    start: datetime
    end: datetime
    after_seq: int
    before_seq: int

    @property
    def window(self) -> Window:
        return (self.start, self.end)


@dataclass
class _Day:
    kept: list[Candle] = field(default_factory=list)
    """The day's candles already on disk at start (a restart): kept before the first new one."""
    trades: list[Trade] = field(default_factory=list)


def complete(trades: Iterable[Trade], after_seq: int | None, before_seq: int) -> bool:
    """Whether `trades` hold every sequence strictly between `after_seq` and `before_seq`.

    With `after_seq` unknown (a window cut to `MAX_BACKFILL`), from the first one read."""
    seqs = {t.seq for t in trades if t.seq and t.seq < before_seq}
    if after_seq is None:
        if not seqs:
            return False
        after_seq = min(seqs) - 1
    return all(s in seqs for s in range(after_seq + 1, before_seq))


class CandleRecorder:
    def __init__(
        self,
        store: CandleStore,
        instrument: str,
        live: TradeStream,
        history: History,
        between: Between,
        clock: Callable[[], datetime],
        sleep: Sleep = asyncio.sleep,
        max_backfill: timedelta = MAX_BACKFILL,
        settle: timedelta = SETTLE,
        retries: Sequence[float] = RETRIES,
    ) -> None:
        self.store = store
        self.instrument = instrument
        self._live = live
        self._history = history
        self._between = between
        self.clock = clock
        self._sleep = sleep
        self.max_backfill = max_backfill
        self.settle = settle
        self.retries = tuple(retries)
        self.days: dict[date, _Day] = {}
        self.current: date | None = None
        self.missing: list[Window] = []
        """Every window still missing (being backfilled, or failed): no filler is built there."""
        self.pending: list[Gap] = []
        self.last_seq = 0
        self.last_time: datetime | None = None
        self.written_until: datetime | None = None
        self._queue: asyncio.Queue[Gap] = asyncio.Queue()

    async def run(self) -> None:
        """Keep the day so far, then record live; a stream that ended lets its backfills
        finish (the tests; the live stream reconnects forever)."""
        self._start()
        worker = asyncio.create_task(self._worker())
        try:
            async for trade in self._live():
                self.add(trade)
            await self._queue.join()
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker

    # --- the stream ------------------------------------------------------------------------

    def _start(self) -> None:
        """A restart (a crash, a deploy) keeps the day so far (#35): the day's candles already on
        disk are kept, and the trades since the last of them are read from the history before
        the stream starts. A history that cannot be read is logged and skipped: recording live
        matters more than the gap, which then has no candle (never a filler)."""
        now = self.clock()
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        kept = self.store.read(self.instrument, THIRTY_S, midnight, now)
        day = _Day(kept=kept)
        if kept:
            resume = kept[-1].start + THIRTY_S
            try:
                day.trades = [t for t in self._history(resume) if t.time.date() == resume.date()]
            except Exception:
                log.exception(
                    "%s: no trades history since %s; recording live", self.instrument, resume
                )
            log.info(
                "%s: kept %d candles of the day, read %d trades since %s",
                self.instrument,
                len(kept),
                len(day.trades),
                f"{resume:%H:%M:%S}",
            )
        self.days[now.date()] = day
        self.current = now.date()
        self.last_seq = max((t.seq for t in day.trades), default=0)
        if day.trades:
            self.last_time = max(t.time for t in day.trades)

    def add(self, trade: Trade) -> None:
        """One live trade: a repeat is skipped by sequence, a hole in the sequence opens a gap,
        and the candles closed by it are written."""
        if trade.seq and trade.seq <= self.last_seq:
            return
        if trade.seq and self.last_seq and trade.seq > self.last_seq + 1 and self.last_time:
            self._open(Gap(self.last_time, trade.time, self.last_seq, trade.seq))
        self.last_seq = max(self.last_seq, trade.seq)
        self.last_time = trade.time
        day = trade.time.date()
        if self.current is not None and day != self.current:
            self._roll(self.current, day, trade.time)
        self.current = day
        self.days.setdefault(day, _Day()).trades.append(trade)
        closed = bucket_start(trade.time, THIRTY_S)
        if self.written_until is None or closed > self.written_until:
            self._flush(day, closed)
            self.written_until = closed

    def _open(self, gap: Gap) -> None:
        log.warning(
            "%s: feed lost between %s and %s (%d trades missed); backfilling",
            self.instrument,
            f"{gap.start:%Y-%m-%d %H:%M:%S}",
            f"{gap.end:%H:%M:%S}",
            gap.before_seq - gap.after_seq - 1,
        )
        self.missing.append(gap.window)
        self.pending.append(gap)
        self._queue.put_nowait(gap)

    def _roll(self, old: date, new: date, now: datetime) -> None:
        """The UTC day changed: the old day's last candles are written, and its trades dropped
        unless a backfill still has to merge into them."""
        state = self.days.get(old)
        if state is not None and state.trades:
            self._flush(old, now)
        self.current = new
        self._release()

    def _touches(self, day: date) -> bool:
        return any(g.start.date() <= day <= g.end.date() for g in self.pending)

    def _release(self) -> None:
        """Drop the past days no backfill needs any more, and the missing windows before them."""
        for day in [d for d in self.days if d != self.current]:
            if not self._touches(day):
                del self.days[day]
        if self.days:
            first = datetime.combine(min(self.days), time.min, UTC)
            self.missing = [w for w in self.missing if w[1] > first]

    def _flush(self, day: date, now: datetime) -> None:
        state = self.days[day]
        new: list[Candle] = _build(state.trades, THIRTY_S, now, self.missing)
        first = new[0].start if new else None
        candles = [c for c in state.kept if first is None or c.start < first] + new
        if candles:
            self.store.write(self.instrument, candles)
            self.store.write(self.instrument, aggregate(candles, FIVE_MIN))

    # --- the backfill ----------------------------------------------------------------------

    async def _worker(self) -> None:
        while True:
            gap = await self._queue.get()
            try:
                await self._backfill(gap)
            except Exception:
                log.exception(
                    "%s: backfill %s-%s failed; the gap stays", self.instrument, gap.start, gap.end
                )
            finally:
                self.pending.remove(gap)
                self._release()
                self._queue.task_done()

    async def _backfill(self, gap: Gap) -> None:
        start, after_seq = gap.start, gap.after_seq
        known: int | None = after_seq
        if gap.end - gap.start > self.max_backfill:
            start, known = gap.end - self.max_backfill, None
            log.warning(
                "%s: a %.0f min gap is longer than %s; backfilling from %s, the rest stays missing",
                self.instrument,
                (gap.end - gap.start).total_seconds() / 60,
                self.max_backfill,
                f"{start:%H:%M:%S}",
            )
        # From the start of the first bucket (its trades before the loss come back too) to the
        # millisecond of the first trade after it (trades sharing it may have been missed).
        begin = bucket_start(start, THIRTY_S)
        end = gap.end + timedelta(milliseconds=1)
        wait = (gap.end + self.settle - self.clock()).total_seconds()
        if wait > 0:
            await self._sleep(wait)
        trades: list[Trade] | None = None
        for attempt, pause in enumerate((0.0, *self.retries)):
            if pause:
                await self._sleep(pause)
            try:
                read = await asyncio.to_thread(lambda: list(self._between(begin, end)))
            except Exception as error:
                log.warning(
                    "%s: trades history %s-%s unreadable (try %d): %r",
                    self.instrument,
                    f"{begin:%H:%M:%S}",
                    f"{end:%H:%M:%S}",
                    attempt + 1,
                    error,
                )
                continue
            if complete(read, known, gap.before_seq):
                # Only the hole's trades: the live feed already has the later ones, or will.
                trades = [t for t in read if t.seq and t.seq < gap.before_seq]
                break
            log.info(
                "%s: the history has not caught up with %s yet (try %d)",
                self.instrument,
                f"{gap.end:%H:%M:%S}",
                attempt + 1,
            )
        if trades is None:
            log.warning(
                "%s: backfill %s-%s incomplete after %d tries; the gap stays",
                self.instrument,
                f"{gap.start:%Y-%m-%d %H:%M:%S}",
                f"{gap.end:%H:%M:%S}",
                1 + len(self.retries),
            )
            return
        self.missing.remove(gap.window)
        if start > gap.start:
            self.missing.append((gap.start, start))
        self._merge(trades)
        log.info(
            "%s: backfilled %d trades of %s-%s",
            self.instrument,
            len(trades),
            f"{begin:%Y-%m-%d %H:%M:%S}",
            f"{end:%H:%M:%S}",
        )

    def _merge(self, trades: list[Trade]) -> None:
        """The backfilled trades join their day's (a repeat is skipped by sequence), and each
        day they touch is written again."""
        by_day: dict[date, list[Trade]] = {}
        for t in trades:
            by_day.setdefault(t.time.date(), []).append(t)
        for day, found in sorted(by_day.items()):
            state = self.days.get(day)
            if state is None:
                log.warning(
                    "%s: %d backfilled trades of %s, a day no longer held; not written",
                    self.instrument,
                    len(found),
                    day,
                )
                continue
            seen = {t.seq for t in state.trades if t.seq}
            state.trades.extend(t for t in found if t.seq not in seen)
            state.trades.sort(key=lambda t: (t.time, t.seq))
            if day == self.current and self.written_until is not None:
                self._flush(day, self.written_until)
            else:
                self._flush(day, datetime.combine(day + timedelta(days=1), time.min, UTC))
