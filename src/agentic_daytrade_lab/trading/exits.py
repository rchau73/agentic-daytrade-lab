"""The playbook's exits (PRD §9 E4 §4-§7, tier 2): X1-X5, one exit per slice, the break-even stop
that pays its fees, the breakout add and the runner.

PRD v3.16, E4 §5, "Exit levels (executed on touch, in the trade's favour)", as the owner
corrected it on 2026-12-18 (#130: "the RSI filters do NOT apply to exits at all"):

    | X1 | EMA 9                            | EMA 9                            |
    | X2 | SMA 20                           | SMA 20                           |
    | X3 | VWAP                             | VWAP                             |
    | X4 | Previous swing high              | Previous swing low               |
    | X5 | The next wall range (call range). The one 30-second exception: inside that range,
           a 30-second sell signal triggers the exit. | (put range), mirrored          |
    - Close levels merge: when EMA 9, SMA 20 and VWAP are "close" to each other, they count as
      one target, and the next exit moves to the following level. [...] It starts as
      0.25 * the 5-minute ATR.
    - Exits execute on touch: the exit order rests on the exchange at the level (a reduce-only
      limit) and fills when the price reaches it; it never waits for the 5-minute close. The
      levels are re-read at each 5-minute close, and the resting orders move with them.

PRD v3.28, E4 §5 (`docs/product/decisions/2026-12-23-exits-beyond-the-range.md`, #246):

    No exit inside the entry range: an exit level (X1-X4) inside the wall range the trade was
    entered in, or not yet past that range's far edge on the target side, does not fire: the
    breakout has not happened. The first exit is the first level beyond the edge that pays the
    trade's fees (§6); with none, X5.

PRD v3.30, E4 §5 (`docs/product/decisions/2026-12-23-averages-are-pullbacks-in-trend.md`, #262):

    Only on the trade's favourable side: at each 5-minute close, X1-X3 (EMA 9, SMA 20, VWAP)
    are exits only if they lie on the target side of the price (below it for a short, above it
    for a long). When the price is on the trend side of a level (a short below it), the level is
    not an exit: a touch is a pullback and a re-entry (§7). An exit order is never placed on the
    wrong side of the market (a reduce-only limit that would fill at once).

PRD v3.24, E4 §4 and §6 (`docs/product/decisions/2026-12-20-one-exit-per-slice.md`, #210):

    x slices entered = x exits, each closing one whole slice; a re-entered slice adds one exit
    back (1 = 1). First exit: the first ladder level [...] whose gain on the exiting slice
    covers the round-trip taker fees of every slice entered. Middle exits: the following
    ladder levels in order. Last exit: X5 (the next wall range). 1 slice targets X4. Breakout
    add: a 1-slice trade whose price makes a 30 s close outside the wall range in the trade's
    favour adds a second slice with a stop at the previous 30 s candle's low [...]; the
    trade's last target becomes X5. If that slice is stopped, back to 1 slice -> X4. The
    runner (step 5) exists only when all 5 slices were entered. After the first exit, all
    remaining stops move to the average entry +- (round-trip taker fees + 0.05 %), so a
    stop-out nets a small win.

The rules as implemented (a long; a short mirrors every comparison):

- **Targets.** On each 5-minute close the levels are read from closed candles only. A level is a
  target when it is above the average entry (it would lock in a profit); no RSI condition (#130).
  X4 is the latest known swing high above the average entry.
- **No exit inside the entry range** (#246, `ExitSettings.beyond_entry_range`): when the trade
  carries the range it was entered in (`Position.entry_range`, the decision's range: the put
  range for a long at the walls, the call range for a trend continuation), a level X1-X4 is a
  target only if it lies strictly beyond the range's far edge on the target side: above its top
  for a long, below its bottom for a short. The others are skipped (`skipped_levels`, journaled
  with the reason `inside the entry range`). The filter comes before the merge rule: a level it
  skips merges with nothing. The levels are re-read at each 5-minute close, so a level that
  moves out past the edge becomes a target, and its exit rests there. A trade with no entry
  range is unchanged. X5 is beyond the trade's range by construction (`x5_range`).
- **On the trend side: a pullback, not an exit** (#262, `ExitSettings.trend_side`): X1-X3 are
  targets only when they lie strictly on the target side of the 5-minute close: above it for a
  long, below it for a short. A level on the other side (a short's EMA 9 above the price) is
  where the trend pulls back to: a re-entry (`trading/reentry.py`), never an exit. It is
  skipped (`skipped_levels`, the reason `on the trend side: a pullback, not an exit`), with
  #246's filter and before the merge rule. X4 and X5 are not filtered; the guard below holds
  for them. The remainder of an exit filled in part at such a level does not keep resting
  there: it takes the next target as the other slices do.
- **The guard** (`wrong_side`): an exit is never placed or moved to the wrong side of the last
  price (a long's sell limit at or below it, a short's buy limit at or above it): that limit
  fills at once as a taker, a market exit in disguise (trade 5993443, 2026-12-23). The bot
  checks it before each order (`exit_orders.rest_calls`); `on_touch` takes `last` for the same.
- **Merge.** EMA 9, SMA 20 and VWAP that sit
  within `merge_atr` * the 5-minute ATR of each other (a chain: each within the distance of the
  next) are ONE target; using it uses all of them, and a later group holding a used level is
  that target again, not a new one. Its price is the member price meets first. X5 is the next
  call range above the trade's own range (`aim`, #164); its order rests at the range's far edge
  (its top), so the 30-second signal inside the range (below) can still take it first.
- **One exit per slice** (`resting_exits`): every open slice not reserved for the runner has one
  reduce-only limit for its whole open size, labelled by its exit number. The slices close in
  the order of `_ordered` (the most risk per USD first, then the largest, then the latest). The
  exits take the ladder's targets nearest first: the first exit the nearest target that pays
  the fees (`pays_fees`), the next ones the following targets (a level that does not pay, one
  the price left behind the first exit, is skipped), and the last one X5. An exit with no
  ladder target left also goes to X5. A trade with one slice open and no exit taken targets X4
  (X5 when there is no fee-paying X4). A re-entered slice is one more open slice: it adds one
  exit. At each 5-minute close the plan is made again and the orders move with the levels; a
  target behind the entry loses its order.
- **The fees** (`round_trip_fees`): the taker fee (`taker_fee`, 0.05 %) on each side of every
  slice entered, on the inverse contract: filled x fee x (1 / fill + 1 / exit price) BTC. The
  exiting slice's gain is its open size x (1 / fill - 1 / exit price) BTC. Since PRD v3.35
  (2026-12-27, variant D; `exit_fees`) the "pays the fees" test counts only the exiting slice's
  own round trip (`fee_scope="slice"`), the exit side at the maker fee (`exit_fee="maker"`: the
  resting limit), plus 0.05 % (`first_exit_min_profit`), and the first exit is the nearest
  fee-paying EMA 9 or SMA 20 (`first_exit_levels`), else the ladder. v3.34's test (the whole
  trade's taker fees, the ladder alone) stays reachable through the settings, for the replay.
- **A fill, partial included** (`on_exit_fill`), takes its exit: its levels are used, a slice it
  left partly open keeps its remainder resting at the same exit (`closing`), and every open
  slice's stop moves to the break-even that pays its fees.
- **Break-even that pays its fees** (`break_even_stop`): the average entry of the open slices,
  A, moved so a stop-out there nets `break_even_profit` (0.05 %) after the taker fee on both
  sides: A (1 + f) / (1 - f - p) for a long, A (1 - f) / (1 + f + p) for a short, on the tick
  away from the entry. Made at every exit fill, and again at each 5-minute close once the first
  exit is taken (a move the price did not allow before). A re-entered slice (§7, #262,
  `Position.own_stops`) keeps its own stop, one tick beyond the touch candle: it is neither
  moved nor counted in that average.
- **X5's 30-second exception** (`on_close_30s`): inside the next wall range a 30-second sell
  signal (the entries' trigger mirrored) closes every open slice but the runner at market.
- **The runner** exists only when `runner_slices` (5) slices were entered: the last slice in
  `_ordered` has no exit until X5 is taken. Then its target is the wall range after X5's: a
  5-minute close inside or past it sells the rest. Until then, on each 5-minute close, its stop
  trails to the open of the latest *impulsive* candle (`ImpulseRule`), when that is better.
- **The breakout add** (`breakout_add`; off since PRD v3.35, `ExitSettings.breakout_add`, the
  replay keeps it as an option): one slice entered, still open, no exit taken and no add
  yet; a 30-second close above the trade's range top. The add is one more slice (B / 5): a
  buy-stop at that close (the entries' mechanics), its stop the low of that 30-second candle
  (the candle before the add fills), once per trade. Stopped, the trade is back to one slice:
  X4 again.
- **The first exit's target, research** (`first_exit_target`, off: "ladder"; the owner's
  question of 2026-12-28, never the bot's rule until decided): the first exit moved nearer, to
  the entry range's far edge ("edge") or the nearest VWAP sigma band ("band"), when it pays the
  slice's fees, is beyond the entry and the close, and is nearer than the ladder's first exit
  (`first_exit_alternative`); only when the ladder would go past X1-X3
  (`first_exit_scope="far"`) or always ("all"); optionally aimed `first_exit_front_atr` ATRs
  earlier. After the first exit the plan is the ladder's.
- **A stop never moves against the trade:** a move that would lower a long's stop is not made,
  and neither is one at or above the reference price (the close, or the exit's fill price).

Every exit and every stop move is in `ExitDecision`, with its reason, and journaled
(`journal_lines`). Pure: no clock, no I/O; the caller passes the candles, the fills and `now`.
`on_touch` simulates a touch for research and tests: every resting exit the price reaches fills.
"""

