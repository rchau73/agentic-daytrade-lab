"""Direction shadows: walls near sigma, and Wyckoff phase A (E4 §2, PRD v3.48): pure.

Shadow only (tier 2, decision 2026-12-30, `docs/product/decisions/2026-12-30-sigma-and-phase-a-
shadows.md`): nothing here places or changes an order, and no live rule reads it. The live side
(the stores, the journal, the clock) is `direction_live.py`. No clock, no I/O.

**Recorded with every 5-minute decision** (`Reading.fields`, on the decision's journal line):
the distance from the decision's wall range to the day's nearest ±1 / ±2 sigma level
(`data/sigma.sigma_distance`: in range widths, 0 inside the range, and in bp from the range's
middle; which level) and the Wyckoff phase of the range episode (`data/wyckoff.py`). No sigma for
the day, or no wall range, is missing (`sigma_missing` says why), never a zero.

**Shadow "sigma defence"** (insight 3, `sigma_defence`): a close at a wall range (a look-to
decision, the negative-gamma refusal of a buy, or a look-to the standing trend continuation did
not take) whose range is within one range width of a ±1 or ±2 sigma level takes the wall's
defence: buy at a put range, sell at a call range, in either gamma regime and whatever the live
rules decided. Its results are split by the gamma regime and by the sigma band (under 0.5 width,
0.5-1 width).

**Shadow "phase A"** (insight 5, `phase_a`): the live decision (a look-to that opens a build:
close inside, rejection, or a continuation's pullback) taken only when the range is in phase A;
otherwise it stands aside.

**The trade** (`SimTrade`), both shadows: today's rules, simulated on the 30 s bars, never an
order.
- **Entries:** the live build (`entries.start_build`, or `continuation.start_build` for the live
  pullback) and `entries.on_close` at each 30 s close (the zone and its edge, the trade's swing
  stop, B ÷ 5 slices up to 5, C2's cap and `check_order` on the bot's account as it stands but
  with no live slice open), the flow gate read at each 30 s close. A working stop-limit fills in a
  later bar that trades through its trigger, at the trigger or the gapped open, unless that is
  past its limit (the slip): then it does not fill. The build ends at exit 1, at a stop, at 5
  slices, or at the next 5-minute close where the shadow does not decide the same side again.
- **Stops and exits:** the edge shadow's exchange (`first_exit_edge.EdgeShadow` with the live
  exit settings): the stops first a tick worse (taker), the resting exits X1-X4 and the wall ladder
  a tick through their limit (maker), the break-even that pays the fees after the first exit, X5's
  30 s exception and the runner (taker). A slice is checked from the bar after its fill.
- **Not played** (`NOT_PLAYED`): the gate between 30 s closes (the live bot reads it every
  second), the re-entries, the pullback slices, the breakout add, the flow exits and the
  constitution's close-alls.

**Shadow "sigma 2 touch"** (`sigma2_touch`, PRD v3.52, `docs/product/decisions/2027-01-01-sigma-2-
touch-shadow.md`): the 5-minute low (high) within `sigma2_touch_widths` range widths of -2 sigma
(+2 sigma), a low below it counting, and the decision's put (call) range within
`sigma2_wall_widths` widths of it: buy at the put range (sell at the call range), in either gamma
regime and whatever the live decision. No sigma, or no range, stands aside with its reason. Its
reason carries both distances in widths. Part 1: the pure rule only, not yet in `SETUPS`.

The result is net of every fee (`result_btc`, `result_r` on the final `shadow exit` line).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import Swing
from agentic_daytrade_lab.data.sigma import (
    DaySigma,
    SigmaDistance,
    SigmaRow,
    sigma_distance,
    sigma_name,
)
from agentic_daytrade_lab.data.wyckoff import A as PHASE_A_LABEL
from agentic_daytrade_lab.data.wyckoff import WyState
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.trading import entries, exits
from agentic_daytrade_lab.trading.continuation import REASON as CONTINUATION_REASON
from agentic_daytrade_lab.trading.entries import Build, Direction
from agentic_daytrade_lab.trading.playbook import NO_BUYS_NEGATIVE, Action, Decision, Rule

SIGMA_DEFENCE = "sigma defence"
PHASE_A = "phase A"
SIGMA2_TOUCH = "sigma 2 touch"
"""The setups' names in the journal (`setup`) and on the monitor."""
SETUPS = (SIGMA_DEFENCE, PHASE_A)
DTE1 = "1DTE walls"
"""The 1DTE walls' shadow (PRD v3.50, `dte1_live.py`): its own class and journal lines, not one
of `SETUPS` (the direction shadows' restart reads those only)."""
PREFIX = {SIGMA_DEFENCE: "SD-", PHASE_A: "PA-", DTE1: "1D-"}
"""A shadow trade's id: the prefix and its decision's trade number (`SD-5994751`)."""
NOT_PLAYED = (
    "the flow gate between 30 s closes",
    "re-entries",
    "pullback slices",
    "the breakout add",
    "flow exits",
    "the constitution's close-alls",
)
NO_SIGMA = "no sigma for the day"
NO_RANGE = "no wall range"
NO_BUYS_PREFIX = NO_BUYS_NEGATIVE.split("{wall}")[0]
EPSILON = fe.EPSILON

