"""The manual desk (#269, PRD E9 "Manual trading", C13): the bot executes the owner's orders.

`docs/product/decisions/2026-12-24-manual-trading-from-the-monitor.md`. The monitor relays the
owner's clicks through the command channel (`manual_channel.py`); the bot, the one process that
holds the trading key and the position check, executes them each tick, on the same order client
and the same sub-account as its own trades, never at the same time:

- **Commands** (`run_commands`): `order` one slice (3 x the C2 slice, PRD v3.33: `_slice_amount`;
  the kind from the price: `trading/manual.py`),
  `move` a pending entry, a stop or a target, `cancel` a pending entry with its bracket, `flatten`
  the manual trade at market with every order of it cancelled, `auto` the bot's automatic trading
  on or off (the same pause switch `deploy.sh stop-bot` writes; off keeps a bot trade open with
  its stops and exits until it ends). Each is answered "done", "refused" with the reason, or
  "error" (the exchange said no).
- **The OCO bracket.** The stop is the order client's protective stop (a reduce-only stop-market
  placed at the fill, C7, `-stop`); the target a reduce-only limit `-tp` placed at the fill
  (within a tick) from the bot's exit rules, slice n on the n-th exit, re-read at each 5-minute
  close unless the owner moved it (pinned). OCO by the bot's own logic, not Deribit's linked
  orders: the target's fill closes the slice and the order client cancels its stop (as an exit
  frees a stop, #108); the stop's fill makes the desk cancel the target; a flat trade has every
  order left cancelled. The labels, the restart adoption and the position check stay the bot's.
  Each loop cancels the siblings first, then keeps the stops, then the targets: a reduce-only
  order Deribit refuses (`invalid_reduce_only_order`: those of the side add up to more than the
  position) is retried at the next loops, journaled (`retry`), up to `TARGET_TRIES`; a stop that
  cannot be placed again at once has its slice closed at market (C7).
- **Interplay** (C13). Manual orders are refused while the bot has a trade open ("the bot has a
  trade open"); while a manual trade is open or a manual entry pending the bot opens no trade
  (`busy`, journaled). C9, C10 and C11 apply: the bot's close-all closes a manual trade too, and
  the kill switch cancels its orders. Pause (auto off) does not stop manual orders.
- **The manual book** (C13): its own limits from the manual trades' P&L (`AccountState.manual`),
  out of every bot metric (`mode_ledger.py` folds the `manual` lines). At the daily one the open
  manual trade is closed.
- **The journal**: one `manual` line per action (opened, order, move, cancel, fill, flatten,
  refused, closed, auto, target placed or re-read, bot entry skipped) with the market as the bot
  reads it (`context`): the 5-minute and 30-second OHLC, EMA 9, SMA 20, VWAP and RSI, the walls,
  the flow gate and the bot's decision at the last 5-minute close.
- **The state** (`write_state`): what the monitor shows and why the controls are disabled.
- **A restart** takes the open manual trade back from its journal lines (`journaled`,
  `adoption`): the order client's `resume` treats its labels as the bot's own.
- **Taking over a bot trade** (PRD E9, decision 2026-12-28, `bot/takeover.py`): with Auto off,
  `takeover` makes the open bot trade the owner's; then `move`, `cancel` and `flatten` on its
  orders go to `Takeover`, and the state shows it as the desk's position and orders
  (`taken_over`). It stays in the bot's book: none of its lines is a `manual` line.
"""

import contextlib
import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from agentic_daytrade_lab.bot import evidence
from agentic_daytrade_lab.bot.bot_orders import bot_orders
from agentic_daytrade_lab.bot.journal import MANUAL, RESUME_DAYS, BotJournal, parse_time
from agentic_daytrade_lab.bot.manual_channel import COMMAND_TTL, STATE_EVERY, Channel, ManualCommand
from agentic_daytrade_lab.bot.stop_keeper import keep_stop
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S
from agentic_daytrade_lab.bot.takeover import Refusal, Takeover
from agentic_daytrade_lab.data import atomic
from agentic_daytrade_lab.data.indicators import indicator_set
from agentic_daytrade_lab.execution.client import (
    ConnectionLost,
    DeribitError,
    TradingHalted,
)
from agentic_daytrade_lab.execution.state import OPEN_STATES, Adoption, Entry, EntryRequest, Fill
from agentic_daytrade_lab.monitor.schema import (
    BotAutoData,
    BotOrdersData,
    BotSwitch,
    ManualBookData,
    ManualOrderData,
    ManualResult,
    ManualResultStatus,
    ManualStateData,
    ManualTradeData,
)
from agentic_daytrade_lab.trading import entries, exits
from agentic_daytrade_lab.trading import manual as rules
from agentic_daytrade_lab.trading.constitution import (
    MANUAL_DRAWDOWN,
    AccountState,
    Intent,
    Leg,
    Order,
    Refused,
    c13_limits,
    cap_slice,
    check_order,
    close_all_due,
    drawdown_room,
    held_loss,
    manual_goal,
    manual_slice_amount,
)

if TYPE_CHECKING:
    from agentic_daytrade_lab.bot.trader import Bot

log = logging.getLogger(__name__)

EVENT = MANUAL
"""The journal's event of every manual line (`mode_ledger.MANUAL_EVENT`)."""
EPSILON = 1e-9
ERRORS = (ConnectionLost, TradingHalted, DeribitError, TimeoutError, ValueError)
BOT_BUSY = "the bot has a trade open"
TARGET_RETRY = timedelta(seconds=1)
"""A target the exchange refused is asked again at the next loop, at most this often (the
stream has brought the orders and the position by then)."""
TARGET_TRIES = 5
"""How many times a refused target is asked again before the desk gives up (journaled)."""
CONTEXT_HISTORY = timedelta(hours=6)
"""The 30-second candles read for the 30 s indicators of a manual line."""
AUTO_FILE = "auto.json"
SWITCH_BY = "the control switch (deploy.sh / adl-bot)"


@dataclass
class ManualSlice:
    """One click: its entry, and its bracket's stop and target."""

    number: int
    label: str
    kind: rules.OrderKind
    price: float  # the line: a stop-limit's trigger, a limit's price, a market's reference
    limit: float
    stop: float
    amount: float
    placed_at: datetime
    target: float | None = None
    target_levels: tuple[str, ...] = ()
    target_reason: str | None = None
    pinned: bool = False
    cancelled: bool = False
    target_error_at: datetime | None = None
    """The exchange's last refusal of the target (None: it rests or was never refused)."""
    target_error: str | None = None
    target_tries: int = 0
    """The retries of a refused target so far (`TARGET_TRIES` at most)."""
    target_gave_up: bool = False
    """Refused `TARGET_TRIES` times again: no more retries until the owner moves the target."""
    stop_closed: str | None = None
    """The close label of the slice closed at market because its stop could not be placed."""


