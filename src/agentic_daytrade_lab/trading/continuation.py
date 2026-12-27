"""Trend continuation at a wall range (PRD E4 §2 and §7, #143; tier 2): trade with the trend
instead of defending the range.

The owner's decision of 2026-12-18 (`docs/product/decisions/2026-12-18-trend-continuation.md`),
for the call range; the put range mirrors every line:

    1. Continuation is confirmed on a 5-minute close when all of these hold:
       - Trend: EMA 9 is above SMA 20, and the gap is at least the average body of the last 5
         five-minute candles, |close - open|.
       - RSI: the 5-minute RSI moves within 50-70.
       - Breakout: the 5-minute candle closes above the last 5-minute swing high.
       - Flow: buying dominates in the aggression accumulated since the price entered the
         range, over 5 to 15 minutes. The continuous flow gate (§3) must be go for a buy.
    2. Then the bot does not sell at that call range. It looks to buy.
    3. The entry uses the re-entry mechanics: a candle that touches or closes below EMA 9,
       SMA 20 or VWAP, then a buy-stop at that candle's close. The stop moves as in §3.
    4. The initial stop is the low of the buying candle, the candle that confirmed the breakout.
    Answers: any gamma regime (5); targets and exits unchanged (6); an open trade on the other
    side closes at once (7); the re-entry RSI filter (§7) applies, and a touch counts (8).

PRD v3.30 (2026-12-23, `decisions/2026-12-23-averages-are-pullbacks-in-trend.md`, #262) corrected
that RSI filter, which the 2026-12-18 decision had copied, inverted, from the old X1 exit rule: it
follows the trend (a buy at EMA 9 needs RSI >= 65, a sell RSI <= 35). It is read with the
re-entries' function (`reentry.rsi_filter`) and this module's own one-sided values: PRD v3.38 (U1)
moved the re-entries and pullback slices to a 50-60 / 40-50 band, not the continuation.

**How each condition is computed** (a buy at the call range; a sell at the put range mirrors):

- **Where:** the 5-minute close is in the call range or its edge, [bottom - half-width, top],
  the same zone as the defence sell's entries (§3); at the put range [bottom, top + half-width].
- **Trend:** gap = EMA 9 - SMA 20 at the close; body = the mean |close - open| of the last
  `body_candles` closed candles, this one included; gap > 0 and gap >= `min_gap_bodies` x body.
- **RSI:** `buy_rsi` low <= RSI 14 <= high (a sell: `sell_rsi`).
- **Breakout:** close > the last 5-minute swing high confirmed by now (a sell: close < the last
  swing low). A wick through it is not enough.
- **Flow:** the candles' buy - sell aggression summed since the price entered the zone (the run
  of 5-minute candles ending at this one whose high-low reached it), that span clamped to
  [`flow_min_window`, `flow_max_window`]: net > `flow_min_net` (a sell: -net); and the §3 flow
  gate (`entries.flow_gate`) go for our side at the close.
- **Gamma:** any regime.

The ranges are every ranked wall's (ranks 1-3 a side, #164), as the playbook's decision: the
call range whose zone holds the close (the nearer wall when two do), else the put range; one
that overlaps a range of the other side is nothing, as there.

**The continuation stands** (a `Watch`) from its confirming close until a 5-minute close leaves
the range and both its edges, EMA 9 stops being above SMA 20 (below, a sell), or `max_wait`
passes. While it stands the opposite look-to decision is not taken (no sell at the call range),
and each later 5-minute close is a pullback candidate:

| Average | Touched (a buy: low <= it; a sell: high >= it) | RSI filter (§7, the trend's, #262)    |
|---------|------------------------------------------------|---------------------------------------|
| EMA 9   | yes                                            | a buy: RSI >= 65; a sell: RSI <= 35   |
| SMA 20  | yes                                            | 40 <= RSI <= 60                       |
| VWAP    | yes                                            | none                                  |

The first average, in that order, that is touched with its filter passing is the pullback: a
look-to decision whose build (`start_build`) puts the buy-stop at that candle's close, moved by
the 30-second closes as in §3 (`entries.on_close`, the flow gate) inside the range and both its
edges, with its initial stop fixed at the confirming candle's low. No pullback, no entry.

Pure: no clock, no I/O. The bot calls `on_close_5m` at each 5-minute close and `apply` to the
playbook's decision.
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Self

from pydantic import BaseModel, Field, model_validator

from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import IndicatorSet, SwingKind, known_swings
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.trading.entries import (
    DEFAULT_SETTINGS as DEFAULT_ENTRY_SETTINGS,
)
from agentic_daytrade_lab.trading.entries import (
    EPSILON,
    Build,
    Direction,
    EntrySettings,
    flow_gate,
)
from agentic_daytrade_lab.trading.playbook import (
    FIVE_MINUTES,
    Action,
    Decision,
    Rule,
    SelectedWall,
    nearest,
    ranked_walls,
)
from agentic_daytrade_lab.trading.reentry import rsi_filter

REASON = "trend continuation"
"""The journal's reason when an open trade on the other side closes at once (answer 7)."""