import json
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, atr, known_swings
from agentic_daytrade_lab.data.walls import WallRow

Side = Literal["long", "short"]
FIVE_MINUTES = timedelta(minutes=5)
THIRTY_SECONDS = timedelta(seconds=30)
EPSILON = 1e-9

X1, X2, X3, X4, X5 = "X1", "X2", "X3", "X4", "X5"
LADDER = (X1, X2, X3, X4)
"""The levels a 5-minute close reads, in the ladder's order. X5 is the next wall range."""
X5_EDGE, X5_WALL = "X5-edge", "X5-wall"
X6_EDGE, X6_WALL, X6 = "X6-edge", "X6-wall", "X6"
WALL_LADDER = (X5_EDGE, X5_WALL, X5, X6_EDGE, X6_WALL, X6)
"""PRD v3.42 (2026-12-27, `decisions/2026-12-27-wall-exit-ladder.md`): the exits after X1-X4
climb the next wall ranges: X5's range's near edge (its bottom for a long), its wall (the
range's middle), its far edge (X5), then the same three levels of the range after it (X6)."""
X5_FAMILY = frozenset(WALL_LADDER)


def reached_x5(used: frozenset[str] | set[str]) -> bool:
    """The trade took an exit in the next wall range or beyond (X5's range, v3.42's ladder):
    the runner's phase may start and no re-entry follows (2026-12-24)."""
    return bool(X5_FAMILY & set(used))


MERGEABLE = (X1, X2, X3)
"""EMA 9, SMA 20 and VWAP: the levels that merge when close (PRD §5)."""
RUNNER = "runner"
EXIT_SKIPPED = "exit skipped"
"""The journal's event for a level inside the entry range (#246)."""


@dataclass(frozen=True)
class Instrument:
    """What sizes and prices round to. BTC-PERPETUAL: 10 USD contracts, 0.5 USD ticks, inverse
    (its average entry is the USD-weighted harmonic mean of the fill prices, as Deribit's)."""

    name: str = "BTC-PERPETUAL"
    contract_size: float = 10.0
    tick_size: float = 0.5
    inverse: bool = True


@dataclass(frozen=True)
class ImpulseRule:
    """What makes a 5-minute candle *impulsive*, the runner's trail (PRD §6 step 5).

    A starting definition, for the owner to confirm and E5 M8 to calibrate:
    - it closed in the trade's direction (above its open for a long);
    - its body is at least `body_atr` * the 5-minute ATR before it ("never a small candle");
    - its volume is at least `volume_multiple` * the mean volume of the `volume_lookback`
      candles before it ("its volume confirms").
    """

    body_atr: float = 0.75
    volume_multiple: float = 1.5
    volume_lookback: int = 20


@dataclass(frozen=True)
class ExitSettings:
    """The exits' starting values (PRD §4-§6: tier 2 rules; E5 calibrates the numbers)."""

    merge_atr: float = 0.25
    """Levels closer than this * the 5-minute ATR are one target (E5 calibrates "close")."""
    taker_fee: float = 0.0005
    """The taker fee a side (BTC-PERPETUAL: 0.05 %): the first exit pays every slice's round
    trip at it, and the break-even stop covers it. The bot passes the exchange's quote."""
    break_even_profit: float = 0.0005
    """What a stop-out at the break-even stop nets after fees, of the price (0.05 %; E5)."""
    runner_slices: int = 5
    """The runner exists only when this many slices were entered (§6, 2026-12-20)."""
    beyond_entry_range: bool = True
    """§5 (2026-12-23, #246): an exit level X1-X4 fires only beyond the entry range's far edge.
    False: the rule before it (a research switch for the replay's comparison)."""
    trend_side: bool = True
    """§5 (2026-12-23, #262): X1-X3 are exits only on the target side of the 5-minute close.
    False: the rule before it (a research switch for the replay's comparison)."""
    exit_fee: Literal["taker", "maker"] = "maker"
    """What `pays_fees` charges the exit itself: "maker" (§6 since v3.35, 2026-12-27: the
    resting exit is a limit that fills as maker, at `maker_fee`; the entries stay taker), or
    "taker" (§6 before it, v3.34: the exit at `taker_fee`)."""
    maker_fee: float = 0.0
    """The maker fee a side (BTC-PERPETUAL: 0 %), read only with `exit_fee="maker"`. A rebate
    the account may quote is not counted: the test stays at 0 or above."""
    fee_scope: Literal["trade", "slice"] = "slice"
    """Whose fees the first exit must gain: "slice" (§6 since v3.35: only the exiting slice's
    own round trip), or "trade" (v3.34: every slice entered)."""
    first_exit_min_profit: float = 0.0005
    """What the first exit must gain beyond the fees, of the exiting slice's entry price (§6
    since v3.35: 0.05 %, the owner's variant D of 2026-12-26 20:15; 0 in v3.34)."""
    first_exit_levels: tuple[str, ...] = (X1, X2)
    """The first exit is the nearest fee-paying target holding one of these levels (§6 since
    v3.35: X1 EMA 9, X2 SMA 20, "keep the intermediate exits"); none pays, the ladder as before.
    (): the ladder alone (v3.34)."""
    breakout_add: bool = False
    """§6 since v3.35 (2026-12-27): no breakout add, so a 30 s close outside the range in the
    trade's favour adds no slice and does not end the build. True: the add of #210 (v3.24-v3.34),
    kept for the replay's comparisons."""
    wall_ladder: bool = True
    """§6 since v3.42 (2026-12-27): the exits after X1-X4 take `WALL_LADDER`'s levels in order,
    one slice each. False: every one of them rests at X5 (v3.24-v3.41), for the replay."""
    first_exit_target: Literal["ladder", "edge", "band"] = "ladder"
    """Research only, never the bot's rule until the owner decides (the owner, 2026-12-28: "for
    the first slice the goal is to reduce the risk and bring the stops to the financial
    break-even"). "ladder": the bot's first exit (§6, above). "edge": the first exit at the
    entry range's far edge on the target side (a short's range bottom); "band": at the nearest
    VWAP sigma band (±1, ±2, ±3 sigma, `Market5m.vwap_sd`) on the target side. Either only when it
    pays the slice's fees (`pays_fees`), lies beyond the average entry and the 5-minute close,
    and is nearer than the ladder's first exit (`first_exit_alternative`); re-planned at each
    plan, like the other levels. After the first exit everything is the ladder's."""
    first_exit_scope: Literal["far", "all"] = "far"
    """With `first_exit_target`: "far" moves the first exit only when the ladder would send it
    past X1-X3 (to X4, the wall ladder, X5, or nowhere); "all": every first exit."""
    first_exit_front_atr: float = 0.0
    """With `first_exit_target`: the alternative is aimed this many 5-minute ATRs earlier,
    toward the entry (front-run; 0.25 in the 2026-12-28 study). When the earlier price does not
    pay the fees, or the ATR is not known yet, the level itself."""
    version: str = "2026-12-27-wall-exit-ladder"
    """The decision these defaults implement (`docs/product/decisions/`)."""
    impulse: ImpulseRule = field(default_factory=ImpulseRule)