@dataclass
class ManualTrade:
    """The owner's manual trade: one side, its slices, until flat."""

    trade: int
    run: str
    direction: rules.Side
    opened_at: datetime
    slices: dict[int, ManualSlice] = field(default_factory=dict)
    fills_seen: set[str] = field(default_factory=set)
    closes: set[str] = field(default_factory=set)  # flatten's close labels
    flattening: str | None = None  # why it is being closed

    @property
    def side(self) -> str:
        return "long" if self.direction == "buy" else "short"


@dataclass
class AutoMeta:
    """The bot's automatic trading as last seen: on (no switch), since when, by whom."""

    switch: BotSwitch = "trading"
    since: datetime | None = None
    by: str | None = None


def _result(
    command: ManualCommand | None,
    command_id: str,
    status: ManualResultStatus,
    now: datetime,
    reason: str | None = None,
    label: str | None = None,
) -> ManualResult:
    return ManualResult(
        id=command_id,
        kind=command.kind if command is not None else "unknown",
        status=status,
        ok=status == "done",
        reason=reason,
        label=label,
        at=now,
    )


class ManualDesk:
    """The owner's manual trade on the bot's order client (see the module)."""

    def __init__(
        self,
        bot: "Bot",
        channel: Channel | None,
        settings: rules.ManualSettings = rules.DEFAULT_MANUAL,
    ) -> None:
        self.bot = bot
        self.channel = channel
        self.settings = settings
        self.trade: ManualTrade | None = None
        self.market_seen: datetime | None = None
        """The 5-minute close the targets were last re-read at."""
        self.last_decision: dict[str, Any] | None = None
        """The bot's playbook decision at the last 5-minute close (the trader sets it)."""
        self.blocked_at: datetime | None = None
        """The last 5-minute decision the desk journaled as skipped because it was busy."""
        self.auto = self._read_auto()
        self.state_at: datetime | None = None
        self.state_text: str | None = None
        self.dirty = True
        self.last_price: float | None = None
        """The last price read from the exchange for a command (else the last 30 s close)."""
        self.takeover = Takeover(self)
        """The open bot trade when the owner takes it over (PRD E9, `bot/takeover.py`)."""

    # --- what the bot reads ----------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """A manual trade is open or a manual entry pending: the bot opens no trade (C13)."""
        return self.trade is not None

    def live(self) -> list[ManualSlice]:
        """The trade's slices still pending or open, by number."""
        trade = self.trade
        if trade is None:
            return []
        return [s for _, s in sorted(trade.slices.items()) if self._live(s)]

    def floating(self, now: datetime) -> float | None:
        """The open manual trade's floating P&L in BTC at the last 30 s close; None with none."""
        trade = self.trade
        last = self.bot.stores.last_closed(THIRTY_S, now)
        if trade is None or last is None or last.close <= 0:
            return None
        sign = 1.0 if trade.direction == "buy" else -1.0
        total = 0.0
        for s in trade.slices.values():
            size, fill = self._open(s), self._fill(s)
            if size > EPSILON and fill:
                total += sign * size * (1 / fill - 1 / last.close)
        return total

    def journal_blocked(self, now: datetime, decision_time: datetime, reason: str) -> None:
        """The bot's look-to decision opened no trade: a manual trade is open (C13)."""
        if self.blocked_at == decision_time:
            return
        self.blocked_at = decision_time
        trade = self.trade
        self._write(
            now,
            "bot entry skipped",
            trade=trade.trade if trade else None,
            decision_time=decision_time,
            reason=f"a manual trade is open (C13): the bot opens no trade; its decision: {reason}",
        )

    # --- the slices, as the order client knows them ----------------------------------------

    def _entry(self, s: ManualSlice) -> Entry | None:
        return self.bot.client.state.entries.get(s.label)

    def _pending(self, s: ManualSlice) -> bool:
        entry = self._entry(s)
        if entry is None or entry.cancel_requested or entry.refused:
            return False
        return entry.state in OPEN_STATES or (entry.state == "sending" and not s.cancelled)

    def _open(self, s: ManualSlice) -> float:
        entry = self._entry(s)
        if entry is None:
            return 0.0
        stopped = entry.stop.filled if entry.stop is not None else 0.0
        return max(entry.filled - entry.exited - stopped, 0.0)

    def _fill(self, s: ManualSlice) -> float | None:
        return self.bot.client.state.fill_price(s.label)

    def _live(self, s: ManualSlice) -> bool:
        return self._pending(s) or self._open(s) > EPSILON

    def _rank(self, s: ManualSlice) -> int:
        live = [x.number for x in self.live()]
        return live.index(s.number) + 1 if s.number in live else len(live) + 1

    # --- the commands ----------------------------------------------------------------------

    async def run_commands(self, now: datetime) -> None:
        """Every command not answered yet, oldest first; a stale one is never executed."""
        if self.channel is None:
            return
        for command, command_id in self.channel.pending():
            if command is None:
                self._answer(_result(None, command_id, "error", now, "not a manual command"))
                continue
            if now - command.at > COMMAND_TTL:
                self._answer(
                    _result(
                        command,
                        command_id,
                        "expired",
                        now,
                        f"not read within {COMMAND_TTL.total_seconds():g} s: never executed",
                    )
                )
                continue
            self._answer(await self.execute(command, now))

    def _answer(self, result: ManualResult) -> None:
        self.dirty = True
        if self.channel is None:
            return
        try:
            self.channel.answer(result)
        except OSError as error:
            log.error("manual: answer %s not written: %s", result.id, error)

    async def execute(self, command: ManualCommand, now: datetime) -> ManualResult:
        """One command, answered: done, refused (journaled with the reason) or error."""
        self.dirty = True
        label: str | None
        taken = self.takeover
        try:
            if command.kind == "takeover":
                label = await taken.take_over(command, now)
            elif command.kind == "reason":
                label = taken.reason(command, now)
            elif command.kind in ("move", "cancel") and taken.owns(command.order):
                move = command.kind == "move"
                label = await (taken.move if move else taken.cancel)(command, now)
            elif command.kind == "flatten" and taken.trade() is not None:
                label = await taken.flatten(command, now)
            elif command.kind == "order":
                label = await self._order(command, now)
            elif command.kind == "move":
                label = await self._move(command, now)
            elif command.kind == "cancel":
                label = await self._cancel(command, now)
            elif command.kind == "flatten":
                label = await self._flatten(f"flattened by the {command.by}", now)
            else:
                label = await self._auto(command, now)
        except Refusal as refused:
            reason = str(refused)
            self._write(
                now,
                "refused",
                trade=self._number(),
                command=command.kind,
                order=command.order,
                side=command.side,
                price=command.price,
                market=command.market,
                reason=reason,
            )
            return _result(command, command.id, "refused", now, reason)
        except ERRORS as error:
            reason = f"{type(error).__name__}: {error}"
            self._write(
                now,
                "error",
                trade=self._number(),
                command=command.kind,
                order=command.order,
                reason=reason,
            )
            await self._drop_if_empty(now, "nothing placed")
            return _result(command, command.id, "error", now, reason)
        return _result(command, command.id, "done", now, label=label)

    def _number(self) -> int | None:
        return None if self.trade is None else self.trade.trade

    def manual_state(self, now: datetime) -> AccountState:
        """What the constitution reads for a manual order: the manual book's P&L and limits, the
        manual slices open, the kill switch only for `flatten` (a pause is the bot's own)."""
        base = self.bot.account_state(now)
        return replace(
            base,
            manual=True,
            test=False,
            open_slices=len(self.live()),
            building_trade=False,
            kill_switch=self.bot.mode == "flatten",
        )

    def blocked(self) -> str | None:
        """Why no manual order can go now, before the constitution: the order client, the bot."""
        client = self.bot.client
        if client.halted:
            return f"trading halted: {client.halted}"
        if not client.ready.is_set():
            return "the order client is not connected"
        if self.bot.trade is not None:
            return BOT_BUSY
        return None

    def _slice_amount(self, state: AccountState) -> float:
        """One click (C13, PRD v3.33): 3 x the C2 slice, 3 x B / 5 (3 x B / 10 on a quiet day);
        the drawdown cap may still make it smaller (`_order`)."""
        return manual_slice_amount(state.b, self.bot.config, state.size_factor)

    def _held(
        self, skip: str | None = None, stops: dict[str, float] | None = None
    ) -> list[tuple[Leg, float]]:
        """Every manual slice that can lose, at its own stop: the open ones at their fill and
        the pending ones at their price (they may fill). `stops` overrides a slice's stop."""
        out: list[tuple[Leg, float]] = []
        for s in self.live():
            if s.label == skip:
                continue
            stop = (stops or {}).get(s.label, s.stop)
            size = self._open(s)
            if size > EPSILON:
                out.append((Leg(size, self._fill(s) or s.price), stop))
            elif self._pending(s):
                out.append((Leg(s.amount, s.price), stop))
        return out

    async def _last(self) -> float:
        last = await self.bot.client.last_price()
        if last is None:
            last = self.bot.last_price
        if last is None:
            raise Refusal("refused: no last price (the exchange's ticker and the candles)")
        self.last_price = last
        return last

    async def _order(self, command: ManualCommand, now: datetime) -> str:
        side = command.side
        if side is None:
            raise Refusal("refused: an order needs a side, buy or sell")
        reason = self.blocked()
        if reason is not None:
            raise Refusal(reason)
        trade = self.trade
        if trade is not None and trade.direction != side:
            raise Refusal(
                f"refused: the manual trade is a {trade.side}: flatten it before a "
                f"{'long' if side == 'buy' else 'short'}"
            )
        if not command.market and (command.price is None or command.price <= 0):
            raise Refusal("refused: a price is needed (or market)")
        last = await self._last()
        order = rules.entry_order(side, command.price, last, command.market, self.settings)
        state = self.manual_state(now)
        amount = self._slice_amount(state)
        if amount > 0:
            cap = cap_slice(
                state,
                [],
                Leg(amount, order.price),
                order.stop,
                self.bot.config,
                self.bot.taker_fee,
                held=self._held(),
            )
            if cap.capped and cap.amount <= 0:
                raise Refusal(f"C2: {cap.reason()}")
            amount = cap.amount
        decision = check_order(state, Order(Intent.ENTRY, 1, amount, True), now, self.bot.config)
        if isinstance(decision, Refused):
            raise Refusal(f"{decision.rule}: {decision.detail}")
        if amount <= 0:
            raise Refusal("C1: no slice: 3 x B / 5 is below one contract")
        if trade is None:
            trade = self._open_trade(side, now)
        number = max(trade.slices, default=0) + 1
        request = EntryRequest(
            trade=trade.trade,
            slice=number,
            direction=side,
            amount=amount,
            price=order.limit,
            stop_price=order.stop,
            trigger_price=order.trigger,
            manual=True,
            market=order.kind == "market",
        )
        label = self.bot.client.state.entry_label(request)
        s = ManualSlice(
            number, label, order.kind, order.price, order.limit, order.stop, amount, now
        )
        trade.slices[number] = s
        self._plan_target(s, now)
        self._write(
            now,
            "order",
            trade=trade.trade,
            label=label,
            slice=number,
            side=side,
            kind=order.kind,
            price=order.price,
            trigger=order.trigger,
            limit=order.limit,
            stop=order.stop,
            amount=amount,
            market=order.kind == "market",
            target=s.target,
            target_levels=list(s.target_levels),
            target_reason=s.target_reason,
            last=last,
            by=command.by,
            capped=amount < self._slice_amount(state) - EPSILON,
        )
        try:
            entry = await self.bot.client.place_entry(request)
        except ERRORS:
            s.cancelled = True
            raise
        if entry.late:
            self._write(now, "late entry", trade=trade.trade, label=label, reason=entry.late)
        return label

    def _open_trade(self, side: rules.Side, now: datetime) -> ManualTrade:
        run = self.bot.client.state.run
        trade = ManualTrade(int(now.timestamp()), run, side, now)
        trade.fills_seen = {f.trade_id for f in self.bot.client.state.fills}
        self.trade = trade
        self._write(now, "opened", trade=trade.trade, run=run, direction=side)
        return trade

    def _find(self, label: str | None) -> tuple[ManualSlice, rules.Role]:
        trade = self.trade
        if trade is None or not label:
            raise Refusal("refused: no manual order with that label")
        state = self.bot.client.state
        for s in trade.slices.values():
            if label == s.label:
                return s, "entry"
            if label == s.label + "-stop":
                return s, "stop"
            if label == state.target_label(s.label):
                return s, "target"
        raise Refusal(f"refused: {label} is not an order of the manual trade")

    async def _move(self, command: ManualCommand, now: datetime) -> str:
        s, role = self._find(command.order)
        trade = self.trade
        assert trade is not None
        if command.price is None or command.price <= 0:
            raise Refusal("refused: a move needs a price")
        if not self._live(s):
            raise Refusal(f"refused: slice {s.number} is closed")
        price = rules.on_tick(command.price, self.settings.tick)
        last = await self._last()
        side = trade.direction
        client = self.bot.client
        label = command.order or s.label
        if role == "entry":
            if self._open(s) > EPSILON or not self._pending(s):
                raise Refusal("refused: the entry has filled: move its stop or its target")
            refusal = rules.entry_move_refusal(s.kind, side, price, last)
            if refusal is not None:
                raise Refusal(refusal)
            old = s.price
            stop = rules.on_tick(s.stop + (price - old), self.settings.tick)
            if s.kind == "stop_limit":
                offset = self.settings.limit_offset_ticks * self.settings.tick
                limit = price + offset if side == "buy" else price - offset
                moved = await client.move_entry(s.label, price, limit, stop)
            else:
                limit = price
                moved = await client.move_limit_entry(s.label, price, stop)
            if not moved:
                raise Refusal("refused: the entry can no longer move (triggered, filled or gone)")
            s.price, s.limit, s.stop = price, limit, stop
            if not s.pinned:
                self._plan_target(s, now)
            self._write(
                now,
                "move",
                trade=trade.trade,
                label=label,
                role=role,
                old=old,
                price=price,
                stop=stop,
                target=s.target,
                last=last,
                by=command.by,
            )
            return label
        if rules.wrong_side(role, side, price, last):
            raise Refusal(rules.wrong_side_reason(role, side, price, last))
        if role == "stop":
            old = s.stop
            state = self.manual_state(now)
            room = drawdown_room(state, self.bot.config)
            needs = held_loss(
                self._held(stops={s.label: price}), self.bot.config, self.bot.taker_fee
            )
            if needs > room + EPSILON and needs > held_loss(
                self._held(), self.bot.config, self.bot.taker_fee
            ):
                raise Refusal(
                    f"C2: the stop at {price:g} would need {needs:.8f} BTC of the manual "
                    f"drawdown left, {room:.8f} BTC"
                )
            await client.move_stop(s.label, price)
            s.stop = price
            self._write(
                now,
                "move",
                trade=trade.trade,
                label=label,
                role=role,
                old=old,
                price=price,
                last=last,
                by=command.by,
            )
            return label
        old_target = s.target
        s.target, s.target_levels, s.pinned = price, (), True
        s.target_error_at, s.target_error, s.target_tries, s.target_gave_up = None, None, 0, False
        s.target_reason = "moved by the owner: pinned, no longer re-read"
        size = self._open(s)
        if size > EPSILON:
            await client.rest_exit(client.state.target_label(s.label), {s.label: size}, price)
        self._write(
            now,
            "move",
            trade=trade.trade,
            label=label,
            role=role,
            old=old_target,
            price=price,
            pinned=True,
            last=last,
            by=command.by,
        )
        return label

    async def _cancel(self, command: ManualCommand, now: datetime) -> str:
        s, role = self._find(command.order)
        trade = self.trade
        assert trade is not None
        if role == "stop":
            raise Refusal("refused: a stop is never cancelled (C7): flatten closes the trade")
        if role == "target":
            raise Refusal("refused: a target is moved, not cancelled: its slice keeps its bracket")
        if not self._pending(s):
            raise Refusal(f"refused: slice {s.number}'s entry is no longer pending")
        await self.bot.client.cancel_entry(s.label)
        s.cancelled = True
        filled = self._open(s)
        self._write(
            now,
            "cancel",
            trade=trade.trade,
            label=s.label,
            slice=s.number,
            filled=filled,
            by=command.by,
            reason="the pending entry and its bracket"
            if filled <= EPSILON
            else "the rest of the entry; the filled part keeps its bracket",
        )
        return s.label

    async def _flatten(self, reason: str, now: datetime) -> str | None:
        trade = self.trade
        if self.bot.trade is not None:
            raise Refusal(BOT_BUSY)
        if trade is None:
            raise Refusal("refused: no manual trade to flatten")
        trade.flattening = reason
        client = self.bot.client
        state = client.state
        for s in trade.slices.values():
            if self._pending(s):
                with contextlib.suppress(*ERRORS):
                    await client.cancel_entry(s.label)
                s.cancelled = True
            with contextlib.suppress(*ERRORS):
                await client.cancel_exit(state.target_label(s.label))
        label = None
        if abs(state.position) > EPSILON:
            label = state.close_label(len(state.closes) + 1)  # what the client will use
            trade.closes.add(label)
        self._write(now, "flatten", trade=trade.trade, label=label, reason=reason)
        if label is not None:
            await client.close_position()
        return label

    async def _auto(self, command: ManualCommand, now: datetime) -> str | None:
        on = bool(command.on)
        control = self.bot.control
        switch = control.read()
        if switch == "flatten":
            raise Refusal(
                "refused: the kill switch (stop-bot --flatten) is on: only deploy.sh start-bot "
                "clears it"
            )
        if on:
            control.start()
        else:  # the owner's pause (#373): deploy.sh start-bot refuses to clear it
            control.stop("pause", by=command.by, at=now)
        self.auto = AutoMeta("trading" if on else "pause", now, command.by)
        self._save_auto()
        trade = self.bot.trade
        self._write(
            now,
            "auto",
            on=on,
            by=command.by,
            bot_trade=trade.trade if trade else None,
            reason=(
                "the bot's automatic trading is on: new bot entries allowed"
                + (
                    f"; trade {trade.trade} stays the owner's (taken over): no new bot entry "
                    "until it closes"
                    if trade is not None and trade.taken_over is not None
                    else ""
                )
                if on
                else "the bot's automatic trading is off (pause): no new bot entries, its resting "
                "entries cancelled"
                + (
                    f"; its open trade {trade.trade} keeps its stops and exits"
                    if trade is not None and trade.taken_over is None
                    else ""
                )
            ),
        )
        await self.bot.apply_control(now)
        return None

    # --- the bracket ------------------------------------------------------------------------

    def _plan_target(self, s: ManualSlice, now: datetime) -> bool:
        """The slice's target from the bot's exit rules at the last 5-minute close; True when it
        changed. A pinned target stays."""
        trade = self.trade
        if trade is None or s.pinned:
            return False
        side = trade.direction
        fill = self._fill(s) or s.price
        legs = []
        for x in self.live() or [s]:
            size = self._open(x) or x.amount
            price = self._fill(x) or x.price
            legs.append(exits.Slice(x.label, price, size, size, x.stop))
        if s not in self.live() and all(x.label != s.label for x in legs):
            legs.append(exits.Slice(s.label, fill, s.amount, s.amount, s.stop))
        walls = self.bot.stores.walls_at(now)
        ranges = [] if walls is None else exits.wall_ranges(walls, rules.exit_side(side))
        ladder = rules.ladder(
            side,
            legs,
            self.bot.market,
            ranges,
            self.last_price or self.bot.last_price,
            self.bot.exit_rules,
        )
        target = rules.rule_target(side, self._rank(s), fill, ladder, self.settings)
        changed = target.price != s.target
        s.target, s.target_levels, s.target_reason = target.price, target.levels, target.reason
        return changed

    async def _rest_target(self, s: ManualSlice, now: datetime) -> None:
        """Keep the slice's reduce-only target resting for what is open (placed at the fill).

        A refusal (Deribit's `invalid_reduce_only_order` when the reduce-only orders of the side
        add up to more than the position, or any other) is asked again at the next loops, at
        most `TARGET_TRIES` times, once the exchange position is the one the fills make: each
        retry and the outcome journaled, so a slice is never left silently without its target."""
        client = self.bot.client
        trade = self.trade
        size = self._open(s)
        if trade is None or s.target is None or size <= EPSILON or s.target_gave_up:
            return
        label = client.state.target_label(s.label)
        if s.target_error_at is not None:
            if now - s.target_error_at < TARGET_RETRY:
                return
            if not await self._retry_target(s, label, now):
                return
        before = client.state.exit_orders.get(label)
        placed = before is not None and before.resting
        try:
            await client.rest_exit(label, {s.label: size}, s.target)
        except ERRORS as error:
            self._target_failed(s, label, str(error), now)
            return
        retries = s.target_tries
        s.target_error_at, s.target_error, s.target_tries = None, None, 0
        if not placed or retries:
            self._write(
                now,
                "target",
                trade=trade.trade,
                label=label,
                slice=s.number,
                price=s.target,
                amount=size,
                levels=list(s.target_levels),
                reason=s.target_reason,
                pinned=s.pinned,
                **({"retries": retries} if retries else {}),
            )

    async def _retry_target(self, s: ManualSlice, label: str, now: datetime) -> bool:
        """One retry of a refused target, journaled; True when it may be sent now: the exchange
        position is the one the bot's fills make (no fill still on its way)."""
        trade = self.trade
        assert trade is not None
        client = self.bot.client
        s.target_tries += 1
        held: float | None = None
        mismatch: str | None
        try:
            held = await client.exchange_position()
        except ERRORS as error:
            mismatch = f"the position not read: {type(error).__name__}: {error}"
        else:
            mismatch = client.state.check_position(held)
        self._write(
            now,
            "retry",
            trade=trade.trade,
            label=label,
            slice=s.number,
            role="target",
            attempt=s.target_tries,
            tries=TARGET_TRIES,
            position=held,
            reason=f"the exchange refused it: {s.target_error}"
            + ("" if mismatch is None else f"; not sent yet: {mismatch}"),
        )
        if mismatch is None:
            return True
        self._target_failed(s, label, mismatch, now)
        return False

    def _target_failed(self, s: ManualSlice, label: str, error: str, now: datetime) -> None:
        """The target was refused (or could not be retried): the next loop asks again, until
        `TARGET_TRIES` retries; then the desk gives up, loudly, and the slice keeps its stop."""
        trade = self.trade
        assert trade is not None
        s.target_error_at, s.target_error = now, error
        if s.target_tries >= TARGET_TRIES:
            s.target_gave_up = True
            reason = (
                f"target not placed after {s.target_tries} retries: {error}: slice {s.number} "
                "keeps its stop, without a target until the owner moves it"
            )
        else:
            reason = (
                f"target not placed: {error}; retry {s.target_tries + 1} of {TARGET_TRIES} at "
                "the next loop"
            )
        self.dirty = True
        self._write(now, "error", trade=trade.trade, label=label, slice=s.number, reason=reason)

    async def _keep_stop(self, s: ManualSlice, now: datetime) -> None:
        """C7, every fill has its stop on the exchange (`stop_keeper.keep_stop`): a stop the
        exchange refused or dropped is asked again at once; still missing, the slice is closed
        at market (its target cancelled first, so the reduce-only close fits the position), and
        the journal says why."""
        trade = self.trade
        if trade is None or s.stop_closed is not None:
            return
        client = self.bot.client

        async def clear() -> None:
            await client.cancel_exit(client.state.target_label(s.label))  # the sibling first

        closed = await keep_stop(
            client,
            s.label,
            s.number,
            lambda action, **fields: self._write(now, action, **fields),
            clear,
            trade=trade.trade,
        )
        if closed is not None:
            trade.closes.add(closed)
            s.stop_closed = closed
            self.dirty = True

    async def _reread(self, now: datetime) -> None:
        """A 5-minute close: every unpinned target follows the bot's rules again; an order is
        moved only to the right side of the market."""
        trade = self.trade
        if trade is None:
            return
        last = self.bot.last_price
        client = self.bot.client
        for s in self.live():
            old = s.target
            if not self._plan_target(s, now) or old is None:
                continue
            assert s.target is not None
            if last is not None and rules.wrong_side("target", trade.direction, s.target, last):
                s.target = old
                continue
            size = self._open(s)
            label = client.state.target_label(s.label)
            self._write(
                now,
                "target",
                trade=trade.trade,
                label=label,
                slice=s.number,
                old=old,
                price=s.target,
                levels=list(s.target_levels),
                reason=f"re-read at the 5-minute close: {s.target_reason}",
            )
            order = client.state.exit_orders.get(label)
            # Only a resting target is moved here; one refused is placed at the new price by
            # its own retry (`_rest_target`), after the siblings' cancels.
            if size > EPSILON and order is not None and order.resting:
                try:
                    await client.rest_exit(label, {s.label: size}, s.target)
                except ERRORS as error:
                    self._write(
                        now,
                        "error",
                        trade=trade.trade,
                        label=label,
                        reason=f"target not moved: {error}",
                    )

    # --- what the exchange did --------------------------------------------------------------

    async def sync(self, now: datetime) -> None:
        """Fills journaled, the brackets kept (target at the fill, OCO), targets re-read at a
        5-minute close, the manual book's daily limit, and the trade's end once flat."""
        self._watch_auto(now)
        trade = self.trade
        if trade is None:
            return
        self._journal_fills(trade, now)
        client = self.bot.client
        state = client.state
        slices = [s for s in trade.slices.values() if self._entry(s) is not None]
        # OCO first: a filled stop or target cancels its sibling before any other reduce-only
        # order goes out. Deribit refuses a reduce-only order when those of the side add up to
        # more than the position (`invalid_reduce_only_order`), and a sibling still resting
        # counts against a position that has just shrunk.
        for s in slices:
            entry = self._entry(s)
            assert entry is not None
            label = state.target_label(s.label)
            order = state.exit_orders.get(label)
            stop_fired = entry.stop is not None and entry.stop.fired
            if (stop_fired or self._open(s) <= EPSILON) and order is not None and order.resting:
                why = "OCO: the stop filled" if stop_fired else "the slice is closed"
                self._write(
                    now, "cancel", trade=trade.trade, label=label, slice=s.number, reason=why
                )
                with contextlib.suppress(*ERRORS):
                    await client.cancel_exit(label)
        if trade.flattening is None:
            for s in slices:
                await self._keep_stop(s, now)  # C7: then every open slice's stop
            for s in slices:
                entry = self._entry(s)
                assert entry is not None
                stop_fired = entry.stop is not None and entry.stop.fired
                if self._open(s) > EPSILON and not stop_fired and s.stop_closed is None:
                    await self._rest_target(s, now)  # then the targets
        market = self.bot.market
        if market is not None and market.time != self.market_seen:
            self.market_seen = market.time
            await self._reread(now)
        await self._limit(now)
        if self.trade is not None and not self.live():
            self._journal_fills(self.trade, now)  # a close sent this loop (C7) filled at once
            await self._finish(now)

    async def _limit(self, now: datetime) -> None:
        """C13: the manual trades' day reached its drawdown: the open manual trade is closed."""
        trade = self.trade
        if trade is None or trade.flattening is not None or self.bot.trade is not None:
            return
        due = close_all_due(self.manual_state(now), now, self.bot.config)
        if due == MANUAL_DRAWDOWN:
            with contextlib.suppress(Refusal, *ERRORS):
                await self._flatten(due, now)

    def _ours(self, trade: ManualTrade, fill: Fill) -> str | None:
        """The fill's part in the manual trade: entry, stop, target or close; None: not its."""
        state = self.bot.client.state
        for s in trade.slices.values():
            if fill.label == s.label:
                return "entry"
            if fill.label == s.label + "-stop":
                return "stop"
            if fill.label == state.target_label(s.label):
                return "target"
        if fill.kind == "close" and (fill.label in trade.closes or self.bot.trade is None):
            return "close"  # flatten's, or the bot's close-all (C9, C11) of the manual trade
        return None

    def _journal_fills(self, trade: ManualTrade, now: datetime) -> None:
        for fill in self.bot.client.state.fills:
            if fill.trade_id in trade.fills_seen:
                continue
            kind = self._ours(trade, fill)
            if kind is None:
                continue
            trade.fills_seen.add(fill.trade_id)
            at = datetime.fromtimestamp(fill.timestamp_ms / 1000, UTC) if fill.timestamp_ms else now
            self.dirty = True
            self._write(
                now,
                "fill",
                trade=trade.trade,
                fill_time=at,
                label=fill.label,
                kind=kind,
                direction=fill.direction,
                amount=fill.amount,
                price=fill.price,
                trade_id=fill.trade_id,
                fee=fill.fee,
                fee_currency=fill.fee_currency,
                liquidity=fill.liquidity,
            )

    async def _finish(self, now: datetime) -> None:
        """Nothing pending, nothing open: every order left of it cancelled, the trade closed."""
        trade = self.trade
        assert trade is not None
        client = self.bot.client
        if abs(client.state.position) > EPSILON and self.bot.trade is None:
            return  # a fill not seen yet: the next tick
        if self._resting() and self.bot.trade is None:
            with contextlib.suppress(*ERRORS):
                await client.cancel_all()  # a stop or a target left over once flat
        filled = any(self._fill(s) for s in trade.slices.values())
        reason = trade.flattening or ("flat" if filled else "no slice filled")
        self._write(now, "closed", trade=trade.trade, reason=reason)
        self.trade = None
        self.dirty = True

    def _resting(self) -> bool:
        trade = self.trade
        if trade is None:
            return False
        state = self.bot.client.state
        for s in trade.slices.values():
            entry = state.entries.get(s.label)
            if entry is not None and (
                entry.state in OPEN_STATES or (entry.stop is not None and entry.stop.resting)
            ):
                return True
            order = state.exit_orders.get(state.target_label(s.label))
            if order is not None and order.resting:
                return True
        return False

    async def _drop_if_empty(self, now: datetime, reason: str) -> None:
        trade = self.trade
        if (
            trade is not None
            and not self.live()
            and not any(self._fill(s) for s in trade.slices.values())
        ):
            self._write(now, "closed", trade=trade.trade, reason=reason)
            self.trade = None

    # --- the auto switch --------------------------------------------------------------------

    def _auto_path(self) -> Any:
        return self.bot.journal.root / "manual" / self.bot.asset / AUTO_FILE

    def _read_auto(self) -> AutoMeta:
        try:
            raw = json.loads(self._auto_path().read_text())
            since = raw.get("since")
            return AutoMeta(
                raw.get("switch", "trading"),
                parse_time(since) if isinstance(since, str) else None,
                raw.get("by"),
            )
        except (OSError, ValueError, AttributeError):
            return AutoMeta()

    def _save_auto(self) -> None:
        auto = self.auto
        record = {
            "switch": auto.switch,
            "since": auto.since.isoformat() if auto.since else None,
            "by": auto.by,
        }
        try:
            atomic.write_text(self._auto_path(), json.dumps(record) + "\n")
        except OSError as error:
            log.warning("manual: auto switch not saved: %s", error)

    def _watch_auto(self, now: datetime) -> None:
        """A switch changed by `deploy.sh` or `adl-bot` (not by the monitor): since now."""
        switch: BotSwitch = self.bot.mode or "trading"
        if switch != self.auto.switch:
            self.auto = AutoMeta(switch, now, SWITCH_BY)
            self._save_auto()
            self.dirty = True

    # --- the journal and the state ----------------------------------------------------------

    def _write(self, now: datetime, action: str, **fields: Any) -> None:
        trade = self.trade
        direction = trade.direction if trade is not None else fields.get("side") or "buy"
        record = {"action": action, **fields, "context": self.context(now, direction)}
        self.bot.journal.write(now, EVENT, **record)

    def context(self, now: datetime, direction: str) -> dict[str, Any]:
        """The market as the bot reads it now (recorded only: a value it cannot read is left
        out): the last 5-minute and 30-second candles with EMA 9, SMA 20, VWAP and RSI, the
        walls and their ranges, the flow gate for `direction`, the bot's last decision."""
        bot = self.bot
        out: dict[str, Any] = {"last": self.last_price or bot.last_price}
        try:
            five = bot.stores.last_closed(FIVE_MIN, now)
            out["5m"] = {**bot.levels_5m, **_ohlc(five)}
        except Exception as error:  # recorded only
            log.warning("manual context: no 5 min (%s)", error)
        try:
            thirty = bot.stores.closed(THIRTY_S, now - CONTEXT_HISTORY, now)
            ind = indicator_set(thirty, bot.entry_settings.swing_fractal)
            levels = evidence.levels_5m(ind, now)
            out["30s"] = {**levels, **_ohlc(thirty[-1] if thirty else None)}
        except Exception as error:
            log.warning("manual context: no 30 s (%s)", error)
        try:
            walls = bot.stores.walls_at(now)
            if walls is not None:
                out["walls"] = {
                    "time": walls.time,
                    "spot": walls.spot,
                    "call_range": [walls.call_low, walls.call_high],
                    "put_range": [walls.put_low, walls.put_high],
                    "call_walls": [[w.low, w.high] for w in walls.call_walls],
                    "put_walls": [[w.low, w.high] for w in walls.put_walls],
                    "flip": walls.flip,
                    "regime": walls.regime,
                }
        except Exception as error:
            log.warning("manual context: no walls (%s)", error)
        try:
            side: entries.Direction = "sell" if direction == "sell" else "buy"
            gate = entries.flow_gate(bot.stores.flow_rows(now), side, now, bot.entry_settings)
            out["flow_gate"] = evidence.gate_fields(gate)
        except Exception as error:
            log.warning("manual context: no flow gate (%s)", error)
        out["bot_decision"] = self.last_decision
        out["bot_trade"] = None if bot.trade is None else bot.trade.trade
        return out

    def state(self, now: datetime) -> ManualStateData:
        """The desk as the monitor shows it (`ManualStateData`)."""
        bot = self.bot
        client = bot.client
        trade = self.trade
        config = bot.config
        reason = self.blocked()
        manual = self.manual_state(now)
        slice_usd = self._slice_amount(manual)
        if reason is None:
            decision = check_order(manual, Order(Intent.ENTRY, 1, slice_usd, True), now, config)
            if isinstance(decision, Refused):
                reason = f"{decision.rule}: {decision.detail}"
        limits = c13_limits(manual.b_btc, config) if manual.b_btc > 0 else None
        goal = manual_goal(manual.b_btc, config)  # +1 % of B, shown, not a lock
        book_refusal = None
        if limits is not None:
            if manual.manual_day_pnl_btc <= limits.daily_drawdown:
                book_refusal = "C13: the manual daily drawdown is reached: until 00:00 UTC"
            elif manual.manual_week_pnl_btc <= limits.weekly_drawdown:
                book_refusal = "C13: the manual weekly drawdown is reached: until Monday"
        last = self.last_price or bot.last_price
        auto = self.auto
        taken = self.takeover
        taken_trade = taken.trade()
        take_over_refusal = None if bot.trade is None or taken_trade else taken.refusal()
        return ManualStateData(
            asset=bot.asset,
            as_of=now,
            run=client.state.run,
            stale=False,
            enabled=reason is None,
            disabled_reason=reason,
            bot_trade_open=bot.trade is not None,
            last_price=last,
            slice_usd=slice_usd or None,
            max_slices=config.slices_per_trade,
            trade=(
                taken.position(last)
                if taken_trade is not None
                else None
                if trade is None
                else self._trade_data(trade, last)
            ),
            orders=(
                taken.orders()
                if taken_trade is not None
                else []
                if trade is None
                else self._orders(trade)
            ),
            book=ManualBookData(
                day_pnl_btc=manual.manual_day_pnl_btc,
                week_pnl_btc=manual.manual_week_pnl_btc,
                daily_drawdown_btc=None if limits is None else limits.daily_drawdown,
                weekly_drawdown_btc=None if limits is None else limits.weekly_drawdown,
                blocked=book_refusal is not None,
                reason=book_refusal,
                goal_btc=goal or None,
                goal_progress=(round(manual.manual_day_pnl_btc / goal, 4) if goal > 0 else None),
            ),
            auto=BotAutoData(
                on=(bot.mode or "trading") == "trading",
                switch=bot.mode or "trading",
                since=auto.since,
                by=auto.by,
            ),
            bot_orders=self._bot_orders(),
            taken_over=taken.data(),
            take_over_ready=bot.trade is not None and taken_trade is None and not take_over_refusal,
            take_over_refusal=take_over_refusal,
        )

    def _bot_orders(self) -> BotOrdersData | None:
        """The bot's own resting orders, for its lines on the monitor; None when they cannot be
        built (shown only: the manual desk's state still goes out)."""
        try:
            return bot_orders(self.bot)
        except Exception as error:
            log.warning("manual: the bot's orders not built: %s", error)
            return None

    def _trade_data(self, trade: ManualTrade, last: float | None) -> ManualTradeData:
        slices = [s for s in trade.slices.values() if self._fill(s)]
        legs = [(self._entry(s), s) for s in slices]
        filled = sum(e.filled for e, _ in legs if e is not None)
        open_ = sum(self._open(s) for s in slices)
        coins = sum((e.filled / (self._fill(s) or 1)) for e, s in legs if e is not None)
        average = filled / coins if coins > EPSILON else None
        pnl_btc = pnl_usd = None
        if average and last and open_ > EPSILON:
            sign = 1.0 if trade.direction == "buy" else -1.0
            opened = [(self._open(s), self._fill(s) or average) for s in slices]
            pnl_btc = round(sum(sign * u * (1 / f - 1 / last) for u, f in opened if u), 8)
            pnl_usd = round(pnl_btc * last, 2)
        return ManualTradeData(
            trade_id=str(trade.trade),
            side=trade.direction,
            opened_at=trade.opened_at,
            slices=sum(1 for s in slices if self._open(s) > EPSILON),
            filled=filled,
            open=open_,
            average_entry=None if average is None else round(average, 2),
            unrealized_pnl_btc=pnl_btc,
            unrealized_pnl_usd=pnl_usd,
        )

    def _orders(self, trade: ManualTrade) -> list[ManualOrderData]:
        state = self.bot.client.state
        exit_side: rules.Side = "sell" if trade.direction == "buy" else "buy"
        out: list[ManualOrderData] = []
        for s in self.live():
            entry = self._entry(s)
            pending = self._pending(s)
            size = self._open(s)
            if pending and entry is not None:
                out.append(
                    ManualOrderData(
                        label=s.label,
                        role="entry",
                        slice=s.number,
                        side=trade.direction,
                        type=s.kind,
                        price=s.price,
                        trigger_price=s.price if s.kind == "stop_limit" else None,
                        amount=s.amount,
                        filled=entry.filled,
                        status="resting" if entry.order_ids else "sending",
                        entry_label=s.label,
                        pinned=False,
                        levels=[],
                        reason=None,
                    )
                )
            stop = None if entry is None else entry.stop
            stop_status: Literal["planned", "sending", "resting"] = (
                "planned" if stop is None else "resting" if stop.resting else "sending"
            )
            out.append(
                ManualOrderData(
                    label=s.label + "-stop",
                    role="stop",
                    slice=s.number,
                    side=exit_side,
                    type="stop_market",
                    price=stop.trigger_price if stop else s.stop,
                    trigger_price=stop.trigger_price if stop else s.stop,
                    amount=size if size > EPSILON else s.amount,
                    filled=0.0 if stop is None else stop.filled,
                    status=stop_status,
                    entry_label=s.label,
                    pinned=False,
                    levels=[],
                    reason=f"{self.settings.stop_points:g} points against the entry",
                )
            )
            if s.target is not None:
                order = state.exit_orders.get(state.target_label(s.label))
                status: Literal["planned", "sending", "resting"] = (
                    "planned" if order is None else "resting" if order.resting else "sending"
                )
                out.append(
                    ManualOrderData(
                        label=state.target_label(s.label),
                        role="target",
                        slice=s.number,
                        side=exit_side,
                        type="limit",
                        price=order.price if order is not None and order.resting else s.target,
                        trigger_price=None,
                        amount=size if size > EPSILON else s.amount,
                        filled=0.0 if order is None else order.filled,
                        status=status,
                        entry_label=s.label,
                        pinned=s.pinned,
                        levels=list(s.target_levels),
                        reason=s.target_reason,
                    )
                )
        return out

    def write_state(self, now: datetime) -> None:
        """Rewrite the state file when it changed, and at least every `STATE_EVERY`."""
        if self.channel is None:
            return
        due = self.state_at is None or now - self.state_at >= STATE_EVERY
        if not (due or self.dirty):
            return
        try:
            data = self.state(now)
        except Exception as error:  # the state is shown only: never in the way of a trade
            log.warning("manual: state not built: %s", error)
            return
        self.dirty = False
        self.state_at = now
        try:
            self.channel.write_state(data)
            if due:
                self.channel.prune_results(now)
        except OSError as error:
            log.warning("manual: state not written: %s", error)

    # --- a restart --------------------------------------------------------------------------

    def restore(self, trade: ManualTrade) -> None:
        """The journal's open manual trade, after `resume` adopted its orders: a slice whose
        entry the exchange no longer lists and that never filled is gone."""
        for s in trade.slices.values():
            entry = self._entry(s)
            if entry is None or (not entry.order_ids and entry.filled <= EPSILON):
                s.cancelled = True
        self.trade = trade
        self.dirty = True