class ContinuationSettings(BaseModel, frozen=True):
    """Tier 2 values (the playbook). Starting values from the owner's decision; E5 (M3, M11)
    calibrates them and the owner approves any change (PRD §2)."""

    version: str = "2026-12-18-trend-continuation"
    enabled: bool = True
    body_candles: int = Field(default=5, ge=1)
    """The trend's minimum gap is the mean body of this many closed 5-minute candles."""
    min_gap_bodies: float = Field(default=1.0, ge=0)
    """EMA 9 - SMA 20 must be at least this x the mean body."""
    buy_rsi: tuple[float, float] = (50.0, 70.0)
    """An uptrend: the 5-minute RSI 14 within these bounds, both included."""
    sell_rsi: tuple[float, float] = (30.0, 50.0)
    flow_min_window: timedelta = timedelta(minutes=5)
    flow_max_window: timedelta = timedelta(minutes=15)
    """The aggression is summed since the price entered the range, clamped to this window."""
    flow_min_net: float = Field(default=0.0, ge=0)
    """Our side's summed aggression must beat the other's by more than this (USD)."""
    ema9_buy_rsi_min: float = 65.0
    """§7 (corrected 2026-12-23, #262): a pullback to EMA 9 counts for a buy when RSI >= this."""
    ema9_sell_rsi_max: float = 35.0
    """§7 (corrected 2026-12-23, #262): a pullback to EMA 9 counts for a sell when RSI <= this."""
    sma20_rsi: tuple[float, float] = (40.0, 60.0)
    """§7: a pullback to SMA 20 counts when the RSI is within these bounds."""
    max_wait: timedelta = timedelta(hours=1)
    """With no pullback for this long after the confirming close, the continuation ends."""

    @model_validator(mode="after")
    def _windows(self) -> Self:
        for low, high in (self.buy_rsi, self.sell_rsi, self.sma20_rsi):
            if low > high:
                raise ValueError("an RSI band's low is above its high")
        five = FIVE_MINUTES
        if self.flow_min_window < five or self.flow_min_window > self.flow_max_window:
            raise ValueError("flow_min_window must be >= 5 minutes and <= flow_max_window")
        if self.flow_min_window % five or self.flow_max_window % five:
            raise ValueError("the flow windows are whole 5-minute candles")
        return self


DEFAULT_CONTINUATION = ContinuationSettings()


@dataclass(frozen=True)
class Check:
    """Every condition at one 5-minute close, with its value: journaled with the decision."""

    direction: Direction
    range_low: float
    range_high: float
    candle_start: datetime
    close: float
    ema9: float | None
    sma20: float | None
    gap: float | None  # EMA 9 - SMA 20
    body: float | None  # the mean |close - open| of the last `body_candles` candles
    trend: bool
    rsi: float | None
    rsi_ok: bool
    swing: float | None  # the last confirmed swing high (a buy) or low (a sell)
    breakout: bool
    flow_net: float  # buy - sell aggression over the window, USD
    flow_minutes: int
    flow_ok: bool  # the net is on our side
    gate_go: bool  # the §3 flow gate for our direction
    gate_reason: str
    stop: float  # the confirming candle's low (a buy) or high (a sell)
    reason: str

    @property
    def confirmed(self) -> bool:
        return self.trend and self.rsi_ok and self.breakout and self.flow_ok and self.gate_go


