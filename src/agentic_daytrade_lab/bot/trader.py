"""The bot's loop (#109): the playbook on a clock, through the order client, into the journal.

**The clock.** `tick(now)` runs about 4 times a second (`run`):

1. the owner's switch (`control.py`): `pause` cancels the resting entry and ends the build,
   `flatten` is the constitution's kill switch (C11);
2. the account balance, every 10 s, for the day's and the week's P&L (the books, #106);
3. the constitution's close-all (`close_all_due`: C3, C9, C11): flat, every order cancelled;
4. each **30-second close** the candle recorder wrote: the entries (`entries.on_close`: place or
   move the working stop at the close, #129) and X5's 30-second exception
   (`exits.on_close_30s`); at a **5-minute close** also the exits (`exits.on_close_5m`: the
   runner), then the decision (`playbook.decide`) with the trend continuation applied
   (`continuation.on_close_5m`, #143), which may open a trade. After each close the
   **resting exits** (#130) are planned again (`exits.resting_exits`, the levels of the last
   5-minute close) and the reduce-only limits on the exchange placed, moved or cancelled to
   match (`exit_orders.rest_calls`);
5. each **new flow second** while a trade is being built: the flow gate (`entries.on_flow`); a
   no-go cancels the working stop, a go places one at the last close;
6. what the exchange did since: fills (a resting exit's fill takes its step at once,
   `exits.on_exit_fill`: the break-even moves and a new plan, without waiting for a close),
   stops that fired (the build ends: stopped out), the resting stops, the open-trade card, and
   the trade's end when it is flat: by exits, by stops or by both (#175). When the trade's own
   fills leave nothing open but the order client still holds an order or a position it never
   heard the end of, the exchange is asked (at most every 10 s, only then): flat with no order
   there closes the trade, "closed on the exchange, reconciled".

A close is read only once it is on disk (a candle on disk has closed), and only after the flow
recorder has written the second that ended with it (or 2 s later): the gate and C10 read that
second. Nothing is read ahead of `now` (`stores.py`).

**Before every order** the rules call `check_order` (entries), and the constitution's
`close_all_due` runs every tick. A slice is B ÷ 5 of notional (`sizing.py`; B ÷ 10 on a quiet
day, #214: the factor read from the day's book), B and the day's
limits read back from the day's book (#152; the limits and the day's and week's P&L in BTC,
#168), and the drawdown cap (`constitution.cap_slice`, in BTC) may make it smaller each time it
is placed or moved; the taker fee is the exchange's quote from the account summary, else the
constitution's. 00:00 UTC changes the books, the journal file and
B and the size factor for the next slices, never the trade: it carries over with its stops and
its filled slices (C8).

**One trade at a time.** A look-to decision opens a trade only when none is open and the owner
has not stopped the bot. Its build ends at the next 5-minute close that is not the same look-to
decision (#129); a trade with no slice then ends, one with slices ends when it is flat. Its
number is its decision's 5-minute index since 1970, so the labels `adl-<run>-<trade>-<slice>`
never repeat.

**Trend continuation (#143).** A confirmed continuation closes a trade open on the other side at
once (journal reason "trend continuation": its working entries cancelled, the position closed)
and stands until its pullback; the pullback opens the trade, a stop at its close and the
confirming candle's extreme as the stop. A restart takes the standing continuation back from
the journal's last `continuation` line.

**The stop (E4 §4, #149).** A trade's one stop is set when it is decided, from the 5-minute
swings of `EntrySettings.swing_fractal` candles on each side (`entries.initial_stop`), and
journaled on the `trade` line with its reason; X4, the continuation and the chart read the same
swings.

**Test mode (#227, PRD C12).** The owner's switch (`trading_mode.py`, the settings volume) is
reread every minute; a change is journaled ("trading mode changed"). A trade's mode is fixed when
it opens: opened under `test`, it is a test trade until it closes, every line of it carries
`mode: "test"` (`BotJournal.test_trades`), and its orders answer to the test limits
(`AccountState.test`). The day's and week's P&L the constitution reads are the counted ones: the
account's change less the test trades' net P&L from the journal (`mode_ledger.py`, reread with
the balance), and the open test trade's floating P&L at the last 30 s close.

**Pullback slices (#222, `trading/pullback.py`).** `pullback_settings.mode` (`ADL_PULLBACK_SLICES`):
off; live (the default since PRD v3.36, 2026-12-27, the touch also needing the re-entries' RSI
table at EMA 9); shadow: at each 5-minute close of an open trade the detector reads the close,
and a signal is a hypothetical slice journalled with `shadow: true` against the trade, followed
at each 30 s close to its own stop, its planned exit (1 = 1) or the trade's end, never an order;
live: the signal stands until the next 5-minute close, its entry (a stop at the close, moved to
each 30 s close while the gate is go) is sent with its own stop, sized by `check_order` and C2
with every open slice to its own stop, and the build's next slice counts it too (`_held`).

**Re-entries and the averages on the trend side (#262, `trading/reentry.py`, PRD v3.30).** At
each 5-minute close of an open trade, before the pullback slices, `reentry.assess` reads the close:
a trend-side pullback to EMA 9 or SMA 20 (the RSI follows the trend) or a VWAP retest re-enters
one slice, before the first exit too, through the same live entry as a pullback slice (one working
entry: on the same candle one slice, not two), its stop one tick beyond the touch candle, kept out
of the break-even moves (`ExitMeta.own_stops`). The resting exits pass the guard
(`exit_orders.rest_calls` with the last 30 s close): none is placed or moved on the wrong side of
the market; a skipped one is journaled once per price.

**Re-entries v3.31 (#267, PRD v3.31 §7) with the 30 s entry of v3.34 (live on testnet:
`ReentrySettings.enabled=True`).** The 5-minute close only arms the re-entry (`reentry.assess` with
the strong trend, none after X5 or beyond it, no VWAP cross or retest in the first UTC hour). Each
30 s close inside the arming is an entry candle (`_reentry_30s`): the bot watches the next candle
(`reentry.Watch`, `_reentry_watch`, once per flow second, from the one-second rows the gate reads)
for a move against the trade of max(1/4 of the entry candle's range, 1/4 of the median range of
the last 20 closed 30 s candles); only then, with the gate go and the price still on that side,
a stop order at the entry candle's close, no tick added. Its own stop follows the running
candle's high (a short; the low for a long) one tick beyond it until the fill, and is set as of
the fill (`reentry.fill_stop`); since U1 (PRD v3.38) it is at least `min_stop_bp` (25 bp) from the
trigger, whichever is farther. No move by the next 30 s close: no order; an order unfilled then:
cancelled; either way that close is the next entry candle, until the next 5-minute close lapses
the arming (`reentry lapsed`). The journal's `reentry` lines: `armed`, `adverse move`, `no
pullback`, `not placed`, `filled` (seconds from the order), `stop`, `lapsed`; the order itself is
the entries' `slice` line. No time stop since U1 (`time_stop_candles` None); with one set (`V3_37`),
`_reentry_time_stop` reads the 3rd 30 s close after the fill
(`reentry.time_stop_at`): a close not beyond the entry in the trade's favour closes that slice at
market (reduce-only), journaled `reentry time stop`. The timers live in memory: a restart in
those 90 s leaves the slice to its stop and exits. `rules="v3.30"` keeps #262's entry at the
5-minute close.

**The touch inside the forming 5-minute candle (v3.37, #311, `trading/intra_candle.py`,
`ReentrySettings.intra_candle`, off by default since 2026-12-27, the owner).** At each
5-minute close of an open trade the bot
seeds the forming candle once (`intra_candle.seed_at`: the last EMA 9, the last 19 closes' sum,
the RSI's Wilder averages, the strong-trend and lateral tests on the closed candles). Inside the
candle, at most once a second, each flow second the tick already read (the build's gate; no read
of its own) and each 30 s close inside it (its high or low, so no touch between the seconds read
is missed) is tested against the forming EMA 9 / SMA 20 with the RSI table on the forming RSI
(O(1) a price). A touch with the gate go arms the 30 s entry above (`pb_arm`, a re-entry or a
pullback slice, journaled `armed (intra-candle)`), once a candle; the candle the touch is in is
the first entry candle. At that 5-minute close the arming lapses, and a close back across the
average against the trade cancels an unfilled order (`cancelled (close across)`). After the
build has ended, the tick reads no flow, so the touch is seen at the 30 s closes. VWAP retests
stay at the close. `intra_candle=False`: v3.36's behaviour exactly.

**The anchored volume profile (#247, `data/volume_profile.py`).** At each 5-minute close the
bot computes the profile anchored at the swing where the move started, journals it (`volume
profile`, after the decision line, with the close's position against the node) and adds its
`vp_...` fields to every mark's evidence. Recorded only: no entry or exit reads it.

**The entry filter in shadow (`trading/entry_filter.py`, `docs/research/entry-filter.md`).** At
each 5-minute close one `entry filter` line: for a decision that would open a trade (a look-to by
the close-inside, rejection or continuation-pullback rule, or a buy refused by negative gamma),
whether it opened (else `blocked`: a trade open, the owner's switch, a manual trade, negative
gamma; `refused`: its first slice's C-rule refusal), the owner's 24/12 features (trend vs the
session VWAP, the pullback beyond the EMA 9 / SMA 20, the 30 s RSI 14, the gate's net USD) and
each variant's `keep` and first failing `reason`; at a close with no such decision, whether the
owner's setup is `armed`. It reads only what the close has already read (the 5-minute
indicators, the volume profile's 30 s candles, the decision's flow rows). Recorded only: no rule
reads it.

**The flow state in shadow (#325, `trading/flow_state.py`, `shadow/flow_state.py`).** At the end
of each tick, the flow rows the tick already read (`_flow_rows`: the gate, a re-entry's watch, a
close's reads; never a read of its own, #289) update the open trade's flow state (for, neutral,
turning, against), and a change writes one `flow state` line with its evidence and the
risk/return left. Recorded only: no order, gate or exit reads it.

**The range edge as the first target, in shadow (PRD v3.43, `shadow/first_exit_edge.py`).** At
the end of each tick, after the bot's own work, each live trade entered on a continuation
pullback is copied in shadow with one change: its first exit rests at the entry range's far
edge (`ExitSettings.first_exit_target="edge"`) when that pays the slice's fees and is nearer than
the live one; after it, today's exits. It reads the trade, its position and `exit_rules`, and
journals `shadow entry`/`update`/`exit` lines (`setup` "edge first exit"). Never an order, and
no rule reads it (`ADL_EDGE_EXIT_SHADOW`, on by default).

**Two direction rules in shadow (PRD v3.48, `shadow/direction.py`).** Each 5-minute decision line
also records the sigma distance from the wall range to the day's nearest +-1/+-2 sigma level
(widths, bp, which level; missing when the day has none) and the Wyckoff phase
(`data/wyckoff.py`), blocked closes included. Beside the live decision, "sigma defence" takes the
wall's defence near sigma in either gamma regime, and "phase A" takes the live decision only in
phase A; each simulates its own trade on today's rules at the end of the tick and journals
`shadow decision` and `shadow entry`/`update`/`exit` lines. Never an order, and no rule reads
them (`ADL_DIRECTION_SHADOWS`, on by default).

**The bot's own path after a takeover, in shadow (PRD E9, `shadow/takeover_path.py`).** Once the
owner takes a trade over, a copy of it, from the position the bot held at the takeover, is
managed by today's exit rules as the bot would have managed it: `shadow entry`/`update`/`exit`
lines (`setup` "bot path after takeover", ids `T-<trade>`), ending when its own path is flat.
The bot's close-alls close it too; the owner's Flatten does not. Never an order; the analyst
compares both paths (`analyst/takeovers.py`).

**The shadows' share of a tick (#290, `shadow/budget.py`).** The shadows run last, after the
order client, the stops, C10 and the health stamp, and each reads at most 10 closes or 50 ms of
work per tick, the oldest first: a backlog (a long pause) is caught up over the next ticks, in
order, never in one tick that freezes the loop. A tick that spends more than 200 ms in them logs
a warning with each shadow's share (`shadow_s` keeps the last tick's seconds).

**Manual trading (#269, PRD E9, C13, `bot/manual.py`).** The owner's orders from the monitor come
through the command channel (`bot/manual_channel.py`) and the bot executes them each tick, right
after the close-all, on the same order client: one writer. While a manual trade is open or a
manual entry pending, a look-to decision opens no trade (journaled, `manual` "bot entry
skipped"); while the bot has a trade open, manual orders are refused. The owner's auto switch
(`POST /api/bot/auto`) is the pause switch above. The manual trades' P&L is out of the counted
P&L (`mode_ledger.py`) and has its own limits (C13). A restart takes an open manual trade back
from its `manual` lines with the bot's own (`resume`).

**Taking over a bot trade (PRD E9, decision 2026-12-28, `bot/takeover.py`).** With Auto off the
owner may take the open trade over (`OpenTrade.taken_over`). `_managed` is the one gate: it is
None for a taken-over trade, so every step above that manages the trade (the entries, the exits
at the closes and at their fills, X5, the breakout add, the pullback slices, the re-entries, the
resting exits, the continuation's close) leaves it alone. Its fills are still journaled, C7
still keeps its stops on the exchange, the close-all (C3, C9, C11) still closes it, and it ends
when flat, `trade closed` with `taken_over_at`. It stays `trade` until then: the bot opens no new
trade, Auto on or off. A restart reads the takeover back from the journal.

**Restart safety.** `start` takes over the trade the journal left open (`resume`: the journal's
orders, the account's trades since, the resting orders) or, with none, starts flat. The
exchange is the truth (#393, decision 2026-12-28, `bot/found.py`): a position the journal does
not name becomes the bot's trade "found on the exchange" (its stop kept or placed at once, the
live exits, no new slice); an order it does not name is adopted when it fits, cancelled
otherwise, each journaled `found`. `StartupRefused` remains for what cannot be made to agree
(see `execution.client.StartupRefused`). A working stop
still resting keeps working (#129): the next flow second reads the gate again, the next close
moves it. With nothing working, the next close places the next slice. A journaled trade the
exchange shows flat with no order resting (its stops filled while the bot was down) is closed at
start, "closed on the exchange, reconciled" (#175).

**What lives only in memory (#393, part 3).** The journal is written whole and synced
(`BotJournal._append`); a torn line is skipped and named on the start line (`torn_lines`). What a
restart rebuilds, and from where: the trade, its slices, working entry, stops, exits, marks, fills
journaled, last stops, exit state and takeover (the journal); the position, orders and fills (the
exchange, `resume`); the pullback setup's end and signals, the re-entries' signals, VWAP cross
used and time stops done (the journal's `pullback` and `reentry` lines); the standing
continuation (its `continuation` line); the manual trade (`bot/manual.py`). What is not rebuilt,
by design, as it is re-read or re-derived at the next tick or close: the market and indicators,
the flow seen, the next targets (`x5`), the plan's reasons, the account, the once-a-candle
markers (`intra_*`, `marked`, `guarded`), an armed signal (`pb_arm`, `re_watch`: it lapses at the
next 5-minute close anyway), and the C7 market closes sent (`stop_closed`: the exchange shows the
slice closed). The pullback setup's "trend seen" is rebuilt only from a signal or the setup's end.

**Crash safety (#393, `tests/test_crash_restart.py`).** A kill at any point (an order sent and
its answer lost, fills while down) resumes the same way: the resting orders are linked by label
first and only then is each slice's stop decided from what the exchange holds (a stop an exit
freed while down is cancelled, a moved one kept where it rests); a stop move the journal wrote
and the exchange never got (a break-even move cut between two slices) is finished
(`_finish_stop_moves`); a re-entry stays out of the build and keeps its own stop; the fills the
journal did not hold are written at start with `while_down`, then the card; a taken-over trade
gets back the position it had at the takeover when nothing filled since, so its bot path can
start. The start line's `reconciled` says what was found and done: the exchange's position, the
open orders, the fills replayed, the stops sent, the moves finished, and since when the bot was
down (`down_since`, `down_s`: the journal's last line before the start).
"""

import contextlib
import json
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Any

from agentic_daytrade_lab.bot import evidence, found
from agentic_daytrade_lab.bot import journal as bj
from agentic_daytrade_lab.bot.control import Control, Mode
from agentic_daytrade_lab.bot.journal import FOUND_RULE, BotJournal, JournaledTrade
from agentic_daytrade_lab.bot.manual import ManualDesk
from agentic_daytrade_lab.bot.manual import adoption as manual_adoption
from agentic_daytrade_lab.bot.manual import journaled as manual_journaled
from agentic_daytrade_lab.bot.manual import merge as merge_adoptions
from agentic_daytrade_lab.bot.manual_channel import Channel
from agentic_daytrade_lab.bot.sizing import slice_size
from agentic_daytrade_lab.bot.stop_keeper import keep_stop
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.bot.takeover import TakenOver, journaled_takeover
from agentic_daytrade_lab.bot.trading_mode import TEST, ModeReading, RuntimeMode
from agentic_daytrade_lab.data import health
from agentic_daytrade_lab.data import volume_profile as vpvr
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import (
    RSI_PERIOD,
    IndicatorSet,
    Swing,
    by_timeframe,
    indicator_set,
    rsi,
)
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.execution.client import (
    NOT_AT_RESTART,
    ConnectionLost,
    DeribitError,
    DeribitOrderClient,
    StartupRefused,
    TradingHalted,
)
from agentic_daytrade_lab.execution.state import (
    OPEN_STATES,
    Adoption,
    Entry,
    EntryRequest,
    Fill,
    Found,
)
from agentic_daytrade_lab.monitor.account import AccountReading, index_now
from agentic_daytrade_lab.monitor.books import books_state, week_start
from agentic_daytrade_lab.monitor.mode_ledger import LedgerReader, ModeLedger
from agentic_daytrade_lab.shadow.budget import SLOW_S as SHADOW_SLOW_S
from agentic_daytrade_lab.shadow.direction_live import DirectionShadows, merged_line
from agentic_daytrade_lab.shadow.dte1_live import Dte1Shadow
from agentic_daytrade_lab.shadow.first_exit_edge_live import EdgeExitShadow
from agentic_daytrade_lab.shadow.flow_exits_live import FlowExitShadow
from agentic_daytrade_lab.shadow.flow_state import FlowStateShadow
from agentic_daytrade_lab.shadow.runner import ShadowRunner
from agentic_daytrade_lab.shadow.takeover_path_live import BotPathShadow
from agentic_daytrade_lab.trading import (
    continuation,
    entries,
    entry_filter,
    exit_orders,
    exits,
    intra_candle,
    playbook,
    pullback,
    reentry,
)
from agentic_daytrade_lab.trading import manual as manual_rules
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    ConstitutionConfig,
    Intent,
    Leg,
    Order,
    Refused,
    check_order,
    close_all_due,
    drawdown_room,
    worst_case_loss,
)
from agentic_daytrade_lab.trading.entries import Build, Context, Direction, EntrySettings
from agentic_daytrade_lab.trading.entry_orders import EntryOrders
from agentic_daytrade_lab.trading.playbook import Action, Decision, Rule
from agentic_daytrade_lab.trading.pullback import PullbackSettings

