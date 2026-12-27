"""The open trade's flow state, journaled in shadow (#325): one `flow state` line per change.

Shadow only: `FlowStateShadow` holds the journal and a `FlowStateTracker`, never an order client
or the stores. The bot's loop calls `observe` once at the end of each tick with the flow rows that
tick already read (the build's gate, the re-entry's watch, a 30 s or 5-minute close's reads), or
None when it read none: **no store read of its own** (#289). It changes no order, gate or exit,
and a failure here is logged and never reaches the bot.

**How often it reads.** As often as the bot reads the flow: every flow second while the trade is
built (the gate) or a re-entry's watch runs, else at the 5-minute closes. The tracker reads every
second it is given, oldest first, so a batch of the recent rows (about two minutes) brings it up
to date; seconds older than the batch stay missing, and a gap longer than a window starts the
windows again.

**The line** (`event` "flow state", `trade` the live trade's number, `recorded_only` true; no rule
reads it): the new state and the previous one, the score, the evidence strings, the second it
was read at (`at`, the end of the newest second), its figures (`effective_usd` for 5/15/30 s,
`net_usd`, `price_change`, `absorption`, `dom_bias`, `against_growing`, `spike`) and the
risk/return left (`price`, `target`, `stop`, `reward_pts`, `risk_pts`, `rr`). A restart journals
the open trade's state again at its first reading.
"""

import logging
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Protocol

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.trading.entries import Direction
from agentic_daytrade_lab.trading.flow_state import (
    DEFAULT_FLOW_STATE,
    EVENT,
    FlowStateSettings,
    FlowStateTracker,
    risk_return,
    row_price,
)

log = logging.getLogger(__name__)

Levels = Callable[[], tuple[tuple[float, ...], float | None]]
"""The open trade's resting exit prices and its stop, asked only when a line is written."""


class LiveTrade(Protocol):
    """What the shadow reads of the bot's open trade (`bot.trader.OpenTrade`)."""

    trade: int
    direction: Direction


class FlowStateShadow:
    """The flow state beside the live trade: rows in, `flow state` lines out."""

    def __init__(self, journal: BotJournal, settings: FlowStateSettings = DEFAULT_FLOW_STATE):
        self.journal = journal
        self.settings = settings
        self.tracker = FlowStateTracker(settings)
        self.journaled: tuple[int, str] | None = None
        """The trade and the state its last line wrote."""

    def observe(
        self,
        now: datetime,
        trade: LiveTrade | None,
        rows: Sequence[FlowRow] | None,
        levels: Levels,
    ) -> None:
        """The rows the tick read (None: it read none); never raises."""
        try:
            self._observe(now, trade, rows, levels)
        except Exception:
            log.exception("flow state shadow: failed; the next tick reads again")

    def _observe(
        self,
        now: datetime,
        trade: LiveTrade | None,
        rows: Sequence[FlowRow] | None,
        levels: Levels,
    ) -> None:
        if rows:
            self.tracker.add_rows(rows)
        if trade is None:
            self.journaled = None
            return
        state = self.tracker.state(trade.direction)
        if state is None:
            return
        previous = (
            self.journaled[1] if self.journaled and self.journaled[0] == trade.trade else None
        )
        if previous == state.state:
            return
        price = next((p for r in reversed(rows or ()) if (p := row_price(r)) is not None), None)
        targets, stop = levels()
        rr = {} if price is None else risk_return(price, trade.direction, targets, stop).data()
        self.journal.write(
            now,
            EVENT,
            trade=trade.trade,
            recorded_only=True,
            previous=previous,
            stale=state.stale(now, self.settings),
            reason=f"flow {state.state}" + (f" (was {previous})" if previous else "")
            + ": " + "; ".join(state.evidence),
            **state.data(),
            **rr,
        )  # fmt: skip
        self.journaled = (trade.trade, state.state)