ENTER, GOES_ON, ASIDE, BUSY = "enter", "build goes on", "stand aside", "shadow trade open"
Verdict = Literal["enter", "build goes on", "stand aside", "shadow trade open"]


# --- what is recorded with each decision --------------------------------------------------------


@dataclass(frozen=True)
class Reading:
    """The decision's sigma distance and Wyckoff phase (None: not read)."""

    sigma: SigmaDistance | None
    sigma_missing: str | None
    phase: WyState | None

    def fields(self) -> dict[str, Any]:
        """The decision line's fields: missing stays null (never a zero)."""
        s, p = self.sigma, self.phase
        return {
            "sigma_level": None if s is None else s.name,
            "sigma_k": None if s is None else s.k,
            "sigma_price": None if s is None else round(s.level, 2),
            "sigma_widths": None if s is None else round(s.widths, 4),
            "sigma_bp": None if s is None else round(s.bp, 2),
            "sigma_band": None if s is None else s.band,
            "sigma_missing": self.sigma_missing,
            "wyckoff_phase": None if p is None else p.phase,
            "wyckoff_event": None if p is None else p.event,
            "wyckoff_age": None if p is None else p.age,
            "wyckoff_val": None if p is None or p.val is None else round(p.val, 2),
            "wyckoff_vah": None if p is None or p.vah is None else round(p.vah, 2),
        }


UNREAD = Reading(None, "not read", None)


def wall_range(decision: Decision) -> tuple[float, float] | None:
    """The range the decision used (`Snapshot.wall`), or None (between the ranges, no walls)."""
    wall = decision.snapshot.wall
    return None if wall is None else wall.bounds


# --- the two shadows' decisions -----------------------------------------------------------------


@dataclass(frozen=True)
class ShadowDecision:
    """One shadow's decision at a 5-minute close: its side (None: it stands aside) and why."""

    setup: str
    time: datetime
    side: Direction | None
    reason: str
    build: Build | None = None
    """The build its side opens (the live one when it is the same), when it can open one."""

    @property
    def number(self) -> int:
        return trade_number(self.time)


def trade_number(decision_time: datetime) -> int:
    """A decision's 5-minute index since 1970, as the bot numbers its trades."""
    return int(decision_time.timestamp()) // 300


def at_wall(decision: Decision) -> bool:
    """The close is at a wall range the study counts (`wall`): a look-to decision, the negative
    gamma's refusal of a buy, or a look-to the standing continuation did not take."""
    if decision.snapshot.wall is None:
        return False
    if decision.action is not Action.NOTHING:
        return True
    reason = decision.reason
    return reason.startswith(NO_BUYS_PREFIX) or (
        reason.startswith(CONTINUATION_REASON) and " stands at the " in reason
    )


def live_side(decision: Decision) -> Direction | None:
    if decision.action is Action.LOOK_TO_BUY:
        return "buy"
    if decision.action is Action.LOOK_TO_SELL:
        return "sell"
    return None


