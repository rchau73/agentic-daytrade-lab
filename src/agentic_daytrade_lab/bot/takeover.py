"""Taking over a bot trade (PRD E9 "Taking over a bot trade", C13; decision 2026-12-28).

`docs/product/decisions/2026-12-28-take-over-a-bot-trade.md`. While Auto is off, the owner may
take the open bot trade over from the monitor (`POST /api/bot/take-over`, a `takeover` command on
the manual channel, executed here by the bot on its tick: one writer). From then on:

- **The bot no longer manages it.** `Bot._managed` (`bot/trader.py`) is the one gate: it is None
  for a taken-over trade, so no exit is placed, moved or taken, no stop is moved, no slice,
  pullback slice, breakout add or re-entry is placed, and no playbook close (the continuation)
  closes it. At the takeover its working entries are cancelled. What still runs is what keeps
  the account safe and the book honest: its fills are journaled, C7 keeps every open slice's
  stop on the exchange (`stop_keeper.keep_stop`), the constitution's close-all (C3, C9, C11) and
  the kill switch still close it, and the trade ends, `trade closed`, once it is flat.
- **The owner manages it with the manual desk's actions** (`ManualDesk.execute` routes them
  here): drag a stop (every stop of the trade at that price moves together: the chart draws them
  as one line) or a target, cancel a target, Flatten. A stop moves but is never cancelled (C7),
  never to the wrong side of the market, and never further than the bot's drawdown left (C2, as
  a manual stop: the trade is in the bot's book).
- **Auto back on does not return it**, and the bot opens no new trade while it is open (one
  trade at a time: `Bot.trade` stays set until it closes).
- **The book:** it stays the bot's trade, its P&L in the bot's book and in C3-C5. Its lines are
  `takeover` lines, never `manual` ones, so the manual book (C13, `mode_ledger.py`) never sees
  it. The `trade closed` line carries `taken_over_at` and `taken_over_price`.
- **The reason** (decision item 6): the takeover needs one from the pick list
  (`TakeoverReason`), with optional free text; each later change may be followed by an optional
  one (`reason` command), journaled with the market. A reason never holds an action back.
- **A restart** reads the takeover back from the journal (`JournaledTrade.taken_over`).

Every line is written BEFORE its order is sent (intent first), with the market as the bot reads
it (`ManualDesk.context`).
"""

import contextlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, get_args

from agentic_daytrade_lab.bot import journal as bj
from agentic_daytrade_lab.bot.bot_orders import bot_orders
from agentic_daytrade_lab.bot.journal import parse_time
from agentic_daytrade_lab.execution.client import ConnectionLost, DeribitError, TradingHalted
from agentic_daytrade_lab.execution.state import OPEN_STATES
from agentic_daytrade_lab.monitor.schema import (
    TAKEOVER_NOTE_MAX,
    ManualOrderData,
    ManualTradeData,
    TakenOverData,
    TakeoverReason,
)
from agentic_daytrade_lab.trading import entries, exits
from agentic_daytrade_lab.trading import manual as rules
from agentic_daytrade_lab.trading.constitution import Leg, drawdown_room, held_loss

if TYPE_CHECKING:
    from agentic_daytrade_lab.bot.manual import ManualDesk
    from agentic_daytrade_lab.bot.manual_channel import ManualCommand
    from agentic_daytrade_lab.bot.trader import Bot, OpenTrade

log = logging.getLogger(__name__)

EVENT = bj.TAKEOVER
EPSILON = 1e-9
TICK = 0.5
"""BTC-PERPETUAL's price step: stops within half of it are one line, moved together."""
ERRORS = (ConnectionLost, TradingHalted, DeribitError, TimeoutError, ValueError)
REASONS: tuple[str, ...] = get_args(TakeoverReason)
STOP_SUFFIX = bj.STOP_SUFFIX
CONSEQUENCE = (
    "The bot stops managing trade #{trade}: no stop moves, exits, slices or re-entries. You "
    "manage it as a manual trade. It stays in the bot's book, marked taken over."
)
"""The confirmation's words (the page shows the same)."""


class Refusal(Exception):
    """A desk command a rule or the market refuses: the text is the reason shown. The manual
    desk's and the takeover's commands share it (`bot/manual.py`)."""