def _ohlc(candle: Any) -> dict[str, Any]:
    if candle is None:
        return {}
    return {
        "start": candle.start,
        "open": candle.open,
        "high": candle.high,
        "low": candle.low,
        "close": candle.close,
        "volume": candle.volume,
    }


def journaled(journal: BotJournal, now: datetime, days: int = RESUME_DAYS) -> ManualTrade | None:
    """The manual trade the journal opened and never closed (a restart), or None."""
    today = now.astimezone(UTC).date()
    trades: dict[int, ManualTrade] = {}
    for back in range(days, -1, -1):
        for record in journal.lines(today - timedelta(days=back)):
            if record.get("event") == EVENT:
                _read(trades, record)
    return max(trades.values(), key=lambda t: t.opened_at) if trades else None


def _read(trades: dict[int, ManualTrade], record: dict[str, Any]) -> None:
    number = record.get("trade")
    if not isinstance(number, int):
        return
    action = record.get("action")
    try:
        if action == "opened":
            direction: rules.Side = "sell" if record.get("direction") == "sell" else "buy"
            trades[number] = ManualTrade(
                number, str(record["run"]), direction, parse_time(record["time"])
            )
            return
        trade = trades.get(number)
        if trade is None:
            return
        if action == "closed":
            del trades[number]
        elif action == "order":
            n = int(record["slice"])
            trade.slices[n] = ManualSlice(
                n,
                str(record["label"]),
                record["kind"],
                float(record["price"]),
                float(record["limit"]),
                float(record["stop"]),
                float(record["amount"]),
                parse_time(record["time"]),
                record.get("target"),
                tuple(record.get("target_levels") or ()),
                record.get("target_reason"),
            )
        elif action == "move":
            _moved(trade, record)
        elif action == "target":
            for s in trade.slices.values():
                if record.get("label") == s.label + "-tp" and record.get("price") is not None:
                    s.target = float(record["price"])
        elif action == "fill":
            trade.fills_seen.add(str(record["trade_id"]))
        elif action == "flatten":
            if record.get("slice") is None:  # one slice closed at market (C7) is not the trade's
                trade.flattening = str(record.get("reason") or "flattened")
            if record.get("label"):
                trade.closes.add(str(record["label"]))
        elif action == "cancel" and record.get("slice") is not None:
            cancelled = trade.slices.get(int(record["slice"]))
            if cancelled is not None and record.get("label") == cancelled.label:
                cancelled.cancelled = True
    except (KeyError, TypeError, ValueError) as error:
        log.warning("manual: skipped a journal line it cannot read (%s)", error)


