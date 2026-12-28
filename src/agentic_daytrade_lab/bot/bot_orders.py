"""The bot's own resting orders, for the monitor's charts and Open trade box (`bot_orders`).

The owner sees the manual trade's orders as lines (#270); this gives the bot's own trade the same
view, read only. It is **generic**: it reads the order state (`execution/state.py`), not the
rules, so any order of the bot's run that rests (or was just sent) is listed with its role:

- **entry**: an entry slice not filled yet (the build's working stop, a re-entry, a pullback
  slice, the breakout add: `kind` names which, from the open trade's working labels; any other
  is "entry"), at its trigger (a stop-limit) or its price (a limit), for the USD still to fill;
- **stop**: a slice's protective stop-market while it rests (or is being placed), for the USD it
  covers, with its reason (the trade's stop, the break-even after the first exit, a re-entry's
  own stop, the breakout add's);
- **target**: an exit step's reduce-only limit (`-x<step>`), with its levels ("X2") and the
  plan's reason; and the runner's target once X5 is taken (`planned`: no order rests, a
  5-minute close beyond it sells the rest).

The manual trade's orders (`-m<trade>-`) are left out: the manual desk lists them.

**Cost.** Built only when the manual state is (`ManualDesk.write_state`: at most once a second, or
when it is marked dirty), from what the bot already holds in memory: no exchange call, no file
read. It goes out in the same state file the monitor already reads (`bot_orders`), and the
monitor pushes it only when it changed.
"""

from typing import TYPE_CHECKING, Literal

from agentic_daytrade_lab.execution.state import OPEN_STATES, Entry, ExecutionState, ExitOrder
from agentic_daytrade_lab.monitor.schema import BotOrderData, BotOrdersData, ManualOrderType

if TYPE_CHECKING:
    from agentic_daytrade_lab.bot.trader import Bot, OpenTrade

EPSILON = 1e-9
TICK = 0.5
"""BTC-PERPETUAL's price step: a stop within half of it is at the trade's stop."""
Status = Literal["planned", "sending", "resting"]


def bot_orders(bot: "Bot") -> BotOrdersData:
    """The bot's resting orders now, from its order state and its open trade."""
    state = bot.client.state
    trade = bot.trade
    orders: list[BotOrderData] = []
    for label, entry in state.entries.items():
        if state.is_manual_label(label):
            continue
        resting = _entry_order(entry, trade)
        if resting is not None:
            orders.append(resting)
        stop = _stop_order(entry, trade)
        if stop is not None:
            orders.append(stop)
    for label, order in state.exit_orders.items():
        if state.is_target_label(label):
            continue
        target = _target_order(state, label, order, trade)
        if target is not None:
            orders.append(target)
    runner = _runner_target(state, trade)
    if runner is not None:
        orders.append(runner)
    return BotOrdersData(
        run=state.run,
        trade_id=None if trade is None else str(trade.trade),
        side=None if trade is None else trade.direction,
        orders=orders,
    )


def _of_trade(trade: "OpenTrade | None", number: int) -> "OpenTrade | None":
    return trade if trade is not None and trade.trade == number else None


def _entry_kind(entry: Entry, trade: "OpenTrade | None") -> str:
    if trade is None:
        return "entry"
    if entry.label == trade.add_label:
        return "breakout add"
    if entry.label == trade.pb_label:
        # a re-entry's arm says so in its class (`reentry.Signal`); a pullback slice's is a
        # `pullback.Check`. Read by name, so a new arm keeps working: anything else is "extra".
        arm = type(trade.pb_arm).__module__ if trade.pb_arm is not None else ""
        return "re-entry" if arm.endswith("reentry") else "pullback" if arm else "extra entry"
    return "entry"


def _entry_order(entry: Entry, trade: "OpenTrade | None") -> BotOrderData | None:
    """An entry still resting: sent and not filled, cancelled or refused. One on its way
    ("sending", no answer yet) is listed only for the open trade (#398: an old trade's or a
    closed trade's never is); one the exchange shows resting always is."""
    if entry.refused or entry.cancel_requested or entry.done:
        return None
    request = entry.request
    sending = not entry.order_ids
    if sending and (trade is None or request.trade != trade.trade):
        return None
    left = request.amount - entry.filled
    if left <= EPSILON or request.market:
        return None
    status: Status = "resting" if entry.state in OPEN_STATES else "sending"
    if entry.order_ids and entry.state not in OPEN_STATES:
        return None  # an answer the bot does not list as resting (triggered, then gone)
    mine = _of_trade(trade, request.trade)
    kind = _entry_kind(entry, mine)
    arm = mine.pb_arm if mine is not None and kind in ("re-entry", "pullback") else None
    # a stop-limit whose trigger fired rests as the limit it created (a new order id)
    trigger = request.trigger_price if len(entry.order_ids) <= 1 else None
    order_type: ManualOrderType = "limit" if trigger is None else "stop_limit"
    return BotOrderData(
        label=entry.label,
        trade_id=str(request.trade),
        role="entry",
        kind=kind,
        name=None if mine is None else mine.entry_marks.get(entry.label),
        slice=request.slice,
        step=None,
        side=request.direction,
        type=order_type,
        price=float(trigger if trigger is not None else request.price),
        trigger_price=None if trigger is None else float(trigger),
        amount=left,
        status=status,
        levels=[],
        reason=_text(getattr(arm, "reason", None)) or _text(entry.late and f"late: {entry.late}"),
    )