def sigma_defence(
    decision: Decision,
    reading: Reading,
    *,
    swings: Sequence[Swing],
    live_build: Build | None,
) -> ShadowDecision:
    """Insight 3: the wall's defence when its range is within one width of ±1 or ±2 sigma."""
    at = decision.time
    s = reading.sigma
    wall = decision.snapshot.wall
    if wall is None or not at_wall(decision):
        return ShadowDecision(SIGMA_DEFENCE, at, None, "not at a wall range")
    if s is None:
        return ShadowDecision(SIGMA_DEFENCE, at, None, reading.sigma_missing or NO_SIGMA)
    if not s.near:
        return ShadowDecision(
            SIGMA_DEFENCE, at, None, f"{s.name} is {s.widths:.2f} range widths away (not within 1)"
        )
    side: Direction = "buy" if wall.side == "put" else "sell"
    why = (
        f"{wall.name} within {s.widths:.2f} width of {s.name} {s.level:,.1f} ({s.band}): "
        f"the wall's defence, {side}"
    )
    if live_build is not None and live_build.direction == side:
        return ShadowDecision(SIGMA_DEFENCE, at, side, f"{why} (as the live decision)", live_build)
    action = Action.LOOK_TO_BUY if side == "buy" else Action.LOOK_TO_SELL
    low, high = wall.bounds
    rule = Rule.CLOSE_INSIDE if low <= decision.snapshot.close <= high else Rule.REJECTION
    try:
        build = entries.start_build(
            replace(decision, action=action, rule=rule), trade_number(at), swings=swings
        )
    except ValueError as error:
        return ShadowDecision(SIGMA_DEFENCE, at, None, f"{why}; no build: {error}")
    live = live_side(decision)
    against = "" if live is None else f" (the live decision: {decision.action.value})"
    return ShadowDecision(SIGMA_DEFENCE, at, side, f"{why}{against}", build)


def sigma2_touch(
    decision: Decision,
    candle: Candle,
    sigma: DaySigma | SigmaRow | None,
    settings: DefendedSettings,
) -> ShadowDecision:
    """The "sigma 2 touch": price reaches -2 sigma (+2 sigma) at a put (call) range.

    Why: on 2027-01-01 a 5-minute low came within 0.87 range widths of -2 sigma near Put 2 and
    price reverted, yet neither the live bot nor "sigma defence" bought. Measured as a shadow.

    A buy needs both: the candle's low at most `sigma2_touch_widths` range widths above -2 sigma
    (a low below it counts), and the decision's put range at most `sigma2_wall_widths` widths from
    -2 sigma. A sell mirrors it with the high, +2 sigma and a call range. Either gamma regime,
    whatever the live decision was. No sigma, or no range of that side, stands aside with the
    reason (never a zero). The result carries no build: the live part wires the entry.
    """
    at = decision.time
    wall = decision.snapshot.wall
    if sigma is None:
        return ShadowDecision(SIGMA2_TOUCH, at, None, NO_SIGMA)
    if wall is None:
        return ShadowDecision(SIGMA2_TOUCH, at, None, NO_RANGE)
    side: Direction = "buy" if wall.side == "put" else "sell"
    k = -2 if side == "buy" else 2
    level = sigma.levels[k]
    name = sigma_name(k).replace("-", "\u2212")
    found = sigma_distance({k: level}, wall.low, wall.high, decision.snapshot.close)
    if found is None:  # a range with no width: there is no distance to state
        return ShadowDecision(SIGMA2_TOUCH, at, None, f"{wall.name} has no usable range")
    # Widths from the level to the candle's low (high): negative once it went through the level.
    through = candle.low - level if side == "buy" else level - candle.high
    touch = through / (wall.high - wall.low)  # found is not None: the range has a width
    edge = "low" if side == "buy" else "high"
    seen = f"{edge} {max(touch, 0.0):.2f} widths from {name}, range {found.widths:.2f} widths"
    if touch > settings.sigma2_touch_widths:
        return ShadowDecision(
            SIGMA2_TOUCH,
            at,
            None,
            f"{seen}: the {edge} is not within {settings.sigma2_touch_widths:g} of {name}",
        )
    if found.widths > settings.sigma2_wall_widths:
        return ShadowDecision(
            SIGMA2_TOUCH,
            at,
            None,
            f"{seen}: the range is not within {settings.sigma2_wall_widths:g} of {name}",
        )
    return ShadowDecision(SIGMA2_TOUCH, at, side, f"{seen} at {wall.name}: look to {side}")


def phase_a(decision: Decision, reading: Reading, *, live_build: Build | None) -> ShadowDecision:
    """Insight 5: the live decision only when the range is in Wyckoff phase A."""
    at = decision.time
    side = live_side(decision)
    if side is None or live_build is None:
        why = (
            "the continuation's entry waits for its pullback"
            if decision.rule is Rule.CONTINUATION
            else "no live look-to decision"
        )
        return ShadowDecision(PHASE_A, at, None, why)
    phase = reading.phase
    if phase is None:
        return ShadowDecision(PHASE_A, at, None, "no Wyckoff phase read: stands aside")
    if phase.phase != PHASE_A_LABEL:
        return ShadowDecision(PHASE_A, at, None, f"phase {phase.phase}, not A: stands aside")
    return ShadowDecision(
        PHASE_A,
        at,
        side,
        f"phase A (closes into the episode: {phase.age}): the live decision, {side}",
        live_build,
    )


# --- the simulated trade ------------------------------------------------------------------------

