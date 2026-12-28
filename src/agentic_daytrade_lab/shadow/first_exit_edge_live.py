"""The range edge as the first target for pullback entries, journaled beside the live trade.

Shadow only (E4 §6, PRD v3.43, decision 2026-12-28): `EdgeExitShadow` holds the stores (read
only) and the journal, never an order client. The bot's loop calls
`tick(now, trade, position, rules)` after its own work, with its open trade, its `position`
method (read only on a new close) and its exits' settings (`Bot.exit_rules`, the quoted taker
fee included); a failure here is logged and never reaches the bot. The rules are
`first_exit_edge.py` (the live exits' pure functions with `first_exit_target="edge"`); this file
reads the market, follows the live trades and writes the lines, as `flow_exits_live.py` does.

Each **30 s close** (a few per tick: `budget.py`, #290): every shadow followed takes the bar
(its stops, its resting exits, X5, and at a 5-minute close `on_close_5m`), the live trade's new
fills and close-alls, and its first exit is planned again (a line when it moved). A shadow whose
live trade ended goes on alone until its own exits and stops close it. The work per close is the
open shadows' slices: one or two shadows at most, a handful of slices; the 5-minute levels are
read once per 5-minute close, the walls once per 30 s close, while a shadow is open.

**Journal lines** (`shadow: true`, `setup` "edge first exit", `trade` the string id `E-<live>`,
never the live trade's int, so the books never count them; `live_trade` names the live trade;
`state` carries the shadow's figures and what a restart takes back):

| `event`         | when                                                                       |
|-----------------|----------------------------------------------------------------------------|
| `shadow entry`  | the shadow starts following a continuation-pullback trade (its slices)     |
| `shadow update` | a live slice joined or was left out, the first exit moved (`first_exit`    |
|                 | beside `live_first_exit`), the stops reached break-even (`break_even`), or |
|                 | a restart took the shadow back (`resumed`)                                 |
| `shadow exit`   | `first exit`, `exit`, `stop`, `break-even`, `X5 signal`, `runner exit`,    |
|                 | `live close`: the slices it closes, the would-be price, P&L after fees;    |
|                 | the last one `final` with the result net of every fee, the entries' too    |

**A restart** takes the shadow back from its last line (today's or yesterday's, read once when
the live trade is taken over) and writes a `shadow update` with `resumed`. With no line (the
shadow was off, or the trade began before it), a trade the live exits already touched starts from
the live position as it stands, its `shadow entry` marked `resumed`: its past is the live's.
"""

import logging
from collections import deque
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from typing import Any, Protocol

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, indicator_set
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.budget import CloseBudget
from agentic_daytrade_lab.shadow.first_exit_edge import (
    DEFAULT_EDGE_SHADOW,
    EdgeShadow,
    EdgeShadowSettings,
    Side,
)
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build

log = logging.getLogger(__name__)

ENTRY = "shadow entry"
UPDATE = "shadow update"
EXIT = "shadow exit"
EVENTS = {fe.UPDATE: UPDATE, fe.EXIT: EXIT}
HISTORY = timedelta(days=2)

PositionSource = Callable[[], exits.Position | None]
"""The bot's open position as the exits see it (`Bot.position`)."""


class LiveTrade(Protocol):
    """What the shadow reads of the bot's open trade (`bot.trader.OpenTrade`)."""

    trade: int
    build: Build
    closes: dict[str, str]
    stop_closed: dict[str, str]

    @property
    def side(self) -> Side: ...