log = logging.getLogger(__name__)

EPSILON = 1e-9
HISTORY = timedelta(days=2)
"""5-minute candles read for the indicators: EMA 9, RSI 14 and SMA 20 warm, the 1 h levels."""
RSI_30S_HISTORY = timedelta(hours=1)
"""The 30 s candles the entry filter's RSI 14 reads at a 5-minute close: 120 bars, Wilder's
smoothing warm to about 1e-4 of the value. Never before the 5-minute candle's UTC day, so the
read (shared with the volume profile's, which always reaches that day) opens no other day's
file; in the first hour of a day (the VWAP-reset hour, no trend) the RSI has fewer bars."""
ACCOUNT_EVERY = timedelta(seconds=10)
ACCOUNT_STALE = timedelta(minutes=1)
"""No balance read for this long: the connection is degraded (C10), no new entry."""
FLOW_WAIT = timedelta(seconds=2)
"""How long a 30 s close waits for the flow row of its last second before it is read anyway."""
FILL_STOP_WAIT = timedelta(seconds=3)
"""v3.34: how long a re-entry's fill waits for the flow to cover its second before its stop is
set with what the bot has seen."""
SIGNAL_LABELS = {Action.LOOK_TO_BUY: "Look to buy", Action.LOOK_TO_SELL: "Look to sell"}
CONTINUATION_LABELS = {"buy": "Continuation buy", "sell": "Continuation sell"}
"""The 5-minute signal of a confirmed trend continuation (#143)."""
ERRORS = (ConnectionLost, TradingHalted, DeribitError, TimeoutError, ValueError)
RECONCILED = "closed on the exchange, reconciled"
RECONCILED_WHILE_DOWN = "reconciled while down"
"""#393: the `bot` line `reconnected`: the exchange read again after an outage."""
"""`trade closed`'s reason when the exchange, not the bot's own state, showed it flat (#175)."""
LATE_ENTRY = "late entry"
"""A stop entry sent as a limit: the price had passed its trigger, within its slip (#216)."""
RECONCILE_EVERY = timedelta(seconds=10)
"""How often a trade that should be flat, but is not by the order client's state, asks the
exchange (#175): only in that state, so a normal tick makes no call."""
HALT_CHECK_EVERY = timedelta(seconds=2)
"""How often a stop halt is checked against the exchange to lift it (C7, PRD v3.33)."""
EXCHANGE_FLAT = "exchange flat"
"""`trade closed`'s reason when trading was halted, the bot's own fills still holding the trade
open, and the exchange showed it flat (#242): a close the bot never saw, such as a stop fill lost
during a reconnect."""
NOT_CONNECTED_ALARM = timedelta(minutes=2)
"""The order client not ready for longer than this: an ERROR in the log (#242)."""
NOT_CONNECTED_EVERY = timedelta(minutes=1)
"""How often that ERROR is repeated while the client stays not ready."""
HEALTH_EVERY = timedelta(seconds=10)
"""How often the bot stamps that its order client is connected (the compose healthcheck)."""
NO_BUYS_PREFIX = playbook.NO_BUYS_NEGATIVE.split("{wall}")[0]
"""The negative-gamma refusals' reasons start so ("negative gamma: no buys at ")."""


def perpetual_taker_fee(summary: dict[str, Any]) -> float | None:
    """The perpetual's taker fee from `get_account_summary` (`extended`: its `fees` list), or
    None when it is not there: the drawdown cap then uses the constitution's (#152)."""
    for fee in summary.get("fees") or ():
        if not isinstance(fee, dict) or fee.get("instrument_type") != "perpetual":
            continue
        with contextlib.suppress(KeyError, TypeError, ValueError):
            value = float(fee["taker_fee"])
            if 0 <= value < 0.01:
                return value
    return None


def trade_number(decision_time: datetime) -> int:
    """The trade's number: its decision's 5-minute index since 1970 (unique, one per close)."""
    return int(decision_time.timestamp()) // int(FIVE_MIN.total_seconds())


@dataclass(frozen=True)
class ExitMeta:
    """The exits' ladder between closes (`exits.Position` without its slices)."""

    steps_taken: int = 0
    base: float | None = None
    exited: float = 0.0
    used: frozenset[str] = frozenset()
    runner_target: tuple[float, float] | None = None
    current: tuple[str, ...] = ()
    closing: tuple[tuple[str, int, tuple[str, ...]], ...] = ()
    """Slices an exit filled in part: their remainder rests at that exit (#210)."""
    added: bool = False
    """The breakout add was placed (#210: once per trade)."""
    own_stops: frozenset[str] = frozenset()
    """The re-entered slices' entry labels (#262): each keeps its own stop."""

    @classmethod
    def of(cls, position: exits.Position) -> "ExitMeta":
        return cls(
            position.steps_taken,
            position.base,
            position.exited,
            position.used,
            position.runner_target,
            position.current,
            position.closing,
            position.added,
            position.own_stops,
        )

    @classmethod
    def from_journal(cls, record: dict[str, Any] | None) -> "ExitMeta":
        if record is None:
            return cls()
        target = record.get("runner_target")
        return cls(
            steps_taken=int(record.get("steps_taken") or 0),
            base=record.get("base"),
            exited=float(record.get("exited") or 0.0),
            used=frozenset(record.get("used") or ()),
            runner_target=None if target is None else (float(target[0]), float(target[1])),
            current=tuple(record.get("current") or ()),
            closing=tuple(
                (str(c[0]), int(c[1]), tuple(str(n) for n in c[2]))
                for c in record.get("closing") or ()
            ),
            added=bool(record.get("added")),
            own_stops=frozenset(record.get("own_stops") or ()),
        )


@dataclass
class OpenTrade:
    trade: int
    run: str
    direction: Direction
    build: Build
    meta: ExitMeta = ExitMeta()
    exit_steps: dict[str, int] = field(default_factory=dict)  # exit label -> step
    exit_levels: dict[str, tuple[str, ...]] = field(default_factory=dict)  # resting exit -> levels
    exit_reasons: dict[str, str] = field(default_factory=dict)  # resting exit -> plan's reason
    closes: dict[str, str] = field(default_factory=dict)  # close-all label -> reason
    entry_marks: dict[str, str] = field(default_factory=dict)  # entry label -> "E1"...
    fills_seen: set[str] = field(default_factory=set)  # Deribit trade ids journaled
    marked: set[str] = field(default_factory=set)  # exit orders and stop seconds marked
    last_stops: list[dict[str, float]] = field(default_factory=list)
    card: dict[str, Any] | None = None
    x5: tuple[float, float] | None = None  # the next wall range now: the last exit's target
    beyond_x5: tuple[float, float] | None = None  # the range after it: the runner's
    add_label: str | None = None  # the breakout add's entry while it works (#210)
    test: bool = False  # a test trade (#227): fixed when it opened
    pb_state: pullback.State = field(default_factory=pullback.State)  # #222: its setup
    pb_arm: pullback.Check | reentry.Signal | None = None
    """Live: a pullback slice's or a re-entry's signal (#262) until the next 5 min close."""
    pb_label: str | None = None  # live: the pullback slice's working entry
    pb_shadow: list[pullback.ShadowSlice] = field(default_factory=list)  # shadow mode
    re_state: reentry.State = field(default_factory=reentry.State)  # #262: its re-entries
    re_timers: dict[str, datetime | None] = field(default_factory=dict)
    """#267: each filled re-entry's label -> the 30 s close its time stop reads (None: done)."""
    re_watch: reentry.Watch | None = None
    """v3.34: the candle running after the re-entry's entry candle, while armed."""
    intra_seed: intra_candle.Seed | None = None
    """v3.37 (#311): the forming 5-minute candle's start values, from the last 5-minute close."""
    intra_armed: datetime | None = None
    """v3.37: the forming candle (its open) a touch inside it already armed: once a candle."""
    intra_seen: datetime | None = None
    """v3.37: the newest flow second the touch test read."""
    intra_noted: datetime | None = None
    """v3.37: the forming candle whose refused touch is journaled (once a candle)."""
    guarded: dict[str, float] = field(default_factory=dict)  # exit label -> price the guard kept
    stop_closed: dict[str, str] = field(default_factory=dict)
    """C7 (#281): entry label -> the market close sent because its stop could not be placed."""
    taken_over: TakenOver | None = None
    """PRD E9: the owner took it over; the bot no longer manages it (`Bot._managed`)."""

    @property
    def side(self) -> exits.Side:
        return "long" if self.direction == "buy" else "short"