Line = tuple[str, dict[str, Any]]
"""("entry", "update" or "exit", the line's fields): the live module writes them."""
ENTRY_LINE, UPDATE_LINE, EXIT_LINE = "entry", fe.UPDATE, fe.EXIT


def pending_fill(pending: entries.Slice, candle: Candle, direction: Direction) -> float | None:
    """A working stop-limit in a later bar: its fill price, or None. A buy-stop fills when the
    bar trades at or above its trigger, at the trigger or the open beyond it, unless that is past
    its limit (the slip, 10 points): then it is not filled (a sell mirrors it)."""
    if direction == "buy":
        if candle.high < pending.trigger - EPSILON:
            return None
        price = max(pending.trigger, candle.open)
        return price if price <= pending.limit + EPSILON else None
    if candle.low > pending.trigger + EPSILON:
        return None
    price = min(pending.trigger, candle.open)
    return price if price >= pending.limit - EPSILON else None


@dataclass
class SimTrade:
    """One shadow trade: its build (today's entries) and its position (today's exits)."""

    setup: str
    decision: ShadowDecision
    build: Build
    shadow: fe.EdgeShadow
    regime: str | None
    reading: Mapping[str, Any]
    live_trade: int | None = None
    entered_at: datetime | None = None
    fills: list[dict[str, Any]] = field(default_factory=list)
    done: bool = False
    restored: bool = False

    @staticmethod
    def start(
        d: ShadowDecision,
        regime: str | None,
        reading: Mapping[str, Any],
        live_trade: int | None,
        instrument: exits.Instrument | None = None,
    ) -> "SimTrade":
        assert d.side is not None and d.build is not None
        build = replace(d.build, trade=d.number)
        side: fe.Side = "long" if d.side == "buy" else "short"
        position = exits.Position(
            side=side,
            slices=(),
            instrument=instrument or exits.Instrument(),
            entry_range=(build.range_low, build.range_high),
        )
        edge = fe.EdgeShadow(d.number, side, d.time, d.time, position)
        return SimTrade(d.setup, d, build, edge, regime, dict(reading), live_trade)

    @property
    def id(self) -> str:
        return f"{PREFIX[self.setup]}{self.decision.number}"

    @property
    def side(self) -> Direction:
        return self.build.direction

    @property
    def open(self) -> bool:
        """The build still works, or a slice is still held."""
        return self.build.ended is None or self.shadow.position.size > EPSILON

    def label(self, number: int) -> str:
        return f"{self.id}-{number}"

    # --- the decision's close ---

    def first(self, flow: Sequence[FlowRow], context: entries.Context, now: datetime) -> list[Line]:
        """At the decision's close: the gate now (as the bot's `_on_flow(force=True)`), a go
        places the first slice's stop at this close."""
        step = entries.on_flow(self.build, flow=flow, context=context, now=now)
        return self._step(step, now)

    def next_decision(self, d: ShadowDecision, now: datetime) -> list[Line]:
        """The next 5-minute close: the build goes on only if the shadow decides the same side."""
        if self.build.ended is not None or d.side == self.side:
            return []
        why = f"5-minute decision: {d.reason}"
        return self._step(entries.end_build(self.build, why, now), now)

    # --- one 30 s bar ---

    def bar(
        self,
        candle: Candle,
        market: exits.Market5m | None,
        ranges: Sequence[tuple[float, float]] | None,
        recent: Sequence[Candle],
        rules: exits.ExitSettings,
        flow: Sequence[FlowRow],
        context: entries.Context | None,
    ) -> list[Line]:
        """The exchange in the bar (the held slices' stops and exits, then the working entry),
        then the 30 s close's entry rule."""
        lines: list[Line] = []
        held = self.shadow.position.size > EPSILON
        out = self.shadow.bar(candle, market, ranges, recent, rules, fills=held)
        lines += out
        stopped = any(
            fields.get("label") in (fe.STOP, fe.BREAK_EVEN)
            for event, fields in out
            if event == fe.EXIT
        )
        if self.build.ended is None and held:
            if stopped:
                lines += self._step(
                    entries.end_build(self.build, "stopped out", candle.end), candle.end
                )
            elif self.shadow.position.steps_taken > 0:
                lines += self._step(
                    entries.end_build(self.build, "exit 1 taken", candle.end), candle.end
                )
        if self.build.ended is None and context is not None and candle.end > self.build.decided_at:
            pending = self.build.pending
            price = None if pending is None else pending_fill(pending, candle, self.side)
            filled = 0.0 if pending is None or price is None else pending.amount
            step = entries.on_close(
                self.build,
                candle,
                flow=flow,
                context=context,
                now=candle.end,
                pending_filled=filled,
                pending_price=price,
            )
            lines += self._step(step, candle.end, rules.taker_fee)
        p = self.shadow.position
        if not held and p.size > EPSILON and ranges is not None:  # X5 aimed at the fill's close
            self.shadow.position = exits.aim(p, ranges, p.entry_range, candle.close)
        if self.build.ended is not None and self.shadow.position.size <= EPSILON:
            self.done = True
        return lines

    def _step(
        self, step: entries.Step, now: datetime, taker_fee: float | None = None
    ) -> list[Line]:
        """The build after an entries step: its new fills join the position."""
        before = len(self.build.slices)
        self.build = step.build
        lines: list[Line] = []
        new = self.build.slices[before:]
        if new:
            fee = exits.DEFAULT_EXIT_SETTINGS.taker_fee if taker_fee is None else taker_fee
            filled = tuple(
                exits.Slice(self.label(s.number), s.fill, s.filled, s.filled, s.stop)
                for s in self.build.slices
                if s.filled > EPSILON
            )
            live = exits.Position(self.shadow.side, filled, self.shadow.position.instrument)
            joined, _ = self.shadow.join(live, fee)
            for s in new:
                self.fills.append(
                    {
                        "label": self.label(s.number),
                        "price": s.fill,
                        "usd": s.filled,
                        "stop": s.stop,
                        "time": now,
                    }
                )
            if self.entered_at is None and joined:
                self.entered_at = now
                self.shadow.since = now
                lines.append((ENTRY_LINE, {"joined": joined, "reason": self._entry_reason()}))
            elif joined:
                lines.append(
                    (
                        UPDATE_LINE,
                        {"joined": joined, "reason": f"simulated {_slices(joined)} filled"},
                    )
                )
        ended = [e for e in step.events if e.kind == entries.ENDED]
        if ended:
            lines.append(
                (
                    UPDATE_LINE,
                    {
                        "build_ended": ended[0].reason,
                        "reason": f"its build ended: {ended[0].reason}",
                    },
                )
            )
        if self.build.ended is not None and self.shadow.position.size <= EPSILON:
            self.done = True
        return lines

    def _entry_reason(self) -> str:
        return (
            f"shadow {self.setup}: {self.decision.reason}; today's entries simulated on the 30 s "
            "bars, never an order"
        )

    # --- the journal's state -------------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        s = self.shadow.state()
        b = self.build
        return {
            **s,
            "setup": self.setup,
            "signal_time": self.decision.time,
            "entry_time": self.entered_at or self.decision.time,
            "size_note": "simulated from today's rules: never an order",
            "target": None,
            "first_exit": None,
            "first_exit_levels": None,
            "live_first_exit": None,
            "regime": self.regime,
            "decision_reason": self.decision.reason,
            "live_trade": self.live_trade,
            "range": [b.range_low, b.range_high],
            "build": {
                "ended": b.ended,
                "slices": len(b.slices),
                "pending": None if b.pending is None else b.pending.trigger,
                "fixed_stop": b.fixed_stop,
            },
            "fills": [{**f, "time": f["time"]} for f in self.fills],
            "not_played": list(NOT_PLAYED),
            **dict(self.reading),
        }


