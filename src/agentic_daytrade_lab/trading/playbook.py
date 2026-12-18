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

The rules as implemented (the main walls, rank 1; a range includes its two edges):

| Regime   | Close inside the put range         | Close inside the call range        |
|----------|------------------------------------|------------------------------------|
| positive | look to buy                        | look to sell                       |
| negative | nothing: no buys at the put range  | look to sell                       |
| neutral  | look to buy (as positive)          | look to sell (as positive)         |

Neutral gamma follows the positive rules (owner's decision on PR #92, 2026-12-18).

Two rules fire a decision (#122, decision 2026-12-18-wall-rejection-and-late-book), and the
journal's `rule` says which one:

- **close inside**: the 5-minute close is inside the range. It is checked first, and keeps its
  reasons ("close inside the call range, positive gamma").
- **rejection**: the candle reached the range and closed outside it, on the side it came from.
  At the call range: high >= the range's bottom and close < the range's bottom. At the put
  range: low <= the range's top and close > the range's top. Its reasons read "rejected at the
  call range, positive gamma". The gamma rules are the same: no buys in negative gamma.

When the put and call ranges overlap, a rejection is nothing (owner: do nothing), and so is a
candle rejected at both ranges at once.

Anything else is "nothing", with its reason: no walls yet, inside both ranges at once (owner:
do nothing), between the walls, outside every range. Between the walls no new trade opens; a
re-entry of slices already exited is the entries story's rule, not this decision's (owner,
2026-12-18). "Do nothing is the default" (PRD §2, principle 1).

**Trend continuation** (#143, `continuation.py`) is applied after this decision by the caller:
a confirmed continuation turns the side (rule "trend continuation"), its pullback is the entry
(rule "continuation pullback"), and while it stands the opposite look-to decision is not taken.

Recorded only, never used by the rule: the 2nd and 3rd walls a side (#84), the 15-minute and
1-hour swings and SMA 20 with their distance to the close, and the volume (decided 2026-12-17).

Pure: no clock, no I/O. The caller passes `now`, so a backtest replays the decision exactly
(E2). Writing the journal is `trading/journal.py`'s job.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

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


# The reasons, in plain words: the journal and the monitor show them as they are.
BUY_POSITIVE = "close inside the put range, positive gamma"
SELL_POSITIVE = "close inside the call range, positive gamma"
SELL_NEGATIVE = "close inside the call range, negative gamma"
NO_BUYS_NEGATIVE = "negative gamma: no buys at the put range"
BUY_NEUTRAL = "close inside the put range, neutral gamma (follows the positive rules)"
SELL_NEUTRAL = "close inside the call range, neutral gamma (follows the positive rules)"
NO_WALLS = "no walls yet"
BOTH_RANGES = "close inside both the put and the call range"
BETWEEN = "close between the put and the call range"
OUTSIDE = "close outside every wall range"
# A rejection (#122): the candle reached the range and closed outside it, on its own side.
REJECTED_AT_CALL_RANGE = "rejected at the call range"
REJECTED_AT_PUT_RANGE = "rejected at the put range"
SELL_REJECTED_POSITIVE = f"{REJECTED_AT_CALL_RANGE}, positive gamma"
SELL_REJECTED_NEGATIVE = f"{REJECTED_AT_CALL_RANGE}, negative gamma"
SELL_REJECTED_NEUTRAL = f"{REJECTED_AT_CALL_RANGE}, neutral gamma (follows the positive rules)"
BUY_REJECTED_POSITIVE = f"{REJECTED_AT_PUT_RANGE}, positive gamma"
BUY_REJECTED_NEUTRAL = f"{REJECTED_AT_PUT_RANGE}, neutral gamma (follows the positive rules)"
NO_BUYS_NEGATIVE_REJECTED = f"negative gamma: no buys at the put range ({REJECTED_AT_PUT_RANGE})"
OVERLAPPING = "the put and call ranges overlap: a rejection is nothing"
REJECTED_AT_BOTH = "rejected at both the put and the call range"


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
    put_range: tuple[float, float] | None  # rank 1: the range the rule uses
    call_range: tuple[float, float] | None
    put_walls: list[RankedWall] = field(default_factory=list)  # ranks 1-3, recorded only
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
    before the first one. `levels` are recorded with the decision and never change it.
    Raises ValueError for a candle that is not 5 minutes, a candle still forming, or walls from
    after `now`: deciding on those would look ahead (PRD §2, principle 3).
    """
    if candle_5m.interval != FIVE_MINUTES:
        raise ValueError(f"expected a 5-minute candle, got {candle_5m.interval}")
    if candle_5m.end > now:
        raise ValueError("the 5-minute candle has not closed yet")
    if walls is not None and walls.time > now:
        raise ValueError("the walls are from after now")
    action, reason = _close_inside_rule(candle_5m.close, walls)
    rule = Rule.CLOSE_INSIDE if action is not Action.NOTHING else None
    if reason in (BETWEEN, OUTSIDE):  # the close is in no range: a rejection may still count
        action, reason = _rejection_rule(candle_5m, walls, (action, reason))
        rule = Rule.REJECTION if action is not Action.NOTHING else None
    return Decision(
        time=candle_5m.end,
        asset=walls.asset if walls is not None else None,
        action=action,
        reason=reason,
        snapshot=_snapshot(candle_5m, walls, levels),
        rule=rule,
    )


def _rejection_rule(
    candle: Candle, walls: WallRow | None, otherwise: tuple[Action, str]
) -> tuple[Action, str]:
    """The candle reached a range and closed outside it on its own side (#122). `otherwise` is
    the close-inside rule's "nothing", kept when there is no rejection."""
    put_range = _put_range(walls)
    call_range = _call_range(walls)
    if walls is None or walls.regime is None or put_range is None or call_range is None:
        return otherwise
    at_call = candle.high >= call_range[0] and candle.close < call_range[0]
    at_put = candle.low <= put_range[1] and candle.close > put_range[1]
    if not (at_call or at_put):
        return otherwise
    if _overlap(put_range, call_range):
        return Action.NOTHING, OVERLAPPING
    if at_call and at_put:
        return Action.NOTHING, REJECTED_AT_BOTH
    regime = walls.regime
    if at_put:
        if regime == POSITIVE:
            return Action.LOOK_TO_BUY, BUY_REJECTED_POSITIVE
        if regime == NEGATIVE:
            return Action.NOTHING, NO_BUYS_NEGATIVE_REJECTED
        if regime == NEUTRAL:
            return Action.LOOK_TO_BUY, BUY_REJECTED_NEUTRAL
        return Action.NOTHING, _unknown(regime)
    if regime == POSITIVE:
        return Action.LOOK_TO_SELL, SELL_REJECTED_POSITIVE
    if regime == NEGATIVE:
        return Action.LOOK_TO_SELL, SELL_REJECTED_NEGATIVE
    if regime == NEUTRAL:
        return Action.LOOK_TO_SELL, SELL_REJECTED_NEUTRAL
    return Action.NOTHING, _unknown(regime)


def _close_inside_rule(close: float, walls: WallRow | None) -> tuple[Action, str]:
    put_range = _put_range(walls)
    call_range = _call_range(walls)
    if walls is None or walls.regime is None or put_range is None or call_range is None:
        return Action.NOTHING, NO_WALLS
    in_put = _inside(close, put_range)
    in_call = _inside(close, call_range)
    regime = walls.regime
    if in_put and in_call:
        return Action.NOTHING, BOTH_RANGES
    if in_put:
        if regime == POSITIVE:
            return Action.LOOK_TO_BUY, BUY_POSITIVE
        if regime == NEGATIVE:
            return Action.NOTHING, NO_BUYS_NEGATIVE
        if regime == NEUTRAL:
            return Action.LOOK_TO_BUY, BUY_NEUTRAL
        return Action.NOTHING, _unknown(regime)
    if in_call:
        if regime == POSITIVE:
            return Action.LOOK_TO_SELL, SELL_POSITIVE
        if regime == NEGATIVE:
            return Action.LOOK_TO_SELL, SELL_NEGATIVE
        if regime == NEUTRAL:
            return Action.LOOK_TO_SELL, SELL_NEUTRAL
        return Action.NOTHING, _unknown(regime)
    if _between(close, put_range, call_range):
        return Action.NOTHING, BETWEEN
    return Action.NOTHING, OUTSIDE


def _unknown(regime: str) -> str:
    """A regime the playbook does not know is named as it is."""
    return f"unknown gamma regime {regime!r}"


def _inside(price: float, bounds: tuple[float, float]) -> bool:
    """Inside a wall range, its two edges included (a close on the edge is in the range)."""
    low, high = bounds
    return low <= price <= high


def _between(price: float, put_range: tuple[float, float], call_range: tuple[float, float]) -> bool:
    """Strictly between the two ranges, whichever side each one is on."""
    lower, upper = sorted((put_range, call_range))
    return lower[1] < price < upper[0]


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """The two ranges share at least one price (edges included)."""
    return a[0] <= b[1] and b[0] <= a[1]


def _put_range(walls: WallRow | None) -> tuple[float, float] | None:
    if walls is None or walls.put_low is None or walls.put_high is None:
        return None
    return (walls.put_low, walls.put_high)


def _call_range(walls: WallRow | None) -> tuple[float, float] | None:
    if walls is None or walls.call_low is None or walls.call_high is None:
        return None
    return (walls.call_low, walls.call_high)


def _snapshot(candle: Candle, walls: WallRow | None, levels: Sequence[TimeframeLevels]) -> Snapshot:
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
        put_range=_put_range(walls),
        call_range=_call_range(walls),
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
