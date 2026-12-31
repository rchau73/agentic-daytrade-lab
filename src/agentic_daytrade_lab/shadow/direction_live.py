"""Direction shadows on the live bot: the sigma distance and the phase on every decision, and the
shadows "sigma defence" and "phase A" journaled beside it (E4 §2, PRD v3.48, decision 2026-12-30).

Shadow only: `DirectionShadows` holds the stores (read only) and the journal, never an order
client. The rules are `direction.py` (pure); this file reads the market and writes the lines.
Every failure is logged and never reaches the bot.

**At each 5-minute close** the bot calls, in `_on_5m`:

1. `record(now, candle, decision)` before it journals the decision: the Wyckoff phase (the
   labeller `data/wyckoff.py`, fed the 30 s candles closed since the last close: about 10, and the
   day's once after a start) and the sigma distance from the decision's wall range to the day's
   nearest ±1 / ±2 sigma level (the `sigma` store's row, as the monitor and the exit on reversal
   read it). Its `fields` ride on the decision's own journal line (`sigma_...`, `wyckoff_...`), on
   every 5-minute decision: the look-to ones, the blocked ones and the closes where no rule fired.
2. `decide(now, decision, reading, ...)` after the live decision acted: each shadow's decision
   (`direction.sigma_defence`, `direction.phase_a`), queued for its close. Pure and cheap.

**Each 30 s close the bot handled** (`tick(now, last_30s, context, rules)`, a few per tick:
`budget.py`): every open shadow trade takes the bar (`SimTrade.bar`: its stops and exits, its
working entry's fill, the entry rule at the close), and at a decision's close each shadow's
decision is applied and journaled (`shadow decision`): a new trade, its build going on, or
standing aside. The work per close is the open shadow trades (two at most, five slices each):
the walls once per close while one holds a slice, the flow and the bot's account once per close
while one is building.

**Journal lines** (`shadow: true`; `setup` "sigma defence" or "phase A"; `trade` the string id
`SD-<n>` / `PA-<n>` with n the decision's trade number, never an int, so the books never count
them; `live_trade` the live trade opened by the same decision, if any; `state` the shadow's
figures, its sigma band and gamma regime for the review's split, and what a restart takes back):

| `event`           | when                                                                    |
|-------------------|-------------------------------------------------------------------------|
| `shadow decision` | at a close at a wall range, or a live look-to: each shadow's `side`,      |
|                   | its `verdict` (enter, build goes on, stand aside, shadow trade open), its |
|                   | reason, the live decision beside it, the sigma distance and the phase       |
| `shadow entry`    | the shadow trade's first simulated fill                                 |
| `shadow update`   | a later simulated fill, its build's end, the stops at break-even, or a  |
|                   | restart that took it back (`resumed`)                                   |
| `shadow exit`     | `first exit`, `exit`, `stop`, `break-even`, `X5 signal`, `runner exit`: |
|                   | the slices it closes, the would-be price, P&L after fees; the last one  |
|                   | `final` with the result net of every fee, the entries' too              |

**A restart** takes each open shadow trade back from its last line (today's or yesterday's, read
once at the first tick): its held slices and their exits go on; its build ended at the restart.
"""

import json
import logging
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data import wyckoff as wy
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import Swing
from agentic_daytrade_lab.data.sigma import SigmaRow, sigma_distance
from agentic_daytrade_lab.data.store import SigmaStore
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.budget import CloseBudget
from agentic_daytrade_lab.trading import entries, exits
from agentic_daytrade_lab.trading.entries import Build
from agentic_daytrade_lab.trading.playbook import Decision

log = logging.getLogger(__name__)

DECISION = "shadow decision"
ENTRY = "shadow entry"
UPDATE = "shadow update"
EXIT = "shadow exit"
EVENTS = {dr.ENTRY_LINE: ENTRY, dr.UPDATE_LINE: UPDATE, dr.EXIT_LINE: EXIT}
SEED = timedelta(hours=1)
"""The 5-minute closes before 00:00 UTC a start reads: the phase A test looks 12 closes back."""
QUEUE_AGE = timedelta(hours=1)
"""A queued decision older than this was never applied (its close was not read): dropped."""

ContextSource = Callable[[datetime], entries.Context | None]
"""The bot's entry context now (`Bot._context`): its account, B ÷ 5 and the taker fee."""


