"""The sweep reclaim's hypothetical trade (#204): the E4 §5-§6 exit ladder, pure, close by close.

The entry is the defended level's (`simulator.on_close_pending`: a 30 s close beyond the stop
beyond the reclaim candle, filled at that close) and so is the size (`simulator.size`). From there,
for a long (a short mirrors it):

- **The ladder** (`ladder_levels`, re-read at the entry and at each 5-minute close): X1 EMA 9, X2
  SMA 20, X3 VWAP (the 5-minute playbook indicators, `data/indicators.py`), X4 the last known
  5-minute swing high, then the ranked wall ranges' lower edges (X5 the nearest), every one above
  the entry. Levels closer than `sweep_merge_atr` x the 5-minute ATR 14 are one target (E4 §5:
  the next exit moves to the following level).
- **Steps 1-4** (E4 §6, `sweep_steps`: 15, 20, 20, 20 % of the size): each on touch of the next
  ladder level above the last exit, at that level, in order (so when every level is there, step
  1 is the first reached, then X2/X3, X4, X5).
- **Break-even** (E4 §4): after step 1, 2 of the 5 slices' share (40 % of the size) has its stop
  at the entry; after step 2 all of it does: the trade can no longer lose (before fees).
- **Step 5, the runner** (25 %): it stays only if the candle that made step 4 confirms a breakout
  (`simulator.breakout`: range and volume expansion, the flow of its seconds on our side), else it
  exits with step 4 ("no breakout"). It targets the next ladder level beyond step 4 (the next wall
  range), and at each 5-minute close its stop trails to the open of the last impulsive 5-minute
  candle in our direction since the entry (`impulse_open`), never down.
- **No clock time stop** (the issue): only `sweep_max_minutes` closes a trade still open.
- Inside one candle the worst comes first: the stops before the ladder.

**Re-entries (E4 §7) are not simulated here**: one position per signal. The pullbacks to EMA 9 /
SMA 20 after an intermediate exit are left to a later story; the ladder's exits are journaled so
the analyst can see where they would have started.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import (
    EMA_PERIOD,
    SMA_PERIOD,
    Swing,
    SwingKind,
    atr,
    ema,
    sma,
    vwap,
)
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.shadow import simulator
from agentic_daytrade_lab.shadow.defended import Side
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.shadow.simulator import ExitLabel, Leg, Pending, ShadowTrade, _time
from agentic_daytrade_lab.trading.playbook import ranked_walls

EPSILON = 1e-9
FIVE_MIN = timedelta(minutes=5)
BREAKEVEN_AFTER_STEP_1 = 0.4
"""E4 §4: after exit 1, two of the five slices' stops move to break-even."""
LADDER_STEPS = 4

Rung = tuple[float, str]


@dataclass(frozen=True)
class LadderTrade(ShadowTrade):
    """A sweep reclaim's shadow trade: the defended trade's fields plus the ladder's state."""

    steps_done: int = 0
    be_share: float = 0.0
    """The share of the initial size whose stop is at the entry while the rest's is not."""
    last_exit: float | None = None
    """The price of the last ladder step: the next step is a level beyond it."""
    ladder: tuple[Rung, ...] = ()
    """The ladder's levels beyond the entry, nearest first, as last read."""
    steps: tuple[float, ...] = (0.15, 0.20, 0.20, 0.20, 0.25)

    def record(self) -> dict[str, Any]:
        raw = super().record()
        raw["ladder"] = [list(r) for r in self.ladder]
        raw["steps"] = list(self.steps)
        return raw

    @classmethod
    def from_record(cls, raw: dict[str, Any]) -> "LadderTrade":
        legs = tuple(Leg(**{**leg, "time": _time(leg["time"])}) for leg in raw.get("legs") or ())
        return cls(
            **{
                **raw,
                "signal_time": _time(raw["signal_time"]),
                "entry_time": _time(raw["entry_time"]),
                "legs": legs,
                "ladder": tuple((float(p), str(n)) for p, n in raw.get("ladder") or ()),
                "steps": tuple(float(x) for x in raw.get("steps") or cls.steps),
            }
        )


# --- the ladder ---------------------------------------------------------------------------------


