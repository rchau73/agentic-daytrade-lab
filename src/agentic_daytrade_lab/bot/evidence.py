"""The evidence journaled with each signal, fill and exit (#154): what the Detail page shows.

The 5-minute decision line (`playbook.journal_line`) already holds the close, the wall ranges,
the regime and the flip, and the 15-minute and 1-hour levels. It does not hold the 5-minute
indicators the owner reads on the chart (EMA 9, SMA 20, VWAP, RSI 14), the last 5/5 swings, the
flow gate at that moment, or the money (B, the slice, the drawdown left). The bot adds them as an
`evidence` object on its `mark` lines (`trader.py`): a signal's at the decision, a fill's at the
moment the bot saw it.

Recorded only: nothing here changes a decision. Pure: the caller passes what it read.
"""

from datetime import datetime
from typing import Any

from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, known_swings
from agentic_daytrade_lab.trading.entries import Gate


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


def levels_5m(ind: IndicatorSet, now: datetime) -> dict[str, Any]:
    """The last 5-minute close known at `now`, its indicators and the last confirmed swings.

    A swing's time is the start of its pivot candle, as the chart draws it. Empty when no
    5-minute candle had closed by `now`.
    """
    closed = [i for i, c in enumerate(ind.candles) if c.end <= now]
    if not closed:
        return {}
    i = closed[-1]
    seen = known_swings(ind.swings, now)
    high = next((s for s in reversed(seen) if s.kind == SwingKind.HIGH), None)
    low = next((s for s in reversed(seen) if s.kind == SwingKind.LOW), None)
    return {
        "candle_time": ind.candles[i].end,
        "close": ind.candles[i].close,
        "ema9": _round(ind.ema9[i]),
        "sma20": _round(ind.sma20[i]),
        "vwap": _round(ind.vwap[i]),
        "rsi14": _round(ind.rsi14[i]),
        "swing_high": None if high is None else high.price,
        "swing_high_time": None if high is None else high.time,
        "swing_low": None if low is None else low.price,
        "swing_low_time": None if low is None else low.time,
    }


def gate_fields(gate: Gate) -> dict[str, Any]:
    """The flow gate as the entries read it (`entries.flow_gate`): go or no-go, why, and the
    decayed aggressor volumes (USD) on our side and theirs."""
    return {
        "gate": gate.go,
        "gate_reason": gate.reason,
        "gate_seconds": gate.seconds,
        "our_volume": round(gate.ours, 2),
        "their_volume": round(gate.theirs, 2),
        "net_volume": round(gate.net, 2),
    }


def money(
    b: float | None,
    slice_usd: float | None,
    drawdown_left_btc: float | None,
    index: float | None = None,
    size_factor: float = 1.0,
    size_reason: str | None = None,
) -> dict[str, Any]:
    """B and the slice before the drawdown cap in USD, and the drawdown left in BTC (#168) with
    its USD reference at `index` (None: unknown); the day's size factor and why (#214: 0.5 on a
    quiet day, the slice is B / 10)."""
    usd = None if drawdown_left_btc is None or not index else drawdown_left_btc * index
    return {
        "b": _round(b),
        "slice_usd": slice_usd,
        "drawdown_left_btc": _round(drawdown_left_btc, 8),
        "drawdown_left": _round(usd),
        "size_factor": size_factor,
        "size_reason": size_reason,
    }