DEFAULT_EXIT_SETTINGS = ExitSettings()
DEFAULT_IMPULSE = ImpulseRule()


@dataclass(frozen=True)
class Slice:
    """One slice of the trade: what filled, at what price, what is still open, its stop."""

    label: str  # the order client's entry label, adl-<run>-<trade>-<slice>
    fill_price: float
    filled: float  # USD
    size: float  # USD still open
    stop: float


@dataclass(frozen=True)
class Position:
    """An open trade as the exits see it. #107 (entries) builds it; #109 keeps it in step."""

    side: Side
    slices: tuple[Slice, ...]
    instrument: Instrument = field(default_factory=Instrument)
    steps_taken: int = 0
    """The highest exit number taken (an exit is taken at its first fill); 0: none yet."""
    base: float | None = None
    """USD open when the first exit was taken (journaled)."""
    exited: float = 0.0
    used: frozenset[str] = frozenset()
    """The levels already taken (a merged target uses all its levels)."""
    runner_target: tuple[float, float] | None = None
    """The wall range after X5's, once X5 is taken: the runner's target."""
    current: tuple[str, ...] = ()
    """The levels of the latest exit taken."""
    closing: tuple[tuple[str, int, tuple[str, ...]], ...] = ()
    """(slice label, exit number, levels) of each slice an exit filled only part of: its
    remainder keeps resting at that exit."""
    x5: tuple[float, float] | None = None
    """The next wall range beyond the trade's own (`aim`): the last exit's target."""
    beyond_x5: tuple[float, float] | None = None
    """The wall range after X5's (`aim`): the runner's target once X5 is taken."""
    added: bool = False
    """The breakout add was placed (once per trade)."""
    entry_range: tuple[float, float] | None = None
    """(low, high) of the wall range the trade was entered in: its decision's range (#246).
    None: no exit level is filtered by it."""
    own_stops: frozenset[str] = frozenset()
    """The labels of the re-entered slices (§7, #262): each keeps its own stop, one tick beyond
    its touch candle; the break-even moves leave them out."""

    @property
    def size(self) -> float:
        return sum(s.size for s in self.slices)

    @property
    def entered(self) -> tuple[Slice, ...]:
        """Every slice that filled, open or closed: the trade's slices entered."""
        return tuple(s for s in self.slices if s.filled > EPSILON)

    @property
    def open_slices(self) -> tuple[Slice, ...]:
        return tuple(s for s in self.slices if s.size > EPSILON)

    @property
    def average_entry(self) -> float:
        """The trade's average entry over every fill (harmonic for an inverse contract)."""
        return _average(self.instrument, [(s.filled, s.fill_price) for s in self.slices])

    @property
    def open_average(self) -> float:
        """The average entry of what is still open (all the fills when nothing is)."""
        if self.size <= EPSILON:
            return self.average_entry
        return _average(self.instrument, [(s.size, s.fill_price) for s in self.slices])

    @property
    def break_even(self) -> float:
        """The average entry rounded to the tick on the trade's side: break-even or better."""
        return _on_tick(self.side, self.average_entry, self.instrument.tick_size)


def _average(instrument: Instrument, legs: Sequence[tuple[float, float]]) -> float:
    total = sum(usd for usd, _ in legs)
    if total <= EPSILON:
        raise ValueError("a position with no fills has no average entry")
    if instrument.inverse:
        return total / sum(usd / price for usd, price in legs if usd > EPSILON)
    return sum(usd * price for usd, price in legs) / total


def _on_tick(side: Side, price: float, tick: float) -> float:
    """On the tick, rounded on the trade's side (up for a long)."""
    ticks = price / tick
    rounded = math.ceil(ticks - EPSILON) if side == "long" else math.floor(ticks + EPSILON)
    return rounded * tick


@dataclass(frozen=True)
class Market5m:
    """A 5-minute close as the exits read it: the levels and the candles before it."""

    time: datetime  # the close: the candle's end
    close: float
    ema9: float | None
    sma20: float | None
    vwap: float | None
    rsi: float | None
    atr: float | None
    swing_highs: tuple[float, ...] = ()  # known by `time`, newest first
    swing_lows: tuple[float, ...] = ()
    candles: tuple[Candle, ...] = ()  # closed 5-minute candles, oldest first, the last at `time`
    atrs: tuple[float | None, ...] = ()  # the ATR at each candle, aligned with `candles`
    vwap_sd: float | None = None
    """The session VWAP's sigma at the close (`indicators.vwap_sd`): the bands are vwap ± k *
    it. Read only by `first_exit_target="band"` (research)."""


@dataclass(frozen=True)
class Target:
    levels: tuple[str, ...]  # one level, or the merged ones
    price: float


SKIPPED_REASON = "inside the entry range"
"""The journal's reason for a level `beyond_entry_range` keeps from firing (#246)."""
TREND_SIDE_REASON = "on the trend side: a pullback, not an exit"
"""The journal's reason for X1-X3 on the trend side of the 5-minute close (#262)."""


@dataclass(frozen=True)
class SkippedLevel:
    """An exit level that would be a target but is not past the entry range's far edge (#246),
    or lies on the trend side of the 5-minute close (#262)."""

    levels: tuple[str, ...]  # one level ("X1"), as the ladder names it
    price: float
    edge: float  # what it did not pass: the entry range's far edge on the target side (its top
    # for a long, #246), or the 5-minute close (#262)
    reason: str = SKIPPED_REASON


@dataclass(frozen=True)
class RestingExit:
    """One reduce-only limit exit to keep resting on the exchange (#130): one slice (#210)."""

    step: int  # the exit's number in the trade (its label's x<step>)
    levels: tuple[str, ...]  # the target ("X1", merged ("X1", "X2"), or ("X5",))
    level: float  # the level's price, as the indicators read it (X5: the range's far edge)
    price: float  # the limit: the level on the tick, rounded toward the touch
    size: float  # USD: the slice's whole open size
    allocations: tuple[tuple[str, float], ...]  # (slice label, USD) it closes when it fills
    reason: str


@dataclass(frozen=True)
class ExitStep:
    step: int  # the exit's number (several slices closed at once: the last one's)
    levels: tuple[str, ...]  # the target taken ("X1", "X1+X2" merged is ("X1", "X2")), or runner
    price: float  # the level's price (X5's signal: the sell-stop's price; runner: the target)
    size: float  # USD
    allocations: tuple[tuple[str, float], ...]  # (slice label, USD) closed by this exit
    reason: str


@dataclass(frozen=True)
class StopMove:
    label: str
    old: float
    new: float
    reason: str


