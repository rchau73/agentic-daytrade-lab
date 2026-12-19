"""The playbook's 5-minute decision (PRD §9 E4 §2, tier 2): look to buy, look to sell or nothing.

PRD v3.15, E4 §2, "Decision (5-minute candle close)", quoted:

    - **Positive gamma**, a 5-minute close inside the put range → **look to buy**.
    - **Positive gamma**, a close inside the call range → **look to sell**.
    - **A rejection counts too** (decided 2026-12-18): a 5-minute candle whose high reached the
      call range and that closed below it → **look to sell**; a candle whose low reached the put
      range and that closed above it → **look to buy** (the gamma rules below still apply). The
      journal records which rule fired.
    - **Negative gamma:** price tends to break through the put wall to the next level, so there
      are **no buys at the put range for now** (decided). Sells keep the normal rules.
    - **Later, confluence:** [...] a buy in negative gamma may be allowed when [...] the measured
      probability supports it. That is a playbook change the owner approves, based on M10's
      evidence.
    - **Higher timeframes weigh the decision (E5 M11, a hypothesis to prove):** the 15-minute and
      1-hour swing highs and lows and SMA 20 [...]
      - Until M11 has evidence, the bot only records these levels and the volume with every
        decision; it changes nothing (decided 2026-12-17).

**Every ranked wall is traded** (#164, PRD v3.21 E4 §1, decision 2026-12-19-trade-all-three-walls):
the three walls on each side (ranked by gamma exposure, #104) each have a range, and the rule
below uses the one the close selects:

- the ranges the 5-minute close is inside; if none, the ranges the candle rejected at the edge of;
- of those, on each side, the range whose wall is nearer the close (overlapping ranges), the
  stronger rank on a tie.

The reasons name the wall and its rank: "close inside Call 2 (47,000), positive gamma". A row
written before #84 has only its main walls: they are rank 1. The walls row known at the close
decides, as before; the trade keeps the range it was decided on (`entries.Build`), even when the
ranks change while it is open.

The rules as implemented (the selected range on each side; a range includes its two edges):

| Regime   | Close inside the put range         | Close inside the call range        |
|----------|------------------------------------|------------------------------------|
| positive | look to buy                        | look to sell                       |
| negative | nothing: no buys at the put range  | look to sell                       |
| neutral  | look to buy (as positive)          | look to sell (as positive)         |

Neutral gamma follows the positive rules (owner's decision on PR #92, 2026-12-18).

Two rules fire a decision (#122, decision 2026-12-18-wall-rejection-and-late-book), and the
journal's `rule` says which one:

- **close inside**: the 5-minute close is inside the range. It is checked first, and keeps its
  reasons, the wall named ("close inside Call 1 (47,500), positive gamma").
- **rejection**: the candle reached the range and closed outside it, on the side it came from.
  At the call range: high >= the range's bottom and close < the range's bottom. At the put
  range: low <= the range's top and close > the range's top. Its reasons read "rejected at
  Call 1 (47,500), positive gamma". The gamma rules are the same: no buys in negative gamma.

When the rejected range overlaps a range of the other side, a rejection is nothing (owner: do
nothing), and so is a candle rejected at a put and a call range at once.

Anything else is "nothing", with its reason: no walls yet, inside a put and a call range at once
(owner: do nothing), between the wall ranges, outside every range (above or below all of them).
Between the ranges no new trade opens; a re-entry of slices already exited is the entries
story's rule, not this decision's (owner, 2026-12-18). "Do nothing is the default" (PRD §2,
principle 1).

**Trend continuation** (#143, `continuation.py`) is applied after this decision by the caller:
a confirmed continuation turns the side (rule "trend continuation"), its pullback is the entry
(rule "continuation pullback"), and while it stands the opposite look-to decision is not taken.

Recorded only, never used by the rule: the 15-minute and 1-hour swings and SMA 20 with their
distance to the close, and the volume (decided 2026-12-17).

Pure: no clock, no I/O. The caller passes `now`, so a backtest replays the decision exactly
(E2). Writing the journal is `trading/journal.py`'s job.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, known_swings
from agentic_daytrade_lab.data.walls import RankedWall, WallRow

FIVE_MINUTES = timedelta(minutes=5)
HIGHER_TIMEFRAMES = {timedelta(minutes=15): "15m", timedelta(hours=1): "1h"}
"""The timeframes whose levels are recorded with each decision (E4 §2, M11)."""


class Action(StrEnum):
    LOOK_TO_BUY = "look to buy"
    LOOK_TO_SELL = "look to sell"
    NOTHING = "nothing"


class Rule(StrEnum):
    """Which rule fired a look-to decision (#122): the journal records it."""

    CLOSE_INSIDE = "close inside"
    REJECTION = "rejection"
    CONTINUATION = "trend continuation"
    """#143: a confirmed trend continuation turns the side (`continuation.apply`)."""
    PULLBACK = "continuation pullback"
    """#143: the continuation's pullback to an average: its entry (`continuation.start_build`)."""


# The reasons, in plain words: the journal and the monitor show them as they are. `{wall}` is
# the selected wall and its rank, "Call 2 (47,000)" (#164): `reason(template, wall)` fills it.
BUY_POSITIVE = "close inside {wall}, positive gamma"
SELL_POSITIVE = "close inside {wall}, positive gamma"
SELL_NEGATIVE = "close inside {wall}, negative gamma"
NO_BUYS_NEGATIVE = "negative gamma: no buys at {wall}"
BUY_NEUTRAL = "close inside {wall}, neutral gamma (follows the positive rules)"
SELL_NEUTRAL = "close inside {wall}, neutral gamma (follows the positive rules)"
NO_WALLS = "no walls yet"
BOTH_RANGES = "close inside both a put and a call range"
BETWEEN = "close between the wall ranges"
OUTSIDE = "close outside every wall range"
# A rejection (#122): the candle reached the range and closed outside it, on its own side.
SELL_REJECTED_POSITIVE = "rejected at {wall}, positive gamma"
SELL_REJECTED_NEGATIVE = "rejected at {wall}, negative gamma"
SELL_REJECTED_NEUTRAL = "rejected at {wall}, neutral gamma (follows the positive rules)"
BUY_REJECTED_POSITIVE = "rejected at {wall}, positive gamma"
BUY_REJECTED_NEUTRAL = "rejected at {wall}, neutral gamma (follows the positive rules)"
NO_BUYS_NEGATIVE_REJECTED = "negative gamma: no buys at {wall} (rejected at its edge)"
OVERLAPPING = "{wall} overlaps a range of the other side: a rejection is nothing"
REJECTED_AT_BOTH = "rejected at both a put and a call range"

WallSide = Literal["call", "put"]


@dataclass(frozen=True)
class SelectedWall:
    """The ranked wall whose range a decision used (#164), and how the close selected it."""

    side: WallSide
    rank: int
    strike: float
    low: float
    high: float

    @property
    def bounds(self) -> tuple[float, float]:
        return (self.low, self.high)

    @property
    def name(self) -> str:
        """ "Call 2 (47,000)": the side, the rank and the strike, as the monitor labels it."""
        return f"{self.side.capitalize()} {self.rank} ({self.strike:,.0f})"


def reason(template: str, wall: SelectedWall) -> str:
    """A reason with its wall named: "close inside Call 2 (47,000), positive gamma"."""
    return template.format(wall=wall.name)


def ranked_walls(walls: WallRow | None, side: WallSide) -> list[SelectedWall]:
    """Every ranked wall of a side with its range (ranks 1-3, #84, #104), strongest first.

    A row written before #84 has only its main wall: it is rank 1. None: no walls.
    """
    if walls is None:
        return []
    ranked = walls.call_walls if side == "call" else walls.put_walls
    if ranked:
        ordered = sorted(ranked, key=lambda w: w.rank)
        return [SelectedWall(side, w.rank, w.strike, w.low, w.high) for w in ordered]
    main, low, high = (
        (walls.call_wall, walls.call_low, walls.call_high)
        if side == "call"
        else (walls.put_wall, walls.put_low, walls.put_high)
    )
    if main is None or low is None or high is None:
        return []
    return [SelectedWall(side, 1, main, low, high)]


def nearest(candidates: Sequence[SelectedWall], price: float) -> SelectedWall | None:
    """The wall nearer `price` (ranges that overlap: the nearer wall wins), the stronger rank on
    a tie; None when there is no candidate."""
    if not candidates:
        return None
    return min(candidates, key=lambda w: (abs(w.strike - price), w.rank))


@dataclass(frozen=True)
class TimeframeLevels:
    """One higher timeframe's levels at the decision: the latest known swings, SMA 20, volume."""

    timeframe: str  # "15m" or "1h"
    swing_high: float | None
    swing_low: float | None
    sma20: float | None
    volume: float | None  # the last closed candle's volume on this timeframe


@dataclass(frozen=True)
class RecordedLevel:
    """A higher-timeframe level as journaled: the level and `close - level` (M11's input)."""

    timeframe: str
    name: str  # "swing_high", "swing_low" or "sma20"
    price: float
    distance: float  # positive when the close is above the level


@dataclass(frozen=True)
class Snapshot:
    """What the decision saw. Everything research needs to replay or study it (E2, M11)."""

    candle_start: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    buy_volume: float
    sell_volume: float
    walls_time: datetime | None
    spot: float | None
    regime: str | None
    flip: float | None
    # The range the rule uses on each side (#164): the one the close selected, else rank 1.
    put_range: tuple[float, float] | None
    call_range: tuple[float, float] | None
    wall: SelectedWall | None = None
    """The ranked wall the decision used, named in its reason (#164); None when none was."""
    put_walls: list[RankedWall] = field(default_factory=list)  # ranks 1-3
    call_walls: list[RankedWall] = field(default_factory=list)
    higher_timeframes: list[TimeframeLevels] = field(default_factory=list)  # recorded only
    levels: list[RecordedLevel] = field(default_factory=list)  # recorded only
    continuation: dict[str, Any] | None = None
    """The trend-continuation check at this close, every condition with its value (#143)."""


@dataclass(frozen=True)
class Decision:
    time: datetime  # the 5-minute close: the candle's end
    asset: str | None
    action: Action
    reason: str
    snapshot: Snapshot
    rule: Rule | None = None  # the rule that fired a look-to decision; None for nothing


def decide(
    candle_5m: Candle,
    walls: WallRow | None,
    levels: Sequence[TimeframeLevels],
    now: datetime,
) -> Decision:
    """The playbook's decision at a 5-minute close (PRD E4 §2; the table in the module docstring).

    `walls` is the latest walls row known at `now` (its `regime` is the gamma regime), or None
    before the first one. Every ranked wall's range is traded (#164): the decision uses the one
    the close is inside, else the one the candle rejects at, the nearer wall when several do.
    `levels` are recorded with the decision and never change it.
    Raises ValueError for a candle that is not 5 minutes, a candle still forming, or walls from
    after `now`: deciding on those would look ahead (PRD §2, principle 3).
    """
    if candle_5m.interval != FIVE_MINUTES:
        raise ValueError(f"expected a 5-minute candle, got {candle_5m.interval}")
    if candle_5m.end > now:
        raise ValueError("the 5-minute candle has not closed yet")
    if walls is not None and walls.time > now:
        raise ValueError("the walls are from after now")
    close = candle_5m.close
    puts, calls = ranked_walls(walls, "put"), ranked_walls(walls, "call")
    put = nearest([w for w in puts if _inside(close, w.bounds)], close)
    call = nearest([w for w in calls if _inside(close, w.bounds)], close)
    action, why = _close_inside_rule(close, walls, put, call)
    rule = Rule.CLOSE_INSIDE if action is not Action.NOTHING else None
    used = None if why in (NO_WALLS, BOTH_RANGES) else (put or call)
    if why in (BETWEEN, OUTSIDE):  # the close is in no range: a rejection may still count
        put, call = _rejected(candle_5m, puts, calls)
        action, why, used = _rejection_rule(walls, puts, calls, put, call, (action, why))
        rule = Rule.REJECTION if action is not Action.NOTHING else None
    return Decision(
        time=candle_5m.end,
        asset=walls.asset if walls is not None else None,
        action=action,
        reason=why,
        snapshot=_snapshot(candle_5m, walls, levels, put, call, used),
        rule=rule,
    )


def _rejected(
    candle: Candle, puts: Sequence[SelectedWall], calls: Sequence[SelectedWall]
) -> tuple[SelectedWall | None, SelectedWall | None]:
    """The ranges the candle reached and closed outside of, on its own side (#122), nearest."""
    at_put = [w for w in puts if candle.low <= w.high and candle.close > w.high]
    at_call = [w for w in calls if candle.high >= w.low and candle.close < w.low]
    return nearest(at_put, candle.close), nearest(at_call, candle.close)


def _rejection_rule(
    walls: WallRow | None,
    puts: Sequence[SelectedWall],
    calls: Sequence[SelectedWall],
    at_put: SelectedWall | None,
    at_call: SelectedWall | None,
    otherwise: tuple[Action, str],
) -> tuple[Action, str, SelectedWall | None]:
    """The candle reached a range and closed outside it on its own side (#122). `otherwise` is
    the close-inside rule's "nothing", kept when there is no rejection."""
    if walls is None or walls.regime is None or not puts or not calls:
        return (*otherwise, None)
    if at_put is None and at_call is None:
        return (*otherwise, None)
    if at_put is not None and at_call is not None:
        return Action.NOTHING, REJECTED_AT_BOTH, None
    if at_put is not None and any(_overlap(at_put.bounds, w.bounds) for w in calls):
        return Action.NOTHING, reason(OVERLAPPING, at_put), at_put
    if at_call is not None and any(_overlap(at_call.bounds, w.bounds) for w in puts):
        return Action.NOTHING, reason(OVERLAPPING, at_call), at_call
    regime = walls.regime
    if at_put is not None:
        if regime == POSITIVE:
            return Action.LOOK_TO_BUY, reason(BUY_REJECTED_POSITIVE, at_put), at_put
        if regime == NEGATIVE:
            return Action.NOTHING, reason(NO_BUYS_NEGATIVE_REJECTED, at_put), at_put
        if regime == NEUTRAL:
            return Action.LOOK_TO_BUY, reason(BUY_REJECTED_NEUTRAL, at_put), at_put
        return Action.NOTHING, _unknown(regime), at_put
    assert at_call is not None
    if regime == POSITIVE:
        return Action.LOOK_TO_SELL, reason(SELL_REJECTED_POSITIVE, at_call), at_call
    if regime == NEGATIVE:
        return Action.LOOK_TO_SELL, reason(SELL_REJECTED_NEGATIVE, at_call), at_call
    if regime == NEUTRAL:
        return Action.LOOK_TO_SELL, reason(SELL_REJECTED_NEUTRAL, at_call), at_call
    return Action.NOTHING, _unknown(regime), at_call


def _close_inside_rule(
    close: float, walls: WallRow | None, put: SelectedWall | None, call: SelectedWall | None
) -> tuple[Action, str]:
    puts, calls = ranked_walls(walls, "put"), ranked_walls(walls, "call")
    if walls is None or walls.regime is None or not puts or not calls:
        return Action.NOTHING, NO_WALLS
    regime = walls.regime
    if put is not None and call is not None:
        return Action.NOTHING, BOTH_RANGES
    if put is not None:
        if regime == POSITIVE:
            return Action.LOOK_TO_BUY, reason(BUY_POSITIVE, put)
        if regime == NEGATIVE:
            return Action.NOTHING, reason(NO_BUYS_NEGATIVE, put)
        if regime == NEUTRAL:
            return Action.LOOK_TO_BUY, reason(BUY_NEUTRAL, put)
        return Action.NOTHING, _unknown(regime)
    if call is not None:
        if regime == POSITIVE:
            return Action.LOOK_TO_SELL, reason(SELL_POSITIVE, call)
        if regime == NEGATIVE:
            return Action.LOOK_TO_SELL, reason(SELL_NEGATIVE, call)
        if regime == NEUTRAL:
            return Action.LOOK_TO_SELL, reason(SELL_NEUTRAL, call)
        return Action.NOTHING, _unknown(regime)
    every = [w.bounds for w in (*puts, *calls)]
    if close < min(low for low, _ in every) or close > max(high for _, high in every):
        return Action.NOTHING, OUTSIDE
    return Action.NOTHING, BETWEEN


def _unknown(regime: str) -> str:
    """A regime the playbook does not know is named as it is."""
    return f"unknown gamma regime {regime!r}"


def _inside(price: float, bounds: tuple[float, float]) -> bool:
    """Inside a wall range, its two edges included (a close on the edge is in the range)."""
    low, high = bounds
    return low <= price <= high


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """The two ranges share at least one price (edges included)."""
    return a[0] <= b[1] and b[0] <= a[1]


def _side_range(
    walls: WallRow | None, side: WallSide, selected: SelectedWall | None
) -> tuple[float, float] | None:
    """The range the rule uses on a side: the selected one, else rank 1 (the strongest)."""
    if selected is not None:
        return selected.bounds
    ranked = ranked_walls(walls, side)
    return ranked[0].bounds if ranked else None


def _snapshot(
    candle: Candle,
    walls: WallRow | None,
    levels: Sequence[TimeframeLevels],
    put: SelectedWall | None,
    call: SelectedWall | None,
    used: SelectedWall | None,
) -> Snapshot:
    return Snapshot(
        candle_start=candle.start,
        open=candle.open,
        high=candle.high,
        low=candle.low,
        close=candle.close,
        volume=candle.volume,
        buy_volume=candle.buy_volume,
        sell_volume=candle.sell_volume,
        walls_time=walls.time if walls is not None else None,
        spot=walls.spot if walls is not None else None,
        regime=walls.regime if walls is not None else None,
        flip=walls.flip if walls is not None else None,
        put_range=_side_range(walls, "put", put),
        call_range=_side_range(walls, "call", call),
        wall=used,
        put_walls=list(walls.put_walls) if walls is not None else [],
        call_walls=list(walls.call_walls) if walls is not None else [],
        higher_timeframes=list(levels),
        levels=_recorded_levels(candle.close, levels),
    )


def _recorded_levels(close: float, levels: Sequence[TimeframeLevels]) -> list[RecordedLevel]:
    out = []
    for tf in levels:
        for name, price in (
            ("swing_high", tf.swing_high),
            ("swing_low", tf.swing_low),
            ("sma20", tf.sma20),
        ):
            if price is not None:
                out.append(RecordedLevel(tf.timeframe, name, price, close - price))
    return out


def higher_timeframe_levels(
    sets: Mapping[timedelta, IndicatorSet], now: datetime
) -> list[TimeframeLevels]:
    """The 15-minute and 1-hour levels a decision at `now` may know, from `by_timeframe`'s sets.

    Only candles closed by `now` and swings confirmed by `now` count, so nothing looks ahead.
    A timeframe with no closed candle yet gives a row of Nones (still journaled).
    """
    out = []
    for interval, label in HIGHER_TIMEFRAMES.items():
        ind = sets.get(interval)
        closed = [i for i, c in enumerate(ind.candles) if c.end <= now] if ind else []
        if ind is None or not closed:
            out.append(TimeframeLevels(label, None, None, None, None))
            continue
        last = closed[-1]
        seen = known_swings(ind.swings, now)
        highs = [s.price for s in seen if s.kind == SwingKind.HIGH]
        lows = [s.price for s in seen if s.kind == SwingKind.LOW]
        out.append(
            TimeframeLevels(
                timeframe=label,
                swing_high=highs[-1] if highs else None,
                swing_low=lows[-1] if lows else None,
                sma20=ind.sma20[last],
                volume=ind.candles[last].volume,
            )
        )
    return out


def journal_line(decision: Decision) -> str:
    """One JSON line for the journal: time, asset, decision, reason, rule and the snapshot.

    `rule` is the rule that fired a look-to decision, "close inside" or "rejection" (#122),
    "trend continuation" or "continuation pullback" (#143); null for nothing.

    Times are ISO 8601 UTC strings; a missing value is null. No trailing newline.
    """
    record: dict[str, Any] = {
        "time": decision.time,
        "asset": decision.asset,
        "decision": decision.action.value,
        "reason": decision.reason,
        "rule": decision.rule.value if decision.rule is not None else None,
        "snapshot": asdict(decision.snapshot),
    }
    return json.dumps(record, default=_json_default, separators=(",", ":"))


def _json_default(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    raise TypeError(f"cannot journal {type(value).__name__}")