@dataclass(frozen=True)
class TakenOver:
    """The owner's takeover of a bot trade: when, at what last price, why, by whom."""

    at: datetime
    price: float | None
    reason: str
    note: str | None
    by: str
    position: exits.Position | None = field(default=None, compare=False)
    """The trade as the bot's exits held it at the takeover, before any change of the owner's:
    where the bot-path shadow starts (`shadow/takeover_path_live.py`). After a restart it is
    rebuilt from the exchange and the `takeover` line's stops when nothing filled since
    (`Bot._takeover_position`, #393); else None."""

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> "TakenOver":
        """From its journal line (`takeover` `taken over`): what a restart reads back."""
        price = record.get("price")
        note = record.get("note")
        return cls(
            at=parse_time(str(record["time"])),
            price=float(price) if isinstance(price, (int, float)) else None,
            reason=str(record.get("reason") or "other"),
            note=str(note) if note else None,
            by=str(record.get("by") or "monitor"),
        )


OWNER_CLOSE = "(taken over)"
"""Ends the reason of the owner's Flatten in `OpenTrade.closes`: the bot-path shadow, which follows
the bot's own close-alls (C3, C9, C11), leaves the owner's out (`owners_close`)."""


def owners_close(reason: str) -> bool:
    """A close of the taken-over trade the owner made (Flatten), not the bot's rules."""
    return reason.endswith(OWNER_CLOSE)


def clean_note(note: str | None) -> str | None:
    """The free text as journaled: trimmed, at most `TAKEOVER_NOTE_MAX` characters, None empty."""
    text = (note or "").strip()
    return text[:TAKEOVER_NOTE_MAX] or None


