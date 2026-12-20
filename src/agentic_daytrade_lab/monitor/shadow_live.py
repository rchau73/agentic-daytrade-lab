"""The shadow's marks every second on `WS /ws/flow` (#197): the monitor's per-second loop.

**Why here, in the monitor, and not in the bot.** The marks are for the page, and the monitor
is the process that holds the page's WebSockets: a mark found here is on the socket with no
hop between processes. The bot's loop trades; a per-second evaluation in it would share its
process (and its GIL) with orders, and would need a file or a socket to reach the monitor,
adding up to a second. The bot's 30 s shadow (`shadow/runner.py`: signals, entries, exits,
journaled) is unchanged; this loop only reads.

**What it reads, read only**, as the bot's runner does (`Stores`, the journal):
- the flow recorder's last 2 minutes of seconds (`recent.parquet`), when its modification time
  changes: about once a second, a moment after the second closed;
- the 30 s candles the candle recorder writes, once one has closed since the last read, with
  the candidate levels (the 5-minute levels again at each 5-minute close: `runner.structural_at`);
- the bot's journal, when today's file changes: the open shadow trade or waiting signal
  (`runner.open_shadow`), for the breakout area;
- `DefendedSettings` (`RuntimeDefended`: the file, at most once a minute).

`step(now)` does one look (called every `POLL` s, in a thread so the reads never stall the
streams) and returns the message's data when a new second was read, or when a second has passed
since the last one (the heartbeat, which keeps coming with no flow at all). Nothing is written.
"""

import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.store import SigmaStore
from agentic_daytrade_lab.monitor.schema import ShadowLiveData, ShadowLiveMark
from agentic_daytrade_lab.shadow import defended
from agentic_daytrade_lab.shadow.live import LiveShadow, Mark
from agentic_daytrade_lab.shadow.runner import SettingsSource, open_shadow, structural_at
from agentic_daytrade_lab.shadow.settings import DefendedSettings

log = logging.getLogger(__name__)

POLL = 0.25
"""How often the loop looks for a new flow second (a `stat`): a mark is out within ~0.3 s of the
recorder writing its second."""
HEARTBEAT = timedelta(seconds=1)
LOG_EVERY = 3600
"""Log the loop's CPU per look every this many looks (15 minutes)."""
CATCH_UP = timedelta(minutes=5)
"""After a gap (a restart), the closes older than this are not replayed one by one."""


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


class ShadowLive:
    """The per-second loop's state: the stores, the journal and the settings in, the data of a
    `shadow` message out. Pure reads; the evaluation is `shadow.live.LiveShadow`."""

    def __init__(self, stores: Stores, journal: BotJournal, settings: SettingsSource) -> None:
        self.stores = stores
        self.journal = journal
        self.settings = settings
        self.live = LiveShadow()
        self.sigma = SigmaStore(stores.root)
        self._recent: tuple[int, int] | None = None
        self._journal: tuple[int, int] | None = None
        self._journal_day: str | None = None
        self._last_close: datetime | None = None
        self._closes_read_at: datetime | None = None
        self._levels_at: datetime | None = None
        self._structural: list[tuple[float, str]] = []
        self._sent_at: datetime | None = None
        self.cpu_seconds = 0.0
        """CPU time spent in `step` (the load measurement, #197)."""
        self.steps = 0

    def step(self, now: datetime) -> ShadowLiveData | None:
        """One look at `now`: the message's data, or None (nothing new, heartbeat not due)."""
        started = _cpu()
        try:
            return self._step(now)
        finally:
            self.cpu_seconds += _cpu() - started
            self.steps += 1
            if self.steps % LOG_EVERY == 0:
                log.info(
                    "shadow marks: %.2f ms CPU per look (%d looks)",
                    1000 * self.cpu_seconds / self.steps,
                    self.steps,
                )

    def _step(self, now: datetime) -> ShadowLiveData | None:
        settings = self.settings.current(now)
        on = settings.enabled and settings.live_marks
        new = self._read(now, settings) if on else False
        if not new and self._sent_at is not None and now - self._sent_at < HEARTBEAT:
            return None
        self._sent_at = now
        second = self.live.last_second
        return ShadowLiveData(
            checked_at=now,
            second=second,
            flow_age=None if second is None else round((now - second).total_seconds() - 1, 3),
            enabled=on,
            marks=[_mark(m) for m in self.live.marks(now, settings)] if on else [],
        )

    # --- the reads ----------------------------------------------------------------------------

    def _read(self, now: datetime, settings: DefendedSettings) -> bool:
        self._read_closes(now, settings)
        self._read_journal(now)
        return self._read_flow(now, settings)

    def _read_flow(self, now: datetime, settings: DefendedSettings) -> bool:
        signature = _signature(self.stores.flow.recent_path(self.stores.instrument))
        if signature is None or signature == self._recent:
            return False
        self._recent = signature
        last = self.live.last_second
        rows = [
            r
            for r in self.stores.flow.read_recent(self.stores.instrument)
            if r.end <= now and (last is None or r.time > last)
        ]
        for row in rows:
            self.live.on_second(row, settings)
        return bool(rows)

    def _read_closes(self, now: datetime, settings: DefendedSettings) -> None:
        if self._last_close is not None and now < self._last_close + THIRTY_S:
            return
        if self._closes_read_at is not None and now - self._closes_read_at < HEARTBEAT:
            return  # a close is due but not written yet: look again in a second, not 4 times
        self._closes_read_at = now
        if self._last_close is None or now - self._last_close > CATCH_UP:
            last = self.stores.last_closed(THIRTY_S, now)
            found = [last] if last is not None else []
        else:
            found = self.stores.closed(THIRTY_S, self._last_close, now)
        if not found:
            return
        start = found[0].end - timedelta(minutes=settings.test_window_minutes)
        window = self.stores.closed(THIRTY_S, start, found[-1].end)
        for candle in found:
            self._on_close(candle, [c for c in window if c.end <= candle.end], settings)
        self._last_close = found[-1].end

    def _on_close(self, candle: Candle, window: list[Candle], settings: DefendedSettings) -> None:
        key = bucket_start(candle.end, FIVE_MIN)
        if self._levels_at != key:
            self._levels_at = key
            self._structural, _ = structural_at(self.stores, self.sigma, candle.end, settings)
        oldest = candle.end - timedelta(minutes=settings.test_window_minutes)
        window = [c for c in window if c.start >= oldest]
        levels = defended.candidate_levels(self._structural, candle.close, settings)
        self.live.on_close(window, levels, settings)

    def _read_journal(self, now: datetime) -> None:
        path = self.journal.path(now)
        signature = _signature(path)
        day = path.name
        if signature == self._journal and day == self._journal_day:
            return
        self._journal, self._journal_day = signature, day
        found = open_shadow(self.journal, now)
        self.live.set_open(found[0] if found is not None else None)


def _mark(m: Mark) -> ShadowLiveMark:
    return ShadowLiveMark(
        id=m.id,
        mark=m.mark,
        time=m.time,
        since=m.since,
        kind=m.kind,
        price=m.price,
        low=m.low,
        high=m.high,
        direction=m.direction,
        refills=m.refills,
        tests=m.tests,
        sizes=list(m.sizes),
        volume=m.volume,
        absorbed=m.absorbed,
        ratio=m.ratio,
        level_names=list(m.level_names),
        text=m.text,
    )


def _cpu() -> float:
    """This thread's CPU time: the loop's own cost, not the rest of the monitor's."""
    return time.thread_time()