class Bot:
    """One asset's bot on one order client."""

    def __init__(
        self,
        client: DeribitOrderClient,
        stores: Stores,
        journal: BotJournal,
        control: Control,
        *,
        constitution: ConstitutionConfig | None = None,
        entry_settings: EntrySettings | None = None,
        exit_settings: exits.ExitSettings | None = None,
        continuation_settings: continuation.ContinuationSettings | None = None,
        shadow: ShadowRunner | None = None,
        trading_mode: RuntimeMode | None = None,
        pullback_settings: PullbackSettings | None = None,
        flow_exits: FlowExitShadow | None = None,
        flow_state: FlowStateShadow | None = None,
        reentry_settings: reentry.ReentrySettings | None = None,
        manual_channel: Channel | None = None,
        entry_filter_shadow: bool = True,
        edge_exit: EdgeExitShadow | None = None,
        takeover_path: BotPathShadow | None = None,
        direction: DirectionShadows | None = None,
        dte1: Dte1Shadow | None = None,
    ) -> None:
        self.client = client
        self.stores = stores
        self.journal = journal
        self.control = control
        self.asset = stores.asset
        self.config = constitution or ConstitutionConfig()
        self.entry_settings = entry_settings or entries.DEFAULT_SETTINGS
        self.exit_settings = exit_settings or exits.DEFAULT_EXIT_SETTINGS
        self.continuation_settings = continuation_settings or continuation.DEFAULT_CONTINUATION
        self.continuation: continuation.Watch | None = None
        """A confirmed trend continuation waiting for its pullback (#143)."""
        self.entry_orders = EntryOrders(client, journal.path(datetime.now(UTC)))
        self.entry_orders.tag = journal.tag_line  # a test trade's lines say so (#227)
        self.trading_mode = trading_mode
        """The owner's test-mode switch (#227); None: always counted (a replay, a test)."""
        self.ledger = LedgerReader(journal.root, stores.asset)
        self.test_ledger: ModeLedger | None = None
        """The test trades' fills, reread with the balance: what the counted P&L leaves out."""
        self.down_fills: set[str] = set()
        """The account's trades a restart replayed that the journal did not hold (#393): their
        `fill` lines say `while_down`."""
        self.late_journaled: set[str] = set()
        """The entries sent as a limit after a passed trigger whose line is written (#216)."""
        self.trade: OpenTrade | None = None
        self.mode: Mode | None = None
        self.reading: AccountReading | None = None
        self.taker_fee: float | None = None
        """The perpetual's taker fee as the account summary quoted it (None: not quoted)."""
        self.account_at: datetime | None = None
        self.last_30s: datetime | None = None
        self.flow_seen: datetime | None = None  # the flow second the gate last read
        self.flat_after_close_all = False
        self.market: exits.Market5m | None = None
        """The last 5-minute close's levels: where the resting exits rest (#130)."""
        self.levels_5m: dict[str, Any] = {}
        """The same close as the journal's evidence (#154): its indicators and its swings."""
        self.profile_5m: dict[str, Any] = {}
        """The anchored volume profile at the same close (#247, `vp_...`): recorded only."""
        self.reconciled_at: datetime | None = None
        self.halt_checked_at: datetime | None = None  # the last stop-halt check (C7)
        """When the exchange was last asked whether a trade that should be flat is (#175)."""
        self.exchange_flat = False
        """That ask's answer, kept until the next one (#242)."""
        self.not_ready_since: datetime | None = None
        self.reconnects_seen = 0
        self.client.on_in_flight = self._write_in_flight  # #393: what a deploy waits for
        """#393: the order client's reconnects already journaled (`_journal_reconnect`)."""
        """Since when the order client has not been ready (#242); None while it is."""
        self.not_ready_alarm_at: datetime | None = None
        self.health_at: datetime | None = None
        """When the bot last stamped its order client connected (#242)."""
        self.shadow = shadow
        self.shadow_s = 0.0
        """The seconds the last tick spent in the shadows (#290)."""
        self.flow_exits = flow_exits
        """The flow-trailed last target and the reversal exit in shadow (#248): journal only."""
        self.edge_exit = edge_exit
        self.takeover_path = takeover_path
        """The bot's own path after a takeover (PRD E9, item 6): shadow, journal only."""
        """The range edge as the first target of the continuation pullbacks, in shadow (PRD
        v3.43): the live trade's exits copied with `first_exit_target="edge"`, journal only."""
        self.direction = direction
        """The sigma distance and the Wyckoff phase on every decision, and the direction shadows
        "sigma defence" and "phase A" (PRD v3.48): recorded and journal only, never an order."""
        self.dte1 = dte1
        """The 1DTE walls in shadow (PRD v3.50): the playbook on the next day's expiry's walls,
        its own simulated trade, journal only, never an order."""
        self.flow_state = flow_state
        """The open trade's flow state in shadow (#325): `flow state` lines only, from the rows
        the tick already read (`read_rows`), never a read of its own."""
        self.read_rows: list[FlowRow] | None = None
        """Every flow read this tick made (`_flow_rows`): the newest, for the flow state."""
        self.pullback_settings = pullback_settings or pullback.DEFAULT_PULLBACK
        """Pullback slices (#222): off, shadow (journalled, never an order) or live."""
        self.reentry_settings = reentry_settings or reentry.DEFAULT_REENTRY
        """Re-entries (#262, §7): the trend-following RSI, the VWAP retest."""
        self.last_price: float | None = None
        """The last 30 s close: the guard keeps the resting exits on the right side of it."""
        self.re_second: datetime | None = None
        """v3.34: the second the re-entry's watch last read the flow (once a second)."""
        self.tick_rows: list[FlowRow] | None = None
        """The flow rows this tick already read (the build's gate, the re-entry's watch): the
        touch inside the forming candle reads its prices from them, never the store (#311)."""
        self.intra_second: datetime | None = None
        """v3.37: the second the touch inside the forming candle was last tested."""
        self.manual = ManualDesk(self, manual_channel or Channel(journal.root, stores.asset))
        """The owner's manual trades from the monitor (#269, C13): executed here, one writer."""
        """Defended levels in shadow mode (#178): built without the order client, it only
        journals hypothetical trades; it runs after the bot's own work and never raises."""
        self.entry_filter_shadow = entry_filter_shadow
        """The owner's 24/12 entry conditions in shadow (`trading/entry_filter.py`): one
        `entry filter` line at each 5-minute close, recorded only, no rule reads it."""
        self.entry_refusal: str | None = None
        """The first slice refusal (a C-rule) the entries journaled since the last 5-minute
        decision: the entry filter's line names it."""

    # --- start ------------------------------------------------------------------------------

    async def start(self, now: datetime) -> None:
        """Reconcile with the exchange: take over the journal's open trade, or start flat.

        A position or orders the journal does not name are adopted (#393, `_adopt_found`).
        Raises `StartupRefused` when the exchange cannot be made to agree (see its docstring);
        the refusal is journaled first.
        """
        down_since = self.journal.last_time(now)  # #393: the last line before this start
        found_now = found.trade_number(now)
        journaled = self.journal.open_trade(now)
        manual = manual_journaled(self.journal, now)  # #269: an open manual trade
        try:
            for run in {t.run for t in (journaled, manual) if t is not None}:
                if run != self.client.state.run:
                    raise ValueError(
                        f"the open trade is run {run}'s; the client runs as {self.client.state.run}"
                    )
            parts = [] if journaled is None else [adoption(journaled, self.client.state.instrument)]
            if manual is not None:
                parts.append(manual_adoption(manual))
            adopted = merge_adoptions(parts)
            if adopted is None:
                await self.client.start()
                if self.client.found is not None:  # #393: the account is the bot's alone
                    await self._adopt_found(self.client.found, now)
                    journaled = self.journal.open_trade(now)  # the found trade, if any
            else:
                await self.client.resume(adopted)
        except Exception as error:
            self.journal.write(now, bj.BOT, status="refused", reason=str(error))
            raise
        self.mode = self.control.read()
        switch = self._switch_changed(now)
        self.continuation = continuation.watch_from_record(self.journal.continuation(now))
        last = self.stores.last_closed(THIRTY_S, now)
        self.last_30s = last.end if last else bucket_start(now, THIRTY_S)
        if manual is not None:
            self.manual.restore(manual)
        moved: list[str] = []
        if journaled is not None:
            await self._restore(journaled, now)
            self.down_fills = {f.trade_id for f in self.client.state.fills} - journaled.fills
            self._takeover_position(journaled)
            moved = await self._finish_stop_moves(journaled)
            self.market = self._market(now)
            managed = self._managed()
            if managed is not None and last is not None:
                self._aim(managed, last.close, now)
            await self._rest_exits(now)  # the resting exits match by label: none placed twice
            await self._reconcile_on_start(journaled, now)
            if self.trade is not None:  # the fills and the card as the exchange holds them (#393)
                self._journal_fills(self.trade, now)
                self._journal_stops(self.trade, now)
                self._journal_card(self.trade, now)
        self.journal.write(
            now,
            bj.BOT,
            status="resumed" if journaled or manual else "started",
            run=self.client.state.run,
            trade=journaled.trade if journaled else None,
            manual_trade=manual.trade if manual else None,
            stopped=self.mode,
            trading_mode=None if switch is None else switch.mode,
            reason=(
                (
                    f"took over manual trade {manual.trade} from the journal and the exchange"
                    if manual
                    else "flat account: no position, no open order"
                )
                if journaled is None
                else f"trade {journaled.trade} {RECONCILED}"
                if self.trade is None
                else f"trade {journaled.trade} {FOUND_RULE}: the bot's, managed as any trade"
                if journaled.found and journaled.trade == found_now
                else f"took over trade {journaled.trade} from the journal and the exchange"
            ),
            reconciled=self._reconciled(down_since, moved, now),
        )
        await self._read_account(now)

    def _reconciled(
        self, down_since: datetime | None, moved: list[str], now: datetime
    ) -> dict[str, Any]:
        """The start line's `reconciled` (#393): what the order client read on the exchange and
        did (`Reconciliation`), the stop moves finished, and how long the bot was down (from
        the journal's last line before this start)."""
        found = self.client.reconciliation
        record = (
            found.record()
            if found is not None
            else {"position": self.client.state.position, "orders": [], "fills": [], "sent": []}
        )
        return {
            **record,
            "fills_while_down": sorted(self.down_fills),
            "stops_moved": moved,
            "down_since": down_since,
            "down_s": None if down_since is None else round((now - down_since).total_seconds(), 1),
            # #393: journal lines a power cut tore, skipped (`BotJournal.lines`): `<file>:<n>`
            "torn_lines": list(self.journal.torn),
        }

    def _write_in_flight(self, count: int, now_ms: int) -> None:
        """#393: the order requests in flight, for `adl-guard` (a deploy waits only for them
        and for the walls, not for a trade open): `health/<ASSET>-orders.json`, rewritten as
        each order request goes out or is answered (a few a minute)."""
        at = datetime.fromtimestamp(now_ms / 1000, UTC)
        try:
            health.write_orders_in_flight(self.journal.root, self.asset, count, at)
        except OSError as error:
            log.warning("in-flight flag not written: %s", error)

    def _journal_reconnect(self, now: datetime) -> None:
        """#393: after an outage the order client read the exchange again (`client.
        _reconcile_after_gap`): the `bot` line `reconnected`, "reconciled while down", with what
        it read and did and how long it was down. Fills replayed are the trade's fills while
        down (`while_down` on their `fill` lines, written by the next sync)."""
        found = self.client.reconciliation
        record = found.record() if found is not None else {}
        down = up = None
        if self.client.gap is not None:
            lost_ms, back_ms = self.client.gap
            down = datetime.fromtimestamp(lost_ms / 1000, UTC)
            up = datetime.fromtimestamp(back_ms / 1000, UTC)
        fills = list(record.get("fills", []))
        self.down_fills |= set(fills)
        halted = self.client.halted
        self.journal.write(
            now,
            bj.BOT,
            status="reconnected",
            reason=f"{RECONCILED_WHILE_DOWN}: {len(fills)} fill(s) replayed, "
            f"{len(record.get('sent', []))} order(s) sent"
            + (f"; halted: {halted}" if halted else ""),
            reconciled={
                **record,
                "fills_while_down": sorted(fills),
                "down_since": down,
                "down_s": None if down is None or up is None else (up - down).total_seconds(),
            },
        )
        self.manual.dirty = True

    def _takeover_position(self, journaled: JournaledTrade) -> None:
        """A trade taken over before the restart gets back the position the bot held at the
        takeover (#393), so the bot-path shadow can still start when the bot died before its
        first line: the slices as they are now, each with the stop the `takeover` line's orders
        show. Only when nothing filled since: the open USD is the line's `open` and no fill
        was replayed; otherwise it stays unknown (None) and there is no bot path."""
        trade = self.trade
        record = journaled.taken_over
        if trade is None or trade.taken_over is None or record is None:
            return
        position = self.position()
        open_at = record.get("open")
        if position is None or self.down_fills or not isinstance(open_at, int | float):
            return
        if abs(position.size - float(open_at)) > EPSILON:
            return
        stops = {
            str(o.get("label", "")).removesuffix(bj.STOP_SUFFIX): float(o["price"])
            for o in record.get("orders") or ()
            if isinstance(o, dict) and o.get("role") == "stop" and o.get("price") is not None
        }
        slices = tuple(replace(s, stop=stops.get(s.label, s.stop)) for s in position.slices)
        trade.taken_over = replace(trade.taken_over, position=replace(position, slices=slices))

    async def _adopt_found(self, what: Found, now: datetime) -> None:
        """#393 (`bot/found.py`): a position the journal does not name becomes the bot's trade,
        "found on the exchange", its lines written before anything is sent; orders that fit it
        are adopted, the others cancelled, each journaled `found`. A flat account's orders are
        all cancelled. No average price from the exchange: refused (never guessed)."""
        run = self.client.state.run
        if abs(what.position) > EPSILON and what.average is None:
            raise StartupRefused(
                f"refusing to trade: a position of {what.position:g} USD the journal does not "
                "name, and the exchange gave no average price to manage it from"
            )
        planned = found.plan(what, now)
        if planned is None:
            flat = "the account is flat: it could only open a position"
            for order in what.orders:
                self._journal_found(now, None, order, "cancelled", reason=flat)
            await self.client.adopt_found(None, what.orders)
            return
        number, direction, average = planned.trade, planned.direction, planned.average
        request_label = f"adl-{run}-{number}-1"
        if planned.stop_order is not None:
            stop = float(planned.stop_order["trigger_price"])
            stop_reason = f"stop {stop:g}: the stop resting on the exchange, kept"
            trade_range = self._found_range(average, now) or (average, average)
        else:
            stop, stop_reason, trade_range = self._found_stop(direction, average, now)
        side = "long" if direction == "buy" else "short"
        reason = (
            f"{FOUND_RULE}: a {side} of {planned.amount:g} USD at {average:g} the journal did not "
            "name; the account is the bot's alone (decision 2026-12-28): managed as any trade, "
            "its exits the live rules, no new slice"
        )
        self.journal.write(now, bj.TRADE, trade=number, run=run, direction=direction,
                           decided_at=now, range=list(trade_range), last_close=average,
                           reason=reason, rule=FOUND_RULE, stop=stop, stop_reason=stop_reason,
                           found=True)  # fmt: skip
        self.journal.write(now, "slice", trade=number, direction=direction, slice=1,
                           trigger=average, limit=average, stop=stop, amount=planned.amount,
                           found=True, reason=reason)  # fmt: skip
        aliases: list[tuple[str, str]] = []
        exits_: list[tuple[str, tuple[tuple[str, float], ...]]] = []
        if planned.stop_order is not None:
            stop_label = request_label + bj.STOP_SUFFIX
            aliases.append((str(planned.stop_order["order_id"]), stop_label))
            self._journal_found(now, number, planned.stop_order, "adopted", role="stop",
                                label=stop_label, reason=stop_reason)  # fmt: skip
        for step, order in enumerate(planned.exits, start=1):
            label = self.client.state.exit_label(number, step)
            amount = float(order.get("amount") or 0.0) - float(order.get("filled_amount") or 0)
            allocations = ((request_label, amount),)
            aliases.append((str(order["order_id"]), label))
            exits_.append((label, allocations))
            self._journal_found(now, number, order, "adopted", role="exit", label=label,
                                reason="a reduce-only limit that fits the position: the "
                                "live plan moves, resizes or cancels it")  # fmt: skip
            self.journal.write(now, bj.EXIT_ORDER, trade=number, step=step, label=label,
                               action="adopt", price=order.get("price"), amount=amount,
                               allocations=list(allocations))  # fmt: skip
        for order in planned.cancel:
            self._journal_found(now, number, order, "cancelled",
                                reason="it does not fit the position")  # fmt: skip
        ended = f"{FOUND_RULE}: its build counts as finished, no new slice"
        self.journal.write(now, "build ended", trade=number, direction=direction, reason=ended)
        self._mark(now, "entry", now, average, direction, "E1", number, amount=planned.amount,
                   order=request_label, reason=reason)  # fmt: skip
        request = EntryRequest(number, 1, direction, planned.amount, average, stop, average)
        adopted = Adoption(
            ((request_label, request),),
            tuple(exits_),
            math.floor(now.timestamp() * 1000),
            found=((request_label, planned.amount, average),),
            aliases=tuple(aliases),
        )
        await self.client.adopt_found(adopted, planned.cancel)

    def _journal_found(
        self, now: datetime, trade: int | None, order: Mapping[str, Any], action: str, **fields: Any
    ) -> None:
        self.journal.write(now, bj.FOUND, trade=trade, action=action,
                           order_id=str(order.get("order_id")), order_label=order.get("label"),
                           order_type=order.get("order_type"), direction=order.get("direction"),
                           amount=order.get("amount"), price=order.get("price"),
                           trigger_price=order.get("trigger_price"), **fields)  # fmt: skip

    def _found_range(self, price: float, now: datetime) -> tuple[float, float] | None:
        """The ranked wall range (either side) holding `price` now, or None."""
        walls = self.stores.walls_at(now)
        if walls is None:
            return None
        ranges = [(w.low, w.high) for w in (*walls.put_walls, *walls.call_walls)]
        return found.range_holding(price, ranges)

    def _found_stop(
        self, direction: Direction, average: float, now: datetime
    ) -> tuple[float, str, tuple[float, float]]:
        """A found position's stop (#393) when none rests: the playbook's stop rule (E4 §4,
        `entries.initial_stop`) at the wall range holding the average, from the 5-minute swings;
        without its inputs, C7's protective stop at the manual bracket's distance. Its reason,
        and the range the trade keeps (the average alone when there is none)."""
        held = self._found_range(average, now)
        missing = "no ranked wall range holds the average"
        if held is not None:
            try:
                history = self.stores.closed(FIVE_MIN, now - HISTORY, now)
                swings = indicator_set(history, self.entry_settings.swing_fractal).swings
                stop, why = entries.initial_stop(direction, swings, average, now, *held)
                rule = f"the playbook's stop rule at the range {held[0]:g}-{held[1]:g}"
                return stop, f"{why} ({rule})", held
            except ValueError as error:
                missing = f"the 5-minute swings were not read ({error})"
        stop = manual_rules.stop_for(direction, average)
        points = manual_rules.DEFAULT_MANUAL.stop_points
        why = (
            f"stop {stop:g} = C7's protective stop, {points:g} points from the average: the "
            f"playbook's stop rule had no input ({missing})"
        )
        return stop, why, (average, average)

    async def _finish_stop_moves(self, journaled: JournaledTrade) -> list[str]:
        """A stop move the journal wrote and the exchange never got (#393): the bot died between
        the line and the edit, or between two slices' edits of one break-even move. A stop still
        resting where the move started (or anywhere but its target, for a move with no known
        start) is moved now; one resting elsewhere was moved since and stays. Returns the entry
        labels moved."""
        state = self.client.state
        moved = []
        for label, (old, new) in sorted(journaled.stop_moves.items()):
            entry = state.entries.get(label)
            stop = None if entry is None else entry.stop
            if stop is None or not stop.resting or stop.exchange_trigger is None:
                continue
            at = stop.exchange_trigger
            if abs(at - new) <= EPSILON or (old is not None and abs(at - old) > EPSILON):
                continue
            log.warning("restart: stop %s rests at %g, the journal moved it to %g", label, at, new)
            try:
                await self.client.move_stop(label, new)
            except ERRORS as error:
                log.error("restart: stop %s not moved to %g: %s", label, new, error)
                continue
            moved.append(label)
        return moved

    async def _reconcile_on_start(self, journaled: JournaledTrade, now: datetime) -> None:
        """The journal's open trade, flat on the exchange with no order resting, is closed (#175).

        `resume` already read the exchange: its position matches the bot's fills and its open
        orders are linked, so no call is made here. A trade still waiting for its first slice
        (nothing filled, the build open) is not closed: the next close places that slice."""
        trade = self.trade
        if trade is None:
            return
        if journaled.ended is None and not self._has_fills(trade):
            return
        state = self.client.state
        if abs(state.position) <= EPSILON and not self._resting_orders():
            await self._finish(trade, RECONCILED, now)

    async def _restore(self, journaled: JournaledTrade, now: datetime) -> None:
        state = self.client.state
        labels = {n: journaled.label(n) for n in journaled.slices}
        self.entry_orders.labels.update({(journaled.trade, n): lab for n, lab in labels.items()})
        slices = []
        pending = None
        working = [
            n
            for n, js in journaled.slices.items()
            if (e := state.entries.get(labels[n])) is not None
            and e.state in OPEN_STATES
            and not js.extra  # a pullback slice's or an add's entry is not the build's (#222)
        ]
        for number, js in sorted(journaled.slices.items()):
            entry = state.entries.get(labels[number])
            if entry is None:
                continue
            if entry.state in OPEN_STATES and number == max(working, default=0) and not js.extra \
                    and journaled.ended is None:  # fmt: skip
                # the working stop keeps working (#129); its fill is counted at the next close
                pending = entries.Slice(
                    number, js.trigger, js.limit, js.stop, js.amount, js.placed_at
                )
                continue
            if entry.state in OPEN_STATES:  # not the build's working stop: nothing should rest
                with contextlib.suppress(*ERRORS):
                    await self.client.cancel_entry(entry.label)
            if entry.filled > EPSILON:
                stop = entry.stop.trigger_price if entry.stop else js.stop
                slices.append(
                    entries.Slice(
                        number,
                        js.trigger,
                        js.limit,
                        stop,
                        js.amount,
                        js.placed_at,
                        entry.filled,
                        state.fill_price(entry.label),
                    )
                )
        build = Build(
            trade=journaled.trade,
            direction=journaled.direction,
            decided_at=journaled.decided_at,
            range_low=journaled.range_low,
            range_high=journaled.range_high,
            # with nothing working, the next close places the next slice: never twice at one
            last_close=None,
            rejection=journaled.rejection,
            slices=tuple(slices),
            pending=pending,
            stop=journaled.trade_stop,
            orders=max(journaled.slices, default=0),
            ended=journaled.ended,
            continuation=journaled.continuation_stop is not None,
            # the trade's one stop (E4 §4): as journaled when it was decided, or where its
            # filled slices' stops rest
            fixed_stop=journaled.initial_stop or journaled.trade_stop,
        )
        meta = ExitMeta.from_journal(journaled.exit_state)
        reentered = frozenset(labels[n] for n, js in journaled.slices.items() if js.reentry)
        if not reentered <= meta.own_stops:  # #393: died before the `exit state` line
            meta = replace(meta, own_stops=meta.own_stops | reentered)
        self.trade = OpenTrade(
            trade=journaled.trade,
            run=journaled.run,
            direction=journaled.direction,
            build=build,
            meta=meta,
            exit_steps={label: step for label, (step, _) in journaled.exits.items()},
            exit_levels=dict(journaled.exit_levels),
            entry_marks=dict(journaled.entry_marks),
            fills_seen=set(journaled.fills),
            last_stops=list(journaled.last_stops),
            test=journaled.test,
            taken_over=journaled_takeover(journaled.taken_over),  # PRD E9: it stays the owner's
            # #393: the rules' per-trade state, rebuilt from the journal, not reset by a restart
            pb_state=pullback.State(
                trend_seen=journaled.pb_signals > 0 or journaled.pb_ended is not None,
                ended=journaled.pb_ended,
                signals=journaled.pb_signals,
            ),
            re_state=reentry.State(vwap_used=journaled.re_vwap_used, signals=journaled.re_signals),
            re_timers=dict.fromkeys(journaled.re_time_stopped),  # None: its time stop ran
        )
        if journaled.test:
            self.journal.test_trades.add(journaled.trade)  # its mode is kept (#227)
        # #398: a slice the journal never closed (replaced by the next, or its cancel line lost)
        # and that the exchange neither holds nor filled is closed now, journaled
        unseen = set(self.client.unseen)
        for number, js in sorted(journaled.slices.items()):
            if labels[number] in unseen and not js.closed:
                self._entry_event(self.trade, now, entries.CANCELLED,
                                  f"slice {number}: {NOT_AT_RESTART}, never filled: closed",
                                  number, label=labels[number])  # fmt: skip

    # --- the loop ---------------------------------------------------------------------------

    def _managed(self) -> OpenTrade | None:
        """The open trade the bot manages: None with no trade, or when the owner took it over
        (PRD E9, decision 2026-12-28). The one gate of every step that places, moves, takes or
        cancels an order of the trade: its stops, exits, slices and re-entries."""
        trade = self.trade
        return trade if trade is not None and trade.taken_over is None else None

    async def tick(self, now: datetime) -> None:
        self.tick_rows = None
        self.read_rows = None
        self._watch_connection(now)
        await self._control(now)
        if self.account_at is None or now - self.account_at >= ACCOUNT_EVERY:
            await self._read_account(now)
        state = self.account_state(now)
        due = close_all_due(replace(state, kill_switch=self.mode == "flatten"), now, self.config)
        if due is not None:
            await self._close_all(due, now)
        await self.manual.run_commands(now)  # #269: the owner's clicks first, within a tick
        for candle in self._new_closes(now):
            await self._on_30s(candle, now)
            # a close re-arms the 30 s entries and re-reads the targets: the monitor's lines
            # move with this tick's state, not the next heartbeat's
            self.manual.dirty = True
        await self._on_flow(now)
        await self._reentry_watch(now)
        await self._intra_tick(now)
        await self._sync(now)
        await self.manual.sync(now)
        await self._lift_stop_halt(now)
        self.manual.write_state(now)
        self._shadows(now)

    def _shadows(self, now: datetime) -> None:
        """The shadows, last in the tick (#290): each reads a few closes per tick (`shadow/
        budget.py`) and never raises; a tick that spent more than `SHADOW_SLOW_S` in them logs
        a warning with each one's share, so a slow shadow shows in the bot's log."""
        spent: dict[str, float] = {}
        start = perf_counter()
        if self.shadow is not None:
            self.shadow.tick(now)
            spent["runner"] = perf_counter() - start
        if self.flow_exits is not None:
            began = perf_counter()
            self.flow_exits.tick(now, self.trade, self.position)
            spent["flow exits"] = perf_counter() - began
        if self.edge_exit is not None:
            began = perf_counter()
            self.edge_exit.tick(now, self.trade, self.position, self.exit_rules)
            spent["edge first exit"] = perf_counter() - began
        if self.takeover_path is not None:
            began = perf_counter()
            self.takeover_path.tick(now, self.trade, self.position, self.exit_rules)
            spent["bot path after takeover"] = perf_counter() - began
        if self.direction is not None:
            began = perf_counter()
            self.direction.tick(now, self.last_30s, lambda _at: self._context(now), self.exit_rules)
            spent["direction"] = perf_counter() - began
        if self.dte1 is not None:
            began = perf_counter()
            self.dte1.tick(now, self.last_30s, lambda _at: self._context(now), self.exit_rules)
            spent["1DTE walls"] = perf_counter() - began
        if self.flow_state is not None:
            began = perf_counter()
            self.flow_state.observe(now, self.trade, self.read_rows, self._flow_levels)
            spent["flow state"] = perf_counter() - began
        total_s = perf_counter() - start
        self.shadow_s = total_s
        if total_s > SHADOW_SLOW_S:
            log.warning(
                "shadows: %.0f ms in one tick (over %.0f ms): %s",
                total_s * 1000,
                SHADOW_SLOW_S * 1000,
                ", ".join(f"{name} {s * 1000:.0f} ms" for name, s in spent.items()),
            )

    def _flow_rows(self, now: datetime) -> list[FlowRow]:
        """The recent flow rows (`Stores.flow_rows`), kept as this tick's `read_rows` so the
        flow state's shadow (#325) reads them without a store read of its own."""
        rows = self.stores.flow_rows(now)
        self.read_rows = rows
        return rows

    def _flow_levels(self) -> tuple[tuple[float, ...], float | None]:
        """The open trade's resting exits' prices and its stop, for the flow state's
        risk/return (#325): asked only when a `flow state` line is written."""
        trade = self.trade
        if trade is None:
            return (), None
        stop = trade.build.stop if trade.build.stop is not None else trade.build.fixed_stop
        position = self.position()
        if position is None or self.market is None or position.size <= EPSILON:
            return (), stop
        resting = exits.resting_exits(position, self.market, self.exit_rules)
        return tuple(e.price for e in resting), stop

    def _watch_connection(self, now: datetime) -> None:
        """A long disconnect is loud (#242): the order client not ready for more than two
        minutes logs an ERROR once a minute (`connection_ok` is already false, so no entry), and
        the stamp the compose healthcheck reads is renewed only while it is ready."""
        if self.client.reconnects != self.reconnects_seen:
            self.reconnects_seen = self.client.reconnects
            self._journal_reconnect(now)
        if self.client.ready.is_set():
            if self.not_ready_since is not None and self.not_ready_alarm_at is not None:
                log.info("order client connected again after %s", now - self.not_ready_since)
            self.not_ready_since = self.not_ready_alarm_at = None
            if self.health_at is None or now - self.health_at >= HEALTH_EVERY:
                self.health_at = now
                try:
                    health.write_bot_connected(self.journal.root, self.asset, now)
                except OSError as error:
                    log.warning("health stamp not written: %s", error)
            return
        if self.not_ready_since is None:
            self.not_ready_since = now
        down = now - self.not_ready_since
        if down <= NOT_CONNECTED_ALARM:
            return
        if self.not_ready_alarm_at is None or now - self.not_ready_alarm_at >= NOT_CONNECTED_EVERY:
            self.not_ready_alarm_at = now
            log.error(
                "order client not connected for %d s: no new entry; %s",
                down.total_seconds(),
                f"trading halted: {self.client.halted}" if self.client.halted else "reconnecting",
            )

    def _switch_changed(self, now: datetime) -> ModeReading | None:
        """The owner's test-mode switch when it changed since the last call (#227)."""
        return None if self.trading_mode is None else self.trading_mode.changed(now)

    def _next_is_test(self, now: datetime) -> bool:
        """A trade opened now is a test trade: the switch says `test` (#227)."""
        return self.trading_mode is not None and self.trading_mode.current(now).mode == TEST

    async def apply_control(self, now: datetime) -> None:
        """Read the owner's switch now (#269: the monitor's auto toggle just wrote it)."""
        await self._control(now)

    async def _control(self, now: datetime) -> None:
        switch = self._switch_changed(now)
        if switch is not None:
            trade = self.trade
            self.journal.write(
                now,
                bj.BOT,
                status="trading mode changed",
                trading_mode=switch.mode,
                reason=(
                    "test: new trades are test trades, in no metric, with their own limits"
                    if switch.mode == TEST
                    else "counted: new trades count in the metrics"
                )
                + (
                    f"; the open trade {trade.trade} stays {'test' if trade.test else 'counted'}"
                    if trade is not None
                    else ""
                ),
                problem=switch.problem,
            )
        mode = self.control.read()
        if mode != self.mode:
            self.mode = mode
            what = {None: "started", "pause": "paused", "flatten": "flattening"}[mode]
            self.journal.write(
                now,
                bj.BOT,
                status=what,
                reason=(
                    "start-bot: entries allowed again"
                    if mode is None
                    else "stop-bot: no new entries; the open position keeps its stops"
                    if mode == "pause"
                    else "stop-bot --flatten: the kill switch (C11), cancel, flatten, stay idle"
                ),
            )
        trade = self.trade
        if mode is not None and trade is not None and trade.build.ended is None:
            await self._end_build(f"stopped by the owner ({mode}): no new entries", now)

    async def _read_account(self, now: datetime) -> None:
        self.account_at = now
        try:
            summary = await self.client.account_summary(self.asset)
            coin = float(summary["margin_balance"])
            usd = summary.get("total_margin_balance_usd")
            if usd is None:
                usd = coin * await self.client.index_price(self.asset)
            margin = summary.get("initial_margin")
            self.taker_fee = perpetual_taker_fee(summary)
            self.reading = AccountReading(
                as_of=now,
                currency=str(summary.get("currency", self.asset)),
                balance_coin=coin,
                balance_usd=float(usd),
                initial_margin=None if margin is None else float(margin),
            )
        except (*ERRORS, KeyError) as error:
            log.warning("account not read: %s", error)
        day = now.astimezone(UTC).date()
        try:
            self.test_ledger = self.ledger.read(week_start(day), day)
        except (OSError, ValueError) as error:
            log.warning("test trades not read: %s", error)

    def account_state(self, now: datetime) -> AccountState:
        """What the constitution reads now: the books, the balance, the feeds' ages."""
        inputs = books_state(
            self.stores.books,
            self.asset,
            now,
            self.reading,
            self.test_ledger,
            self._test_floating(now),
            self.manual.floating(now),
        )
        ages: dict[str, timedelta] = {}
        if self.last_30s is not None:
            ages["candles_30s"] = now - self.last_30s
        walls = self.stores.walls_at(now)
        if walls is not None:
            ages["walls"] = now - walls.time
        flow_confirmed = self.stores.flow_confirmed()  # C10 since the confirmation (v3.47)
        if flow_confirmed is not None:
            ages["flow"] = max(now - flow_confirmed, timedelta(0))
        trade = self.trade
        fresh = self.reading is not None and now - self.reading.as_of <= ACCOUNT_STALE
        return AccountState(
            b=inputs.b or 0.0,
            b_btc=inputs.b_btc or 0.0,
            limits=inputs.limits,
            day_pnl_btc=inputs.day_pnl_btc or 0.0,
            week_pnl_btc=inputs.week_pnl_btc or 0.0,
            open_slices=len(self._open_slices()),
            data_age=ages,
            building_trade=trade is not None
            and trade.build.ended is None
            and trade.meta.steps_taken == 0,
            connection_ok=self.client.ready.is_set() and self.client.halted is None and fresh,
            kill_switch=self.mode is not None,
            size_factor=1.0 if inputs.size_factor is None else inputs.size_factor,
            size_reason=inputs.size_reason,
            test=trade.test if trade is not None else self._next_is_test(now),
            test_day_pnl_btc=inputs.test_day_pnl_btc or 0.0,
            test_week_pnl_btc=inputs.test_week_pnl_btc or 0.0,
            manual_day_pnl_btc=inputs.manual_day_pnl_btc or 0.0,
            manual_week_pnl_btc=inputs.manual_week_pnl_btc or 0.0,
        )

    def _test_floating(self, now: datetime) -> float | None:
        """The open test trade's floating P&L in BTC at the last 30 s close (#227): what the
        account holds of it beyond its fills; None with no open test trade."""
        trade = self.trade
        if trade is None or not trade.test:
            return None
        last = self.stores.last_closed(THIRTY_S, now)
        if last is None or last.close <= 0:
            return None
        sign = 1.0 if trade.direction == "buy" else -1.0
        return sum(
            sign * s.size * (1 / s.fill_price - 1 / last.close)
            for s in self._open_slices()
            if s.fill_price > 0
        )

    def _index(self) -> float | None:
        """The coin's index from the last account reading: the USD references' rate (#168)."""
        return index_now(self.reading)

    def _new_closes(self, now: datetime) -> list[Candle]:
        """The 30 s candles closed since the last one handled, once the flow caught up."""
        if self.last_30s is None or now < self.last_30s + THIRTY_S:
            return []
        found = self.stores.closed(THIRTY_S, self.last_30s, now)
        if not found:
            return []
        flow_end = self.stores.flow_end()
        newest = found[-1].end
        if (flow_end is None or flow_end < newest) and now < newest + FLOW_WAIT:
            return []  # its last second's flow is not written yet: wait for it (C10)
        return found

    # --- the closes -------------------------------------------------------------------------

    async def _on_30s(self, candle: Candle, now: datetime) -> None:
        self.last_30s = candle.end
        self.last_price = candle.close
        trade = self._managed()  # PRD E9: a taken-over trade is the owner's
        if trade is not None:
            await self._take_exit_fills(trade, now)  # an exit touched first ends the build
            await self._settle_add(trade, now)
        if trade is not None and trade.build.ended is None and candle.end > trade.build.decided_at:
            await self._entries(trade, candle, now)
        if trade is not None:
            self._aim(trade, candle.close, now)
        position = self.position()
        walls = self.stores.walls_at(now)
        if trade is not None and position is not None and position.size > EPSILON and walls:
            recent = self.stores.closed(THIRTY_S, candle.end - 3 * THIRTY_S, candle.end)
            if len(recent) >= 3:
                await self._x5(trade, recent, walls, now)
        if trade is not None and trade is self.trade and candle.end > trade.build.decided_at:
            await self._breakout_add(trade, candle, now)
        if trade is not None and trade is self.trade:
            await self._intra_30s(trade, candle, now)
            await self._pullback_30s(trade, candle, now)
        if candle.end == bucket_start(candle.end, FIVE_MIN):
            found = self.stores.closed(FIVE_MIN, candle.end - FIVE_MIN, candle.end)
            if found and found[-1].end == candle.end:
                await self._on_5m(found[-1], now)
        await self._rest_exits(now)

    def _context(self, now: datetime) -> Context:
        state = self.account_state(now)
        b = state.b if state.b > 0 else None
        size = slice_size(b, self.config, state.size_factor, state.size_reason)
        return Context(state, size, self.entry_settings, self.config, self.taker_fee, self._held())

    def _held(self) -> tuple[tuple[Leg, float], ...]:
        """The open slices outside the build (a pullback slice, #222), each with its own stop:
        C2's cap on the build's next slice counts them too."""
        trade = self.trade
        if trade is None:
            return ()
        build = trade.build
        numbers = [s.number for s in build.slices]
        if build.pending is not None:
            numbers.append(build.pending.number)
        mine = {self.entry_orders.labels.get((trade.trade, n)) for n in numbers}
        return tuple(
            (Leg(s.size, s.fill_price), s.stop) for s in self._open_slices() if s.label not in mine
        )

    async def _entries(self, trade: OpenTrade, candle: Candle, now: datetime) -> None:
        step = entries.on_close(
            trade.build,
            candle,
            flow=self._flow_rows(now),
            context=self._context(now),
            now=now,
            pending_filled=self.entry_orders.pending_filled(trade.build),
            pending_price=self.entry_orders.pending_price(trade.build),
        )
        await self._run_entries(step, now)

    async def _on_flow(self, now: datetime, force: bool = False) -> None:
        """The flow gate, once per new flow second (`latest.json`), while the trade is built."""
        trade = self._managed()
        if trade is None or trade.build.ended is not None:
            return
        flow_end = self.stores.flow_end()
        if not force and (flow_end is None or flow_end == self.flow_seen):
            return
        self.flow_seen = flow_end
        rows = self.tick_rows = self._flow_rows(now)
        step = entries.on_flow(
            trade.build,
            flow=rows,
            context=self._context(now),
            now=now,
            pending_filled=self.entry_orders.pending_filled(trade.build),
            pending_price=self.entry_orders.pending_price(trade.build),
        )
        if step.commands or step.events or step.build != trade.build:
            await self._run_entries(step, now)

    async def _run_entries(self, step: entries.Step, now: datetime) -> None:
        trade = self.trade
        assert trade is not None
        self.entry_orders.journal_path = self.journal.path(now)
        if self.entry_refusal is None:
            self.entry_refusal = next(
                (f"{e.data.get('rule')}: {e.data.get('detail')}"
                 for e in step.events if e.kind == entries.REFUSED),
                None,
            )  # fmt: skip
        try:
            trade.build = await self.entry_orders.run(step, now)
        except ERRORS as error:
            trade.build = step.build
            self.journal.write(now, bj.ERROR, trade=trade.trade, reason=f"entries: {error}")
        self._journal_late(trade, now)

    def _journal_late(self, trade: OpenTrade, now: datetime) -> None:
        """One line per slice the order client sent as a limit because the price had already
        passed its trigger, within the allowed slip (#216)."""
        for (number_trade, number), label in self.entry_orders.labels.items():
            entry = self.client.state.entries.get(label)
            if number_trade != trade.trade or entry is None or entry.late is None:
                continue
            if label in self.late_journaled:
                continue
            self.late_journaled.add(label)
            self._entry_event(trade, now, LATE_ENTRY, f"slice order {number}: {entry.late}",
                              number, label=label, limit=entry.request.price,
                              amount=entry.request.amount)  # fmt: skip

    async def _end_build(self, reason: str, now: datetime) -> None:
        trade = self.trade
        if trade is not None and trade.build.ended is None:
            await self._run_entries(entries.end_build(trade.build, reason, now), now)

    async def _on_5m(self, candle: Candle, now: datetime) -> None:
        history = self.stores.closed(FIVE_MIN, candle.end - HISTORY, now)
        position = self.position()
        fractal = self.entry_settings.swing_fractal
        ind = indicator_set(history, fractal)
        self.market = exits.market_5m(ind, now)  # a trade's exits rest there
        self.levels_5m = evidence.levels_5m(ind, now)
        if self._managed() is not None and position is not None and position.size > EPSILON:
            assert self.market is not None
            closed = exits.on_close_5m(position, self.market, self.exit_rules)
            await self._apply_exits(closed, now)
        walls = self.stores.walls_at(now)
        levels = playbook.higher_timeframe_levels(by_timeframe(history, fractal), now)
        decision = playbook.decide(candle, walls, levels, now)
        flow = self._flow_rows(now)  # read once: the continuation and the entry filter
        step = continuation.on_close_5m(
            self.continuation,
            ind,
            walls,
            flow,
            now,
            self.continuation_settings,
            self.entry_settings,
        )
        self.continuation = step.watch
        decision = continuation.apply(decision, step)
        direction = self.direction
        reading = None if direction is None else direction.record(now, candle, decision)
        line = playbook.journal_line(decision)  # PRD v3.48: the sigma distance and the phase on it
        self.journal.write_line(
            now, line if reading is None else merged_line(line, reading.fields())
        )
        self.manual.last_decision = {  # #269: the manual lines' context
            "time": decision.time,
            "action": str(decision.action),
            "rule": None if decision.rule is None else str(decision.rule),
            "reason": decision.reason,
        }
        at, thirty = self._thirty_5m(ind, walls, candle, now)
        self.profile_5m = self._volume_profile(ind, walls, candle, now, at, thirty)
        if self.profile_5m:
            self.journal.write(now, bj.VOLUME_PROFILE, decision_time=decision.time,
                               close=candle.close, **self.profile_5m)  # fmt: skip
        if step.changed:
            self.journal.write(
                now,
                bj.CONTINUATION,
                status=(
                    "confirmed"
                    if step.started
                    else "pullback"
                    if step.pullback
                    else "ended"
                    if step.ended
                    else "watching"
                ),
                reason=decision.reason if step.started or step.pullback else step.ended,
                ended=step.ended,
                notes=list(step.notes),
                watch=continuation.watch_record(step.watch),
            )
        before, block = self.trade, self._entry_block(decision)
        self.entry_refusal = None
        live_build = None if direction is None else self._decision_build(decision, ind.swings)
        await self._on_decision(decision, ind.swings, now)
        if direction is not None and reading is not None:
            trade = self.trade
            opened = trade.trade if trade is not None and trade is not before else None
            direction.decide(now, decision, reading, swings=ind.swings, live_build=live_build,
                             live_trade=opened, market=self.market, blocked=block)  # fmt: skip
        if self.dte1 is not None:
            trade = self.trade
            opened = trade.trade if trade is not None and trade is not before else None
            self.dte1.decide_dte1(now, candle, levels, swings=ind.swings, live=decision,
                                  live_trade=opened, market=self.market)  # fmt: skip
        if self.entry_filter_shadow:
            opened = self.trade is not None and self.trade is not before
            self._entry_filter(decision, ind, thirty, flow, opened, block, now)
        await self._pullback_5m(ind, now)

    def _thirty_5m(
        self, ind: IndicatorSet, walls: WallRow | None, candle: Candle, now: datetime
    ) -> tuple[vpvr.Anchor | None, list[Candle]]:
        """The volume profile's anchor and the 30 s candles read once at this 5-minute close:
        from the anchor (the profile) or `RSI_30S_HISTORY` back (the entry filter's RSI),
        whichever is earlier. A failure is a warning: none, never in the way of the decision."""
        try:
            at: vpvr.Anchor | None = vpvr.anchor(ind.candles, ind.swings, walls, now)
        except Exception as error:  # recorded only
            log.warning("volume profile: no anchor (%s)", error)
            at = None
        since = None if at is None else self._profile_since(at, candle)
        if self.entry_filter_shadow:
            day = candle.start.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
            rsi_since = max(candle.end - RSI_30S_HISTORY, day)
            since = rsi_since if since is None else min(since, rsi_since)
        if since is None:
            return at, []
        try:
            return at, self.stores.closed(THIRTY_S, since, now)
        except Exception as error:  # recorded only
            log.warning("30 s candles: not read at the 5-minute close (%s)", error)
            return at, []

    @staticmethod
    def _profile_since(at: vpvr.Anchor, candle: Candle) -> datetime:
        return at.time if at.time > candle.end - HISTORY else candle.end - HISTORY

    def _volume_profile(
        self,
        ind: IndicatorSet,
        walls: WallRow | None,
        candle: Candle,
        now: datetime,
        at: vpvr.Anchor | None,
        thirty: Sequence[Candle],
    ) -> dict[str, Any]:
        """The anchored volume profile at this 5-minute close (#247), as journal fields with the
        close's position against the node. Recorded only: nothing reads it to decide, and a
        failure is a warning, never in the way of the decision."""
        if at is None:
            return {}
        try:
            trade = self.trade
            near = None if trade is None else (trade.build.range_low, trade.build.range_high)
            since = self._profile_since(at, candle)
            mine = [c for c in thirty if c.start >= since]
            found = vpvr.summarize(ind.candles, ind.swings, mine, walls, now, near, at=at)
            return vpvr.journal_fields(found, candle.close)
        except Exception as error:  # recorded only
            log.warning("volume profile: not computed (%s)", error)
            return {}

    # --- the entry filter in shadow (`trading/entry_filter.py`): recorded only ---------------

    def _entry_block(self, decision: Decision) -> str | None:
        """Why a decision that would open a trade does not, read before `_on_decision` acts:
        the negative-gamma refusal, a trade already open, the owner's switch, a manual trade
        (C13). None: it opens (its first slice may still be refused, `entry_refusal`)."""
        if decision.action is Action.NOTHING:
            return _gamma_refusal(decision)
        trade = self.trade
        if trade is not None:
            direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
            if trade.build.ended is None and direction == trade.direction:
                return "a trade is open on the same side: its build goes on"
            return "a trade is open"
        if self.mode is not None:
            return f"the owner's switch: {self.mode}"
        if self.manual.busy:
            return "a manual trade is open (C13)"
        return None

    def _entry_filter(
        self,
        decision: Decision,
        ind: IndicatorSet,
        thirty: Sequence[Candle],
        flow: Sequence[FlowRow],
        opened: bool,
        block: str | None,
        now: datetime,
    ) -> None:
        """One `entry filter` line at this 5-minute close: for a decision that would open a trade
        (look-to by the close-inside, rejection or pullback rule, or refused by negative gamma),
        its features and each variant's keep and reason; otherwise whether the owner's setup is
        armed. Reads only what the close already has; a failure is a warning."""
        try:
            line = self._entry_filter_line(decision, ind, thirty, flow, opened, block, now)
            if line is not None:
                self.journal.write(now, entry_filter.EVENT, **line)
        except Exception as error:  # recorded only
            log.warning("entry filter: not journaled (%s)", error)

    def _entry_filter_line(
        self,
        decision: Decision,
        ind: IndicatorSet,
        thirty: Sequence[Candle],
        flow: Sequence[FlowRow],
        opened: bool,
        block: str | None,
        now: datetime,
    ) -> dict[str, Any] | None:
        if not ind.candles:
            return None
        i = len(ind.candles) - 1
        last = ind.candles[i]
        closes = [c.close for c in thirty if c.end <= now]
        rsi30 = rsi(closes, RSI_PERIOD)[-1] if closes else None

        def at(direction: Direction) -> entry_filter.Features:
            gate = entries.flow_gate(flow, direction, now, self.entry_settings)
            return entry_filter.features(
                direction,
                start=last.start,
                close=last.close,
                vwap=ind.vwap[i],
                ema9=ind.ema9[i],
                sma20=ind.sma20[i],
                rsi30=rsi30,
                net_usd=gate.net,
            )

        entry = _entry_rule(decision)
        if entry is None:
            side = entry_filter.trend_side(last.close, ind.vwap[i], last.start)
            found = None if side is None else at(side)
            return {
                "decision_time": decision.time,
                "decision": False,
                "side": side,
                "defined": not entry_filter.in_vwap_reset(last.start),
                "armed": found is not None and found.armed(),
                **(found.fields() if found is not None else {}),
            }
        rule, direction = entry
        f = at(direction)
        return {
            "decision_time": decision.time,
            "decision": True,
            "rule": rule,
            "side": direction,
            "opened": opened,
            "blocked": block,
            "refused": self.entry_refusal if opened else None,
            "defined": f.defined,
            **f.fields(),
            **entry_filter.verdicts(f),
        }

    def _decision_build(self, decision: Decision, swings: Sequence[Swing]) -> Build | None:
        """The build a look-to decision opens, as `_on_decision` makes it (pure, nothing sent):
        the direction shadows' copy of the live decision (PRD v3.48). None for no look-to, a
        confirmed continuation (its entry waits for the pullback), or no range."""
        if decision.action is Action.NOTHING or decision.rule is Rule.CONTINUATION:
            return None
        number = trade_number(decision.time)
        try:
            watch = self.continuation
            if decision.rule is Rule.PULLBACK and watch is not None:
                return continuation.start_build(watch, decision, number)
            return entries.start_build(decision, number, swings=swings)
        except ValueError as error:
            log.warning("direction shadows: no build for the decision (%s)", error)
            return None

    async def _on_decision(
        self, decision: Decision, swings: Sequence[Swing], now: datetime
    ) -> None:
        if decision.rule is Rule.CONTINUATION:
            await self._on_continuation(decision, now)
            return
        trade = self.trade
        label = SIGNAL_LABELS.get(decision.action)
        direction: Direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
        building = trade is not None and trade.build.ended is None
        if building and trade is not None and (label is None or direction != trade.direction):
            await self._end_build(f"5-minute decision: {decision.reason}", now)
        if label is None:
            return
        number = trade_number(decision.time)
        opens = self.trade is None and self.mode is None and not self.manual.busy
        if self.trade is None and self.mode is None and self.manual.busy:
            self.manual.journal_blocked(now, decision.time, decision.reason)  # C13 (#269)
        test = opens and self._next_is_test(now)
        if test:
            self.journal.test_trades.add(number)  # its signal's line says so too (#227)
        self._mark(
            now,
            kind="signal",
            time=decision.time,
            price=decision.snapshot.close,
            side=direction,
            label=label,
            trade=number if opens else None,
            reason=decision.reason,
            evidence=self._evidence(now, direction),
        )
        if not opens:
            return
        watch = self.continuation
        if decision.rule is Rule.PULLBACK and watch is not None:
            build = continuation.start_build(watch, decision, number)
        else:
            build = entries.start_build(decision, number, swings=swings)
        self.trade = OpenTrade(number, self.client.state.run, direction, build, test=test)
        self.journal.write(
            now,
            bj.TRADE,
            trade=number,
            run=self.client.state.run,
            direction=direction,
            decided_at=decision.time,
            range=[build.range_low, build.range_high],
            last_close=decision.snapshot.close,
            reason=decision.reason,
            rule=decision.rule,
            stop=build.fixed_stop,
            stop_reason=build.stop_reason or None,
            zone=list(build.zone),
            edge=build.edge,
        )
        await self._on_flow(now, force=True)  # the gate now: go places a stop at this close

    async def _on_continuation(self, decision: Decision, now: datetime) -> None:
        """A confirmed trend continuation (#143): the 5-minute signal, and a trade open on the
        other side closed at once. The entry waits for the pullback."""
        direction: Direction = "buy" if decision.action is Action.LOOK_TO_BUY else "sell"
        trade = self._managed()  # PRD E9: the continuation never closes a taken-over trade
        self._mark(
            now,
            kind="signal",
            time=decision.time,
            price=decision.snapshot.close,
            side=direction,
            label=CONTINUATION_LABELS[direction],
            trade=None,
            reason=decision.reason,
            evidence=self._evidence(now, direction),
        )
        if trade is not None and trade.direction != direction:
            await self._close_trade(
                continuation.REASON,
                f"{continuation.REASON}: the {trade.direction} closes at once",
                bj.CLOSE,
                now,
            )

    # --- exits ------------------------------------------------------------------------------

    def _slices(self) -> list[exits.Slice]:
        """The trade's filled slices, in order: what is still open of each, its stop, its fill."""
        trade = self.trade
        if trade is None:
            return []
        state = self.client.state
        out = []
        numbered = sorted(
            (n, lab) for (t, n), lab in self.entry_orders.labels.items() if t == trade.trade
        )
        for _, label in numbered:
            entry = state.entries.get(label)
            if entry is None or entry.filled <= EPSILON:
                continue
            stopped = entry.stop.filled if entry.stop is not None else 0.0
            size = max(entry.filled - entry.exited - stopped, 0.0)
            price = state.fill_price(label) or entry.request.trigger_price or entry.request.price
            stop = entry.stop.trigger_price if entry.stop else entry.request.stop_price
            out.append(exits.Slice(label, price, entry.filled, size, stop))
        return out

    def _open_slices(self) -> list[exits.Slice]:
        return [s for s in self._slices() if s.size > EPSILON]

    def position(self) -> exits.Position | None:
        """The open trade as the exits see it: the order client's fills and stops, the ladder."""
        trade = self.trade
        slices = tuple(self._slices())
        if trade is None or not slices:
            return None
        meta = trade.meta
        return exits.Position(
            side=trade.side,
            slices=slices,
            steps_taken=meta.steps_taken,
            base=meta.base,
            exited=meta.exited,
            used=meta.used,
            runner_target=meta.runner_target,
            current=meta.current,
            closing=meta.closing,
            x5=trade.x5,
            beyond_x5=trade.beyond_x5,
            added=meta.added,
            entry_range=(trade.build.range_low, trade.build.range_high),  # #246
            own_stops=meta.own_stops,  # #262: the re-entered slices keep their own stops
        )

    @property
    def exit_rules(self) -> exits.ExitSettings:
        """The exits' settings with the exchange's quoted taker fee, when it was read (#210)."""
        if self.taker_fee is None:
            return self.exit_settings
        return replace(self.exit_settings, taker_fee=self.taker_fee)

    def _aim(self, trade: OpenTrade, price: float, now: datetime) -> None:
        """X5 and the range after it at `price`, from the walls known now (#210): the last
        exit rests at X5's far edge."""
        walls = self.stores.walls_at(now)
        position = self.position()
        if walls is None or position is None or position.size <= EPSILON:
            return
        own = (trade.build.range_low, trade.build.range_high)
        aimed = exits.aim(position, exits.wall_ranges(walls, trade.side), own, price)
        trade.x5, trade.beyond_x5 = aimed.x5, aimed.beyond_x5

    def _market(self, now: datetime) -> exits.Market5m | None:
        """The last 5-minute close's levels from the stores (a restart), or None."""
        try:
            history = self.stores.closed(FIVE_MIN, now - HISTORY, now)
            ind = indicator_set(history, self.entry_settings.swing_fractal)
            market = exits.market_5m(ind, now)
        except ValueError:
            return None
        self.levels_5m = evidence.levels_5m(ind, now)
        return market

    async def _x5(
        self, trade: OpenTrade, recent: list[Candle], walls: WallRow, now: datetime
    ) -> None:
        """X5's 30-second exception: the resting exits are cancelled first, so nothing sells
        twice, then the steps left up to 4 go at market."""
        ranges = exits.wall_ranges(walls, trade.side)
        own = (trade.build.range_low, trade.build.range_high)  # the range it was decided on
        position = self.position()
        assert position is not None
        decision = exits.on_close_30s(position, recent, ranges, self.exit_rules, own)
        if not decision.steps:
            return
        if self._my_resting_exits(trade):
            for label in sorted(self._my_resting_exits(trade)):
                self._journal_rest(trade, now, "cancel", label, reason="X5 takes the steps")
                with contextlib.suppress(*ERRORS):
                    await self.client.cancel_exit(label)
            await self._take_exit_fills(trade, now)  # a fill that raced the cancel counts first
            position = self.position()
            if position is None or position.size <= EPSILON:
                return
            decision = exits.on_close_30s(position, recent, ranges, self.exit_rules, own)
        await self._apply_exits(decision, now)

    # --- the breakout add (#210) ------------------------------------------------------------

    async def _breakout_add(self, trade: OpenTrade, candle: Candle, now: datetime) -> None:
        """§6: a 1-slice trade's 30 s close outside its range in its favour adds one slice, a
        stop entry at that close with its own stop at the candle's extreme; once per trade.

        The build ends first (its working entry cancelled). The add passes `check_order` and
        the drawdown cap (C2: the open slice at its stop and the add at its own); refused, it is
        spent all the same. It works until the next 30 s close (`_settle_add`).

        Off since PRD v3.35 (2026-12-27, `ExitSettings.breakout_add`): `exits.breakout_add` is
        None, so no slice is added and the build is not ended."""
        position = self.position()
        if position is None or self.mode is not None or trade.add_label is not None:
            return
        low, high = trade.build.range_low, trade.build.range_high
        rules = self.exit_rules
        if exits.breakout_add(position, candle, low, high, rules) is None:
            return
        if trade.build.ended is None:
            await self._end_build("breakout add: the build ends", now)
            position = self.position()
            if position is None:
                return
        add = exits.breakout_add(position, candle, low, high, rules)
        if add is None:
            return
        trade.meta = replace(trade.meta, added=True)
        self.journal.write(now, bj.EXIT_STATE, trade=trade.trade, **asdict(trade.meta))
        number = trade.build.orders + 1
        trade.build = replace(trade.build, orders=number)
        settings = self.entry_settings
        offset = settings.limit_offset_ticks * settings.tick
        limit = add.trigger + offset if trade.direction == "buy" else add.trigger - offset
        context = self._context(now)
        amount, refused = self._add_amount(position, add, context, now)
        if refused is not None:
            self._entry_event(trade, now, entries.REFUSED, f"{add.reason}; {refused}", number,
                              rule="breakout add", detail=refused)  # fmt: skip
            return
        self._entry_event(trade, now, entries.SLICE, add.reason, number, amount=amount,
                          trigger=add.trigger, limit=limit, stop=add.stop,
                          breakout_add=True, **context.size.journal())  # fmt: skip
        request = EntryRequest(
            trade=trade.trade,
            slice=number,
            direction=trade.direction,
            amount=amount,
            price=limit,
            stop_price=add.stop,
            trigger_price=add.trigger,
        )
        try:
            entry = await self.client.place_entry(request)
        except ERRORS as error:
            self._entry_event(trade, now, entries.REFUSED,
                              f"breakout add not sent: the order client refused ({error})",
                              number, rule="order client", detail=str(error))  # fmt: skip
            return
        self.entry_orders.labels[(trade.trade, number)] = entry.label
        trade.add_label = entry.label
        self._journal_late(trade, now)

    def _add_amount(
        self,
        position: exits.Position,
        add: exits.BreakoutAdd,
        context: Context,
        now: datetime,
    ) -> tuple[float, str | None]:
        """One slice of B / 5 for the add, after `check_order` and C2's drawdown cap: the open
        slice stopped at its stop and the add at its own, fees and a tick included."""
        size = context.size.amount
        verdict = check_order(
            context.account,
            Order(Intent.ENTRY, slices=1, amount=size, has_stop=True),
            now,
            self.config,
        )
        if isinstance(verdict, Refused):
            return 0.0, f"refused by {verdict.rule}: {verdict.detail}"
        fee = self.taker_fee
        room = drawdown_room(context.account, self.config)
        base = sum(
            worst_case_loss([Leg(s.size, s.fill_price)], None, s.stop, self.config, fee)
            for s in position.open_slices
        )
        per_usd = worst_case_loss([], Leg(1.0, add.trigger), add.stop, self.config, fee)
        step = self.config.contract_usd
        fits = (room - base) / per_usd if per_usd > 0 else 0.0
        amount = min(size, math.floor(max(fits, 0.0) / step + EPSILON) * step)
        if amount < step:
            return 0.0, (
                f"refused by C2: capped by the drawdown left: room {room:.8f} BTC, the open "
                f"slice needs {base:.8f} BTC"
            )
        return amount, None

    async def _settle_add(self, trade: OpenTrade, now: datetime) -> None:
        """The breakout add works one 30 s candle: at the next close what did not fill is
        cancelled (a part fill is the slice)."""
        label = trade.add_label
        if label is None:
            return
        trade.add_label = None
        entry = self.client.state.entries.get(label)
        if entry is None or entry.state not in OPEN_STATES:
            return
        with contextlib.suppress(*ERRORS):
            await self.client.cancel_entry(label)
        if entry.filled <= EPSILON:
            number = int(label.rsplit("-", 1)[-1])
            self._entry_event(trade, now, entries.CANCELLED,
                              "breakout add not filled within its 30 s candle: cancelled",
                              number)  # fmt: skip

    # --- pullback slices (#222) -------------------------------------------------------------

    async def _pullback_5m(self, ind: IndicatorSet, now: datetime) -> None:
        """At a 5-minute close: an unfilled pullback entry is cancelled, then the detector
        (`pullback.assess`) reads this close for the open trade. Shadow: a hypothetical slice is
        journalled; live: the signal stands until the next 5-minute close and its entry is
        placed at this close."""
        settings = self.pullback_settings
        trade = self._managed()
        if trade is None or not ind.candles:
            return
        arm = trade.pb_arm
        intra = isinstance(arm, reentry.Signal) and arm.intra
        across = self._intra_across(trade, arm, ind) if intra else None
        why = "not filled by the next 5-minute close"
        await self._pullback_cancel(trade, why if across is None else across, now)
        if isinstance(arm, reentry.Signal) and arm.intra:  # v3.37 (#311): armed inside it
            self.journal.write(now, reentry.EVENT, trade=trade.trade,
                               status=intra_candle.LAPSED if across is None
                               else intra_candle.CANCELLED,
                               reason=f"{_arm_name(arm)} at {arm.level} armed inside the 5-minute "
                               f"candle at {arm.armed_at:%H:%M:%S} UTC: "
                               + ("no fill by its close, the arming lapses" if across is None
                                  else f"{across}, the arming ends"),
                               level=arm.level, kind=arm.kind, touch_time=arm.time,
                               armed_at=arm.armed_at)  # fmt: skip
        elif isinstance(arm, reentry.Signal) and arm.on_30s:  # v3.34: armed, never filled
            self.journal.write(now, reentry.EVENT, trade=trade.trade, status="lapsed",
                               reason=f"re-entry at {arm.level} armed at {arm.time:%H:%M} UTC: "
                               "no fill by the next 5-minute close, the arming lapses",
                               level=arm.level, touch_time=arm.time)  # fmt: skip
        trade.pb_arm, trade.re_watch = None, None
        armed = await self._reentry_5m(trade, ind, now)
        i = len(ind.candles) - 1
        walls = self.stores.walls_at(now) if settings.mode != "off" or self._intra_on() else None
        inside = pullback.in_a_wall_range(ind.candles[i].close, walls)
        self._intra_seed(trade, ind, inside)
        if settings.mode == "off":
            return
        reading = pullback.reading_at(ind, i, inside, settings)
        position = self.position()
        if reading is None or position is None:
            return
        gate = entries.flow_gate(self._flow_rows(now), trade.direction, now, self.entry_settings)
        trade.pb_state, check = pullback.assess(
            trade.pb_state,
            reading,
            trade.direction,
            filled=len(position.entered),  # a trade is up to 5 slices entered (C2)
            gate=gate.go,
            settings=settings,
            rsi_settings=self.reentry_settings,  # v3.36: the re-entries' RSI table
        )
        if not check.fired and not check.ended:
            return
        if settings.mode == "shadow":
            self._pullback_shadow_signal(trade, check, now)
            return
        status = "signal" if check.fired else "ended"
        reason = check.reason
        if check.fired and armed:
            status, reason = "skipped", f"one slice, not two: the re-entry takes it ({reason})"
        self.journal.write(now, pullback.LIVE_EVENT, trade=trade.trade, status=status,
                           reason=reason, **check.data())  # fmt: skip
        if check.fired and not armed and self.mode is None:
            trade.pb_arm = check
            await self._pullback_place(trade, check.reading.close, now)

    async def _reentry_5m(self, trade: OpenTrade, ind: IndicatorSet, now: datetime) -> bool:
        """§7 (#262): the re-entry test at this close (`reentry.assess`); a signal is journaled
        and its entry placed at the close, as a live pullback slice's. True when it is armed."""
        position = self.position()
        if position is None or position.size <= EPSILON or self.mode is not None:
            return False
        gate = entries.flow_gate(self._flow_rows(now), trade.direction, now, self.entry_settings)
        working = 1 if trade.build.pending is not None else 0
        trade.re_state, check = reentry.assess(
            trade.re_state,
            ind,
            len(ind.candles) - 1,
            trade.direction,
            since=trade.build.decided_at,
            open_slices=len(position.open_slices),
            working=working,
            gate=gate.go,
            settings=self.reentry_settings,
            x5_taken=exits.reached_x5(position.used),  # #267; v3.42's wall ladder
            x5=trade.x5,
        )
        if check.signal is None:
            if check.notes:
                self.journal.write(now, reentry.EVENT, trade=trade.trade, status="skipped",
                                   reason=check.reason, notes=list(check.notes))  # fmt: skip
            return False
        signal = check.signal
        self.journal.write(now, reentry.EVENT, trade=trade.trade, status="signal",
                           reason=signal.reason, **signal.data())  # fmt: skip
        trade.pb_arm = signal
        if signal.on_30s:  # v3.31 (#267): armed; the entry from the next 30 s close
            return True
        await self._pullback_place(trade, signal.close, now)
        return trade.pb_arm is not None

    # --- the touch inside the forming 5-minute candle (v3.37, #311) ---------------------------

    def _intra_on(self) -> bool:
        settings = self.reentry_settings
        return settings.intra_candle and settings.rules == "v3.31"

    def _intra_seed(self, trade: OpenTrade, ind: IndicatorSet, in_range: bool) -> None:
        """At a 5-minute close: the forming candle's seed (`intra_candle.seed_at`), once; every
        price inside the candle is then O(1)."""
        position = self.position()
        if not self._intra_on() or position is None or position.size <= EPSILON:
            trade.intra_seed = None
            return
        trade.intra_seed = intra_candle.seed_at(
            ind,
            trade.direction,
            in_range=in_range,
            settings=self.reentry_settings,
            pullback_settings=self.pullback_settings,
        )

    @staticmethod
    def _intra_across(
        trade: OpenTrade, arm: pullback.Check | reentry.Signal | None, ind: IndicatorSet
    ) -> str | None:
        """At the 5-minute close that ends an arming inside the candle: why its close came back
        across the average against the trade (the touch repainted), or None."""
        if not isinstance(arm, reentry.Signal) or not ind.candles:
            return None
        i = len(ind.candles) - 1
        average = ind.ema9[i] if arm.level == reentry.EMA9 else ind.sma20[i]
        close = ind.candles[i].close
        if average is None or not intra_candle.closed_across(trade.direction, close, average):
            return None
        side = "above" if trade.direction == "sell" else "below"
        return (
            f"the 5-minute close {close:g} came back {side} {arm.level} {average:,.1f}, against "
            "the trade: the touch repainted"
        )

    def _intra_ready(self, trade: OpenTrade) -> intra_candle.Seed | None:
        """The seed when a touch may arm now: the setting on, no arming standing, not paused,
        not armed inside this candle already."""
        seed = trade.intra_seed
        if not self._intra_on() or seed is None or trade.pb_arm is not None:
            return None
        if self.mode is not None or trade.intra_armed == seed.start:
            return None
        return seed

    async def _intra_30s(self, trade: OpenTrade, candle: Candle, now: datetime) -> None:
        """At a 30 s close inside the forming 5-minute candle (not its last: that is the 5-minute
        close): the candle's high (a short; its low for a long) against the forming averages, so
        no touch between the seconds the bot read is missed. Armed as of this close."""
        seed = self._intra_ready(trade)
        if seed is None or candle.start < seed.start or candle.end >= seed.end:
            return
        extreme = candle.low if trade.direction == "buy" else candle.high
        await self._intra_try(trade, seed, candle.open, extreme, candle.end, now)

    async def _intra_tick(self, now: datetime) -> None:
        """At most once a second: the flow seconds this tick already read (the build's gate or
        the re-entry's watch: no store read of its own), each second's price against the
        forming averages (`intra_candle.check`, O(1) a price)."""
        trade, rows = self._managed(), self.tick_rows
        seed = None if trade is None else self._intra_ready(trade)
        if trade is None or seed is None or not rows:
            return
        second = now.replace(microsecond=0)
        if self.intra_second == second:
            return
        self.intra_second = second
        for row in rows:
            seen = trade.intra_seen
            if row.time < seed.start or row.end >= seed.end or (seen and row.time <= seen):
                continue
            trade.intra_seen = row.time
            price = reentry.row_price(row)
            if price is None:
                continue
            if await self._intra_try(trade, seed, price, price, row.end, now):
                return

    def _re_room(self, trade: OpenTrade, position: exits.Position) -> str | None:
        """Why a re-entry may not arm now (`reentry.assess`'s own checks), or None."""
        settings = self.reentry_settings
        working = 1 if trade.build.pending is not None else 0
        if not settings.enabled:
            return "re-entries off"
        if not position.open_slices:
            return "no slice open"
        if len(position.open_slices) + working >= settings.max_slices:
            return f"{settings.max_slices} slices"
        if exits.reached_x5(position.used):
            return "after X5"
        return None

    def _pb_room(self, trade: OpenTrade, position: exits.Position) -> str | None:
        """Why a pullback slice may not arm now (`pullback.assess`'s own checks), or None."""
        settings = self.pullback_settings
        if settings.mode != "live":
            return f"pullback slices {settings.mode}"
        if trade.pb_state.ended is not None:
            return "setup ended"
        if len(position.entered) >= settings.max_slices:
            return f"{settings.max_slices} slices"
        return None

    async def _intra_try(
        self,
        trade: OpenTrade,
        seed: intra_candle.Seed,
        open_: float,
        extreme: float,
        at: datetime,
        now: datetime,
    ) -> bool:
        """The touch test on one price or bar seen at `at`; a touch with the gate go arms the
        30 s entry (`trade.pb_arm`, journaled `armed (intra-candle)` with the forming values).
        True when it armed."""
        position = self.position()
        if position is None or position.size <= EPSILON:
            return False
        check = intra_candle.check(
            seed,
            open_,
            extreme,
            reentry_room=self._re_room(trade, position),
            pullback_room=self._pb_room(trade, position),
            x5=trade.x5,
            settings=self.reentry_settings,
            pullback_settings=self.pullback_settings,
        )
        touch = check.touch
        notes = list(check.notes)
        if touch is not None:
            rows = self.tick_rows if self.tick_rows is not None else self._flow_rows(now)
            gate = entries.flow_gate(rows, trade.direction, now, self.entry_settings)
            if not gate.go:
                notes.append(f"{touch.reason} (flow gate {gate.reason})")
                touch = None
        if touch is None:
            if notes and trade.intra_noted != seed.start:  # once a candle
                trade.intra_noted = seed.start
                self.journal.write(now, reentry.EVENT, trade=trade.trade, status="skipped",
                                   reason="no arming inside the forming candle: "
                                   + "; ".join(notes), notes=notes,
                                   intra_candle=True)  # fmt: skip
            return False
        signal = intra_candle.to_signal(touch, seed, at, self.reentry_settings.tick)
        trade.pb_arm, trade.re_watch, trade.intra_armed = signal, None, seed.start
        self.journal.write(now, reentry.EVENT, trade=trade.trade, status=intra_candle.ARMED,
                           reason=touch.reason, armed_at=at, candle_start=seed.start,
                           **touch.data())  # fmt: skip
        return True

    def _watch_stop(self, trade: OpenTrade, watch: reentry.Watch) -> float:
        """The armed slice's own stop from the running candle: a re-entry's
        (`reentry.fill_stop`, at least `min_stop_bp` from the trigger since U1, PRD v3.38), a
        pullback slice armed inside the candle its own 25 bp minimum too
        (`intra_candle.watch_stop`)."""
        settings = self.reentry_settings
        arm, tick, floor_bp = trade.pb_arm, settings.tick, settings.min_stop_bp
        if not isinstance(arm, reentry.Signal):
            return reentry.fill_stop(watch, tick, floor_bp)
        return intra_candle.watch_stop(
            arm, watch, tick, self.pullback_settings, reentry_min_stop_bp=floor_bp
        )

    def _pullback_shadow_signal(
        self, trade: OpenTrade, check: pullback.Check, now: datetime
    ) -> None:
        if check.ended:
            self.journal.write(now, pullback.SLICE_EVENT, shadow=True, setup=pullback.SETUP,
                               id=f"P-{trade.trade}", trade=f"P-{trade.trade}",
                               live_trade=trade.trade, side=trade.direction, status="ended",
                               reason=check.reason, **check.data())  # fmt: skip
            return
        amount = self._context(now).size.amount
        made, line = pullback.start_shadow(check, trade.trade, len(trade.pb_shadow) + 1, amount)
        trade.pb_shadow.append(made)
        self._write_shadow(line, now)

    def _write_shadow(self, line: dict[str, Any], now: datetime) -> None:
        fields = dict(line)
        event = str(fields.pop("event"))
        self.journal.write(now, event, **fields)

    async def _pullback_30s(self, trade: OpenTrade, candle: Candle, now: datetime) -> None:
        """At a 30 s close: shadow slices take the candle; a live signal's entry is placed,
        moved to this close or cancelled (the gate no-go, beyond X5); a re-entry's time stop."""
        await self._reentry_time_stop(trade, candle, now)
        if trade.pb_shadow:
            position = self.position()
            open_ = position is not None and position.size > EPSILON
            rules = self.exit_rules
            for n, s in enumerate(trade.pb_shadow):
                if s.done:
                    continue
                exit_price = pullback.planned_exit(s, position, self.market, rules)
                be = pullback.break_even_for(s, position, rules)
                trade.pb_shadow[n], lines = pullback.shadow_on_close(
                    s, candle, trade_open=open_, exit_price=exit_price, break_even=be,
                    settings=self.pullback_settings, taker_fee=rules.taker_fee,
                )  # fmt: skip
                for line in lines:
                    self._write_shadow(line, now)
        if trade.pb_arm is None or _before_arm(trade.pb_arm, candle.end):
            return
        if isinstance(trade.pb_arm, reentry.Signal) and trade.pb_arm.on_30s:
            await self._reentry_30s(trade, trade.pb_arm, candle, now)
            return
        label = trade.pb_label
        entry = self.client.state.entries.get(label) if label else None
        if entry is not None and entry.filled > EPSILON:
            if entry.state in OPEN_STATES:  # a part fill is the slice: the rest is cancelled
                with contextlib.suppress(*ERRORS):
                    await self.client.cancel_entry(entry.label)
            trade.pb_arm, trade.pb_label = None, None
            return
        if entry is not None and entry.state not in OPEN_STATES:
            trade.pb_label = entry = None
        if entry is None:
            await self._pullback_place(trade, candle.close, now, candle=candle)
        else:
            await self._pullback_move(trade, entry.label, candle.close, now, candle)

    async def _reentry_30s(
        self, trade: OpenTrade, arm: reentry.Signal, candle: Candle, now: datetime
    ) -> None:
        """v3.34, at a 30 s close of an armed re-entry: a fill ends the arming (its stop set as
        of the fill); an order still unfilled is cancelled; a watch whose move against never
        came is journaled; then this close is the next entry candle, unless it is the 5-minute
        close that ends the arming."""
        watch = trade.re_watch
        label = trade.pb_label
        entry = self.client.state.entries.get(label) if label else None
        if entry is not None and entry.filled > EPSILON:
            if watch is not None and not watch.done:
                rows = self._flow_rows(now)
                await self._reentry_filled(trade, watch, entry, rows, now, final=True)
            if entry.state in OPEN_STATES:  # a part fill is the slice: the rest is cancelled
                with contextlib.suppress(*ERRORS):
                    await self.client.cancel_entry(entry.label)
            trade.pb_arm, trade.pb_label, trade.re_watch = None, None, None
            return
        if entry is not None and entry.state in OPEN_STATES:
            if arm.intra and candle.end == arm.time + FIVE_MIN:
                return  # #311: the 5-minute close cancels it, lapsed or closed across
            await self._pullback_cancel(
                trade, "not filled by the next 30 s close, the watch starts again from it", now
            )
        elif watch is not None and not watch.reached:
            self.journal.write(now, reentry.EVENT, trade=trade.trade, status="no pullback",
                               reason=f"no move against of {watch.threshold:g} on the 30 s "
                               f"candle after {watch.start:%H:%M:%S} (it reached "
                               f"{watch.adverse:g}): no order", **watch.data())  # fmt: skip
        trade.pb_label, trade.re_watch = None, None
        if candle.end >= arm.time + FIVE_MIN or self.mode is not None:
            return  # the 5-minute close lapses the arming (`_pullback_5m`)
        settings = self.reentry_settings
        since = candle.end - settings.adverse_median_candles * THIRTY_S
        recent = [c for c in self.stores.closed(THIRTY_S, since, candle.end) if c.end < candle.end]
        watch = reentry.start_watch(trade.direction, candle, [*recent, candle], settings)
        trade.re_watch = watch
        median = "none" if watch.median_range is None else f"{watch.median_range:g}"
        self.journal.write(now, reentry.EVENT, trade=trade.trade, status="armed",
                           reason=f"{_arm_name(arm)} at {arm.level}: the entry candle closed at "
                           f"{candle.close:g}; waiting for the next 30 s candle to move against "
                           f"the trade by {watch.threshold:g} (max({settings.adverse_frac:g} x "
                           f"its range {watch.entry_range:g}, {settings.adverse_vol_frac:g} x the "
                           f"median range {median})) before a {trade.direction}-stop at "
                           f"{candle.close:g}", level=arm.level, **watch.data())  # fmt: skip

    async def _reentry_watch(self, now: datetime) -> None:
        """v3.34, once per second while a re-entry's watch runs: the running candle's extremes
        from the flow's one-second rows (`reentry.observe`); the move against places the stop
        order at the entry candle's close (with the gate go and the price still on that side);
        while it rests, its own stop follows the running extreme and a no-go gate cancels it; a
        fill sets its stop as of the fill."""
        trade = self._managed()
        watch = trade.re_watch if trade is not None else None
        if trade is None or watch is None or watch.done or now < watch.start:
            return
        second = now.replace(microsecond=0)
        if self.re_second == second:
            return
        self.re_second = second
        rows = self.tick_rows = self._flow_rows(now)  # the one read a second, as the gate
        entry = self.client.state.entries.get(watch.label) if watch.label else None
        if entry is not None and entry.filled > EPSILON:
            await self._reentry_filled(trade, watch, entry, rows, now, final=False)
            return
        watch = trade.re_watch = reentry.observe(watch, rows)
        if entry is not None and entry.state in OPEN_STATES:
            gate = entries.flow_gate(rows, trade.direction, now, self.entry_settings)
            if not gate.go:
                trade.re_watch = replace(watch, stopped=True, label=None)
                await self._pullback_cancel(trade, f"flow gate {gate.reason}", now)
                return
            stop = self._watch_stop(trade, watch)
            if entry.stop is None and stop != entry.request.stop_price:
                with contextlib.suppress(*ERRORS):  # before the fill: only the request changes
                    await self.client.move_stop(entry.label, stop)
            return
        if entry is not None:  # cancelled or refused by the exchange, unfilled
            trade.pb_label = None
            trade.re_watch = replace(watch, stopped=True, label=None)
            return
        if watch.stopped or self.mode is not None or now >= watch.end:
            return  # past the candle, its close (waiting for the flow) restarts the watch
        if not watch.reached:
            if not watch.adverse_reached:
                return
            watch = trade.re_watch = replace(watch, reached=True)
            self.journal.write(now, reentry.EVENT, trade=trade.trade, status="adverse move",
                               reason=f"the 30 s candle after {watch.start:%H:%M:%S} moved "
                               f"against the trade by {watch.adverse:g} (>= {watch.threshold:g}):"
                               f" a {trade.direction}-stop at {watch.close:g}",
                               **watch.data())  # fmt: skip
        if not watch.far_side:
            return  # the price is back across the trigger: wait for it on the far side
        why = await self._pullback_place(trade, watch.close, now, self._watch_stop(trade, watch))
        if trade.pb_arm is None:  # a C-rule refusal spends the signal
            trade.re_watch = None
        elif why is None and trade.pb_label is not None:
            trade.re_watch = replace(watch, placed_at=now, label=trade.pb_label)
        elif why is not None and why != watch.why:
            stopped = why.startswith("the order client")
            trade.re_watch = replace(watch, why=why, stopped=stopped)
            self.journal.write(now, reentry.EVENT, trade=trade.trade, status="not placed",
                               reason=f"the move against came, no order yet: {why}",
                               **watch.data())  # fmt: skip

    async def _reentry_filled(
        self,
        trade: OpenTrade,
        watch: reentry.Watch,
        entry: Entry,
        rows: list[FlowRow],
        now: datetime,
        *,
        final: bool,
    ) -> None:
        """v3.34: the re-entry filled. Its stop is one tick beyond the running candle's extreme
        as of the fill (the rows whose second ended by it), moved there when it differs; then the
        `filled` and `stop` lines. Until the flow covers the fill's second it waits (`final`: the
        30 s close, no more waiting)."""
        state = self.client.state
        times = [f.timestamp_ms for f in state.fills
                 if f.kind == "entry" and f.label == entry.label and f.timestamp_ms]  # fmt: skip
        fill_at = datetime.fromtimestamp(min(times) / 1000, UTC) if times else now
        watch = reentry.observe(watch, rows, until=fill_at)
        covered = any(r.end > fill_at for r in rows)  # the fill's own second is written
        if not final and not covered and now - fill_at < FILL_STOP_WAIT:
            trade.re_watch = watch
            return
        stop = self._watch_stop(trade, watch)
        current = entry.stop.trigger_price if entry.stop is not None else entry.request.stop_price
        if stop != current:
            try:
                await self.client.move_stop(entry.label, stop)
            except ERRORS as error:
                reason = f"re-entry stop not moved to {stop:g}: {error}"
                self.journal.write(now, bj.ERROR, trade=trade.trade, reason=reason)
        fills = [f for f in state.fills if f.kind == "entry" and f.label == entry.label]
        amount = sum(f.amount for f in fills)
        price = sum(f.price * f.amount for f in fills) / amount if amount > 0 else None
        seconds = None if watch.placed_at is None else (fill_at - watch.placed_at).total_seconds()
        after = "" if seconds is None else f", {seconds:.1f} s after the order"
        shown = "" if price is None else f" at {price:g}"
        self.journal.write(now, reentry.EVENT, trade=trade.trade, status="filled",
                           reason=f"re-entry filled{shown}{after}", label=entry.label,
                           fill_price=price, amount=amount, fill_time=fill_at,
                           placed_at=watch.placed_at, seconds=seconds,
                           **watch.data())  # fmt: skip
        side = "low" if trade.direction == "buy" else "high"
        extreme = watch.low if trade.direction == "buy" else watch.high
        seen = "unknown" if extreme is None else f"{extreme:g}"
        arm = trade.pb_arm
        pb_arm = isinstance(arm, reentry.Signal) and not arm.is_reentry
        floor_bp = (
            self.pullback_settings.min_stop_bp if pb_arm else self.reentry_settings.min_stop_bp
        )
        floor = (
            f", at least {floor_bp:g} bp from the trigger {watch.close:g}" if floor_bp > 0 else ""
        )
        self.journal.write(now, reentry.EVENT, trade=trade.trade, status="stop",
                           reason=f"re-entry stop {stop:g}: the farther of one tick beyond the "
                           f"running 30 s candle's {side} {seen} as of the fill{floor}",
                           label=entry.label, stop=stop, **watch.data())  # fmt: skip
        trade.re_watch = replace(watch, done=True)

    async def _reentry_time_stop(self, trade: OpenTrade, candle: Candle, now: datetime) -> None:
        """#267: each re-entered slice filled since its timer was set: at the `time_stop_candles`
        -th 30 s close after its fill, a close not beyond its entry in the trade's favour closes
        it at market (reduce-only), journaled `reentry time stop`."""
        state = self.client.state
        for new in self._open_slices():
            if new.label not in trade.meta.own_stops or new.label in trade.re_timers:
                continue
            times = [f.timestamp_ms for f in state.fills
                     if f.kind == "entry" and f.label == new.label and f.timestamp_ms]  # fmt: skip
            at = datetime.fromtimestamp(min(times) / 1000, UTC) if times else candle.start
            trade.re_timers[new.label] = reentry.time_stop_at(at, self.reentry_settings)
        for label, due in list(trade.re_timers.items()):
            if due is None or candle.end < due:
                continue
            trade.re_timers[label] = None
            s = next((x for x in self._open_slices() if x.label == label), None)
            if s is None or not reentry.time_stop_due(trade.direction, s.fill_price, candle.close):
                continue
            n = self.reentry_settings.time_stop_candles or 0
            reason = reentry.time_stop_reason(trade.direction, s.fill_price, candle.close, n)
            close_label = state.close_label(len(state.closes) + 1)  # what the client will use
            trade.closes[close_label] = reentry.TIME_STOP
            self.journal.write(now, reentry.EVENT, trade=trade.trade, status="time stop",
                               reason=reason, label=label, close_label=close_label,
                               entry=s.fill_price, close=candle.close,
                               amount=s.size)  # fmt: skip
            try:
                await self.client.reduce_position({label: s.size})
            except ERRORS as error:
                self.journal.write(now, bj.ERROR, trade=trade.trade,
                                   reason=f"{reentry.TIME_STOP}: {error}")  # fmt: skip

    def _pullback_order(
        self,
        trade: OpenTrade,
        price: float,
        now: datetime,
        candle: Candle | None = None,
        own_stop: float | None = None,
    ) -> tuple[float, float, float, str | None]:
        """The pullback entry at `price`: its limit, its own stop (from the trigger: a stop entry
        fills at or beyond it; `own_stop`: the caller's, v3.34's re-entry), its amount after
        `check_order` and C2 (every open slice to its own stop), or why not (amount 0)."""
        check = trade.pb_arm
        assert check is not None
        settings = self.entry_settings
        offset = settings.limit_offset_ticks * settings.tick
        limit = price + offset if trade.direction == "buy" else price - offset
        again = _is_reentry(check)  # a re-entry: v3.31 30 s stop, v3.30 fixed (#311: not a
        # pullback slice armed inside the candle, which keeps the pullback slice's rules)
        if own_stop is not None:
            stop = own_stop
        elif isinstance(check, reentry.Signal):
            bar = candle if candle is not None and check.on_30s else None
            stop = (
                check.stop
                if bar is None
                else reentry.entry_stop(
                    check, bar.high, bar.low, self.reentry_settings, trigger=price
                )
            )
        else:
            stop = pullback.pullback_stop(
                trade.direction, check.extreme, price, self.pullback_settings
            )
        position = self.position()
        if position is None or position.size <= EPSILON:
            return limit, stop, 0.0, "no slice open: a pullback only adds"
        working = 1 if trade.build.pending is not None else 0
        # a pullback slice counts the slices entered (#222); a re-entry the slices open (C2)
        count = len(position.open_slices if again else position.entered)
        most = self.reentry_settings.max_slices if again else self.pullback_settings.max_slices
        if count + working >= most:
            return limit, stop, 0.0, f"{most} slices"
        on_30s = isinstance(check, reentry.Signal) and check.on_30s
        if again and on_30s and exits.reached_x5(position.used):
            return limit, stop, 0.0, "after X5: no re-entry"
        if again and not reentry.safe_trigger(trade.direction, price, stop):
            return limit, stop, 0.0, f"the price {price:g} is past its stop {stop:g}"
        gate = entries.flow_gate(self._flow_rows(now), trade.direction, now, self.entry_settings)
        if not gate.go:
            return limit, stop, 0.0, f"flow gate {gate.reason}"
        if not pullback.within_bounds(trade.direction, price, trade.x5):
            return limit, stop, 0.0, f"beyond the next wall range {trade.x5}"
        context = self._context(now)
        held = tuple((Leg(s.size, s.fill_price), s.stop) for s in position.open_slices)
        intent = Intent.REENTRY if again else Intent.ENTRY  # C4: no re-entries after the target
        amount, refused = pullback.slice_amount(
            context.account, held, price, stop, context.size.amount, self.config,
            self.taker_fee, now, intent,
        )  # fmt: skip
        return limit, stop, amount, refused

    async def _pullback_place(
        self,
        trade: OpenTrade,
        price: float,
        now: datetime,
        own_stop: float | None = None,
        candle: Candle | None = None,
    ) -> str | None:
        """Place the pullback entry (or a re-entry's) at `price`; None when it went out, else
        why not (a C-rule refusal also spends the signal: `pb_arm` None)."""
        limit, stop, amount, why = self._pullback_order(trade, price, now, candle, own_stop)
        if why is not None:
            if why.startswith("refused"):  # C2-C5 or check_order: the signal is spent
                what = _arm_name(trade.pb_arm)
                self._entry_event(trade, now, entries.REFUSED, f"{what}: {why}",
                                  trade.build.orders + 1, rule=what, detail=why,
                                  **_arm_flag(trade.pb_arm))  # fmt: skip
                trade.pb_arm = None
            return why
        number = trade.build.orders + 1
        trade.build = replace(trade.build, orders=number)
        check = trade.pb_arm
        assert check is not None
        self._entry_event(trade, now, entries.SLICE,
                          f"{check.reason}: stop entry at {price:g}, limit {limit:g}, its own "
                          f"stop {stop:g}", number, amount=amount, trigger=price, limit=limit,
                          stop=stop, **_arm_flag(check))  # fmt: skip
        request = EntryRequest(
            trade=trade.trade,
            slice=number,
            direction=trade.direction,
            amount=amount,
            price=limit,
            stop_price=stop,
            trigger_price=price,
        )
        try:
            entry = await self.client.place_entry(request)
        except ERRORS as error:
            self._entry_event(trade, now, entries.REFUSED,
                              f"{_arm_name(check)} not sent: the order client refused ({error})",
                              number, rule="order client", detail=str(error),
                              **_arm_flag(check))  # fmt: skip
            return f"the order client refused ({error})"
        self.entry_orders.labels[(trade.trade, number)] = entry.label
        trade.pb_label = entry.label
        if _is_reentry(check):  # its own stop: no break-even move (#262)
            trade.meta = replace(trade.meta, own_stops=trade.meta.own_stops | {entry.label})
            self.journal.write(now, bj.EXIT_STATE, trade=trade.trade, **asdict(trade.meta))
        self._journal_late(trade, now)
        return None

    async def _pullback_move(
        self, trade: OpenTrade, label: str, price: float, now: datetime,
        candle: Candle | None = None,
    ) -> None:  # fmt: skip
        entry = self.client.state.entries[label]
        number = entry.request.slice
        limit, stop, amount, why = self._pullback_order(trade, price, now, candle)
        if why is not None or amount < entry.request.amount - EPSILON:
            reason = why or f"C2: only {amount:g} USD fits now"
            await self._pullback_cancel(trade, reason, now)
            return
        if entry.request.trigger_price == price and entry.request.stop_price == stop:
            return  # v3.31 (#267): the same close with another 30 s high still moves the stop
        try:
            moved = await self.client.move_entry(label, price, limit, stop)
        except ERRORS as error:
            moved = False
            log.info("pullback entry %s not moved: %s", label, error)
        if moved:
            self._entry_event(trade, now, entries.MOVED,
                              f"{_arm_name(trade.pb_arm)}: the working stop moves to {price:g}, "
                              f"limit {limit:g}, its own stop {stop:g}", number, trigger=price,
                              limit=limit, stop=stop, **_arm_flag(trade.pb_arm))  # fmt: skip

    async def _pullback_cancel(self, trade: OpenTrade, reason: str, now: datetime) -> None:
        """Cancel the pullback entry still working and unfilled (a part fill is the slice)."""
        label = trade.pb_label
        entry = self.client.state.entries.get(label) if label else None
        trade.pb_label = None
        if entry is None or entry.state not in OPEN_STATES:
            return
        with contextlib.suppress(*ERRORS):
            await self.client.cancel_entry(entry.label)
        if entry.filled <= EPSILON:
            what = _arm_name(trade.pb_arm)
            self._entry_event(trade, now, entries.CANCELLED,
                              f"{what}: {reason}: the working stop is cancelled",
                              entry.request.slice, **_arm_flag(trade.pb_arm))  # fmt: skip

    def _entry_event(
        self, trade: OpenTrade, now: datetime, kind: str, reason: str, number: int, **data: Any
    ) -> None:
        event = entries.Event(now, trade.trade, trade.direction, kind, reason, number, data)
        self.journal.write_line(now, entries.journal_line(event))

    def _exit_slices(self, fill: Fill) -> tuple[str, ...]:
        """The slices a resting exit's fill closed, as its plan names them (#210: one)."""
        return tuple(str(name) for name, _ in self.client.state.exit_plans.get(fill.label) or [])

    def _my_resting_exits(self, trade: OpenTrade) -> dict[str, exit_orders.Resting]:
        prefix = self.client.state.exit_label(trade.trade, 0)[:-1]
        return {
            label: exit_orders.Resting(order.price, order.remaining)
            for label, order in self.client.state.resting_exits.items()
            if label.startswith(prefix)
        }

    async def _rest_exits(self, now: datetime) -> None:
        """Make the reduce-only limits on the exchange match the plan (#130), by label."""
        trade = self.trade
        if trade is None:
            return
        if await self._end_if_halted_flat(now):
            return  # no exit is sent for a position the exchange no longer holds (#242)
        if self._managed() is None:
            return  # PRD E9: the owner manages a taken-over trade's exits
        await self._take_exit_fills(trade, now)
        position = self.position()
        plan: tuple[exits.RestingExit, ...] = ()
        if position is not None and position.size > EPSILON and self.market is not None:
            plan = exits.resting_exits(position, self.market, self.exit_rules)
        state = self.client.state
        last = self.last_price  # a restart before its first 30 s close: the last 5 min close
        if last is None and self.market is not None:
            last = self.market.close
        calls = exit_orders.rest_calls(
            plan, self._my_resting_exits(trade), lambda step: state.exit_label(trade.trade, step),
            trade.side, last,
        )  # fmt: skip
        for call in calls:
            if isinstance(call, exit_orders.Skip):  # the guard (#262): nothing is sent
                order = call.order
                if trade.guarded.get(call.label) != order.price:
                    trade.guarded[call.label] = order.price
                    self._journal_rest(
                        trade, now, "skip", call.label, reason=call.reason, plan=order.reason,
                        levels=list(order.levels), level=order.level, price=order.price,
                        last=call.last,
                    )  # fmt: skip
                continue
            trade.guarded.pop(call.label, None)
            if isinstance(call, exit_orders.Cancel):
                self._journal_rest(trade, now, "cancel", call.label, reason="no longer a target")
            else:
                order = call.order
                trade.exit_steps[call.label] = order.step
                trade.exit_levels[call.label] = order.levels
                trade.exit_reasons[call.label] = order.reason
                self._journal_rest(
                    trade,
                    now,
                    call.action,
                    call.label,
                    reason=order.reason,
                    levels=list(order.levels),
                    level=order.level,
                    price=order.price,
                    amount=order.size,
                    allocations=list(call.allocations.items()),
                )
            try:
                await exit_orders.execute_rests(self.client, [call])
            except ERRORS as error:
                self.journal.write(now, bj.ERROR, trade=trade.trade, reason=f"exits: {error}")

    def _journal_rest(
        self, trade: OpenTrade, now: datetime, action: str, label: str, **fields: Any
    ) -> None:
        """A resting exit placed, moved or cancelled: written BEFORE it is sent."""
        self.journal.write(
            now,
            bj.EXIT_ORDER,
            trade=trade.trade,
            step=trade.exit_steps.get(label),
            label=label,
            action=action,
            **fields,
        )

    async def _take_exit_fills(self, trade: OpenTrade, now: datetime) -> bool:
        """Each new fill of a resting exit takes its step now (#130): no waiting for a close.
        True when one did (the plan is made again)."""
        state = self.client.state
        taken = False
        for fill in list(state.fills):
            if fill.kind != "close" or fill.trade_id in trade.fills_seen:
                continue
            if fill.label not in trade.exit_levels:
                continue
            self._journal_fill(trade, fill, now)
            position = self.position()
            if position is None:
                continue
            at = datetime.fromtimestamp(fill.timestamp_ms / 1000, UTC) if fill.timestamp_ms else now
            decision = exits.on_exit_fill(
                position,
                trade.exit_steps[fill.label],
                trade.exit_levels[fill.label],
                fill.price,
                fill.amount,
                at,
                self.exit_rules,
                slices=self._exit_slices(fill),
            )
            await self._apply_exits(decision, now)
            taken = True
        return taken

    async def _apply_exits(self, decision: exits.ExitDecision, now: datetime) -> None:
        trade = self.trade
        assert trade is not None
        for line in exits.journal_lines(decision, self.asset):  # skipped levels too (#246)
            record = {**_loads(line), "trade": trade.trade, "run": trade.run}
            self.journal.write_line(now, bj.dumps(record))
        if not decision.steps and not decision.stop_moves:
            return
        trade.meta = ExitMeta.of(decision.position)
        self.journal.write(now, bj.EXIT_STATE, trade=trade.trade, **asdict(trade.meta))
        state = self.client.state
        try:
            for call in exit_orders.calls(decision):
                if isinstance(call, exit_orders.Reduce):
                    label = state.close_label(len(state.closes) + 1)  # what the client will use
                    self.journal.write(
                        now,
                        bj.EXIT_ORDER,
                        trade=trade.trade,
                        step=call.step,
                        label=label,
                        allocations=list(call.allocations.items()),
                    )
                    trade.exit_steps[label] = call.step
                    await self.client.reduce_position(call.allocations)
                else:
                    await self.client.move_stop(call.label, call.trigger_price)
        except ERRORS as error:
            self.journal.write(now, bj.ERROR, trade=trade.trade, reason=f"exits: {error}")
        if decision.steps:
            steps = ", ".join(str(s.step) for s in decision.steps)
            await self._end_build(f"exit step {steps} taken: the build ends", now)

    # --- close-all --------------------------------------------------------------------------

    async def _close_all(self, reason: str, now: datetime) -> None:
        await self._close_trade(reason, f"close-all: {reason}", bj.CLOSE_ALL, now)

    async def _close_trade(self, reason: str, ended: str, event: str, now: datetime) -> None:
        """Flat at once: the build ended (its working entry cancelled), the position closed at
        market, every order cancelled. `event` is the journal's: close-all or a playbook close."""
        trade = self.trade
        holding = abs(self.client.state.position) > EPSILON or self._resting_orders()
        if trade is not None and trade.build.ended is None:
            await self._end_build(ended, now)
        if not holding:
            return
        state = self.client.state
        label = state.close_label(len(state.closes) + 1)
        self.journal.write(
            now, event, trade=trade.trade if trade else None, reason=reason, label=label
        )
        if trade is not None:
            trade.closes[label] = reason
        try:
            await self.client.close_position()
            await self.client.cancel_all()
        except ERRORS as error:
            self.journal.write(now, bj.ERROR, reason=f"close-all ({reason}): {error}")

    def _resting_orders(self) -> bool:
        if self.client.state.resting_exits:
            return True
        for entry in self.client.state.entries.values():
            if entry.state in OPEN_STATES or (entry.stop is not None and entry.stop.resting):
                return True
        return False

    # --- what the exchange did --------------------------------------------------------------

    async def _sync(self, now: datetime) -> None:
        trade = self.trade
        if trade is None:
            return
        if await self._end_if_halted_flat(now):
            return
        if self._managed() is not None and await self._take_exit_fills(trade, now):
            await self._rest_exits(now)
            if self.trade is not trade:
                return
        self._journal_fills(trade, now)
        await self._keep_stops(trade, now)
        state = self.client.state
        mine = [state.entries[lab] for (t, _), lab in self.entry_orders.labels.items()
                if t == trade.trade and lab in state.entries]  # fmt: skip
        if trade.build.ended is None and any(e.stop is not None and e.stop.fired for e in mine):
            await self._end_build("stopped out: a protective stop fired", now)
        self._journal_stops(trade, now)
        flat = abs(state.position) <= EPSILON and not any(e.state in OPEN_STATES for e in mine)
        done = trade.build.ended is not None and trade.build.pending is None
        if done and flat:
            await self._finish(trade, "flat" if self._has_fills(trade) else "no slice filled", now)
            return
        if done and self._open_amount() <= EPSILON and await self._flat_on_exchange(now):
            await self._finish(trade, RECONCILED, now)
            return
        self._journal_card(trade, now)

    async def _keep_stops(self, trade: OpenTrade, now: datetime) -> None:
        """C7 (PRD v3.33, #281): every filled slice of the trade has its stop on the exchange
        (`stop_keeper.keep_stop`, as the manual desk's): one refused or dropped is placed again
        at once, its halt lifting once it rests (`_lift_stop_halt`); still missing, the trade's
        resting exits are cancelled (the next close places them again for what stays open) and
        the slice is closed at market. Journaled `protective stop` (`retry`, `stop`, `flatten`)."""
        numbered = sorted(
            (n, lab) for (t, n), lab in self.entry_orders.labels.items() if t == trade.trade
        )

        async def clear() -> None:
            for label in self._my_resting_exits(trade):
                await self.client.cancel_exit(label)

        def write(action: str, **fields: Any) -> None:
            self.journal.write(now, bj.PROTECTIVE_STOP, action=action, **fields)

        for number, label in numbered:
            if label in trade.stop_closed:
                continue
            closed = await keep_stop(self.client, label, number, write, clear, trade=trade.trade)
            if closed is not None:
                trade.stop_closed[label] = closed
                trade.closes[closed] = f"C7: slice {number}'s stop could not be placed"

    async def _finish(self, trade: OpenTrade, reason: str, now: datetime) -> None:
        """The trade is flat: its fills not yet journaled written (#256: a stop that filled
        while the bot was down, replayed by `resume`), leftover orders cancelled, the card
        emptied, then `trade closed`. A fill the journal already holds is not written again."""
        self._journal_fills(trade, now)
        if self._resting_orders():
            with contextlib.suppress(*ERRORS):
                await self.client.cancel_all()  # a stop or an exit left over once flat
        self._journal_card(trade, now, closed=True)
        taken = trade.taken_over
        self.journal.write(
            now,
            bj.TRADE_CLOSED,
            trade=trade.trade,
            reason=reason,
            **(
                {"taken_over_at": taken.at, "taken_over_price": taken.price}
                if taken is not None
                else {}
            ),
        )
        self.trade = None
        self.exchange_flat = False

    async def _lift_stop_halt(self, now: datetime) -> None:
        """C7 (PRD v3.33): a halt caused by a refused or dropped stop ends when the stop placed
        again rests on the exchange (read back) and the position matches the fills; entries
        resume, the bot's and the manual book's, with no restart. Asked when the client's own
        view has every such stop resting, at most every `HALT_CHECK_EVERY`. Any other halt
        stays until a restart."""
        if not self.client.state.halt_stops_resting():
            return
        if self.halt_checked_at is not None and now - self.halt_checked_at < HALT_CHECK_EVERY:
            return
        self.halt_checked_at = now
        halt = self.client.halted
        lifted = await self.client.lift_stop_halt()
        if lifted is not None:
            self.journal.write(now, bj.BOT, status="halt lifted", reason=lifted, halt=halt)

    async def _end_if_halted_flat(self, now: datetime) -> bool:
        """Trading halted and the exchange flat, with no order there that could open one, while
        the trade is still open by the bot's own fills (#242): a close the bot never saw (a stop
        fill lost in a reconnect). No resting exit is sent again (Deribit refuses each one as
        `invalid_reduce_only_order`): the trade ends by the #175 path, reason `EXCHANGE_FLAT`.
        Asked only while halted, at most every `RECONCILE_EVERY`. True when the trade ended."""
        trade = self.trade
        if trade is None or self.client.halted is None:
            return False
        if not await self._flat_on_exchange(now):
            return False
        log.warning(
            "trade %s: the exchange is flat while trading is halted (%s); closing it",
            trade.trade,
            self.client.halted,
        )
        if trade.build.ended is None:
            await self._end_build(f"{EXCHANGE_FLAT} while trading is halted", now)
        await self._finish(trade, EXCHANGE_FLAT, now)
        return True

    def _open_amount(self) -> float:
        """USD of the trade still open by its own fills: entries less exits and stops."""
        return sum(s.size for s in self._slices())

    async def _flat_on_exchange(self, now: datetime) -> bool:
        """The build is over and the trade's own fills closed it, yet the order client still
        holds an order open or a position (#175): an update it never received. Ask the exchange,
        at most every `RECONCILE_EVERY` and only in this state: flat, with no order there but
        reduce-only ones (an exit or a stop left over, which can only close), means the trade is
        closed. What the client thought open and the exchange does not list is marked gone."""
        if self.reconciled_at is not None and now - self.reconciled_at < RECONCILE_EVERY:
            return self.exchange_flat  # the last answer, until the next ask (#242)
        self.reconciled_at = now
        self.exchange_flat = False
        try:
            size = await self.client.exchange_position()
            if abs(size) > EPSILON:
                return False
            orders = await self.client.open_orders()
        except ERRORS as error:
            log.warning("reconcile: exchange not read: %s", error)
            return False
        if any(not o.get("reduce_only") for o in orders):
            return False  # an order that could still open a position: not flat yet
        # flat: a reduce-only order left (an exit, a stop) can only close, and `_finish` cancels it
        self.client.state.mark_gone({str(o["order_id"]) for o in orders})
        self.exchange_flat = True
        return True

    def _has_fills(self, trade: OpenTrade) -> bool:
        state = self.client.state
        return any(
            state.entries[lab].filled > EPSILON
            for (t, _), lab in self.entry_orders.labels.items()
            if t == trade.trade and lab in state.entries
        )

    def _journal_fills(self, trade: OpenTrade, now: datetime) -> None:
        state = self.client.state
        ours = {lab for (t, _), lab in self.entry_orders.labels.items() if t == trade.trade}
        for fill in state.fills:
            if fill.trade_id in trade.fills_seen:
                continue
            entry_label = fill.label.removesuffix(bj.STOP_SUFFIX)
            if fill.kind != "close" and entry_label not in ours:
                continue
            if fill.kind == "close" and fill.label not in trade.exit_steps | trade.closes:
                continue
            self._journal_fill(trade, fill, now)

    def _journal_fill(self, trade: OpenTrade, fill: Fill, now: datetime) -> None:
        """A fill's line (the price it touched, the exchange's time) and its marker."""
        trade.fills_seen.add(fill.trade_id)
        at = datetime.fromtimestamp(fill.timestamp_ms / 1000, UTC) if fill.timestamp_ms else now
        self.journal.write(
            now,
            bj.FILL,
            trade=trade.trade,
            fill_time=at,
            label=fill.label,
            kind=fill.kind,
            direction=fill.direction,
            amount=fill.amount,
            price=fill.price,
            trade_id=fill.trade_id,
            fee=fill.fee,
            fee_currency=fill.fee_currency,
            liquidity=fill.liquidity,
            **({"while_down": True} if fill.trade_id in self.down_fills else {}),
        )
        self._mark_fill(trade, fill, at, now)

    def _mark_fill(self, trade: OpenTrade, fill: Fill, at: datetime, now: datetime) -> None:
        """One marker per order: E1-E5 at a slice's first fill, X1-X5 at an exit step's (its
        step), "Close" for a close-all, "Stop" when protective stops fire (one per second and
        price, however many slices they close)."""
        if fill.kind == "entry":
            if fill.label in trade.entry_marks:
                return
            label = f"E{len(trade.entry_marks) + 1}"
            trade.entry_marks[fill.label] = label
            self._mark(now, "entry", at, fill.price, trade.direction, label, trade.trade,
                       amount=fill.amount, order=fill.label,
                       evidence=self._evidence(now, trade.direction))  # fmt: skip
            return
        if fill.kind == "close":
            key = fill.label
            step = trade.exit_steps.get(fill.label)
            label = f"X{step}" if step else "Close"
            reason = trade.closes.get(fill.label) or f"exit step {step}"
        else:
            key = f"stop {at:%Y%m%d%H%M%S} {fill.price}"
            label, reason = "Stop", "a protective stop fired"
        if key in trade.marked:
            return
        trade.marked.add(key)
        self._mark(now, "exit", at, fill.price, trade.direction, label, trade.trade,
                   amount=fill.amount, order=fill.label, reason=reason,
                   evidence=self._evidence(now, trade.direction))  # fmt: skip

    def _resting_stops(self, trade: OpenTrade) -> list[dict[str, float]]:
        state = self.client.state
        by_price: dict[float, float] = {}
        for (t, _), label in self.entry_orders.labels.items():
            entry = state.entries.get(label)
            if t != trade.trade or entry is None or entry.stop is None or not entry.stop.resting:
                continue
            price = entry.stop.trigger_price
            by_price[price] = by_price.get(price, 0.0) + entry.stop.amount
        return [{"price": p, "amount": a} for p, a in sorted(by_price.items())]

    def _journal_stops(self, trade: OpenTrade, now: datetime) -> None:
        stops = self._resting_stops(trade)
        if stops == trade.last_stops:
            return
        trade.last_stops = stops
        main = max(stops, key=lambda s: s["amount"])["price"] if stops else None
        self._mark(now, "stop", now, main, trade.direction, "Stop", trade.trade, stops=stops)

    def _journal_card(self, trade: OpenTrade, now: datetime, closed: bool = False) -> None:
        card = self._card(trade, closed)
        if card == trade.card:
            return
        trade.card = card
        self.journal.write(now, bj.OPEN_TRADE, **card)

    def _card(self, trade: OpenTrade, closed: bool) -> dict[str, Any]:
        position = self.position()
        slices = self._slices()
        filled = sum(s.filled for s in slices)
        average = None
        if slices:
            average = exits.Position(trade.side, tuple(slices)).average_entry
        status = (
            "closed"
            if closed
            else "building"
            if trade.build.ended is None and slices
            else "watching"
            if not slices
            else "open"
        )
        return {
            "trade": trade.trade,
            "run": trade.run,
            "status": status,
            "side": trade.direction,
            "decided_at": trade.build.decided_at,
            "range": [trade.build.range_low, trade.build.range_high],
            "average_entry": None if average is None else round(average, 2),
            "slices": len(slices),
            "max_slices": self.config.slices_per_trade,
            "filled": filled,
            "open": 0.0 if position is None or closed else position.size,
            "stops": [] if closed else self._resting_stops(trade),
            "exits": sorted(trade.exit_steps.values()),
            "steps_taken": trade.meta.steps_taken,
            "build": trade.build.ended,
        }

    def _evidence(self, now: datetime, direction: Direction) -> dict[str, Any]:
        """What the Detail page shows beside a signal or a fill (#154): the last 5-minute
        close's indicators and swings, the flow gate now (for `direction`), B, the slice and the
        drawdown left. Recorded only; a value it cannot read is left out, never an error."""
        out = dict(self.levels_5m)
        out.update(self.profile_5m)  # #247: the anchored volume profile at that close
        try:
            gate = entries.flow_gate(self._flow_rows(now), direction, now, self.entry_settings)
            out.update(evidence.gate_fields(gate))
        except Exception as error:  # recorded only: never in the way of a mark or an order
            log.warning("evidence: no flow gate (%s)", error)
        try:
            state = self.account_state(now)
            b = state.b if state.b > 0 else None
            out.update(
                evidence.money(
                    b,
                    slice_size(b, self.config, state.size_factor).amount,
                    drawdown_room(state, self.config) if b is not None else None,
                    self._index(),
                    size_factor=state.size_factor,
                    size_reason=state.size_reason,
                )
            )
        except Exception as error:  # recorded only, as above
            log.warning("evidence: no B (%s)", error)
        return out

    def _mark(
        self,
        now: datetime,
        kind: str,
        time: datetime,
        price: float | None,
        side: Direction,
        label: str,
        trade: int | None,
        **fields: Any,
    ) -> None:
        self.journal.write(
            now,
            bj.MARK,
            kind=kind,
            mark_time=time,
            price=price,
            side=side,
            label=label,
            trade=trade,
            **fields,
        )


