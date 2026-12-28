"""The hypothetical trade of a defended level (E4 §8, #178): pure, close by close, no orders.

For a buy at a support (a sell at a resistance mirrors it):

- **Entry**: a buy-stop `entry_ticks` above the rejection candle's high, placed on its 30 s
  close. It counts as filled on the first 30 s close above it, at that close (we only look on
  closes, so the fill is never better than what a close showed). No such close within
  `entry_window_candles`, or a close below the stop first: the signal expires.
- **Stop** (fail fast): `stop_ticks` below the defended extreme. R is entry minus stop.
- **Each later 30 s candle**, in this order (the worst case first when a candle reaches both):
  1. its low at or below the stop: the rest exits at the stop ("stop", "break-even" once moved,
     "trail" for the runner);
  2. +`breakeven_r` R reached: the stop moves to the entry;
  3. +`partial_r` R reached: `partial_fraction` exits there. The runner keeps the rest only if
     that candle confirms a **breakout**: its range and its volume at least
     `breakout_range_ratio` / `breakout_volume_ratio` times the average of the
     `breakout_lookback_candles` before it, and the delta of its seconds on our side. Without
     it, the rest exits at the same price ("no breakout"): the trade ends at the partial with
     its stop at break-even;
  4. the runner: exits on touch at its target (the next level beyond the partial: a wall, sigma,
     % level, swing or round number), and at each 5-minute close its stop trails to the last
     5-minute swing low below the price (never down);
  5. the **time stop**: no +`time_stop_min_r` R within `time_stop_candles`: out at the close;
  6. still open after `runner_max_minutes`: out at the close.
- **Result** in R (each exit's share x its R) and in BTC as the books count the inverse
  perpetual: amount x (1/entry - 1/exit) for a long, plus Deribit's taker fee on the entry and
  on every exit (amount x fee / price). The BTC result is None when B was not known (no size).
- **Size** (the decision of 2026-12-20): 1 slice (B ÷ 5); outside a wall range, at most what
  makes the stop cost 0.1 % of B in BTC; against the gamma rule, half of it, and only with a
  score of at least `high_score` (else no trade).
"""

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.indicators import Swing, SwingKind
from agentic_daytrade_lab.shadow.defended import Level, Side, Signal
from agentic_daytrade_lab.shadow.settings import DefendedSettings
from agentic_daytrade_lab.trading.constitution import ConstitutionConfig, slice_amount

ExitLabel = Literal[
    "stop",
    "break-even",
    "trail",
    "partial",
    "no breakout",
    "target",
    "time stop",
    "max time",
    "exit 1",
    "exit 2",
    "exit 3",
    "exit 4",
    "trailed target",
    "reversal exit",
    "live exit",
    "first exit",
    "exit",
    "X5 signal",
    "runner exit",
    "live close",
]
"""The defended level's exits, then the sweep reclaim's ladder steps 1-4 (`ladder.py`, #204), then
the flow exits' (`flow_exits.py`, #248: the trailed last target, the reversal, the live exits),
then the edge first exit's (`first_exit_edge.py`, PRD v3.43: its first and later resting exits,
X5's 30 s exception, the runner, the live trade's close-all)."""
DEFENDED = "defended level"
FIVE_MIN = timedelta(minutes=5)
EPSILON = 1e-9