def ladder_levels(
    side: Side,
    entry: float,
    candles_5m: Sequence[Candle],
    swings_5m: Sequence[Swing],
    walls: WallRow | None,
    settings: DefendedSettings,
) -> tuple[Rung, ...]:
    """The exit levels beyond `entry` in the trade's direction, nearest first, close ones merged.

    `candles_5m` are the closed 5-minute candles (the day's and enough before for SMA 20);
    `swings_5m` the swings known now."""
    sign = 1.0 if side == "buy" else -1.0
    raw: list[Rung] = []
    if candles_5m:
        closes = [c.close for c in candles_5m]
        for value, name in (
            (ema(closes, EMA_PERIOD)[-1], "X1 EMA 9"),
            (sma(closes, SMA_PERIOD)[-1], "X2 SMA 20"),
            (vwap(candles_5m)[-1], "X3 VWAP"),
        ):
            if value is not None:
                raw.append((round(value, 1), name))
    kind = SwingKind.HIGH if side == "buy" else SwingKind.LOW
    beyond = [s for s in swings_5m if s.kind is kind and sign * (s.price - entry) > 0]
    if beyond:
        last = max(beyond, key=lambda s: s.time)
        raw.append((last.price, f"X4 5 m swing {'high' if side == 'buy' else 'low'}"))
    walls_side = sorted(
        (w.low if side == "buy" else w.high, w.strike, w.side)
        for s in ("call", "put")
        for w in ranked_walls(walls, s)
    )
    for edge, strike, wall_side in walls_side:
        raw.append((edge, f"X5 {wall_side} wall {strike:,.0f} range"))
    ahead = sorted((r for r in raw if sign * (r[0] - entry) > 0), key=lambda r: sign * r[0])
    span = None
    if len(candles_5m) > 15:
        span = atr(candles_5m)[-1]
    gap = settings.sweep_merge_atr * span if span else 0.0
    merged: list[Rung] = []
    for price, name in ahead:
        if merged and abs(price - merged[-1][0]) <= gap:
            merged[-1] = (merged[-1][0], f"{merged[-1][1]} + {name}")
        else:
            merged.append((price, name))
    return tuple(merged)


def impulse_open(
    side: Side, candles_5m: Sequence[Candle], since: datetime, settings: DefendedSettings
) -> float | None:
    """The open of the last impulsive 5-minute candle in the trade's direction that closed after
    `since`: range and volume at least `breakout_range_ratio` / `breakout_volume_ratio` x the
    average of the `breakout_lookback_candles` before it (its volume confirms, E4 §6)."""
    n = settings.breakout_lookback_candles
    for i in range(len(candles_5m) - 1, n - 1, -1):
        c = candles_5m[i]
        if c.end <= since:
            break
        if (c.close - c.open) * (1 if side == "buy" else -1) <= 0:
            continue
        before = candles_5m[i - n : i]
        span = sum(b.high - b.low for b in before) / n
        volume = sum(b.volume for b in before) / n
        if (
            span > 0
            and volume > 0
            and c.high - c.low >= settings.breakout_range_ratio * span
            and c.volume >= settings.breakout_volume_ratio * volume
        ):
            return c.open
    return None


# --- the trade ----------------------------------------------------------------------------------


def enter(
    p: Pending,
    candle: Candle,
    amount: float,
    size_note: str,
    ladder: tuple[Rung, ...],
    settings: DefendedSettings,
) -> LadderTrade:
    fee = settings.taker_fee if settings.sweep_fees_in_r else 0.0
    entry = candle.close
    sign = 1.0 if p.side == "buy" else -1.0
    return LadderTrade(
        id=p.id,
        side=p.side,
        signal_time=p.signal_time,
        entry_time=candle.end,
        entry=entry,
        stop=p.stop,
        initial_stop=p.stop,
        risk=abs(entry - p.stop) + 2 * fee * entry,
        amount_usd=amount,
        size_note=size_note,
        score=p.score,
        inside_wall_range=p.inside_wall_range,
        against_gamma=p.against_gamma,
        target=_next(ladder, entry, sign),
        fee=fee,
        setup=p.setup,
        ladder=ladder,
        steps=tuple(settings.sweep_steps),
    )


def _next(ladder: Sequence[Rung], beyond: float, sign: float) -> float | None:
    ahead = [p for p, _ in ladder if sign * (p - beyond) > EPSILON]
    return min(ahead, key=lambda p: sign * p) if ahead else None


def _rung(ladder: Sequence[Rung], beyond: float, sign: float) -> Rung | None:
    ahead = [r for r in ladder if sign * (r[0] - beyond) > EPSILON]
    return min(ahead, key=lambda r: sign * r[0]) if ahead else None


def refresh(trade: LadderTrade, ladder: tuple[Rung, ...]) -> LadderTrade:
    """The ladder as re-read at a 5-minute close; the target is its next level."""
    if trade.closed:
        return trade
    beyond = trade.last_exit if trade.last_exit is not None else trade.entry
    return replace(trade, ladder=ladder, target=_next(ladder, beyond, trade.sign))


def _exit(
    trade: LadderTrade, time: datetime, label: ExitLabel, price: float, fraction: float
) -> Leg:
    return Leg(time, label, price, round(fraction, 6), round(fraction * trade.net_r_at(price), 4))