def _gamma_refusal(decision: Decision) -> str | None:
    """The negative-gamma refusal of a buy (the close-inside or rejection rule's "no buys")."""
    return decision.reason if decision.reason.startswith(NO_BUYS_PREFIX) else None


def _entry_rule(decision: Decision) -> tuple[str, Direction] | None:
    """The rule and side of a decision that would open a trade: a look-to by the close-inside,
    rejection or continuation-pullback rule, or a buy that negative gamma refused. None for the
    rest (nothing, or a confirmed continuation that waits for its pullback)."""
    if decision.action is Action.NOTHING:
        if _gamma_refusal(decision) is None:
            return None
        rejected = "(rejected at its edge)" in decision.reason
        return str(Rule.REJECTION if rejected else Rule.CLOSE_INSIDE), "buy"
    if decision.rule is None or decision.rule is Rule.CONTINUATION:
        return None
    return str(decision.rule), "buy" if decision.action is Action.LOOK_TO_BUY else "sell"


def _before_arm(arm: pullback.Check | reentry.Signal, end: datetime) -> bool:
    """A 30 s candle closing at `end` comes before the live signal: at or before the 5-minute
    close it was decided at; an arming inside the forming candle (#311), before the touch was
    seen (the candle the touch is in is the first entry candle)."""
    if isinstance(arm, reentry.Signal) and arm.intra and arm.armed_at is not None:
        return end < arm.armed_at
    return end <= (arm.time if isinstance(arm, reentry.Signal) else arm.reading.time)