@dataclass(frozen=True)
class ExitDecision:
    time: datetime
    side: Side
    steps: tuple[ExitStep, ...]
    stop_moves: tuple[StopMove, ...]
    position: Position  # after the steps and the moves
    notes: tuple[str, ...] = ()  # what was considered and not done, in plain words
    skipped: tuple[SkippedLevel, ...] = ()  # levels inside the entry range at this close (#246)


@dataclass(frozen=True)
class BreakoutAdd:
    """The breakout add's slice (§6, #210): a stop entry at `trigger`, its own stop at `stop`."""

    trigger: float  # the 30 s close outside the range: the buy-stop's (sell-stop's) trigger
    stop: float  # that 30 s candle's low (high for a short), on the tick away from the price
    reason: str


# --- reading the market --------------------------------------------------------------------


def market_5m(ind: IndicatorSet, now: datetime) -> Market5m:
    """The latest 5-minute close known at `now`, with its levels, from `indicator_set`'s output.

    Only candles closed by `now` and swings confirmed by `now` are read: nothing looks ahead.
    """
    closed = [c for c in ind.candles if c.end <= now]
    if not closed:
        raise ValueError("no 5-minute candle has closed yet")
    if closed[-1].interval != FIVE_MINUTES:
        raise ValueError(f"expected 5-minute candles, got {closed[-1].interval}")
    i = len(closed) - 1
    seen = known_swings(ind.swings, now)
    atrs = atr(closed)
    return Market5m(
        time=closed[-1].end,
        close=closed[-1].close,
        ema9=ind.ema9[i],
        sma20=ind.sma20[i],
        vwap=ind.vwap[i],
        rsi=ind.rsi14[i],
        atr=atrs[i],
        swing_highs=tuple(s.price for s in reversed(seen) if s.kind == SwingKind.HIGH),
        swing_lows=tuple(s.price for s in reversed(seen) if s.kind == SwingKind.LOW),
        candles=tuple(closed),
        atrs=tuple(atrs),
        vwap_sd=max(ind.vwap_p1[i] - ind.vwap[i], 0.0),  # vwap_band(center, sd, 1) - center
    )


def wall_ranges(walls: WallRow, side: Side) -> list[tuple[float, float]]:
    """The wall ranges an exit can target: the call walls for a long, the put walls for a short.

    The ranked walls (#84, #104), or the row's main range when the file predates them.
    """
    ranked = walls.call_walls if side == "long" else walls.put_walls
    if ranked:
        return sorted((w.low, w.high) for w in ranked)
    low, high = (
        (walls.call_low, walls.call_high) if side == "long" else (walls.put_low, walls.put_high)
    )
    return [] if low is None or high is None else [(low, high)]


def aim(
    position: Position,
    ranges: Sequence[tuple[float, float]],
    trade_range: tuple[float, float] | None,
    price: float,
) -> Position:
    """The position with its X5 (the next wall range at `price`, beyond `trade_range`, #164)
    and the range after it, from the wall ranges on the trade's side (`wall_ranges`)."""
    side = position.side
    x5 = x5_range(ranges, side, price, trade_range)
    if x5 is None or position.size <= EPSILON:
        return replace(position, x5=None, beyond_x5=None)
    if not _beyond(side, _near(side, x5), position.average_entry):
        return replace(position, x5=None, beyond_x5=None)
    return replace(position, x5=x5, beyond_x5=runner_range(ranges, side, x5))


def _near(side: Side, r: tuple[float, float]) -> float:
    """The edge of a range price meets first: its bottom for a long."""
    return r[0] if side == "long" else r[1]


def _far(side: Side, r: tuple[float, float]) -> float:
    """The edge price meets last: its top for a long."""
    return r[1] if side == "long" else r[0]


# --- the fees ------------------------------------------------------------------------------


