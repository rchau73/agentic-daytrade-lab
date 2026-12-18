"""The spike strategy's decision rules, free of NautilusTrader (#12, #100).

`WallStopStrategy` (Nautilus, backtest and the first live run) and `live_own` (our own order
client on testnet) both decide with these functions, so the two runs make the same decisions
from the same candle and walls; only where the orders go differs.
"""

import math
from datetime import datetime, timedelta

TICK = 0.5
"""BTC-PERPETUAL's price increment on Deribit."""

WALLS_MAX_AGE = timedelta(minutes=2)
"""C10: no entry on walls older than 2 minutes."""


def wants_entry(previous_close: float, close: float) -> bool:
    """A 30-second close lower than the one before."""
    return close < previous_close


def entry_prices(high: float, tick: float, limit_offset_ticks: int) -> tuple[float, float]:
    """The buy stop-limit's trigger (one tick above the candle's high) and its limit price
    (`limit_offset_ticks` higher: the slippage it accepts)."""
    trigger = high + tick
    return trigger, trigger + limit_offset_ticks * tick


def initial_stop(signal_low: float, put_low: float, tick: float) -> float:
    """The lower of the signal candle's low and the put range's bottom (PRD Q4), on the tick
    grid, rounded down (a long's stop never moves closer by rounding)."""
    return math.floor(min(signal_low, put_low) / tick) * tick


def walls_fresh(walls_time: datetime | None, has_walls: bool, now: datetime) -> bool:
    return walls_time is not None and has_walls and now - walls_time <= WALLS_MAX_AGE