def _is_reentry(arm: pullback.Check | reentry.Signal | None) -> bool:
    """A re-entry's signal (§7), not a pullback slice's (one armed inside the candle included)."""
    return isinstance(arm, reentry.Signal) and arm.is_reentry


def _arm_name(arm: pullback.Check | reentry.Signal | None) -> str:
    return "re-entry" if _is_reentry(arm) else "pullback slice"


def _arm_flag(arm: pullback.Check | reentry.Signal | None) -> dict[str, Any]:
    """The entry lines' flag: `reentry` (#262, with its level) or `pullback` (#222); an arming
    inside the forming candle (#311) also `intra_candle`."""
    intra = {"intra_candle": True} if isinstance(arm, reentry.Signal) and arm.intra else {}
    if _is_reentry(arm):
        assert isinstance(arm, reentry.Signal)
        return {"reentry": True, "level": arm.level, **intra}
    return {"pullback": True, **intra}


def adoption(journaled: JournaledTrade, instrument: str) -> Adoption:
    """The order client's `Adoption` from the journal's open trade."""
    requests = []
    for number, js in sorted(journaled.slices.items()):
        label = journaled.label(number)
        requests.append(
            (
                label,
                EntryRequest(
                    trade=journaled.trade,
                    slice=number,
                    direction=journaled.direction,
                    amount=js.amount,
                    price=js.limit,
                    stop_price=journaled.stops.get(label, js.stop),
                    trigger_price=js.trigger,
                ),
            )
        )
    exits_ = tuple((label, allocations) for label, (_, allocations) in journaled.exits.items())
    # a found trade (#393) is replayed from the second it was found: the trades before it made
    # the position the journal did not name, and they are not the bot's labels
    since = journaled.decided_at - (timedelta(0) if journaled.found else timedelta(minutes=1))
    found = tuple(
        (journaled.label(n), js.amount, js.trigger)
        for n, js in sorted(journaled.slices.items())
        if js.found
    )
    return Adoption(
        tuple(requests),
        exits_,
        math.floor(since.timestamp() * 1000),
        found=found,
        aliases=tuple(sorted(journaled.aliases.items())),
    )


def _loads(line: str) -> dict[str, Any]:
    record: dict[str, Any] = json.loads(line)
    return record