@dataclass(frozen=True)
class Watch:
    """A confirmed continuation, waiting for its pullback."""

    direction: Direction
    range_low: float
    range_high: float
    confirmed_at: datetime  # the confirming candle's end
    stop: float  # the initial stop of its entries
    reason: str

    @property
    def zone(self) -> tuple[float, float]:
        """The range and both its edges: where it stands and where its stop may work."""
        half = (self.range_high - self.range_low) / 2
        return self.range_low - half, self.range_high + half

    def in_zone(self, price: float) -> bool:
        low, high = self.zone
        return low - EPSILON <= price <= high + EPSILON


@dataclass(frozen=True)
class Pullback:
    level: str  # "EMA 9", "SMA 20" or "VWAP"
    price: float  # the average
    rsi: float | None
    close: float  # where the stop goes
    reason: str


@dataclass(frozen=True)
class Step:
    """One 5-minute close: the watch after it, the check, a pullback, and what changed."""

    watch: Watch | None
    check: Check | None = None
    started: bool = False  # a continuation was confirmed at this close
    pullback: Pullback | None = None
    ended: str | None = None  # why the watch standing before this close ended
    notes: tuple[str, ...] = ()  # pullbacks considered and not taken

    @property
    def changed(self) -> bool:
        """Something to journal: confirmed, a pullback, an end, or a touch not taken."""
        return (
            self.started or self.pullback is not None or self.ended is not None or bool(self.notes)
        )


def on_close_5m(
    watch: Watch | None,
    ind: IndicatorSet,
    walls: WallRow | None,
    flow: Sequence[FlowRow],
    now: datetime,
    settings: ContinuationSettings = DEFAULT_CONTINUATION,
    entry_settings: EntrySettings = DEFAULT_ENTRY_SETTINGS,
) -> Step:
    """The continuation at the latest 5-minute close known at `now` (`ind`: 5-minute indicators)."""
    closed = [i for i, c in enumerate(ind.candles) if c.end <= now]
    if not closed:
        return Step(watch)
    i = closed[-1]
    if ind.candles[i].interval != FIVE_MINUTES:
        raise ValueError(f"expected 5-minute candles, got {ind.candles[i].interval}")
    if not settings.enabled:
        return Step(None, ended="continuation is disabled" if watch else None)
    ended = None
    if watch is not None:
        ended = _ended(watch, ind, i, now, settings)
        if ended is not None:
            watch = None
    check = confirm(ind, i, walls, flow, now, settings, entry_settings)
    if check is not None and check.confirmed:
        new = Watch(
            check.direction, check.range_low, check.range_high, now, check.stop, check.reason
        )
        return Step(new, check, started=True, ended=ended)
    if watch is None:
        return Step(None, check, ended=ended)
    pullback, notes = _pullback(watch, ind, i, settings)
    return Step(watch, check, pullback=pullback, notes=notes)


def confirm(
    ind: IndicatorSet,
    i: int,
    walls: WallRow | None,
    flow: Sequence[FlowRow],
    now: datetime,
    settings: ContinuationSettings = DEFAULT_CONTINUATION,
    entry_settings: EntrySettings = DEFAULT_ENTRY_SETTINGS,
) -> Check | None:
    """Every condition at candle `i` of `ind`, or None when its close is at no range.

    Every ranked wall counts (#164). A close in the zone of a call range (a buy) and of a put
    range (a sell) at once is checked both ways: only one side can have the trend, and the
    confirmed one is taken (else the one the trend points to, else the call range's)."""
    puts, calls = ranked_walls(walls, "put"), ranked_walls(walls, "call")
    if not puts or not calls:
        return None
    close = ind.candles[i].close
    candidates: list[tuple[Direction, SelectedWall]] = []
    call = _at(close, "buy", calls)
    if call is not None and not any(_overlap(call.bounds, w.bounds) for w in puts):
        candidates.append(("buy", call))
    put = _at(close, "sell", puts)
    if put is not None and not any(_overlap(put.bounds, w.bounds) for w in calls):
        candidates.append(("sell", put))
    ema9, sma20 = ind.ema9[i], ind.sma20[i]
    if ema9 is not None and sma20 is not None and ema9 < sma20:
        candidates.reverse()  # a downtrend: the sell at the put range first
    checks = [
        _check(ind, i, direction, wall.bounds, flow, now, settings, entry_settings)
        for direction, wall in candidates
    ]
    return next((c for c in checks if c.confirmed), checks[0] if checks else None)