@dataclass(frozen=True)
class DirectionSettings:
    enabled: bool = True
    """The two shadows; the sigma distance and the phase are recorded either way."""


@dataclass(frozen=True)
class Queued:
    """The shadows' decisions at one close, waiting for that close's bar."""

    decisions: tuple[dr.ShadowDecision, ...]
    regime: str | None
    reading: Mapping[str, Any]
    live: Mapping[str, Any]
    live_trade: int | None


class DirectionShadows:
    """One asset's direction shadows: stores and a journal in, lines out."""

    SETUPS: tuple[str, ...] = dr.SETUPS
    """The setups a restart takes back (the 1DTE shadow, a subclass, has its own)."""

    def __init__(
        self,
        stores: Stores,
        journal: BotJournal,
        settings: DirectionSettings = DirectionSettings(),
    ) -> None:
        self.stores = stores
        self.journal = journal
        self.settings = settings
        self.sigma = SigmaStore(stores.root)
        self.labeller = wy.Labeller()
        self.last_5m: datetime | None = None
        """The last 5-minute close the labeller read."""
        self.fed: datetime | None = None
        """Where the next 30 s candles the labeller reads start (the last fed one's end)."""
        self._sigma: tuple[date, SigmaRow] | None = None
        self.queue: dict[datetime, Queued] = {}
        self.trades: dict[str, dr.SimTrade] = {}
        """The open shadow trade of each setup (one at a time, as the live bot)."""
        self.last_30s: datetime | None = None
        self.budget = CloseBudget()
        self.recent: deque[Candle] = deque(maxlen=3)
        self.market: exits.Market5m | None = None
        self.restored = False

    # --- at the 5-minute close: what is recorded --------------------------------------------

    def record(self, now: datetime, candle: Candle, decision: Decision) -> dr.Reading:
        """The decision's sigma distance and Wyckoff phase; never raises (not read: null)."""
        try:
            phase: wy.WyState | None = self._phase(candle)
        except Exception:
            log.exception("direction shadows: the Wyckoff phase was not read")
            phase = None
        try:
            sigma, missing = self._sigma_distance(decision, now)
        except Exception:
            log.exception("direction shadows: the sigma distance was not read")
            sigma, missing = None, "not read"
        return dr.Reading(sigma, missing, phase)

    def _phase(self, candle: Candle) -> wy.WyState | None:
        end = candle.end
        day = wy.day_of_close(int(end.timestamp()))
        midnight = datetime.fromtimestamp(day * wy.DAY, UTC)
        if self.last_5m is None or self.last_5m < midnight - SEED:  # a start, or a gap: the day
            self.labeller = wy.Labeller()
            self.last_5m, self.fed = None, midnight
        start = self.last_5m or midnight - SEED
        fives = [
            c
            for c in self.stores.closed(FIVE_MIN, start, end)
            if self.last_5m is None or c.end > self.last_5m
        ]
        if not fives or fives[-1].end != end:
            fives.append(candle)
        assert self.fed is not None
        thirties = self.stores.closed(THIRTY_S, self.fed, end)
        state: wy.WyState | None = None
        i = 0
        for five in fives:
            while i < len(thirties) and thirties[i].end <= five.end:
                c = thirties[i]
                self.labeller.bar(int(c.start.timestamp()), c.high, c.low, c.close, c.volume)
                i += 1
            state = self.labeller.close(int(five.end.timestamp()), five.close, five.high, five.low)
        if thirties:
            self.fed = thirties[min(i, len(thirties)) - 1].end if i else self.fed
        self.last_5m = end
        return state

    def _sigma_distance(self, decision: Decision, now: datetime) -> tuple[Any, str | None]:
        wall = decision.snapshot.wall
        row = self._sigma_row(decision.time, now)
        if wall is None:
            return None, dr.NO_RANGE
        if row is None:
            return None, dr.NO_SIGMA
        found = sigma_distance(row.levels, wall.low, wall.high, decision.snapshot.close)
        return found, None if found is not None else dr.NO_SIGMA

    def _sigma_row(self, at: datetime, now: datetime) -> SigmaRow | None:
        """The day's sigma row (a close at 00:00 is the day before's), once it was recorded by
        `now`; read once a day once found."""
        day = date.fromordinal(date(1970, 1, 1).toordinal() + wy.day_of_close(int(at.timestamp())))
        if self._sigma is not None and self._sigma[0] == day:
            row = self._sigma[1]
        else:
            found = self.sigma.read(self.stores.asset, day)
            if found is None:
                return None
            row = found
            self._sigma = (day, row)
        if row.time > now or (row.iv_at is not None and row.iv_at > now):
            return None
        return row

    # --- at the 5-minute close: the shadows' decisions ---------------------------------------

    def decide(
        self,
        now: datetime,
        decision: Decision,
        reading: dr.Reading,
        *,
        swings: Sequence[Swing],
        live_build: Build | None,
        live_trade: int | None,
        market: exits.Market5m | None,
        blocked: str | None = None,
    ) -> None:
        """Each shadow's decision at this close, applied when its bar is read; never raises."""
        if not self.settings.enabled:
            return
        try:
            self.market = market
            ds = (
                dr.sigma_defence(decision, reading, swings=swings, live_build=live_build),
                dr.phase_a(decision, reading, live_build=live_build),
            )
            if not (dr.at_wall(decision) or live_build is not None or any(d.side for d in ds)):
                return  # between the ranges, nothing decided: no line
            live = {
                "action": decision.action.value,
                "rule": None if decision.rule is None else str(decision.rule),
                "reason": decision.reason,
                "trade": live_trade,
                "blocked": blocked,
            }
            regime = decision.snapshot.regime
            self.queue[decision.time] = Queued(ds, regime, reading.fields(), live, live_trade)
        except Exception:
            log.exception("direction shadows: the decision at %s was not queued", now)

    # --- the clock ------------------------------------------------------------------------------

    def tick(
        self,
        now: datetime,
        handled: datetime | None,
        context: ContextSource,
        rules: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
    ) -> None:
        """Every 30 s close the bot has handled (`handled`: its last) since the last one; never
        raises."""
        try:
            self._tick(now, handled, context, rules)
        except Exception:
            log.exception("direction shadows: tick failed; the next one reads again")

    def _tick(
        self,
        now: datetime,
        handled: datetime | None,
        context: ContextSource,
        rules: exits.ExitSettings,
    ) -> None:
        if not self.settings.enabled or handled is None:
            return
        if not self.restored:
            self.restored = True
            self._restore(now)
        if self.last_30s is None:
            self.last_30s = handled - THIRTY_S
        if handled <= self.last_30s:
            return
        found = self.stores.closed(THIRTY_S, self.last_30s, handled)[: self.budget.max_closes]
        if not found:
            self.last_30s = handled
            return
        self.budget.run(found, lambda candle: self.on_close(candle, context, rules))

    def on_close(
        self,
        candle: Candle,
        context: ContextSource,
        rules: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
    ) -> None:
        """One 30 s close: the open shadow trades take the bar, then a decision's close."""
        self.last_30s = candle.end
        self.recent.append(candle)
        reads = _Reads(self.stores, candle.end, context)
        for setup, t in list(self.trades.items()):
            building = t.build.ended is None
            held = t.shadow.position.size > fe.EPSILON
            ranges = reads.ranges(t.shadow.side) if held or building else None
            flow = reads.flow() if building else ()
            ctx = _shadow_context(reads.context(), t) if building else None
            lines = t.bar(candle, self.market, ranges, tuple(self.recent), rules, flow, ctx)
            self._lines(candle.end, t, lines)
            if t.done:
                del self.trades[setup]
        for at in [t for t in self.queue if t < candle.end - QUEUE_AGE]:
            del self.queue[at]
        queued = self.queue.pop(candle.end, None)
        if queued is not None:
            for d in queued.decisions:
                self._apply(d, queued, candle, reads, rules)

    def _apply(
        self,
        d: dr.ShadowDecision,
        q: Queued,
        candle: Candle,
        reads: "_Reads",
        rules: exits.ExitSettings,
    ) -> None:
        at = candle.end
        t = self.trades.get(d.setup)
        verdict: str = dr.ASIDE
        opens: str | None = None
        if t is not None:
            lines = t.next_decision(d, at)
            self._lines(at, t, lines)
            if t.done:
                del self.trades[d.setup]
                t = None
            elif t.build.ended is None:
                verdict = dr.GOES_ON
            elif d.side is not None:
                verdict = dr.BUSY
        if t is None and d.side is not None and d.build is not None:
            new = dr.SimTrade.start(d, q.regime, q.reading, q.live_trade)
            ctx = _shadow_context(reads.context(), new)
            if ctx is not None:
                self._lines(at, new, new.first(reads.flow(), ctx, at))
            if not new.done:
                self.trades[d.setup] = new
            verdict, opens = dr.ENTER, new.id
        self.journal.write(
            at,
            DECISION,
            shadow=True,
            setup=d.setup,
            decision_time=d.time,
            side=d.side,
            verdict=verdict,
            opens=opens,
            reason=d.reason,
            live=dict(q.live),
            live_trade=q.live_trade,
            regime=q.regime,
            **dict(q.reading),
        )

    # --- writing ----------------------------------------------------------------------------------

    def _lines(self, at: datetime, t: dr.SimTrade, lines: Sequence[dr.Line]) -> None:
        for event, fields in lines:
            if t.entered_at is None and event != dr.ENTRY_LINE:
                continue  # nothing filled yet: the decision's line says it all
            if event == dr.UPDATE_LINE and t.shadow.done:
                continue  # after its final exit: that line is the trade's last
            self.journal.write(
                at,
                EVENTS[event],
                shadow=True,
                trade=t.id,
                id=t.id,
                setup=t.setup,
                live_trade=t.live_trade,
                side=t.side,
                state=t.state(),
                **fields,
            )

    # --- a restart ------------------------------------------------------------------------------

    def _restore(self, now: datetime) -> None:
        """Each setup's open shadow trade from its last line, today's or yesterday's: once."""
        last: dict[str, Mapping[str, Any]] = {}
        day = now.astimezone(UTC).date()
        for on in (day - timedelta(days=1), day):
            for record in self.journal.lines(on):
                if (
                    record.get("shadow") is True
                    and record.get("setup") in self.SETUPS
                    and record.get("event") in (ENTRY, UPDATE, EXIT)
                ):
                    last[str(record.get("trade"))] = record
        for key, found in last.items():
            if found.get("final") or not isinstance(found.get("state"), dict):
                continue
            setup = str(found["setup"])
            try:
                t = dr.restore(found, setup)
            except (KeyError, TypeError, ValueError, IndexError) as error:
                log.warning("direction shadows: cannot take back %s (%s)", key, error)
                continue
            if t.shadow.position.size <= fe.EPSILON:
                continue
            self.trades[setup] = t
            self.journal.write(
                now,
                UPDATE,
                shadow=True,
                trade=t.id,
                id=t.id,
                setup=setup,
                live_trade=t.live_trade,
                side=t.side,
                state=t.state(),
                resumed=True,
                reason="a restart: the shadow takes back its held slices; its build ended",
            )