def on_close(
    trade: LadderTrade,
    candle: Candle,
    before: Sequence[Candle],
    rows: Sequence[FlowRow],
    settings: DefendedSettings,
    *,
    trail_to: float | None = None,
) -> tuple[LadderTrade, list[Leg], str | None]:
    """One later 30 s candle. `trail_to`: at a 5-minute close, the open of the last impulsive
    5-minute candle (`impulse_open`), for the runner. Returns the trade, its new exits and a
    note (the level an exit took, the breakout's reading, a trailed stop), or None."""
    if trade.closed:
        return trade, [], None
    t = replace(trade, candles=trade.candles + 1)
    sign = t.sign
    favourable = candle.high if sign > 0 else candle.low
    adverse = candle.low if sign > 0 else candle.high
    legs: list[Leg] = []
    notes: list[str] = []

    def close_all(label: ExitLabel, price: float) -> None:
        nonlocal t
        if t.remaining > EPSILON:
            legs.append(_exit(t, candle.end, label, price, t.remaining))
        t = replace(t, remaining=0.0, closed=True, be_share=0.0)

    def done() -> tuple[LadderTrade, list[Leg], str | None]:
        return replace(t, legs=t.legs + tuple(legs)), legs, "; ".join(notes) or None

    t = replace(t, worst_r=round(max(t.worst_r, -t.r_at(adverse)), 4))
    # 1. the stops, the worst first
    at_entry = sign * (t.stop - t.entry) >= 0
    if t.be_share > EPSILON and not at_entry and sign * (adverse - t.entry) <= 0:
        share = min(t.be_share, t.remaining)
        legs.append(_exit(t, candle.end, "break-even", t.entry, share))
        t = replace(t, remaining=round(t.remaining - share, 6), be_share=0.0)
        if t.remaining <= EPSILON:
            t = replace(t, closed=True)
            return done()
    if sign * (adverse - t.stop) <= 0:
        label: ExitLabel = "trail" if t.runner else "break-even" if at_entry else "stop"
        close_all(label, t.stop)
        return done()
    t = replace(t, best_r=max(t.best_r, t.r_at(favourable)))
    # 2. the ladder's steps 1-4, on touch, in order
    while t.steps_done < LADDER_STEPS and not t.closed:
        beyond = t.last_exit if t.last_exit is not None else t.entry
        rung = _rung(t.ladder, beyond, sign)
        if rung is None or sign * (favourable - rung[0]) < 0:
            break
        price, name = rung
        step = t.steps_done + 1
        share = min(t.steps[step - 1], t.remaining)
        label = ("exit 1", "exit 2", "exit 3", "exit 4")[step - 1]
        legs.append(_exit(t, candle.end, label, price, share))
        notes.append(f"exit {step} at {name} {price:,.1f}")
        remaining = round(t.remaining - share, 6)
        t = replace(t, steps_done=step, last_exit=price, remaining=remaining)
        if step == 1:
            t = replace(t, be_share=min(BREAKEVEN_AFTER_STEP_1, remaining))
        if step == 2:
            moved = t.entry if sign * (t.entry - t.stop) > 0 else t.stop
            t = replace(t, stop=moved, breakeven=True, be_share=0.0)
        if t.remaining <= EPSILON:
            t = replace(t, closed=True, remaining=0.0)
            return done()
        if step == LADDER_STEPS:
            confirmed, why = breakout(t, candle, before, rows, settings)
            if confirmed:
                t = replace(t, runner=True, target=_next(t.ladder, price, sign))
                notes.append(f"breakout confirmed ({why}): the runner trails")
            else:
                notes.append(f"no breakout ({why}): the runner exits with step 4")
                close_all("no breakout", price)
                return done()
    t = replace(
        t, target=_next(t.ladder, t.last_exit or t.entry, sign) if not t.runner else t.target
    )
    # 3. the runner: its target, and its stop trailed at the 5-minute closes
    if t.runner:
        if t.target is not None and sign * (favourable - t.target) >= 0:
            close_all("target", t.target)
            return done()
        if (
            trail_to is not None
            and sign * (trail_to - t.stop) > 0
            and sign * (candle.close - trail_to) > 0
        ):
            notes.append(
                f"runner's stop trailed {t.stop:,.1f} -> {trail_to:,.1f} (impulsive candle's open)"
            )
            t = replace(t, stop=trail_to)
    if candle.end - t.entry_time >= timedelta(minutes=settings.sweep_max_minutes):
        close_all("max time", candle.close)
    return done()


def breakout(
    trade: ShadowTrade,
    candle: Candle,
    before: Sequence[Candle],
    rows: Sequence[FlowRow],
    settings: DefendedSettings,
) -> tuple[bool, str]:
    """`simulator.breakout` on the candle's seconds; with none recorded (the research store, a
    gap in the flow), the candle's own buy/sell delta stands for their flow."""
    seconds = [r for r in rows if candle.start <= r.time < candle.end]
    if seconds:
        return simulator.breakout(trade, candle, before, seconds, settings)
    _, why = simulator.breakout(trade, candle, before, [], settings)
    ours = trade.sign * candle.delta
    if ours <= 0:
        return False, why.replace(
            "delta +0 USD on our side", f"candle delta {ours:+,.0f} USD on our side"
        )
    recent = list(before)[-settings.breakout_lookback_candles :]
    span = sum(c.high - c.low for c in recent) / len(recent) if recent else 0.0
    volume = sum(c.volume for c in recent) / len(recent) if recent else 0.0
    range_ok = span > 0 and candle.high - candle.low >= settings.breakout_range_ratio * span
    volume_ok = volume > 0 and candle.volume >= settings.breakout_volume_ratio * volume
    why = why.replace("delta +0 USD on our side", f"candle delta {ours:+,.0f} USD on our side")
    return range_ok and volume_ok, why


def is_five_minute_close(candle: Candle) -> bool:
    return candle.end.timestamp() % FIVE_MIN.total_seconds() == 0