def restore(record: Mapping[str, Any], setup: str) -> SimTrade:
    """A shadow trade as its last journal line left it (a restart): the held slices and their
    exits come back; its build does not (it ended at the restart). Raises KeyError, TypeError or
    ValueError on a line it cannot read."""
    state = record["state"]
    number = int(str(record["trade"]).split("-", 1)[1])
    edge = fe.restore({"state": state, "live_trade": number})
    decided = edge.decided_at
    side: Direction = "buy" if state["side"] == "buy" else "sell"
    low, high = (float(x) for x in state["range"])
    build = Build(
        trade=number,
        direction=side,
        decided_at=decided,
        range_low=low,
        range_high=high,
        last_close=None,
        ended="a restart: the build ended",
        fixed_stop=state.get("build", {}).get("fixed_stop"),
    )
    reading = {k: state.get(k) for k in Reading(None, None, None).fields()}
    d = ShadowDecision(setup, decided, side, str(state.get("decision_reason") or ""))
    trade = SimTrade(setup, d, build, edge, state.get("regime"), reading, state.get("live_trade"))
    trade.entered_at = edge.since
    trade.restored = True
    return trade


def _slices(labels: Sequence[str]) -> str:
    return f"slice{'s' if len(labels) > 1 else ''} {', '.join(labels)}"