class Takeover:
    """The owner's side of a taken-over bot trade, on the manual desk (see the module)."""

    def __init__(self, desk: "ManualDesk") -> None:
        self.desk = desk

    @property
    def bot(self) -> "Bot":
        return self.desk.bot

    def trade(self) -> "OpenTrade | None":
        """The open bot trade when the owner took it over, else None."""
        trade = self.bot.trade
        return trade if trade is not None and trade.taken_over is not None else None

    # --- may the owner take over now? -------------------------------------------------------

    def refusal(self) -> str | None:
        """Why the open bot trade cannot be taken over now, or None when it can."""
        bot = self.bot
        trade = bot.trade
        if trade is None:
            return "refused: no bot trade is open"
        if trade.taken_over is not None:
            return f"refused: trade {trade.trade} is already taken over"
        if bot.mode is None:
            return "refused: Auto is on: turn it off first (the bot manages its trade while on)"
        if bot.mode == "flatten":
            return "refused: the kill switch (C11) is closing the trade"
        if not bot.client.ready.is_set():
            return "refused: the order client is not connected"
        if sum(s.size for s in bot._slices()) <= EPSILON:
            return f"refused: trade {trade.trade} has no open position"
        return None

    # --- the commands -----------------------------------------------------------------------

    async def take_over(self, command: "ManualCommand", now: datetime) -> str:
        """The open bot trade becomes the owner's: journaled first (the time, the last price,
        the reason, the trade's orders, the market), then its working entries cancelled."""
        why = self.refusal()
        if why is not None:
            raise Refusal(why)
        if command.reason not in REASONS:
            raise Refusal(f"refused: a takeover needs its reason, one of: {', '.join(REASONS)}")
        trade = self.bot.trade
        assert trade is not None
        try:
            last: float | None = await self.desk._last()
        except Refusal:
            last = None  # no price read: journaled as unknown, never invented
        note = clean_note(command.note)
        orders = [
            o.model_dump(mode="json")
            for o in bot_orders(self.bot).orders
            if o.trade_id == str(trade.trade)
        ]
        self._write(
            now,
            trade,
            bj.TAKEN_OVER,
            price=last,
            reason=command.reason,
            note=note,
            by=command.by,
            orders=orders,
            open=sum(s.size for s in self.bot._slices()),
            steps_taken=trade.meta.steps_taken,
            consequence=CONSEQUENCE.format(trade=trade.trade),
        )
        held = self.bot.position()
        trade.taken_over = TakenOver(now, last, str(command.reason), note, command.by, held)
        await self._stop_working(trade, now)
        self.desk.dirty = True
        return str(trade.trade)

    async def _stop_working(self, trade: "OpenTrade", now: datetime) -> None:
        """No new slice: the build ended, every entry of the trade still working cancelled (its
        filled part keeps its stop), the re-entry and pullback arms dropped."""
        bot = self.bot
        if trade.build.ended is None:
            await bot._end_build("taken over by the owner: the bot places no new slice", now)
        state = bot.client.state
        for (number_trade, number), label in sorted(bot.entry_orders.labels.items()):
            entry = state.entries.get(label)
            if number_trade != trade.trade or entry is None:
                continue
            if entry.state not in OPEN_STATES or entry.cancel_requested:
                continue
            bot._entry_event(
                trade,
                now,
                entries.CANCELLED,
                f"slice {number} cancelled: taken over by the owner, the bot places no new slice",
                number,
                label=label,
            )
            try:
                await bot.client.cancel_entry(label)
            except ERRORS as error:
                bot.journal.write(
                    now, bj.ERROR, trade=trade.trade, reason=f"takeover: {label}: {error}"
                )
        trade.pb_arm = None
        trade.pb_label = None
        trade.re_watch = None
        trade.add_label = None
        trade.intra_seed = None
        trade.re_timers.clear()

    def owns(self, label: str | None) -> bool:
        """`label` is a stop or a target of the taken-over trade."""
        trade = self.trade()
        if trade is None or not label:
            return False
        return label.removesuffix(STOP_SUFFIX) in self._entry_labels(trade) or (
            label in self.bot._my_resting_exits(trade)
            or (
                label in self.bot.client.state.exit_orders
                and label.startswith(self._exit_prefix(trade))
            )
        )

    async def move(self, command: "ManualCommand", now: datetime) -> str:
        """Drag a stop (all the trade's stops at that price) or a target to `command.price`."""
        trade = self.trade()
        assert trade is not None
        label = command.order or ""
        if command.price is None or command.price <= 0:
            raise Refusal("refused: a move needs a price")
        price = rules.on_tick(command.price, self.desk.settings.tick)
        last = await self.desk._last()
        if label.endswith(STOP_SUFFIX):
            return await self._move_stop(trade, label, price, last, command, now)
        return await self._move_target(trade, label, price, last, command, now)

    async def _move_stop(
        self,
        trade: "OpenTrade",
        label: str,
        price: float,
        last: float,
        command: "ManualCommand",
        now: datetime,
    ) -> str:
        if rules.wrong_side("stop", trade.direction, price, last):
            raise Refusal(rules.wrong_side_reason("stop", trade.direction, price, last))
        stops = self._stops(trade)
        at = stops.get(label.removesuffix(STOP_SUFFIX))
        if at is None:
            raise Refusal(f"refused: {label} is not on the exchange (filled, or being placed)")
        group = sorted(e for e, p in stops.items() if abs(p - at) <= TICK / 2)
        bot = self.bot
        state = bot.account_state(now)
        held = [
            (Leg(s.size, s.fill_price), price if s.label in group else s.stop)
            for s in bot._open_slices()
        ]
        now_held = [(Leg(s.size, s.fill_price), s.stop) for s in bot._open_slices()]
        needs = held_loss(held, bot.config, bot.taker_fee)
        room = drawdown_room(state, bot.config)
        if needs > room + EPSILON and needs > held_loss(now_held, bot.config, bot.taker_fee):
            raise Refusal(
                f"C2: the stop at {price:g} would need {needs:.8f} BTC of the bot's drawdown "
                f"left, {room:.8f} BTC"
            )
        self._write(
            now,
            trade,
            "move",
            role="stop",
            label=label,
            labels=[g + STOP_SUFFIX for g in group],
            old=at,
            price=price,
            last=last,
            by=command.by,
        )
        for entry_label in group:
            await bot.client.move_stop(entry_label, price)
        return label

    async def _move_target(
        self,
        trade: "OpenTrade",
        label: str,
        price: float,
        last: float,
        command: "ManualCommand",
        now: datetime,
    ) -> str:
        client = self.bot.client
        order = client.state.exit_orders.get(label)
        if order is None or not order.resting or label not in self.bot._my_resting_exits(trade):
            raise Refusal(f"refused: {label} is not a resting target of trade {trade.trade}")
        if rules.wrong_side("target", trade.direction, price, last):
            raise Refusal(rules.wrong_side_reason("target", trade.direction, price, last))
        allocations = {
            str(name): float(amount)
            for name, amount in client.state.exit_plans.get(label, [])
            if float(amount) > EPSILON
        }
        if not allocations:
            raise Refusal(f"refused: {label} has nothing left to close")
        self._write(
            now,
            trade,
            "move",
            role="target",
            label=label,
            step=trade.exit_steps.get(label),
            old=order.price,
            price=price,
            amount=sum(allocations.values()),
            levels=list(trade.exit_levels.get(label, ())),
            last=last,
            by=command.by,
        )
        await client.rest_exit(label, allocations, price)
        return label

    async def cancel(self, command: "ManualCommand", now: datetime) -> str:
        """Cancel a target; a stop is never cancelled (C7): Flatten closes the trade."""
        trade = self.trade()
        assert trade is not None
        label = command.order or ""
        if label.endswith(STOP_SUFFIX):
            raise Refusal("refused: a stop is never cancelled (C7): flatten closes the trade")
        order = self.bot.client.state.exit_orders.get(label)
        if order is None or not order.resting or label not in self.bot._my_resting_exits(trade):
            raise Refusal(f"refused: {label} is not a resting target of trade {trade.trade}")
        self._write(
            now,
            trade,
            "cancel",
            role="target",
            label=label,
            step=trade.exit_steps.get(label),
            price=order.price,
            amount=order.remaining,
            levels=list(trade.exit_levels.get(label, ())),
            by=command.by,
        )
        await self.bot.client.cancel_exit(label)
        return label

    async def flatten(self, command: "ManualCommand", now: datetime) -> str | None:
        """Close the taken-over trade at market, every order of it cancelled (the bot's own
        close: its fills and its `trade closed` stay in the bot's book)."""
        trade = self.trade()
        assert trade is not None
        reason = f"flattened by the {command.by} {OWNER_CLOSE}"
        self._write(now, trade, "flatten", reason=reason, by=command.by)
        state = self.bot.client.state
        label = state.close_label(len(state.closes) + 1)
        await self.bot._close_trade(reason, reason, bj.CLOSE, now)
        return label

    def reason(self, command: "ManualCommand", now: datetime) -> str:
        """The optional reason for a change just made (journaled after it, never before)."""
        trade = self.trade()
        if trade is None:
            raise Refusal("refused: no taken-over trade")
        if command.reason not in REASONS:
            raise Refusal(f"refused: a reason is one of: {', '.join(REASONS)}")
        self._write(
            now,
            trade,
            "reason",
            change=command.change,
            label=command.order,
            reason=command.reason,
            note=clean_note(command.note),
            by=command.by,
        )
        return str(trade.trade)

    # --- the journal ------------------------------------------------------------------------

    def _write(self, now: datetime, trade: "OpenTrade", action: str, **fields: Any) -> None:
        self.bot.journal.write(
            now,
            EVENT,
            action=action,
            trade=trade.trade,
            run=trade.run,
            **fields,
            context=self.desk.context(now, trade.direction),
        )

    # --- what the monitor shows -------------------------------------------------------------

    def data(self) -> TakenOverData | None:
        trade = self.trade()
        if trade is None or trade.taken_over is None:
            return None
        taken = trade.taken_over
        reason: TakeoverReason = (
            taken.reason if taken.reason in REASONS else "other"  # type: ignore[assignment]
        )
        return TakenOverData(
            trade_id=str(trade.trade),
            at=taken.at,
            price=taken.price,
            reason=reason,
            note=taken.note,
            by=taken.by,
        )

    def position(self, last: float | None) -> ManualTradeData | None:
        """The taken-over trade as the desk's position: its filled slices, open USD, average
        entry and floating P&L at `last`."""
        trade = self.trade()
        if trade is None:
            return None
        slices = self.bot._slices()
        filled = sum(s.filled for s in slices)
        open_ = sum(s.size for s in slices)
        average = exits.Position(trade.side, tuple(slices)).average_entry if slices else None
        pnl_btc = pnl_usd = None
        if last and open_ > EPSILON:
            sign = 1.0 if trade.direction == "buy" else -1.0
            pnl_btc = round(
                sum(sign * s.size * (1 / s.fill_price - 1 / last) for s in slices if s.size), 8
            )
            pnl_usd = round(pnl_btc * last, 2)
        return ManualTradeData(
            trade_id=str(trade.trade),
            side=trade.direction,
            opened_at=trade.build.decided_at,
            slices=sum(1 for s in slices if s.size > EPSILON),
            filled=filled,
            open=open_,
            average_entry=None if average is None else round(average, 2),
            unrealized_pnl_btc=pnl_btc,
            unrealized_pnl_usd=pnl_usd,
        )

    def orders(self) -> list[ManualOrderData]:
        """Its resting orders as the desk's lines: one stop per price (the stops there move
        together), and each exit step's resting target (an X cancels it)."""
        trade = self.trade()
        if trade is None:
            return []
        state = self.bot.client.state
        exit_side: rules.Side = "sell" if trade.direction == "buy" else "buy"
        out: list[ManualOrderData] = []
        groups: dict[float, list[str]] = {}
        stops = self._stops(trade)
        for label, price in stops.items():
            near = next((p for p in groups if abs(p - price) <= TICK / 2), price)
            groups.setdefault(near, []).append(label)
        for price, labels in sorted(groups.items()):
            first = sorted(labels, key=self._slice_number)[0]
            entries_ = [state.entries[x] for x in labels]
            amount = sum(e.stop.amount - e.stop.filled for e in entries_ if e.stop is not None)
            resting = all(e.stop is not None and e.stop.resting for e in entries_)
            out.append(
                ManualOrderData(
                    label=first + STOP_SUFFIX,
                    role="stop",
                    slice=self._slice_number(first),
                    side=exit_side,
                    type="stop_market",
                    price=price,
                    trigger_price=price,
                    amount=amount,
                    filled=0.0,
                    status="resting" if resting else "sending",
                    entry_label=first,
                    pinned=False,
                    levels=[],
                    reason=f"the bot's stop for {len(labels)} of its slices: they move together",
                )
            )
        for label in sorted(self.bot._my_resting_exits(trade)):
            order = state.exit_orders[label]
            if order.remaining <= EPSILON or order.cancel_sent:
                continue
            step = trade.exit_steps.get(label)
            out.append(
                ManualOrderData(
                    label=label,
                    role="target",
                    slice=step if step is not None else 0,
                    side=exit_side,
                    type="limit",
                    price=order.price,
                    trigger_price=None,
                    amount=order.remaining,
                    filled=order.filled,
                    status="resting" if order.resting else "sending",
                    entry_label=label,
                    pinned=False,
                    levels=list(trade.exit_levels.get(label, ())),
                    reason=trade.exit_reasons.get(label),
                )
            )
        return out

    # --- the trade's orders -----------------------------------------------------------------

    def _entry_labels(self, trade: "OpenTrade") -> set[str]:
        return {lab for (t, _), lab in self.bot.entry_orders.labels.items() if t == trade.trade}

    def _slice_number(self, label: str) -> int:
        tail = label.rsplit("-", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    def _exit_prefix(self, trade: "OpenTrade") -> str:
        return self.bot.client.state.exit_label(trade.trade, 0)[:-1]

    def _stops(self, trade: "OpenTrade") -> dict[str, float]:
        """Each slice's protective stop resting (or being placed) for what is open: entry label
        -> its trigger price."""
        state = self.bot.client.state
        out: dict[str, float] = {}
        for label in self._entry_labels(trade):
            entry = state.entries.get(label)
            stop = None if entry is None else entry.stop
            if stop is None or stop.fired or stop.refused or stop.cancel_sent:
                continue
            if not (stop.resting or stop.state == "placing"):
                continue
            if stop.amount - stop.filled <= EPSILON:
                continue
            trigger = stop.exchange_trigger
            out[label] = float(stop.trigger_price if trigger is None else trigger)
        return out


def journaled_takeover(record: dict[str, Any] | None) -> TakenOver | None:
    """A restart's takeover from the journal (`JournaledTrade.taken_over`), or None. An
    unreadable line is a takeover all the same (the bot must not manage the trade again)."""
    if record is None:
        return None
    try:
        return TakenOver.from_record(record)
    except (KeyError, TypeError, ValueError) as error:
        log.warning("takeover: its journal line unreadable (%s): taken over all the same", error)
        with contextlib.suppress(KeyError, TypeError, ValueError):
            return TakenOver(parse_time(str(record["time"])), None, "other", None, "monitor")
        return TakenOver(datetime.fromtimestamp(0, UTC), None, "other", None, "monitor")