def round_trip_fees(
    position: Position, price: float, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> float:
    """BTC: the taker fee on both sides of every slice entered, the exit at `price` (inverse)."""
    fee = settings.taker_fee
    return sum(s.filled * fee * (1 / s.fill_price + 1 / price) for s in position.entered)


def slice_gain(position: Position, s: Slice, price: float) -> float:
    """BTC: what closing the slice's open size at `price` gains before fees (inverse)."""
    gain = s.size * (1 / s.fill_price - 1 / price)
    return gain if position.side == "long" else -gain


def exit_fees(
    position: Position, s: Slice, price: float, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> float:
    """BTC: the fees an exit at `price` closing slice `s` must gain (§6), plus
    `first_exit_min_profit`. The defaults are v3.35's (2026-12-27): slice `s`'s own round trip
    (`fee_scope="slice"`), its entry at the taker fee and the exit at `maker_fee`
    (`exit_fee="maker"`). v3.34's (`"taker"`, `"trade"`): `round_trip_fees`, every slice
    entered, taker on both sides."""
    profit = s.size * settings.first_exit_min_profit / s.fill_price
    if settings.exit_fee == "taker" and settings.fee_scope == "trade":
        return round_trip_fees(position, price, settings) + profit
    out_rate = settings.maker_fee if settings.exit_fee == "maker" else settings.taker_fee
    paying = (s,) if settings.fee_scope == "slice" else position.entered
    fees = sum(x.filled * (settings.taker_fee / x.fill_price + out_rate / price) for x in paying)
    return fees + profit


def pays_fees(
    position: Position, s: Slice, price: float, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> bool:
    """§6: an exit at `price` closing slice `s` gains at least `exit_fees` (v3.35: its own
    round trip with a maker exit, plus 0.05 %; v3.34: the whole trade's taker fees)."""
    return slice_gain(position, s, price) >= exit_fees(position, s, price, settings) - EPSILON


def break_even_stop(position: Position, settings: ExitSettings = DEFAULT_EXIT_SETTINGS) -> float:
    """§4: the stop where a stop-out of the open slices nets `break_even_profit` after the taker
    fee on both sides, on the inverse contract; on the tick away from the entry.

    A long of U USD at A stopped at S nets U (1/A - 1/S) - U f (1/A + 1/S) = U p / A when
    S = A (1 + f) / (1 - f - p); a short, S = A (1 - f) / (1 + f + p)."""
    a = position.open_average
    f, p = settings.taker_fee, settings.break_even_profit
    raw = a * (1 + f) / (1 - f - p) if position.side == "long" else a * (1 - f) / (1 + f + p)
    return _on_tick(position.side, raw, position.instrument.tick_size)


# --- the plan: one exit per slice ----------------------------------------------------------


def has_runner(position: Position, settings: ExitSettings = DEFAULT_EXIT_SETTINGS) -> bool:
    """§6: the runner exists only when all 5 slices were entered."""
    return len(position.entered) >= settings.runner_slices


def runner_phase(position: Position, settings: ExitSettings = DEFAULT_EXIT_SETTINGS) -> bool:
    """X5 is taken and the runner is all that is left."""
    return (
        has_runner(position, settings)
        and reached_x5(position.used)
        and len(position.open_slices) == 1
    )


def limit_price(side: Side, level: float, tick: float) -> float:
    """The level on the tick, rounded toward the touch: up for a long's sell, down for a short's
    buy, so the limit fills when the price reaches the level and not before."""
    return _on_tick(side, level, tick)


def resting_exits(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> tuple[RestingExit, ...]:
    """The reduce-only limits to keep resting: one per open slice (#210), see the docstring.

    First the remainder of each slice an exit filled in part, at that exit's levels; then the
    other open slices but the runner, in `_ordered`'s order, each on the next target."""
    side = position.side
    if position.size <= EPSILON or runner_phase(position, settings):
        return ()
    tick = position.instrument.tick_size
    entry = position.average_entry
    found = _level_prices(position, market)
    if position.x5 is not None:
        found[X5] = _far(side, position.x5)
    found.update({t.levels[0]: t.price for t in wall_levels(position, market, settings)})
    out: list[RestingExit] = []
    by_label = {s.label: s for s in position.open_slices}
    held: set[str] = set()
    for label, step, names in position.closing:
        s = by_label.get(label)
        if s is None:
            continue
        prices = [found[n] for n in names if n in found]
        if settings.trend_side:
            # an average on the trend side is no exit (#262): the remainder takes the next one
            prices = [found[n] for n in names if n in found and _is_exit(n, found[n], side, market)]
            if not prices:
                continue
        held.add(label)
        if not prices:
            continue
        level = min(prices) if side == "long" else max(prices)
        if not _beyond(side, level, entry):
            continue
        out.append(
            RestingExit(
                step, names, level, limit_price(side, level, tick), s.size, ((label, s.size),),
                f"the rest of exit {step} at {_name(names)} {level:g}",
            )
        )  # fmt: skip
    rest = [s for s in _ordered(position) if s.label not in held]
    if has_runner(position, settings) and rest:
        rest = rest[:-1]  # the runner: no exit until X5 is taken
    if not rest:
        return tuple(out)
    for n, (s, target, why) in enumerate(_assign(position, market, rest, settings), start=1):
        if target is None:
            continue
        step = position.steps_taken + n
        price = limit_price(side, target.price, tick)
        out.append(
            RestingExit(
                step, target.levels, target.price, price, s.size, ((s.label, s.size),),
                f"exit {step} ({why}): {_name(target.levels)} {target.price:g}, one slice "
                f"{s.size:g} USD; a reduce-only limit rests there",
            )
        )  # fmt: skip
    return tuple(out)


EDGE = "EDGE"
"""`first_exit_target="edge"` (research): the entry range's far edge on the target side."""
BAND_SIGMAS = (1, 2, 3)
"""`first_exit_target="band"` (research): the VWAP sigma bands read, ±1, ±2 and ±3 sigma."""
FIRST_EXIT_NEAR = frozenset(MERGEABLE)
"""A first exit at one of these is not "far" (`first_exit_scope="far"` leaves it alone)."""


def band_name(k: int) -> str:
    """A VWAP sigma band's level name: "VWAP1sd-up", "VWAP3sd-down" (no "+": merged levels
    are joined by it in the journal and the replay's fills)."""
    return f"VWAP{abs(k)}sd-{'up' if k > 0 else 'down'}"


def first_exit_alternative(
    position: Position, market: Market5m, s: Slice, settings: ExitSettings
) -> Target | None:
    """Research (the owner, 2026-12-28; `ExitSettings.first_exit_target`): the first exit's
    alternative target for slice `s`, the nearest candidate (the entry range's far edge, or the
    VWAP ±1/2/3 sigma bands) that lies beyond the average entry and the 5-minute close on the
    target side and pays the slice's fees (`pays_fees`). With `first_exit_front_atr`, each
    candidate is aimed that many 5-minute ATRs toward the entry, or at the level itself when the
    earlier price does not pay (or the ATR is not known). None: no candidate qualifies."""
    side = position.side
    if settings.first_exit_target == "edge":
        if position.entry_range is None:
            return None
        candidates = [(EDGE, _far(side, position.entry_range))]
    elif settings.first_exit_target == "band":
        if market.vwap is None or market.vwap_sd is None or market.vwap_sd <= EPSILON:
            return None
        sd, vwap = market.vwap_sd, market.vwap
        candidates = [(band_name(j), vwap + j * sd) for k in BAND_SIGMAS for j in (k, -k)]
    else:
        return None
    front = settings.first_exit_front_atr * market.atr if market.atr is not None else 0.0
    sign = 1.0 if side == "long" else -1.0
    entry = position.average_entry
    found: list[Target] = []
    for name, level in candidates:
        tries = (level - sign * front, level) if front > EPSILON else (level,)
        for price in tries:
            if (
                _beyond(side, price, entry)
                and _beyond(side, price, market.close)
                and pays_fees(position, s, price, settings)
            ):
                found.append(Target((name,), price))
                break
    if not found:
        return None
    return min(found, key=lambda t: t.price if side == "long" else -t.price)


def _assign(
    position: Position, market: Market5m, rest: Sequence[Slice], settings: ExitSettings
) -> list[tuple[Slice, Target | None, str]]:
    """`_ladder_assign`, then (research, off by default) the first exit moved nearer to
    `first_exit_alternative` when `first_exit_target` asks and the scope holds."""
    out = _ladder_assign(position, market, rest, settings)
    first = position.steps_taken == 0 and not position.closing
    if not first or settings.first_exit_target == "ladder" or not out:
        return out
    s, today, _ = out[0]
    far = today is None or not set(today.levels) & FIRST_EXIT_NEAR
    if settings.first_exit_scope == "far" and not far:
        return out
    alt = first_exit_alternative(position, market, s, settings)
    if alt is None:
        return out
    if today is not None and not _beyond(position.side, today.price, alt.price):
        return out  # the ladder's first exit is already nearer
    why = f"the first exit at the {settings.first_exit_target} (research), paying the fees"
    return [(s, alt, why), *out[1:]]


def _ladder_assign(
    position: Position, market: Market5m, rest: Sequence[Slice], settings: ExitSettings
) -> list[tuple[Slice, Target | None, str]]:
    """Each slice to close, in order, and its target: the ladder nearest first, from the first
    level paying the fees, the last X5; one slice alone, X4."""
    side = position.side
    ladder = sorted(
        targets(position, market, settings),
        key=lambda t: (t.price if side == "long" else -t.price, LADDER.index(t.levels[0])),
    )
    first = position.steps_taken == 0 and not position.closing
    # the first exit is the first level paying the fees; the next ones follow it, so a level
    # that does not pay (one the price has left behind) is no exit either
    ladder = [t for t in ladder if pays_fees(position, rest[0], t.price, settings)]
    if first and settings.first_exit_levels:  # v3.35 (variant D): the first exit at an average
        at = [i for i, t in enumerate(ladder) if set(t.levels) & set(settings.first_exit_levels)]
        if at:
            ladder = ladder[at[0] :]
    x5 = None if position.x5 is None else Target((X5,), _far(side, position.x5))
    walls = [
        t
        for t in wall_levels(position, market, settings)
        if pays_fees(position, rest[0], t.price, settings)
    ]
    if first and len(position.open_slices) == 1 and not has_runner(position, settings):
        x4 = [t for t in ladder if t.levels == (X4,)]
        if x4:
            return [(rest[0], x4[0], "one slice: X4, paying the fees")]
        return [(rest[0], x5, "one slice: no fee-paying X4, the next wall range")]
    out: list[tuple[Slice, Target | None, str]] = []
    k = len(rest)
    w = 0  # the wall ladder's next level (v3.42)
    for i, s in enumerate(rest):
        if i < k - 1 and i < len(ladder):
            why = "the first level paying the fees" if first and i == 0 else "the next level"
            out.append((s, ladder[i], why))
        elif settings.wall_ladder and walls:
            out.append((s, walls[min(w, len(walls) - 1)], "the wall ladder: the next wall level"))
            w += 1
        else:
            out.append((s, x5, "the last exit: the next wall range"))
    return out


def wall_levels(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> list[Target]:
    """v3.42's wall ladder (`WALL_LADDER`): X5's range's near edge, its wall (the middle), its
    far edge (X5), then the range after it, in the order price meets them; a level used, behind
    the entry, or that the 5-minute close has reached is skipped. Off, or no X5: []."""
    if not settings.wall_ladder or position.x5 is None:
        return []
    side = position.side
    found: list[tuple[str, float]] = []
    for names, r in (
        ((X5_EDGE, X5_WALL, X5), position.x5),
        ((X6_EDGE, X6_WALL, X6), position.beyond_x5),
    ):
        if r is None:
            continue
        found += [
            (names[0], _near(side, r)),
            (names[1], (r[0] + r[1]) / 2),
            (names[2], _far(side, r)),
        ]
    entry = position.average_entry
    return [
        Target((n,), p)
        for n, p in found
        if n not in position.used and _beyond(side, p, entry) and _beyond(side, p, market.close)
    ]


def _ordered(position: Position) -> list[Slice]:
    """The open slices in the order the exits close them: the most risk per USD first (the stop
    farthest below break-even), then the largest (a slice C2's cap made smaller pays the
    trade's fees last; it is the runner when there is one), then the latest."""
    slices = position.slices
    order = sorted(
        (i for i, s in enumerate(slices) if s.size > EPSILON),
        key=lambda i: (-_risk_per_usd(position, slices[i]), -slices[i].size, -i),
    )
    return [slices[i] for i in order]


def on_close_5m(
    position: Position,
    market: Market5m,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
) -> ExitDecision:
    """At a 5-minute close: the runner's trail and its target; once the first exit is taken,
    every open stop at the break-even that pays its fees (a re-entered slice, or a move the
    price did not allow before). The exits themselves rest (`resting_exits`)."""
    side = position.side
    notes: list[str] = []
    if position.size <= EPSILON:
        return ExitDecision(market.time, side, (), (), position, ("nothing open",))
    if runner_phase(position, settings):
        return _runner(position, market, settings)
    moves: list[StopMove] = []
    if position.steps_taken >= 1:
        position, moves = _to_break_even(position, market.close, settings, notes)
    skipped = skipped_levels(position, market, settings)
    inside = [k for k in skipped if k.reason == SKIPPED_REASON]
    if inside:
        notes.append(
            f"{', '.join(_name(k.levels) for k in inside)} {SKIPPED_REASON} (its far edge "
            f"{inside[0].edge:g}): no exit rests there"
        )
    trend = [k for k in skipped if k.reason == TREND_SIDE_REASON]
    if trend:
        notes.append(
            f"{', '.join(f'{_name(k.levels)} {k.price:g}' for k in trend)} {TREND_SIDE_REASON} "
            f"(the close {market.close:g}): no exit rests there"
        )
    notes.append("the exits rest on the exchange: a touch fills them")
    return ExitDecision(market.time, side, (), tuple(moves), position, tuple(notes), skipped)


def on_exit_fill(
    position: Position,
    step: int,
    levels: tuple[str, ...],
    price: float,
    amount: float,
    time: datetime,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
    allocations: tuple[tuple[str, float], ...] = (),
    slices: tuple[str, ...] = (),
) -> ExitDecision:
    """A resting exit `step` filled `amount` USD at `price` (a touch, partial included).

    `position` is the trade as the exchange left it: its slices already smaller by the fill
    (the order client takes the fill off them). `slices` names the slices the fill closed (the
    bot: from the order's plan); `allocations`, when given, also books them on the step (the
    research and tests: a step with allocations is a market order to `exit_orders.calls`, so
    the bot leaves them out: the fill already happened). The exit is taken at its first fill:
    its levels are used, a slice it left partly open keeps its remainder at this exit, and every
    open stop moves to the break-even that pays its fees.
    """
    side = position.side
    notes: list[str] = []
    base = position.base if position.base is not None else position.size + amount
    names = {label for label, _ in allocations} | set(slices)
    by_label = {s.label: s for s in position.slices}
    closing = tuple(c for c in position.closing if c[0] not in names) + tuple(
        (label, step, levels)
        for label in sorted(names)
        if label in by_label and by_label[label].size > EPSILON
    )
    after = replace(
        position,
        base=base,
        exited=position.exited + amount,
        used=position.used | set(levels),
        steps_taken=max(position.steps_taken, step),
        current=levels,
        closing=closing,
    )
    if reached_x5(set(levels)) and after.runner_target is None:
        after = replace(after, runner_target=after.beyond_x5)
    exit_step = ExitStep(
        step=step,
        levels=levels,
        price=price,
        size=amount,
        allocations=allocations,
        reason=(
            f"exit {step}: the price touched {_name(levels)}, the resting limit filled "
            f"{amount:g} USD at {price:g}"
        ),
    )
    after, moves = _to_break_even(after, price, settings, notes)
    return ExitDecision(time, side, (exit_step,), tuple(moves), after, tuple(notes))


def on_touch(
    position: Position,
    market: Market5m,
    price: float,
    time: datetime,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
    last: float | None = None,
) -> ExitDecision:
    """Research and tests: the price trades at `price`; every resting exit it reaches fills
    completely at its limit, nearest first (what the exchange does with `resting_exits`).

    `last`: the price when the exits were placed; an exit on its wrong side (`wrong_side`) is
    not placed (the guard, #262), so it does not fill."""
    side = position.side
    steps: list[ExitStep] = []
    moves: list[StopMove] = []
    notes: list[str] = []
    plan = resting_exits(position, market, settings)
    if last is not None:
        plan = tuple(o for o in plan if not wrong_side(side, o.price, last))
    for order in sorted(plan, key=lambda o: o.price if side == "long" else -o.price):
        if order.size <= EPSILON or not _at_or_beyond(side, price, order.price):
            continue
        filled = _reduce(position, order.allocations)
        d = on_exit_fill(
            filled, order.step, order.levels, order.price, order.size, time, settings,
            order.allocations,
        )  # fmt: skip
        position = d.position
        steps += d.steps
        moves += d.stop_moves
        notes += d.notes
    return ExitDecision(time, side, tuple(steps), tuple(moves), position, tuple(notes))


def wrong_side(side: Side, price: float, last: float) -> bool:
    """The guard (#262): an exit limit at `price` on the wrong side of the last price, one that
    would fill at once as a taker: a long's sell limit at or below it, a short's buy limit at or
    above it."""
    return not _beyond(side, price, last)


def _reduce(position: Position, allocations: Sequence[tuple[str, float]]) -> Position:
    taken = dict(allocations)
    slices = tuple(replace(s, size=s.size - taken.get(s.label, 0.0)) for s in position.slices)
    return replace(position, slices=slices)


def _level_prices(position: Position, market: Market5m) -> dict[str, float]:
    """X1-X3 where they exist, and X4: the latest known swing beyond the average entry."""
    found = levels(market)
    swings = market.swing_highs if position.side == "long" else market.swing_lows
    beyond = [p for p in swings if _beyond(position.side, p, position.average_entry)]
    if beyond:
        found[X4] = beyond[0]
    return found


def levels(market: Market5m) -> dict[str, float]:
    """X1-X3 where they exist (past the warm-up)."""
    found: dict[str, float] = {}
    for name, price in ((X1, market.ema9), (X2, market.sma20), (X3, market.vwap)):
        if price is not None:
            found[name] = price
    return found


def entry_edge(position: Position, settings: ExitSettings = DEFAULT_EXIT_SETTINGS) -> float | None:
    """The entry range's far edge on the target side (its top for a long), when the rule
    applies (#246); None: no filter."""
    if not settings.beyond_entry_range or position.entry_range is None:
        return None
    return _far(position.side, position.entry_range)


def _past_edge(
    position: Position, found: dict[str, float], settings: ExitSettings
) -> tuple[dict[str, float], dict[str, float]]:
    """The levels split by the entry range's far edge: (past it, not past it) (#246)."""
    edge = entry_edge(position, settings)
    if edge is None:
        return dict(found), {}
    past = {n: p for n, p in found.items() if _beyond(position.side, p, edge)}
    return past, {n: p for n, p in found.items() if n not in past}


def _is_exit(name: str, price: float, side: Side, market: Market5m) -> bool:
    """#262: X1-X3 only strictly on the target side of the 5-minute close (above it for a
    long); the other levels are not filtered here."""
    return name not in MERGEABLE or _beyond(side, price, market.close)


def _target_side(
    position: Position, market: Market5m, found: dict[str, float], settings: ExitSettings
) -> tuple[dict[str, float], dict[str, float]]:
    """The levels split by the 5-minute close: (exits, X1-X3 on the trend side) (#262)."""
    if not settings.trend_side:
        return dict(found), {}
    side = position.side
    kept = {n: p for n, p in found.items() if _is_exit(n, p, side, market)}
    return kept, {n: p for n, p in found.items() if n not in kept}


def skipped_levels(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> tuple[SkippedLevel, ...]:
    """The levels X1-X4 that would be targets (beyond the entry, unused) but are not past the
    entry range's far edge (#246), or lie on the trend side of the 5-minute close (#262), in the
    ladder's order: no exit rests there. A level both filters skip is journaled for #246."""
    if position.size <= EPSILON:
        return ()
    past, inside = _past_edge(position, _level_prices(position, market), settings)
    _, trend = _target_side(position, market, past, settings)
    edge = entry_edge(position, settings)
    entry = position.average_entry
    out = [
        SkippedLevel((n,), inside[n], edge)
        for n in inside
        if edge is not None and n not in position.used and _beyond(position.side, inside[n], entry)
    ]
    out += [
        SkippedLevel((n,), trend[n], market.close, TREND_SIDE_REASON)
        for n in trend
        if n not in position.used and _beyond(position.side, trend[n], entry)
    ]
    return tuple(sorted(out, key=lambda k: LADDER.index(k.levels[0])))


def targets(
    position: Position, market: Market5m, settings: ExitSettings = DEFAULT_EXIT_SETTINGS
) -> list[Target]:
    """The close's ladder targets, in the ladder's order: past the entry range's far edge (#246),
    on the target side of the close (#262), then merged, beyond the entry, unused."""
    side = position.side
    entry = position.average_entry
    found, _ = _past_edge(position, _level_prices(position, market), settings)
    found, _ = _target_side(position, market, found, settings)
    groups = _merge({n: p for n, p in found.items() if n in MERGEABLE}, market.atr, settings)
    groups += [(n,) for n in found if n not in MERGEABLE]
    out = []
    for group in sorted(groups, key=lambda g: LADDER.index(g[0])):
        if any(n in position.used for n in group):
            continue
        prices = [found[n] for n in group]
        price = min(prices) if side == "long" else max(prices)  # the first one price meets
        if _beyond(side, price, entry):
            out.append(Target(group, price))
    return out


def _merge(
    found: dict[str, float], atr_value: float | None, settings: ExitSettings
) -> list[tuple[str, ...]]:
    """EMA 9, SMA 20 and VWAP within `merge_atr` * ATR of the next one form one group."""
    if not found:
        return []
    ordered = sorted(found, key=lambda n: found[n])
    if atr_value is None:  # ATR still warming up: nothing to measure "close" with
        return [(n,) for n in ordered]
    limit = settings.merge_atr * atr_value
    groups: list[list[str]] = [[ordered[0]]]
    for name in ordered[1:]:
        if found[name] - found[groups[-1][-1]] <= limit + EPSILON:
            groups[-1].append(name)
        else:
            groups.append([name])
    return [tuple(sorted(g, key=LADDER.index)) for g in groups]


def _runner(position: Position, market: Market5m, settings: ExitSettings) -> ExitDecision:
    """After X5: the runner's target sells the rest; otherwise its stop trails."""
    side = position.side
    notes: list[str] = []
    target = position.runner_target
    if target is not None:
        near = _near(side, target)
        if _at_or_beyond(side, market.close, near):
            reason = f"5-minute close {market.close:g} reached the next wall range {target}"
            position, step = _close(position, position.open_slices, (RUNNER,), near, reason)
            return ExitDecision(market.time, side, (step,), (), position, ())
    else:
        notes.append("no wall range after X5's: the runner rides its trail")
    impulsive = last_impulsive(market.candles, market.atrs, side, settings.impulse)
    if impulsive is None:
        notes.append("no impulsive candle: the runner's stop stays")
        return ExitDecision(market.time, side, (), (), position, tuple(notes))
    reason = f"runner trail: open of the impulsive candle of {impulsive.start:%H:%M}"
    position, moves = _move_stops(
        position, [s.label for s in position.slices], impulsive.open, market.close, reason, notes
    )
    return ExitDecision(market.time, side, (), tuple(moves), position, tuple(notes))


def is_impulsive(
    candles: Sequence[Candle],
    atrs: Sequence[float | None],
    i: int,
    side: Side,
    rule: ImpulseRule = DEFAULT_IMPULSE,
) -> bool:
    """`ImpulseRule` for candle `i`: in the trade's direction, a big body, a volume that confirms.

    The ATR and the volume average are those BEFORE the candle, so a huge candle does not raise
    its own bar. Too few candles before it to measure either: not impulsive.
    """
    if i < rule.volume_lookback or i < 1:
        return False
    candle = candles[i]
    body = candle.close - candle.open if side == "long" else candle.open - candle.close
    bar = atrs[i - 1]
    if body <= 0 or bar is None or body < rule.body_atr * bar:
        return False
    before = candles[i - rule.volume_lookback : i]
    average = sum(c.volume for c in before) / rule.volume_lookback
    return candle.volume >= rule.volume_multiple * average and candle.volume > 0


def last_impulsive(
    candles: Sequence[Candle],
    atrs: Sequence[float | None],
    side: Side,
    rule: ImpulseRule = DEFAULT_IMPULSE,
) -> Candle | None:
    """The latest impulsive candle, or None."""
    for i in range(len(candles) - 1, -1, -1):
        if is_impulsive(candles, atrs, i, side, rule):
            return candles[i]
    return None


# --- the 30-second exception: X5 ------------------------------------------------------------


def x5_range(
    ranges: Sequence[tuple[float, float]],
    side: Side,
    price: float,
    trade_range: tuple[float, float] | None = None,
) -> tuple[float, float] | None:
    """The next wall range: the nearest on the trade's side whose far edge price has not passed,
    beyond the trade's own range when it is given (#164): above its top for a long, below its
    bottom for a short."""
    if trade_range is not None:
        ranges = [
            r
            for r in ranges
            if (r[0] > trade_range[1] if side == "long" else r[1] < trade_range[0])
        ]
    if side == "long":
        ahead = sorted(r for r in ranges if r[1] >= price)
        return ahead[0] if ahead else None
    ahead = sorted((r for r in ranges if r[0] <= price), key=lambda r: r[1], reverse=True)
    return ahead[0] if ahead else None


def runner_range(
    ranges: Sequence[tuple[float, float]], side: Side, x5: tuple[float, float]
) -> tuple[float, float] | None:
    """The wall range after X5's on the trade's side: the runner's target."""
    if side == "long":
        after = sorted(r for r in ranges if r[0] > x5[1])
        return after[0] if after else None
    after = sorted((r for r in ranges if r[1] < x5[0]), key=lambda r: r[1], reverse=True)
    return after[0] if after else None


def x5_signal(candles_30s: Sequence[Candle], x5: tuple[float, float], side: Side) -> float | None:
    """The 30-second exit signal inside X5's range, or None; the price it fills at.

    A long's sell signal mirrors the entries' sell (PRD §3): a 30-second candle closed higher
    than the one before, inside the range, and the latest candle traded below its low (where
    the sell-stop at that low fills). A short mirrors it.
    """
    if len(candles_30s) < 3:
        return None
    before, setup, last = candles_30s[-3:]
    if any(c.interval != THIRTY_SECONDS for c in (before, setup, last)):
        raise ValueError("expected 30-second candles")
    if not x5[0] <= setup.close <= x5[1]:
        return None
    if side == "long" and setup.close > before.close and last.low < setup.low:
        return setup.low
    if side == "short" and setup.close < before.close and last.high > setup.high:
        return setup.high
    return None


def on_close_30s(
    position: Position,
    candles_30s: Sequence[Candle],
    ranges: Sequence[tuple[float, float]],
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
    trade_range: tuple[float, float] | None = None,
) -> ExitDecision:
    """X5 at a 30-second close: every open slice but the runner at market, and its target.

    `ranges` are the wall ranges on the trade's side (`wall_ranges`); `trade_range` is the range
    the trade was decided on (its build's), so X5 is a range beyond it (#164).
    """
    if not candles_30s:
        raise ValueError("no 30-second candle")
    side = position.side
    last = candles_30s[-1]
    nothing = ExitDecision(last.end, side, (), (), position, ())
    if position.size <= EPSILON or runner_phase(position, settings):
        return nothing
    x5 = x5_range(ranges, side, last.close, trade_range)
    if x5 is None or not _beyond(side, _near(side, x5), position.average_entry):
        return replace(nothing, notes=("no wall range ahead of the trade",))
    price = x5_signal(candles_30s, x5, side)
    if price is None:
        return nothing
    closing = _ordered(position)
    if has_runner(position, settings):
        closing = closing[:-1]  # the runner stays
    if not closing:
        return nothing
    reason = f"30-second signal inside the next wall range {x5}: the stop at {price:g} filled"
    position, step = _close(position, closing, (X5,), price, reason)
    position = replace(position, runner_target=runner_range(ranges, side, x5))
    notes: list[str] = []
    position, moves = _to_break_even(position, last.close, settings, notes)
    return ExitDecision(last.end, side, (step,), tuple(moves), position, tuple(notes))


# --- the breakout add ----------------------------------------------------------------------


def breakout_add(
    position: Position,
    candle: Candle,
    range_low: float,
    range_high: float,
    settings: ExitSettings = DEFAULT_EXIT_SETTINGS,
) -> BreakoutAdd | None:
    """§6 (#210): a 1-slice trade's 30-second close outside its wall range in its favour (above
    the top for a long, below the bottom for a short) adds one slice: a stop entry at that close,
    its stop at that candle's low (high for a short). Once per trade, before any exit.

    Off since PRD v3.35 (2026-12-27, `ExitSettings.breakout_add`): always None, so the bot adds
    no slice and its build goes on; the replay can switch it back on."""
    if not settings.breakout_add:
        return None
    if position.added or position.steps_taken > 0 or position.closing:
        return None
    if len(position.entered) != 1 or len(position.open_slices) != 1:
        return None
    side = position.side
    tick = position.instrument.tick_size
    close = candle.close
    if side == "long":
        if close <= range_high + EPSILON:
            return None
        stop = math.floor(min(candle.low, close - tick) / tick + EPSILON) * tick
        edge = f"above the range top {range_high:g}"
        what = "low"
    else:
        if close >= range_low - EPSILON:
            return None
        stop = math.ceil(max(candle.high, close + tick) / tick - EPSILON) * tick
        edge = f"below the range bottom {range_low:g}"
        what = "high"
    reason = (
        f"breakout add: the 30 s close {close:g} is {edge} in the trade's favour; one more "
        f"slice at that close, its stop at the candle's {what} {stop:g}"
    )
    return BreakoutAdd(close, stop, reason)


# --- slices and stops ----------------------------------------------------------------------


def _close(
    position: Position,
    slices: Sequence[Slice],
    names: tuple[str, ...],
    price: float,
    reason: str,
) -> tuple[Position, ExitStep]:
    """Close these slices whole, at once: one exit each, numbered after the last one taken."""
    allocations = tuple((s.label, s.size) for s in slices if s.size > EPSILON)
    size = sum(usd for _, usd in allocations)
    step = position.steps_taken + max(len(allocations), 1)
    position = _reduce(position, allocations)
    first = step - len(allocations) + 1
    which = f"exit {step}" if len(allocations) <= 1 else f"exits {first}-{step}"
    taken = ExitStep(step, names, price, size, allocations, f"{which}: {reason}")
    after = replace(
        position,
        steps_taken=step,
        base=position.base if position.base is not None else position.size + size,
        exited=position.exited + size,
        used=position.used | set(names),
        current=names,
        closing=tuple(c for c in position.closing if c[0] not in dict(allocations)),
    )
    return after, taken


def _risk_per_usd(position: Position, s: Slice) -> float:
    """How far the slice's stop sits on the losing side of break-even (0 at or past it)."""
    gap = position.break_even - s.stop if position.side == "long" else s.stop - position.break_even
    return max(gap, 0.0)


def _to_break_even(
    position: Position, close: float, settings: ExitSettings, notes: list[str]
) -> tuple[Position, list[StopMove]]:
    """§4 (2026-12-20): every open stop to the break-even that pays its fees."""
    moving = tuple(s for s in position.slices if s.label not in position.own_stops)
    if sum(s.size for s in moving) <= EPSILON:
        return position, []  # nothing open, or only re-entered slices: they keep their own stops
    stop = break_even_stop(replace(position, slices=moving), settings)
    fee, profit = settings.taker_fee, settings.break_even_profit
    reason = (
        f"after the first exit: every stop to break-even that pays its fees, the open average "
        f"{_open_average(position, moving):.1f} + fees {2 * fee:.2%} + {profit:.2%}"
        if position.side == "long"
        else f"after the first exit: every stop to break-even that pays its fees, the open "
        f"average {_open_average(position, moving):.1f} - fees {2 * fee:.2%} - {profit:.2%}"
    )
    labels = [s.label for s in moving if s.size > EPSILON]
    return _move_stops(position, labels, stop, close, reason, notes)


def _open_average(position: Position, slices: tuple[Slice, ...]) -> float:
    return replace(position, slices=slices).open_average


def _move_stops(
    position: Position,
    labels: Sequence[str],
    price: float,
    close: float,
    reason: str,
    notes: list[str],
) -> tuple[Position, list[StopMove]]:
    """Move these slices' stops to `price`, only where that is better and still a valid stop."""
    side = position.side
    if not _beyond(side, close, price):
        notes.append(f"stop {price:g} not moved: it is not on the safe side of the close {close:g}")
        return position, []
    moves = []
    slices = list(position.slices)
    for i, s in enumerate(slices):
        if s.label not in labels or s.size <= EPSILON:
            continue
        if not _beyond(side, price, s.stop):
            continue  # already there or better: never against the trade
        moves.append(StopMove(s.label, s.stop, price, reason))
        slices[i] = replace(s, stop=price)
    return replace(position, slices=tuple(slices)), moves


def _beyond(side: Side, a: float, b: float) -> bool:
    """`a` is strictly in the trade's favour of `b` (above for a long)."""
    return a > b + EPSILON if side == "long" else a < b - EPSILON


def _at_or_beyond(side: Side, a: float, b: float) -> bool:
    return a >= b - EPSILON if side == "long" else a <= b + EPSILON


def _name(levels: Sequence[str]) -> str:
    return "+".join(levels)


# --- the journal ----------------------------------------------------------------------------


def journal_lines(decision: ExitDecision, asset: str | None = None) -> list[str]:
    """One JSON line per exit, per stop move and per skipped level (PRD E4: everything
    journaled).

    `event` is "exit", "stop" or "exit skipped" (a level inside the entry range, #246, its
    `reason` "inside the entry range"); times are ISO 8601 UTC. A decision with none writes
    nothing.
    """
    lines = []
    for step in decision.steps:
        record: dict[str, Any] = {
            "time": decision.time,
            "asset": asset,
            "event": "exit",
            "side": decision.side,
            **asdict(step),
            "remaining": decision.position.size,
        }
        lines.append(_dumps(record))
    for move in decision.stop_moves:
        record = {
            "time": decision.time,
            "asset": asset,
            "event": "stop",
            "side": decision.side,
            **asdict(move),
        }
        lines.append(_dumps(record))
    for skipped in decision.skipped:
        record = {
            "time": decision.time,
            "asset": asset,
            "event": EXIT_SKIPPED,
            "side": decision.side,
            **asdict(skipped),
        }
        lines.append(_dumps(record))
    return lines


def _dumps(record: dict[str, Any]) -> str:
    return json.dumps(record, default=_json_default, separators=(",", ":"))


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"cannot journal {type(value).__name__}")