def _moved(trade: ManualTrade, record: dict[str, Any]) -> None:
    label, role, price = record.get("label"), record.get("role"), float(record["price"])
    for s in trade.slices.values():
        if role == "entry" and label == s.label:
            s.price = price
            s.stop = float(record.get("stop") or s.stop)
        elif role == "stop" and label == s.label + "-stop":
            s.stop = price
        elif role == "target" and label == s.label + "-tp":
            s.target, s.pinned = price, True


def adoption(trade: ManualTrade) -> Adoption:
    """The order client's `Adoption` of the journal's open manual trade (#269): its entries
    (labels `adl-<run>-m<trade>-<n>`) with their stops, its targets and its flatten closes."""
    entries_: list[tuple[str, EntryRequest]] = []
    exits_: list[tuple[str, tuple[tuple[str, float], ...]]] = []
    for n, s in sorted(trade.slices.items()):
        request = EntryRequest(
            trade=trade.trade,
            slice=n,
            direction=trade.direction,
            amount=s.amount,
            price=s.limit,
            stop_price=s.stop,
            trigger_price=s.price if s.kind == "stop_limit" else None,
            manual=True,
            market=s.kind == "market",
        )
        entries_.append((s.label, request))
        exits_.append((s.label + "-tp", ((s.label, s.amount),)))
    exits_ += [(label, ()) for label in sorted(trade.closes)]
    since = trade.opened_at - timedelta(minutes=1)
    return Adoption(tuple(entries_), tuple(exits_), int(since.timestamp() * 1000))


def merge(adoptions: Iterable[Adoption]) -> Adoption | None:
    """One `Adoption` of the bot's trade and the manual trade (either may be missing)."""
    parts = list(adoptions)
    if not parts:
        return None
    return Adoption(
        tuple(e for a in parts for e in a.entries),
        tuple(x for a in parts for x in a.exits),
        min(a.since_ms for a in parts),
        found=tuple(f for a in parts for f in a.found),  # #393: a found trade's parts
        aliases=tuple(x for a in parts for x in a.aliases),
    )