def trend_test(
    ind: IndicatorSet, i: int, direction: Direction, body_candles: int, min_gap_bodies: float
) -> tuple[float | None, float | None, bool]:
    """The trend at candle `i` (§2, also the pullback slices', #222): gap = EMA 9 - SMA 20, body
    = the mean |close - open| of the last `body_candles` closed candles, this one included; a
    buy's trend holds when gap > 0 and gap >= `min_gap_bodies` x body (a sell mirrors it)."""
    sign = 1 if direction == "buy" else -1
    ema9, sma20 = ind.ema9[i], ind.sma20[i]
    gap = None if ema9 is None or sma20 is None else ema9 - sma20
    first = i - body_candles + 1
    body = (
        None
        if first < 0
        else sum(abs(c.close - c.open) for c in ind.candles[first : i + 1]) / body_candles
    )
    trend = (
        gap is not None
        and body is not None
        and sign * gap > 0
        and sign * gap >= min_gap_bodies * body - EPSILON
    )
    return gap, body, trend


def _check(
    ind: IndicatorSet,
    i: int,
    direction: Direction,
    bounds: tuple[float, float],
    flow: Sequence[FlowRow],
    now: datetime,
    settings: ContinuationSettings,
    entry_settings: EntrySettings,
) -> Check:
    """Every condition at candle `i` for a continuation `direction` at the range `bounds`."""
    candle = ind.candles[i]
    buy = direction == "buy"
    sign = 1 if buy else -1

    ema9, sma20, rsi = ind.ema9[i], ind.sma20[i], ind.rsi14[i]
    gap, body, trend = trend_test(ind, i, direction, settings.body_candles, settings.min_gap_bodies)
    low, high = settings.buy_rsi if buy else settings.sell_rsi
    rsi_ok = rsi is not None and low <= rsi <= high

    kind = SwingKind.HIGH if buy else SwingKind.LOW
    levels = [s.price for s in known_swings(ind.swings, now) if s.kind == kind]
    swing = levels[-1] if levels else None
    breakout = swing is not None and sign * (candle.close - swing) > 0

    minutes = _flow_minutes(ind, i, _confirm_zone(direction, bounds), settings)
    span = ind.candles[i - minutes // 5 + 1 : i + 1]
    net = sum(c.buy_volume - c.sell_volume for c in span)
    flow_ok = sign * net > settings.flow_min_net
    gate = flow_gate(flow, direction, now, entry_settings)

    parts = [
        _trend_text(buy, gap, body, trend),
        f"RSI {rsi:.1f}" if rsi is not None else "RSI none",
        _breakout_text(buy, candle.close, swing, breakout),
        f"flow {_usd(net)} over {minutes} min, gate {'go' if gate.go else 'no-go'}",
    ]
    failed = [
        name
        for name, ok in (
            ("trend", trend),
            ("RSI", rsi_ok),
            ("breakout", breakout),
            ("flow", flow_ok and gate.go),
        )
        if not ok
    ]
    text = ", ".join(parts)
    reason = (
        f"continuation: {text}" if not failed else f"no continuation ({', '.join(failed)}): {text}"
    )
    return Check(
        direction=direction,
        range_low=bounds[0],
        range_high=bounds[1],
        candle_start=candle.start,
        close=candle.close,
        ema9=ema9,
        sma20=sma20,
        gap=gap,
        body=body,
        trend=trend,
        rsi=rsi,
        rsi_ok=rsi_ok,
        swing=swing,
        breakout=breakout,
        flow_net=net,
        flow_minutes=minutes,
        flow_ok=flow_ok,
        gate_go=gate.go,
        gate_reason=gate.reason,
        stop=candle.low if buy else candle.high,
        reason=reason,
    )


def apply(decision: Decision, step: Step) -> Decision:
    """The playbook's decision with the continuation applied: confirmed or a pullback (a
    look-to decision), the opposite side not taken while it stands, the check journaled."""
    if step.check is not None:
        snapshot = replace(decision.snapshot, continuation=asdict(step.check))
        decision = replace(decision, snapshot=snapshot)
    watch = step.watch
    if watch is None:
        return decision
    action = Action.LOOK_TO_BUY if watch.direction == "buy" else Action.LOOK_TO_SELL
    if step.started and step.check is not None:
        return replace(decision, action=action, reason=step.check.reason, rule=Rule.CONTINUATION)
    if step.pullback is not None:
        return replace(decision, action=action, reason=step.pullback.reason, rule=Rule.PULLBACK)
    if decision.action not in (Action.NOTHING, action):
        where = "call" if watch.direction == "buy" else "put"
        return replace(
            decision,
            action=Action.NOTHING,
            reason=f"{REASON} stands at the {where} range: not taken ({decision.reason})",
            rule=None,
        )
    return decision


def start_build(watch: Watch, decision: Decision, trade: int) -> Build:
    """The build a pullback opens: the stop at the pullback's close, the confirming candle's
    extreme as its stop, moved as in §3 inside the range and both its edges."""
    if decision.rule is not Rule.PULLBACK:
        raise ValueError("a continuation build needs a pullback decision")
    close = decision.snapshot.close
    return Build(
        trade=trade,
        direction=watch.direction,
        decided_at=decision.time,
        range_low=watch.range_low,
        range_high=watch.range_high,
        last_close=close if watch.in_zone(close) else None,
        continuation=True,
        fixed_stop=watch.stop,
    )


def watch_record(watch: Watch | None) -> dict[str, Any] | None:
    return None if watch is None else asdict(watch)


def watch_from_record(record: dict[str, Any] | None) -> Watch | None:
    """A watch as `watch_record` journaled it (a restart); None when there was none."""
    if not record:
        return None
    direction: Direction = "buy" if record["direction"] == "buy" else "sell"
    return Watch(
        direction=direction,
        range_low=float(record["range_low"]),
        range_high=float(record["range_high"]),
        confirmed_at=datetime.fromisoformat(str(record["confirmed_at"])),
        stop=float(record["stop"]),
        reason=str(record["reason"]),
    )


# --- the parts ------------------------------------------------------------------------------


def _ended(
    watch: Watch, ind: IndicatorSet, i: int, now: datetime, settings: ContinuationSettings
) -> str | None:
    if now - watch.confirmed_at > settings.max_wait:
        return f"no pullback within {_duration(settings.max_wait)}"
    close = ind.candles[i].close
    if not watch.in_zone(close):
        low, high = watch.zone
        return f"close {close:,.1f} outside the range and its edges [{low:,.1f}, {high:,.1f}]"
    ema9, sma20 = ind.ema9[i], ind.sma20[i]
    sign = 1 if watch.direction == "buy" else -1
    if ema9 is None or sma20 is None or sign * (ema9 - sma20) <= 0:
        return f"EMA 9 no longer {'above' if sign > 0 else 'below'} SMA 20"
    return None


def _pullback(
    watch: Watch, ind: IndicatorSet, i: int, settings: ContinuationSettings
) -> tuple[Pullback | None, tuple[str, ...]]:
    """The first average touched with its RSI filter passing (§7), or None and the reasons."""
    candle = ind.candles[i]
    rsi = ind.rsi14[i]
    buy = watch.direction == "buy"
    notes = []
    for name, level in (("EMA 9", ind.ema9[i]), ("SMA 20", ind.sma20[i]), ("VWAP", ind.vwap[i])):
        if level is None:
            continue
        extreme = candle.low if buy else candle.high
        touched = extreme <= level + EPSILON if buy else extreme >= level - EPSILON
        if not touched:
            continue
        touch = (
            f"{'low' if buy else 'high'} {extreme:,.1f} {'≤' if buy else '≥'} {name} {level:,.1f}"
        )
        ok, rule = _rsi_filter(name, buy, rsi, settings)
        if not ok:
            notes.append(f"{touch}, but {rule}")
            continue
        reason = (
            f"{REASON} pullback: {touch}, {rule}; {watch.direction}-stop at the close "
            f"{candle.close:,.1f}, stop {watch.stop:,.1f}"
        )
        return Pullback(name, level, rsi, candle.close, reason), tuple(notes)
    return None, tuple(notes)


def _rsi_filter(
    name: str, buy: bool, rsi: float | None, settings: ContinuationSettings
) -> tuple[bool, str]:
    """The re-entries' RSI table (§7, `reentry.rsi_filter`) with this setting's values."""
    return rsi_filter(
        name,
        buy,
        rsi,
        ema9_buy_min=settings.ema9_buy_rsi_min,
        ema9_sell_max=settings.ema9_sell_rsi_max,
        sma20_band=settings.sma20_rsi,
    )


def _flow_minutes(
    ind: IndicatorSet, i: int, zone: tuple[float, float], settings: ContinuationSettings
) -> int:
    """Minutes since the price entered the zone (whole candles), clamped to the window."""
    count = 0
    j = i
    while j >= 0:
        c = ind.candles[j]
        if c.high < zone[0] or c.low > zone[1]:
            break
        if j < i and c.end != ind.candles[j + 1].start:  # a gap in the candles
            break
        count += 1
        j -= 1
    lowest = int(settings.flow_min_window / FIVE_MINUTES)
    highest = int(settings.flow_max_window / FIVE_MINUTES)
    candles = min(max(count, lowest), highest, i + 1)
    return candles * 5


def _confirm_zone(direction: Direction, bounds: tuple[float, float]) -> tuple[float, float]:
    """The range and its edge on the side the defence's entries take (§3)."""
    half = (bounds[1] - bounds[0]) / 2
    return (bounds[0] - half, bounds[1]) if direction == "buy" else (bounds[0], bounds[1] + half)


def _at(close: float, direction: Direction, walls: Sequence[SelectedWall]) -> SelectedWall | None:
    """The ranked wall whose confirm zone holds the close; the nearer wall when several do."""
    return nearest([w for w in walls if _in(close, _confirm_zone(direction, w.bounds))], close)


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def _in(price: float, bounds: tuple[float, float]) -> bool:
    return bounds[0] - EPSILON <= price <= bounds[1] + EPSILON


def _trend_text(buy: bool, gap: float | None, body: float | None, ok: bool) -> str:
    if gap is None or body is None:
        return "gap none (indicators warming up)"
    if buy:
        return f"gap {gap:+,.0f} {'≥' if ok else '<'} body {body:,.0f}"
    return f"gap {gap:+,.0f} {'≤' if ok else '>'} -body {body:,.0f}"


def _breakout_text(buy: bool, close: float, swing: float | None, ok: bool) -> str:
    name = "swing" if buy else "swing low"
    if swing is None:
        return f"close {close:,.0f}, no {name} yet"
    if buy:
        return f"close {close:,.0f} {'>' if ok else '≤'} {name} {swing:,.0f}"
    return f"close {close:,.0f} {'<' if ok else '≥'} {name} {swing:,.0f}"


def _usd(value: float) -> str:
    size = abs(value)
    if size >= 1e6:
        return f"{value / 1e6:+.1f}M"
    if size >= 1e3:
        return f"{value / 1e3:+.0f}K"
    return f"{value:+.0f}"


def _duration(span: timedelta) -> str:
    minutes = int(span.total_seconds() // 60)
    return f"{minutes // 60} h" if minutes % 60 == 0 else f"{minutes} min"
