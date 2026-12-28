"""What the account holds that the journal does not name, at start (#393).

The owner's decision (2026-12-28, `docs/product/decisions/2026-12-28-exchange-is-the-truth.md`,
PRD v3.46 "Restarts and outages"): the account is the bot's alone, so whatever it holds is the
bot's.

- **A position** becomes a bot trade, "found on the exchange": its side and average price are
  the exchange's; one slice (`-1`) for the whole position, its build counted as finished (no new
  slice), its exits the live rules from the next close. Its number is the second it was found
  (`int(now.timestamp())`), which no 5-minute decision's number (a 5-minute index) can equal.
- **Its stop** is kept when one rests on the exchange: the largest reduce-only stop on the
  closing side, resized to the position. Otherwise one is placed at once by the playbook's stop
  rule (`entries.initial_stop`, E4 §4) at the ranked wall range that holds the average; with no
  such range (or no 5-minute candles to read the swings from) the rule has no input, and the
  stop is C7's protective one, the manual bracket's distance (`trading/manual.stop_for`, 50
  points), and the journal says so.
- **Orders** are adopted when they fit the position, cancelled otherwise. They fit: that stop,
  and the reduce-only limits on the closing side, nearest the average first, while their sum
  stays within the position (adopted as the trade's exits `-x1`, `-x2`...: the live plan, at
  once and at each close, moves, resizes or cancels them). Anything else, and every order on a
  flat account, is cancelled: it could only open a position or close one that is not there.

This module only plans (`plan`); `Bot._adopt_found` writes the journal lines first, then the
order client adopts and cancels (`DeribitOrderClient.adopt_found`).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from agentic_daytrade_lab.bot.journal import FOUND_RULE
from agentic_daytrade_lab.execution.state import EPSILON, Found, opposite
from agentic_daytrade_lab.trading.entries import Direction

__all__ = ["FOUND_RULE", "FoundPlan", "plan", "range_holding", "trade_number"]
STOP_TYPES = frozenset({"stop_market", "stop_limit"})

Order = Mapping[str, Any]


@dataclass(frozen=True)
class FoundPlan:
    """The found position as the bot's trade, and what becomes of each order found."""

    trade: int
    direction: Direction
    amount: float
    average: float
    stop_order: Order | None
    exits: tuple[Order, ...]
    """Adopted as the trade's exits, in step order (`-x1` first)."""
    cancel: tuple[Order, ...]


def trade_number(now: datetime) -> int:
    """A found trade's number: the second it was found (never a 5-minute decision's index)."""
    return int(now.timestamp())


def _amount(order: Order) -> float:
    return float(order.get("amount") or 0.0) - float(order.get("filled_amount") or 0.0)


def plan(found: Found, now: datetime) -> FoundPlan | None:
    """The plan for a position found with `found.average` known; None when the account is
    flat (then every order found is cancelled: `found.orders`)."""
    size, average = found.position, found.average
    if abs(size) <= EPSILON or average is None:
        return None
    direction: Direction = "buy" if size > 0 else "sell"
    closing = opposite(direction)
    amount = abs(size)
    reducing = [o for o in found.orders if o.get("reduce_only") and o.get("direction") == closing]
    stops = [o for o in reducing if o.get("order_type") in STOP_TYPES]
    stop = max(stops, key=_amount, default=None)
    exits: list[Order] = []
    room = amount
    limits = [o for o in reducing if o.get("order_type") == "limit"]
    for order in sorted(limits, key=lambda o: abs(float(o.get("price") or 0.0) - average)):
        left = _amount(order)
        if EPSILON < left <= room + EPSILON:
            exits.append(order)
            room -= left
    kept = {id(o) for o in [*exits, *([stop] if stop is not None else [])]}
    cancel = tuple(o for o in found.orders if id(o) not in kept)
    return FoundPlan(trade_number(now), direction, amount, average, stop, tuple(exits), cancel)


def range_holding(price: float, ranges: list[tuple[float, float]]) -> tuple[float, float] | None:
    """The first wall range (low, high) that holds `price`, or None."""
    return next(((lo, hi) for lo, hi in sorted(ranges) if lo <= price <= hi), None)
