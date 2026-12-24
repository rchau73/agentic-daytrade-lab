"""C7 (PRD v3.33): every fill has its protective stop on the exchange, for the bot's slices
(`bot/trader.py`, #281) and the manual desk's (`bot/manual.py`, #276) alike.

A stop the exchange refused or dropped (`DeribitOrderState.missing_stop`) is asked again at once
(`DeribitOrderClient.replace_stop`), journaled `retry`, then `stop` once it is placed. Still
missing, the slice is closed at market (what might make the reduce-only close not fit the
position cancelled first) and journaled `flatten`; a close that could not be sent is journaled
`error` and asked again at the next loop. The stop halt the refusal raised lifts once the stop
rests (`lift_stop_halt`); any other halt stays until a restart.

Each caller writes the lines in its own journal event (`write(action, **fields)`): the manual
desk's `manual`, the bot's `protective stop`; the fields are the same.
"""

import contextlib
from collections.abc import Awaitable, Callable
from typing import Any

from agentic_daytrade_lab.execution.client import (
    ConnectionLost,
    DeribitError,
    DeribitOrderClient,
    TradingHalted,
)

ERRORS = (ConnectionLost, TradingHalted, DeribitError, TimeoutError, ValueError)
EPSILON = 1e-9
STOP_SUFFIX = "-stop"

Write = Callable[..., None]
"""`write(action, **fields)`: one journal line."""


def open_amount(client: DeribitOrderClient, label: str) -> float:
    """What is still open of the slice: filled, less what its exits and its stop closed."""
    entry = client.state.entries.get(label)
    if entry is None:
        return 0.0
    stopped = entry.stop.filled if entry.stop is not None else 0.0
    return max(entry.filled - entry.exited - stopped, 0.0)


async def keep_stop(
    client: DeribitOrderClient,
    label: str,
    number: int,
    write: Write,
    clear: Callable[[], Awaitable[None]],
    **fields: Any,
) -> str | None:
    """Keep slice `number`'s (entry `label`) protective stop on the exchange (C7).

    Nothing is done while the stop rests, fired or is on its way. A missing one is placed again
    at once; still missing, `clear` is awaited (the reduce-only orders that would no longer fit,
    errors ignored) and the slice closed at market. Returns that close's label once it is sent,
    else None (the stop placed again, nothing missing, or the close not sent: retried at the
    next loop). `fields` ride on every line (the trade's number)."""
    if not client.state.missing_stop(label):
        return None
    stop_label = label + STOP_SUFFIX
    size = open_amount(client, label)
    write(
        "retry",
        **fields,
        label=stop_label,
        slice=number,
        role="stop",
        attempt=1,
        tries=1,
        reason="the stop is not on the exchange (refused or dropped): placed again at once",
    )
    why = "the exchange refused it again"
    try:
        protected = await client.replace_stop(label)
    except ERRORS as error:
        protected, why = False, f"{type(error).__name__}: {error}"
    entry = client.state.entries.get(label)
    if protected and entry is not None and entry.stop is not None:
        write(
            "stop",
            **fields,
            label=stop_label,
            slice=number,
            price=entry.stop.trigger_price,
            amount=size,
            reason="placed again after the exchange refused or dropped it (C7)",
        )
        return None
    with contextlib.suppress(*ERRORS):
        await clear()
    state = client.state
    close = state.close_label(len(state.closes) + 1)  # what the client will use
    reason = f"C7: slice {number}'s stop could not be placed ({why}): the slice closed at market"
    write("flatten", **fields, label=close, slice=number, amount=size, reason=reason)
    try:
        await client.reduce_position({label: size})
    except ERRORS as error:
        write(
            "error",
            **fields,
            label=close,
            slice=number,
            reason=f"{reason}: not sent: {error}; asked again at the next loop",
        )
        return None
    return close