def _stop_order(entry: Entry, trade: "OpenTrade | None") -> BotOrderData | None:
    """A slice's protective stop while it rests or is being placed."""
    stop = entry.stop
    if stop is None or stop.fired or stop.refused or stop.cancel_sent:
        return None
    if not (stop.resting or stop.state == "placing"):
        return None
    if stop.amount <= EPSILON:
        return None
    request = entry.request
    mine = _of_trade(trade, request.trade)
    price = stop.exchange_trigger if stop.exchange_trigger is not None else stop.trigger_price
    return BotOrderData(
        label=stop.label,
        trade_id=str(request.trade),
        role="stop",
        kind="stop",
        name=None if mine is None else mine.entry_marks.get(entry.label),
        slice=request.slice,
        step=None,
        side=stop.direction,
        type="stop_market",
        price=float(price),
        trigger_price=float(price),
        amount=stop.amount - stop.filled,
        status="resting" if stop.resting else "sending",
        levels=[],
        reason=_stop_reason(entry, float(price), mine),
    )


def _stop_reason(entry: Entry, price: float, trade: "OpenTrade | None") -> str | None:
    """Why the stop rests where it does, from the trade's state (not from journal events)."""
    if trade is None:
        return None
    if entry.label in trade.meta.own_stops:
        return "re-entry: its own stop beyond the touch candle"
    if entry.label == trade.add_label:
        return "breakout add: the 30 s candle's extreme"
    if trade.meta.steps_taken > 0:
        return "after the first exit: break-even that pays its fees, or trailed"
    fixed = trade.build.fixed_stop
    if fixed is None or abs(fixed - price) <= TICK / 2:
        return _text(trade.build.stop_reason) or "the trade's stop"
    return "the slice's own stop"


def _exit_step(state: ExecutionState, label: str) -> tuple[int, int] | None:
    """(trade, step) of a bot exit label `adl-<run>-<trade>-x<step>`; None for another."""
    if not state.is_exit_label(label):
        return None
    parts = label.removeprefix(f"adl-{state.run}-").split("-")
    if len(parts) != 2 or not parts[0].isdigit():
        return None
    return int(parts[0]), int(parts[1][1:])


def _target_order(
    state: ExecutionState, label: str, order: ExitOrder, trade: "OpenTrade | None"
) -> BotOrderData | None:
    if order.refused or order.cancel_sent:
        return None
    if not (order.resting or order.state == "placing"):
        return None
    if order.remaining <= EPSILON:
        return None
    parsed = _exit_step(state, label)
    if parsed is None:
        return None
    number, step = parsed
    mine = _of_trade(trade, number)
    levels = list(mine.exit_levels.get(label, ())) if mine is not None else []
    reason = mine.exit_reasons.get(label) if mine is not None else None
    return BotOrderData(
        label=label,
        trade_id=str(number),
        role="target",
        kind="exit",
        name=f"X{step}",
        slice=None,
        step=step,
        side=order.direction,
        type="limit",
        price=float(order.price),
        trigger_price=None,
        amount=order.remaining,
        status="resting" if order.resting else "sending",
        levels=levels,
        reason=_text(reason),
    )


def _runner_target(state: ExecutionState, trade: "OpenTrade | None") -> BotOrderData | None:
    """The runner's target once X5 is taken: the wall range after X5's, its near edge. Planned:
    a 5-minute close inside or past it sells the rest (no order rests)."""
    if trade is None or trade.meta.runner_target is None:
        return None
    low, high = trade.meta.runner_target
    long = trade.direction == "buy"
    return BotOrderData(
        label=f"adl-{state.run}-{trade.trade}-runner",
        trade_id=str(trade.trade),
        role="target",
        kind="runner",
        name="Runner",
        slice=None,
        step=None,
        side="sell" if long else "buy",
        type="limit",
        price=float(low if long else high),
        trigger_price=None,
        amount=0.0,
        status="planned",
        levels=["runner"],
        reason=f"a 5-minute close in or past {low:,.1f} to {high:,.1f} sells the rest",
    )


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