class _Reads:
    """What one close reads, once, and only when a shadow needs it."""

    def __init__(self, stores: Stores, at: datetime, context: ContextSource) -> None:
        self.stores = stores
        self.at = at
        self._context = context
        self._walls: Any = None
        self._walls_read = False
        self._flow: list[FlowRow] | None = None
        self._ctx: entries.Context | None = None
        self._ctx_read = False

    def ranges(self, side: fe.Side) -> list[tuple[float, float]] | None:
        if not self._walls_read:
            self._walls_read = True
            self._walls = self.stores.walls_at(self.at)
        return None if self._walls is None else exits.wall_ranges(self._walls, side)

    def flow(self) -> list[FlowRow]:
        if self._flow is None:
            self._flow = self.stores.flow_rows(self.at)
        return self._flow

    def context(self) -> entries.Context | None:
        if not self._ctx_read:
            self._ctx_read = True
            self._ctx = self._context(self.at)
        return self._ctx


def _shadow_context(ctx: entries.Context | None, t: dr.SimTrade) -> entries.Context | None:
    """The bot's entry context with the shadow's own position: its open slices, no live slice,
    the owner's switch and the manual desk out of it (they stop the live bot, not a shadow)."""
    if ctx is None:
        return None
    held = len(t.shadow.position.open_slices)
    account = replace(
        ctx.account, open_slices=held, building_trade=True, kill_switch=False, manual=False
    )
    return replace(ctx, account=account, held=())


def merged_line(line: str, fields: Mapping[str, Any]) -> str:
    """A rule's journal line with the recorded fields added (the decision's `sigma_...`)."""
    record = json.loads(line)
    record.update(fields)
    return json.dumps(record, separators=(",", ":"))
