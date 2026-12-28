"""The bot's own path after a takeover, journaled beside the owner's (PRD E9, decision item 6).

Shadow only: `BotPathShadow` holds the stores (read only) and the journal, never an order
client. The bot's loop calls `tick(now, trade, position, rules)` after its own work, with its
open trade, its `position` method (read only on a new close) and its exits' settings
(`Bot.exit_rules`); a failure here is logged and never reaches the bot. The rules are
`takeover_path.py` (the live exits' pure functions, unchanged); this file reads the market,
follows the taken-over trade and writes the lines, as `first_exit_edge_live.py` does.

Each **30 s close** (a few per tick: `budget.py`, #290): a trade the owner took over and not
followed yet starts its bot path from the position the bot held at the takeover
(`TakenOver.position`); every bot path followed takes the bar (its stops, its resting exits, X5,
and at a 5-minute close `on_close_5m`), the bot's own close-alls while the live trade is open
(never the owner's Flatten), and the bar's adverse extreme for both paths' figures. A bot path
whose live trade ended goes on alone until its own exits and stops close it. The work per close
is one taken-over trade's slices; the 5-minute levels are read once per 5-minute close, the walls
once per 30 s close, and only while a bot path is open.

**Journal lines** (`shadow: true`, `setup` "bot path after takeover", `trade` the string id
`T-<live>`, never the live trade's int, so the books never count them; `live_trade` names the
live trade; `state` carries the figures, `state.path` the comparison's, and what a restart takes
back):

| `event`         | when                                                                       |
|-----------------|----------------------------------------------------------------------------|
| `shadow entry`  | the bot path starts at the takeover: the slices held, the takeover's time, |
|                 | price and reason, and what it does not play (`not_played`)                 |
| `shadow update` | the stops reached break-even (`break_even`), the owner's trade closed      |
|                 | (`owner_closed`: the bot path goes on alone), or a restart took the bot    |
|                 | path back (`resumed`)                                                      |
| `shadow exit`   | `first exit`, `exit`, `stop`, `break-even`, `X5 signal`, `runner exit`,    |
|                 | `live close` (a close-all): the slices it closes, the would-be price, P&L  |
|                 | after fees; the last one `final`                                           |

**A restart** takes the bot path back from its last line (today's or yesterday's, read once when
the taken-over trade is seen again) and writes a `shadow update` with `resumed`. A trade taken
over before a restart with no bot-path line yet starts its bot path from the position the
restart rebuilt (#393: the slices with the stops the `takeover` line shows, when nothing filled
since); with fills since, that position is not known any more, and a path from the owner's stops
would not be the bot's: no bot path (a warning).
"""

import logging
from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any, Protocol

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.bot.takeover import owners_close
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, indicator_set
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow import takeover_path as tp
from agentic_daytrade_lab.shadow.budget import CloseBudget
from agentic_daytrade_lab.shadow.first_exit_edge import Side
from agentic_daytrade_lab.shadow.takeover_path import BotPath, Taken
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build

log = logging.getLogger(__name__)

ENTRY = "shadow entry"
UPDATE = "shadow update"
EXIT = "shadow exit"
EVENTS = {fe.UPDATE: UPDATE, fe.EXIT: EXIT}
HISTORY = timedelta(days=2)

PositionSource = Callable[[], exits.Position | None]


class LiveTrade(Protocol):
    """What the shadow reads of the bot's open trade (`bot.trader.OpenTrade`)."""

    trade: int
    build: Build
    closes: dict[str, str]

    @property
    def taken_over(self) -> Taken | None: ...

    @property
    def side(self) -> Side: ...