class EdgeExitShadow:
    """The edge-first-exit shadow of one asset's live trades: stores and a journal in, lines out."""

    def __init__(
        self,
        stores: Stores,
        journal: BotJournal,
        settings: EdgeShadowSettings = DEFAULT_EDGE_SHADOW,
        *,
        swing_fractal: int = SWING_FRACTAL,
    ) -> None:
        self.stores = stores
        self.journal = journal
        self.settings = settings
        self.swing_fractal = swing_fractal
        self.last_30s: datetime | None = None
        self.budget = CloseBudget()
        """The closes one tick reads (#290): the oldest first, the rest at the next ticks."""
        self.followed: dict[int, EdgeShadow] = {}
        self.live: dict[int, LiveTrade] = {}
        """Each followed shadow's live trade, kept after the bot drops it: its close-alls."""
        self.checked: int | None = None
        """The last live trade the shadow decided on (followed or not)."""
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
            log.exception("edge first exit shadow: tick failed; the next one reads again")

    def _tick(
        self,
        now: datetime,
        trade: LiveTrade | None,
        position: PositionSource,
        rules: exits.ExitSettings,
    ) -> None:
        if not self.settings.enabled:
            return
        if self.last_30s is None:
            last = self.stores.last_closed(THIRTY_S, now)
            self.last_30s = last.end if last else bucket_start(now, THIRTY_S)
        if now < self.last_30s + THIRTY_S:
            return
        found = self.stores.closed(THIRTY_S, self.last_30s, now)[: self.budget.max_closes]
        held = position() if found and trade is not None else None
        self.budget.run(found, lambda candle: self.on_close(candle, trade, held, rules))

    def on_close(
        self,
        candle: Candle,
        trade: LiveTrade | None,
        position: exits.Position | None,
        rules: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
    ) -> None:
        """One 30 s close with the live trade as the bot holds it after that close."""
        self.last_30s = candle.end
        self.recent.append(candle)
        started: int | None = None
        if (
            trade is not None
            and trade.trade != self.checked
            and trade.trade not in self.followed
            and position is not None
            and position.open_slices
        ):
            self.checked = trade.trade
            if fe.applies(trade.build, self.settings):
                started = self._follow(trade, position, candle, rules)
        if not self.followed:
            return
        if candle.end == bucket_start(candle.end, FIVE_MIN) or self._market is None:
            self._market = self._read_market(candle.end)
        walls = self.stores.walls_at(candle.end)
        mine = fe.shadow_rules(rules, self.settings)
        for number, f in list(self.followed.items()):
            live_trade = self.live.get(number)
            alive = trade is not None and trade.trade == number
            live = position if alive else None
            lines: list[fe.Line] = []
            if live is not None:
                lines += self._join(f, live, rules)
            ranges = exits.wall_ranges(walls, f.side) if walls is not None else None
            lines += f.bar(
                candle, self._market, ranges, tuple(self.recent), mine, fills=number != started
            )
            if live_trade is not None and not f.done:
                lines += f.live_closes(live_trade.closes, live_trade.stop_closed, candle, rules)
            if not f.done:
                planned = f.plan(self._market, mine, live, rules)
                if planned is not None:
                    lines.append(planned)
            for event, fields in lines:
                self._write(candle.end, EVENTS[event], f, **fields)
            if f.done:
                del self.followed[number]
                self.live.pop(number, None)

    # --- following the live trade ---------------------------------------------------------------

    def _follow(
        self, trade: LiveTrade, position: exits.Position, candle: Candle, rules: exits.ExitSettings
    ) -> int | None:
        """Start (or take back) the shadow of `trade`; its number when it starts on this bar."""
        number = trade.trade
        last = self._last_line(number, candle.end)
        if last is not None and last.get("final"):
            return None  # the shadow of this trade already ended
        if last is not None:
            try:
                f = fe.restore(last)
            except (KeyError, TypeError, ValueError) as error:
                log.warning("edge first exit shadow: cannot take back E-%s (%s)", number, error)
            else:
                f.closes_seen = set(trade.closes)
                self.followed[number] = f
                self.live[number] = trade
                self._write(
                    candle.end,
                    UPDATE,
                    f,
                    resumed=True,
                    reason=(
                        "a restart: the shadow takes back its last state and follows live trade "
                        f"{number} again"
                    ),
                )
                return None
        resumed = position.steps_taken > 0 or position.exited > fe.EPSILON
        f = EdgeShadow(
            number=number,
            side=trade.side,
            decided_at=trade.build.decided_at,
            since=candle.end,
            position=exits.Position(
                side=trade.side,
                slices=(),
                instrument=position.instrument,
                entry_range=position.entry_range,
            ),
            closes_seen=set(trade.closes),
            resumed=resumed,
        )
        if resumed:  # the live exits already touched it: its past is the live's
            f.position = position
            for s in position.slices:
                if s.filled > fe.EPSILON:
                    f.joined.add(s.label)
                    f.entry_fees_btc += s.filled * rules.taker_fee / s.fill_price
                    f.filled_usd += s.filled
                    f.risk_btc += s.filled * abs(1 / s.fill_price - 1 / s.stop) + (
                        2 * s.filled * rules.taker_fee / s.fill_price
                    )
            f.initial_stop = trade.build.fixed_stop or position.slices[0].stop
        else:
            f.join(position, rules.taker_fee)
        self.followed[number] = f
        self.live[number] = trade
        self._write(
            candle.end,
            ENTRY,
            f,
            resumed=resumed,
            reason=(
                f"the shadow follows live trade {number}"
                f"{', a continuation pullback' if trade.build.continuation else ''}: "
                f"{len(f.position.open_slices)} slices; its first exit rests at the entry "
                "range's far edge when that pays the fees and is nearer than the live one, "
                "then today's exits (never an order)"
            ),
        )
        return number

    def _join(
        self, f: EdgeShadow, live: exits.Position, rules: exits.ExitSettings
    ) -> list[fe.Line]:
        joined, left = f.join(live, rules.taker_fee)
        out: list[fe.Line] = []
        if joined:
            out.append(
                (
                    fe.UPDATE,
                    {
                        "joined": joined,
                        "reason": (f"live {_slices(joined)} filled: the shadow holds it too"),
                    },
                )
            )
        if left:
            out.append(
                (
                    fe.UPDATE,
                    {
                        "left_out": left,
                        "reason": (
                            f"live {_slices(left)} filled after the shadow's first exit: its "
                            "build had ended, the shadow leaves it out"
                        ),
                    },
                )
            )
        return out

    def _last_line(self, number: int, now: datetime) -> Mapping[str, Any] | None:
        """This trade's last shadow line, today's or yesterday's: read once per live trade."""
        wanted = f"E-{number}"
        found: Mapping[str, Any] | None = None
        day = now.date()
        for on in (day - timedelta(days=1), day):
            for record in self.journal.lines(on):
                if (
                    record.get("shadow") is True
                    and record.get("id") == wanted
                    and record.get("setup") == fe.SETUP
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
            log.debug("edge first exit shadow: no 5-minute levels at %s (%s)", now, error)
            return None

    # --- writing ----------------------------------------------------------------------------------

    def _write(self, at: datetime, event: str, f: EdgeShadow, **fields: Any) -> None:
        self.journal.write(
            at,
            event,
            shadow=True,
            trade=f.id,
            id=f.id,
            setup=fe.SETUP,
            live_trade=f.number,
            side="buy" if f.side == "long" else "sell",
            state=f.state(),
            **fields,
        )


def _slices(labels: list[str]) -> str:
    return f"slice{'s' if len(labels) > 1 else ''} {', '.join(labels)}"