@dataclass(frozen=True)
class Pending:
    """A signal waiting for its entry: the stop beyond the rejection candle."""

    id: str
    side: Side
    signal_time: datetime
    level: float
    trigger: float
    stop: float
    extreme: float
    score: float
    inside_wall_range: bool
    against_gamma: bool
    target: float | None
    seen: int = 0
    setup: str = DEFENDED
    """The setup that made it: "defended level", or "sweep reclaim" (#204)."""

    @property
    def sign(self) -> float:
        return 1.0 if self.side == "buy" else -1.0

    def record(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_record(cls, raw: dict[str, Any]) -> "Pending":
        return cls(**{**raw, "signal_time": _time(raw["signal_time"])})


@dataclass(frozen=True)
class Leg:
    time: datetime
    label: ExitLabel
    price: float
    fraction: float
    """Of the trade's initial size."""
    r: float
    """This exit's R: its share x (exit - entry) / R, signed for the trade's side."""


@dataclass(frozen=True)
class ShadowTrade:
    """An open (or closed) hypothetical trade, flat enough to journal and read back."""

    id: str
    side: Side
    signal_time: datetime
    entry_time: datetime
    entry: float
    stop: float
    initial_stop: float
    risk: float
    """R in USD: |entry - initial stop|."""
    amount_usd: float
    """0: B was not known; the result is then in R only."""
    size_note: str
    score: float
    inside_wall_range: bool
    against_gamma: bool
    target: float | None
    candles: int = 0
    best_r: float = 0.0
    """The maximum favourable excursion in R (MFE)."""
    worst_r: float = 0.0
    """The maximum adverse excursion in R, as a positive number (MAE)."""
    breakeven: bool = False
    partial: bool = False
    runner: bool = False
    remaining: float = 1.0
    legs: tuple[Leg, ...] = ()
    closed: bool = False
    fee: float = 0.0
    """The taker fee rate counted in R (`fees_in_r`); 0: R is gross of fees."""
    setup: str = DEFENDED

    @property
    def sign(self) -> float:
        return 1.0 if self.side == "buy" else -1.0

    def r_at(self, price: float) -> float:
        return self.sign * (price - self.entry) / self.risk

    def net_r_at(self, price: float) -> float:
        """R at this exit price, less the entry's and this exit's fees (0 without `fee`)."""
        return self.r_at(price) - self.fee * (self.entry + price) / self.risk

    @property
    def result_r(self) -> float:
        return round(sum(leg.r for leg in self.legs), 4)

    def record(self) -> dict[str, Any]:
        raw = asdict(self)
        raw["legs"] = [asdict(leg) for leg in self.legs]
        return raw

    @classmethod
    def from_record(cls, raw: dict[str, Any]) -> "ShadowTrade":
        legs = tuple(Leg(**{**leg, "time": _time(leg["time"])}) for leg in raw.get("legs") or ())
        return cls(
            **{
                **raw,
                "signal_time": _time(raw["signal_time"]),
                "entry_time": _time(raw["entry_time"]),
                "legs": legs,
            }
        )


def _time(value: Any) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(str(value))


# --- the signal's entry -------------------------------------------------------------------------


def runner_target(side: Side, beyond: float, levels: Sequence[Level]) -> float | None:
    """The nearest level beyond `beyond` in the trade's direction, or None."""
    if side == "buy":
        above = [lv.price for lv in levels if lv.price > beyond]
        return min(above) if above else None
    below = [lv.price for lv in levels if lv.price < beyond]
    return max(below) if below else None


def pending(signal: Signal, levels: Sequence[Level], settings: DefendedSettings) -> Pending:
    ticks = settings.tick
    if signal.side == "buy":
        trigger = signal.rejection.high + settings.entry_ticks * ticks
        stop = signal.extreme - settings.stop_ticks * ticks
    else:
        trigger = signal.rejection.low - settings.entry_ticks * ticks
        stop = signal.extreme + settings.stop_ticks * ticks
    floor = trigger * settings.min_stop_bp / 10_000
    if abs(trigger - stop) < floor:  # the study's minimum stop: widen it, never narrow it
        stop = trigger - floor if signal.side == "buy" else trigger + floor
    risk = abs(trigger - stop)
    sign = 1.0 if signal.side == "buy" else -1.0
    target = runner_target(signal.side, trigger + sign * settings.partial_r * risk, levels)
    return Pending(
        id=signal.id,
        side=signal.side,
        signal_time=signal.time,
        level=signal.level.price,
        trigger=trigger,
        stop=stop,
        extreme=signal.extreme,
        score=signal.score,
        inside_wall_range=signal.inside_wall_range,
        against_gamma=signal.against_gamma,
        target=target,
    )


Outcome = Literal["wait", "enter", "expired", "invalidated"]


def on_close_pending(
    p: Pending, candle: Candle, settings: DefendedSettings
) -> tuple[Pending, Outcome]:
    """A later 30 s close: entered (a close beyond the trigger), invalidated (a close beyond the
    stop), expired (`entry_window_candles` closes without either) or still waiting."""
    seen = replace(p, seen=p.seen + 1)
    if p.sign * (candle.close - p.trigger) > 0:
        return seen, "enter"
    if p.sign * (candle.close - p.stop) <= 0:
        return seen, "invalidated"
    if seen.seen >= settings.entry_window_candles:
        return seen, "expired"
    return seen, "wait"


def size(
    p: Pending,
    entry: float,
    b_usd: float | None,
    b_btc: float | None,
    settings: DefendedSettings,
    config: ConstitutionConfig | None = None,
) -> tuple[float, str]:
    """The trade's amount in USD contracts and why (1 slice; the 0.1 % of B cap outside a wall
    range; half against the gamma rule). 0 when B is not known."""
    config = config or ConstitutionConfig()
    if not b_usd:
        return 0.0, "no B for the day: result in R only"
    amount = slice_amount(b_usd, config)
    notes = [f"1 slice {amount:,.0f} USD"]
    if not p.inside_wall_range:
        fee = settings.taker_fee
        per_usd = abs(1 / p.stop - 1 / entry) + fee / entry + fee / p.stop
        if b_btc and per_usd > 0:
            cap = settings.max_risk_b_pct / 100 * b_btc / per_usd
            capped = math.floor(cap / config.contract_usd + EPSILON) * config.contract_usd
            if capped < amount:
                amount = capped
                notes.append(f"capped at {amount:,.0f} USD by {settings.max_risk_b_pct:g} % of B")
    if p.against_gamma:
        half = amount * settings.against_gamma_size
        amount = math.floor(half / config.contract_usd + EPSILON) * config.contract_usd
        notes.append(f"{settings.against_gamma_size:g}x against the gamma rule")
    return amount, ", ".join(notes)


def enter(
    p: Pending,
    candle: Candle,
    amount: float,
    size_note: str,
    settings: DefendedSettings | None = None,
) -> ShadowTrade:
    entry = candle.close
    fee = settings.taker_fee if settings is not None and settings.fees_in_r else 0.0
    return ShadowTrade(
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
        target=p.target,
        fee=fee,
        setup=p.setup,
    )


# --- the trade, close by close ------------------------------------------------------------------


def breakout(
    trade: ShadowTrade,
    candle: Candle,
    before: Sequence[Candle],
    rows: Sequence[FlowRow],
    settings: DefendedSettings,
) -> tuple[bool, str]:
    """Range expansion, volume and the flow of the candle's seconds on our side, with why."""
    recent = list(before)[-settings.breakout_lookback_candles :]
    if not recent:
        return False, "no candles to compare"
    span = sum(c.high - c.low for c in recent) / len(recent)
    volume = sum(c.volume for c in recent) / len(recent)
    delta = sum(r.delta for r in rows if candle.start <= r.time < candle.end)
    our = trade.sign * delta
    range_ok = span > 0 and candle.high - candle.low >= settings.breakout_range_ratio * span
    volume_ok = volume > 0 and candle.volume >= settings.breakout_volume_ratio * volume
    flow_ok = our > 0
    why = (
        f"range {(candle.high - candle.low) / span if span else 0:.1f}x, "
        f"volume {candle.volume / volume if volume else 0:.1f}x, "
        f"delta {our:+,.0f} USD on our side"
    )
    return range_ok and volume_ok and flow_ok, why


def _exit(
    trade: ShadowTrade, time: datetime, label: ExitLabel, price: float, fraction: float
) -> Leg:
    return Leg(time, label, price, round(fraction, 6), round(fraction * trade.net_r_at(price), 4))


def on_close(
    trade: ShadowTrade,
    candle: Candle,
    before: Sequence[Candle],
    rows: Sequence[FlowRow],
    swings_5m: Sequence[Swing],
    settings: DefendedSettings,
) -> tuple[ShadowTrade, list[Leg], str | None]:
    """One later 30 s candle (see the module's order). Returns the trade, its new exits and a
    note (the breakout's reading, a trailed stop), or None."""
    if trade.closed:
        return trade, [], None
    t = replace(trade, candles=trade.candles + 1)
    sign = t.sign
    favourable = candle.high if sign > 0 else candle.low
    adverse = candle.low if sign > 0 else candle.high
    legs: list[Leg] = []
    note: str | None = None

    def close_all(label: ExitLabel, price: float) -> None:
        nonlocal t
        legs.append(_exit(t, candle.end, label, price, t.remaining))
        t = replace(t, remaining=0.0, closed=True)

    t = replace(t, worst_r=round(max(t.worst_r, -t.r_at(adverse)), 4))
    if sign * (adverse - t.stop) <= 0:
        label: ExitLabel = "trail" if t.runner else "break-even" if t.breakeven else "stop"
        close_all(label, t.stop)
        return _done(t, legs), legs, note
    t = replace(t, best_r=max(t.best_r, t.r_at(favourable)))
    if not t.breakeven and t.best_r >= settings.breakeven_r:
        t = replace(t, breakeven=True, stop=t.entry)
    if not t.partial and t.best_r >= settings.partial_r:
        price = t.entry + sign * settings.partial_r * t.risk
        share = min(settings.partial_fraction, t.remaining)
        legs.append(_exit(t, candle.end, "partial", price, share))
        t = replace(t, partial=True, remaining=round(t.remaining - share, 6))
        confirmed, why = breakout(t, candle, before, rows, settings)
        if t.remaining <= EPSILON:
            t = replace(t, closed=True)
        elif confirmed:
            t = replace(t, runner=True)
            note = f"breakout confirmed ({why}): the runner trails"
        else:
            note = f"no breakout ({why}): the trade ends at the partial"
            close_all("no breakout", price)
        if t.closed:
            return _done(t, legs), legs, note
    if t.runner:
        if t.target is not None and sign * (favourable - t.target) >= 0:
            close_all("target", t.target)
            return _done(t, legs), legs, note
        if candle.end.timestamp() % FIVE_MIN.total_seconds() == 0:
            trailed = trail(t, candle.close, swings_5m)
            if trailed is not None and sign * (trailed - t.stop) > 0:
                note = f"runner's stop trailed {t.stop:,.1f} -> {trailed:,.1f} (5 m swing)"
                t = replace(t, stop=trailed)
    if (
        not t.partial
        and settings.time_stop_candles > 0
        and t.candles >= settings.time_stop_candles
        and t.best_r < settings.time_stop_min_r
    ):
        close_all("time stop", candle.close)
    elif candle.end - t.entry_time >= timedelta(minutes=settings.runner_max_minutes):
        close_all("max time", candle.close)
    return _done(t, legs), legs, note


def trail(trade: ShadowTrade, close: float, swings_5m: Sequence[Swing]) -> float | None:
    """The last known 5-minute swing low below the close (a short: swing high above it)."""
    if trade.side == "buy":
        lows = [s for s in swings_5m if s.kind is SwingKind.LOW and s.price < close]
        return max(lows, key=lambda s: s.time).price if lows else None
    highs = [s for s in swings_5m if s.kind is SwingKind.HIGH and s.price > close]
    return max(highs, key=lambda s: s.time).price if highs else None


def _done(t: ShadowTrade, legs: list[Leg]) -> ShadowTrade:
    return replace(t, legs=t.legs + tuple(legs))


@dataclass(frozen=True)
class Result:
    r: float
    pnl_btc: float | None
    fees_btc: float | None
    """The result in BTC is after fees: pnl_btc already has them taken off."""


def leg_btc(trade: ShadowTrade, leg: Leg, settings: DefendedSettings) -> tuple[float, float] | None:
    """One exit's (P&L, fees) in BTC: its share of the amount x (1/entry - 1/exit), signed by
    the side, less the taker fee of its exit and its share of the entry's. None with no size."""
    if trade.amount_usd <= 0:
        return None
    part = trade.amount_usd * leg.fraction
    fees = part * settings.taker_fee / trade.entry + part * settings.taker_fee / leg.price
    gross = trade.sign * part * (1 / trade.entry - 1 / leg.price)
    return gross - fees, fees


def result(trade: ShadowTrade, settings: DefendedSettings) -> Result:
    """The trade's result in R and in BTC (inverse perpetual, taker fees on every fill): the sum
    of its exits' (`leg_btc`)."""
    legs = [leg_btc(trade, leg, settings) for leg in trade.legs]
    if trade.amount_usd <= 0 or any(x is None for x in legs):
        return Result(trade.result_r, None, None)
    pnl = sum(x[0] for x in legs if x is not None)
    fees = sum(x[1] for x in legs if x is not None)
    return Result(trade.result_r, round(pnl, 8), round(fees, 8))