class BotPathShadow:
    """The bot path of one asset's taken-over trades: stores and a journal in, lines out."""

    def __init__(
        self,
        stores: Stores,
        journal: BotJournal,
        *,
        enabled: bool = True,
        swing_fractal: int = SWING_FRACTAL,
    ) -> None:
        self.stores = stores
        self.journal = journal
        self.enabled = enabled
        self.swing_fractal = swing_fractal
        self.last_30s: datetime | None = None
        self.budget = CloseBudget()
        self.followed: dict[int, BotPath] = {}
        self.alive: set[int] = set()
        """The followed bot paths whose live trade is still open."""
        self.live: dict[int, LiveTrade] = {}
        """Each followed bot path's live trade, kept after the bot drops it: a close-all (C3,
        C9, C11) may close it and end it in one tick, before the next 30 s close is read."""
        self.checked: int | None = None
        """The last taken-over trade the shadow decided on (followed or not)."""
        self.recent: deque[Candle] = deque(maxlen=3)
        self._market: exits.Market5m | None = None

    # --- the clock -------------------------------------------------------------------------------

    def tick(
        self,
        now: datetime,
        trade: LiveTrade | None,
        position: PositionSource,
        rules: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
    ) -> None:
        """Every 30 s close written since the last one; never raises."""
        try:
            self._tick(now, trade, position, rules)
        except Exception:
            log.exception("bot path shadow: tick failed; the next one reads again")

    def _tick(
        self,
        now: datetime,
        trade: LiveTrade | None,
        position: PositionSource,
        rules: exits.ExitSettings,
    ) -> None:
        if not self.enabled:
            return
        taken = trade is not None and trade.taken_over is not None
        if not taken and not self.followed:
            self.last_30s = None  # nothing to follow: no read at all
            return
        if self.last_30s is None:
            fresh = trade.taken_over if trade is not None else None
            if fresh is not None and fresh.position is not None:
                # taken over in this process: from the bar the takeover fell in (it reads no fill)
                self.last_30s = bucket_start(fresh.at, THIRTY_S)
            else:
                last = self.stores.last_closed(THIRTY_S, now)
                self.last_30s = last.end if last else bucket_start(now, THIRTY_S)
        if now < self.last_30s + THIRTY_S:
            return
        found = self.stores.closed(THIRTY_S, self.last_30s, now)[: self.budget.max_closes]
        held = position() if found and taken else None
        self.budget.run(found, lambda candle: self.on_close(candle, trade, held, rules))

    def on_close(
        self,
        candle: Candle,
        trade: LiveTrade | None,
        owner: exits.Position | None,
        rules: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
    ) -> None:
        """One 30 s close with the live trade (and the owner's position) after that close."""
        self.last_30s = candle.end
        self.recent.append(candle)
        if (
            trade is not None
            and trade.taken_over is not None
            and trade.trade not in self.followed
            and trade.trade != self.checked
        ):
            self.checked = trade.trade
            self._follow(trade, candle)
        if not self.followed:
            return
        if candle.end == bucket_start(candle.end, FIVE_MIN) or self._market is None:
            self._market = self._read_market(candle.end)
        walls = self.stores.walls_at(candle.end)
        for number, f in list(self.followed.items()):
            alive = trade is not None and trade.trade == number
            lines: list[fe.Line] = []
            if not alive and number in self.alive:
                self.alive.discard(number)
                f.owner_done = True
                lines.append(
                    (
                        fe.UPDATE,
                        {
                            "owner_closed": True,
                            "reason": (
                                f"the owner's trade {number} is closed: the bot path goes on "
                                "alone until its own exits and stops close it"
                            ),
                        },
                    )
                )
            fresh = candle.start >= f.since
            if fresh:
                f.track(candle, owner if alive else None)
            ranges = exits.wall_ranges(walls, f.side) if walls is not None else None
            lines += f.bar(candle, self._market, ranges, tuple(self.recent), rules, fills=fresh)
            live_trade = self.live.get(number)
            if live_trade is not None and not f.done:
                bots = {k: v for k, v in live_trade.closes.items() if not owners_close(v)}
                lines += f.live_closes(bots, {}, candle, rules)
            for event, fields in lines:
                self._write(candle.end, EVENTS[event], f, **fields)
            if f.done:
                del self.followed[number]
                self.alive.discard(number)
                self.live.pop(number, None)

    # --- following the taken-over trade ----------------------------------------------------------

    def _follow(self, trade: LiveTrade, candle: Candle) -> None:
        """Start (or take back) the bot path of the taken-over `trade`."""
        number = trade.trade
        taken = trade.taken_over
        assert taken is not None
        last = self._last_line(number, candle.end)
        if last is not None and last.get("final"):
            return  # this bot path already ended
        if last is not None:
            try:
                f = tp.restore(last)
            except (KeyError, TypeError, ValueError) as error:
                log.warning("bot path shadow: cannot take back T-%s (%s)", number, error)
                return
            f.closes_seen = set(trade.closes)
            self._take(f, trade)
            self._write(
                candle.end,
                UPDATE,
                f,
                resumed=True,
                reason=f"a restart: the bot path of trade {number} takes back its last state",
            )
            return
        held = taken.position
        if held is None or not held.open_slices:
            log.warning(
                "bot path shadow: trade %s was taken over with no position the shadow knows "
                "(a restart before its first line): no bot path",
                number,
            )
            return
        f = tp.start(number, trade.side, trade.build.decided_at, taken, held)
        f.closes_seen = set(trade.closes)
        self._take(f, trade)
        price = "an unknown price" if taken.price is None else f"{taken.price:,.1f}"
        self._write(
            taken.at,
            ENTRY,
            f,
            price=taken.price,
            stop=f.initial_stop,
            taken_over_at=taken.at,
            takeover_reason=taken.reason,
            not_played=list(tp.NOT_PLAYED),
            reason=(
                f"the owner took trade {number} over at {price} ({taken.reason}): the shadow "
                f"manages its {len(held.open_slices)} open slices as the bot would have, by "
                "today's exit rules (never an order)"
            ),
        )

    def _take(self, f: BotPath, trade: LiveTrade) -> None:
        self.followed[trade.trade] = f
        self.live[trade.trade] = trade
        if not f.owner_done:
            self.alive.add(trade.trade)

    def _last_line(self, number: int, now: datetime) -> Mapping[str, Any] | None:
        """This trade's last bot-path line, today's or yesterday's: read once per trade."""
        wanted = f"{tp.PREFIX}{number}"
        found: Mapping[str, Any] | None = None
        day = now.date()
        for on in (day - timedelta(days=1), day):
            for record in self.journal.lines(on):
                if (
                    record.get("shadow") is True
                    and record.get("id") == wanted
                    and record.get("setup") == tp.SETUP
                ):
                    found = record
        return found

    # --- reading ----------------------------------------------------------------------------------

    def _read_market(self, now: datetime) -> exits.Market5m | None:
        try:
            history = self.stores.closed(FIVE_MIN, now - HISTORY, now)
            if not history:
                return None
            return exits.market_5m(indicator_set(history, self.swing_fractal), now)
        except ValueError as error:  # too little history for the levels yet
            log.debug("bot path shadow: no 5-minute levels at %s (%s)", now, error)
            return None

    # --- writing ----------------------------------------------------------------------------------

    def _write(self, at: datetime, event: str, f: BotPath, **fields: Any) -> None:
        self.journal.write(
            at,
            event,
            shadow=True,
            trade=f.id,
            id=f.id,
            setup=tp.SETUP,
            live_trade=f.number,
            side="buy" if f.side == "long" else "sell",
            state=f.state(),
            **fields,
        )
