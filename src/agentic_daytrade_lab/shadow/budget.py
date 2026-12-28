"""How many closes a shadow handles in one bot tick (#290).

The shadows (`runner.py`, `flow_exits_live.py`, `first_exit_edge_live.py`) run inside the bot's
async tick, after the order client, the stops, C10 and the health stamp. A backlog (474 closes
after a 6 h pause on 26/12) handled in one go froze the event loop: the Deribit websocket dropped
and the health stamp stopped. So each shadow takes, per tick, the **oldest** closes it has not
read yet, in time order, and stops after `max_closes` of them or once `seconds` are spent (always
at least one, so it moves on); the rest wait for the next ticks (every 0.25 s). A close is never
skipped and never read twice: the shadow's own `last_30s` moves with each close it reads, and the
next tick reads from there.

Each close is read as of that close (its candles, walls, flow and settings), so the lines are the
same whether a backlog is read in one tick or in many (`tests/test_shadow_budget.py`).
"""

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from agentic_daytrade_lab.data.candles import Candle

MAX_CLOSES = 10
"""At most this many closes per shadow per tick."""
SECONDS = 0.05
"""A shadow stops taking closes once a tick has spent this long in it (three shadows tick)."""
SLOW_S = 0.2
"""The bot logs a warning when its shadows spent more than this in one tick (`bot/trader.py`)."""

Clock = Callable[[], float]
"""Seconds from a monotonic clock (`time.perf_counter`); a test passes its own."""


@dataclass(frozen=True)
class CloseBudget:
    """At most `max_closes` closes, or `seconds` of work, per tick."""

    max_closes: int = MAX_CLOSES
    seconds: float = SECONDS
    clock: Clock = field(default=time.perf_counter, compare=False)

    def __post_init__(self) -> None:
        if self.max_closes < 1:
            raise ValueError(f"max_closes must be at least 1, not {self.max_closes}")

    def run(self, closes: Sequence[Candle], step: Callable[[Candle], None]) -> int:
        """`step` on the oldest closes, in order, within the budget; how many it stepped."""
        start = self.clock()
        done = 0
        for candle in closes[: self.max_closes]:
            step(candle)
            done += 1
            if self.clock() - start >= self.seconds:
                break
        return done


UNLIMITED = CloseBudget(max_closes=1_000_000, seconds=float("inf"))
"""Every close in one tick: a replay, or the equivalence test's reference."""
