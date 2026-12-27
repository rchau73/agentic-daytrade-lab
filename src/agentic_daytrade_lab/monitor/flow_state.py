"""The live flow state for the Overview (#325): `GET /api/flow-state`, read only.

The page asks about once a second. Each ask looks at the flow recorder's `recent.parquet` (a
`stat`); only when it changed (a new second, about once a second) are its rows read and the new
seconds fed to one `FlowStateTracker`, the same one the bot's shadow and the research replay use.
The answer carries both directions: the page shows the open trade's side, or both when flat.
Shadow: nothing here trades, and no order is reachable from it.

Bounded: one small file (the last ~2 minutes of seconds) per new second, never a day's parts; the
tracker keeps at most 31 seconds per window. Concurrent asks share one lock, so the tracker is
fed once per new second whatever the number of pages.
"""

import logging
import os
import threading
from datetime import datetime
from pathlib import Path

from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.monitor.schema import FlowStateNow, FlowStateReading
from agentic_daytrade_lab.trading.flow_state import (
    DEFAULT_FLOW_STATE,
    SECOND,
    FlowState,
    FlowStateSettings,
    FlowStateTracker,
)

log = logging.getLogger(__name__)


def _signature(path: Path) -> tuple[int, int] | None:
    try:
        found = os.stat(path)
    except OSError:
        return None
    return found.st_mtime_ns, found.st_size


def reading(state: FlowState | None) -> FlowStateReading | None:
    if state is None:
        return None
    return FlowStateReading(
        direction=state.direction,
        state=state.state,
        score=round(state.score, 3),
        evidence=list(state.evidence),
        at=state.at,
        effective_usd=[round(v) for v in state.effective_usd],
        net_usd=round(state.net_usd),
        price_change=round(state.price_change, 2),
        absorption=state.absorption,
        dom_bias=None if state.dom_bias is None else round(state.dom_bias, 3),
        against_growing=state.against_growing,
        spike=state.spike,
    )


class FlowStateLive:
    """One asset's live flow state: the recorder's recent seconds in, `FlowStateNow` out."""

    def __init__(
        self,
        store: FlowStore,
        instrument: str,
        asset: str,
        settings: FlowStateSettings = DEFAULT_FLOW_STATE,
    ) -> None:
        self.store = store
        self.instrument = instrument
        self.asset = asset
        self.settings = settings
        self.tracker = FlowStateTracker(settings)
        self._seen: tuple[int, int] | None = None
        self._lock = threading.Lock()

    def read(self, now: datetime) -> FlowStateNow:
        with self._lock:
            self._update()
            last = self.tracker.last
            end = None if last is None else last + SECOND
            buy, sell = self.tracker.state("buy"), self.tracker.state("sell")
        return FlowStateNow(
            asset=self.asset,
            as_of=now,
            newest_end=end,
            stale=end is None or now - end > self.settings.max_age,
            buy=reading(buy),
            sell=reading(sell),
        )

    def _update(self) -> None:
        path = self.store.recent_path(self.instrument)
        signature = _signature(path)
        if signature is None or signature == self._seen:
            return
        try:
            rows = self.store.read_recent(self.instrument)
        except (OSError, ValueError) as error:  # a file being replaced: the next ask reads it
            log.warning("flow state: recent flow not read (%s)", error)
            return
        self._seen = signature
        self.tracker.add_rows(rows)
