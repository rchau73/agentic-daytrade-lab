"""The last target follows the flow; exit on reversal (E4 §6, PRD v3.28, #248): the pure rules.

Shadow only (tier 2, decision 2026-12-23): nothing here places or changes an order. The live
journaling is `flow_exits_live.py`; the replay is `research/flow_exits.py`. No clock, no I/O:
the same inputs give the same answer, so the bot's tick, the replay and the tests read the same
code.

**The flow-trailed last target** (`Trail`, `trail_step`). It is not the runner (the runner keeps
its own rule and can go further). The last target starts at the next wall range's near edge and
steps outward along the ladder (`ladder`), for a long:

    range low -> the wall -> range top -> the next wall's range low -> its wall -> ...

A short mirrors it (range top -> wall -> range low -> the next put range's top ...). The wall is
the range's middle (the ranges are built symmetric around the strike). The target steps each time
the price comes within `trail_k_atr` x the 5-minute ATR of it **while the flow is strong**
(`flow_strong`): the trade's side leads the decayed aggression (its share of the buy + sell
volume, decayed with `trail_half_life_s`, at least `trail_share`) and the last closed 5-minute
candle did not come back to EMA 9 (a long: its low above EMA 9). Without strong flow a target the
price trades through by a tick is hit: the slices it holds exit there (a resting limit).

**The exit on reversal** (`reversal`): at a 5-minute close, all three together:

- (a) **the flow turned**: the candle's aggression balance against the trade is at least
  `reversal_balance_ratio` x the average 5-minute volume of the `volume_lookback` candles before
  it, or the last `reversal_run` candles all had the balance against the trade while the price
  still extended (the close beyond the close before the run);
- (b) **stretched**: the close is at least `stretch_atr` x the ATR beyond EMA 9 and beyond SMA 20
  on the trade's side;
- (c) **near a daily sigma level**: the close, in sigma from the 00:00 UTC open (the `sigma` store),
  within `sigma_band` of a whole level at least `sigma_min_level` on the trade's side.

It closes the **whole trade**: every open slice, the runner included (the owner, 2026-12-23).
It is an exit only: no reversal trade. The balances are ratios of the volume, so one setting
reads Deribit's USD and Binance's BTC alike.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Literal

from agentic_daytrade_lab.data.candles import Candle

Side = Literal["long", "short"]
EPSILON = 1e-9
SETUP = "flow exit"
"""The shadow setup's name in the journal (`setup`) and on the monitor."""
TRAILED = "trailed target"
REVERSAL = "reversal exit"
FOLLOWED = "live exit"
"""The exit labels: the trailed target hit, the reversal, the rest followed the live exits."""


@dataclass(frozen=True)
class FlowExitSettings:
    """Every threshold of the two rules. The defaults are the calibration's (see
    `docs/research/flow-trailed-exits.md`); the live shadow reads them from here."""

    enabled: bool = True
    trail_half_life_s: float = 300.0
    """The decay of the aggression the trail reads (seconds)."""
    trail_share: float = 0.55
    """Strong flow: the trade's side has at least this share of the decayed buy + sell volume."""
    trail_k_atr: float = 0.5
    """The target steps out when the price is within this x the 5-minute ATR of it."""
    reversal_balance_ratio: float = 0.5
    """(a) one candle: the balance against the trade >= this x the average 5-minute volume."""
    reversal_run: int = 3
    """(a) or this many candles in a row with the balance against the trade, the price extending."""
    stretch_atr: float = 2.0
    """(b) the close beyond EMA 9 and SMA 20 by at least this x the ATR."""
    sigma_band: float = 0.35
    """(c) within this many sigma of a whole sigma level."""
    sigma_min_level: int = 1
    """(c) the level is at least this many sigma from the open, on the trade's side."""
    volume_lookback: int = 20
    tick: float = 0.5


DEFAULT_FLOW_EXITS = FlowExitSettings()


def sign_of(side: Side) -> int:
    return 1 if side == "long" else -1


# --- the ladder and the trail --------------------------------------------------------------------


@dataclass(frozen=True)
class Rung:
    price: float
    name: str  # "range low", "wall", "range top"
    wall: float  # the range's wall (its middle)


def ladder(
    side: Side, ranges: Iterable[tuple[float, float]], first: tuple[float, float]
) -> tuple[Rung, ...]:
    """The trail's rungs from the wall range `first` (the last target's, X5) outward, through
    every range beyond it on the trade's side (the call ranges for a long, the put ranges for a
    short). A long: each range's low, its wall, its top; a short mirrors it."""
    if side == "long":
        chosen = sorted(r for r in {*ranges, first} if r[0] >= first[0] - EPSILON)
        out: list[Rung] = []
        for low, high in chosen:
            wall = (low + high) / 2
            out += [Rung(low, "range low", wall), Rung(wall, "wall", wall)]
            out.append(Rung(high, "range top", wall))
    else:
        chosen = sorted((r for r in {*ranges, first} if r[1] <= first[1] + EPSILON), reverse=True)
        out = []
        for low, high in chosen:
            wall = (low + high) / 2
            out += [Rung(high, "range top", wall), Rung(wall, "wall", wall)]
            out.append(Rung(low, "range low", wall))
    keep: list[Rung] = []
    for rung in out:  # never a step back: overlapping ranges keep the outward order
        if not keep or sign_of(side) * (rung.price - keep[-1].price) > EPSILON:
            keep.append(rung)
    return tuple(keep)


@dataclass(frozen=True)
class Step:
    time: datetime
    before: Rung
    after: Rung
    price: float  # the price that came within reach (the bar's high for a long)
    atr: float
    share: float | None


@dataclass(frozen=True)
class Trail:
    """The flow-trailed last target of one trade."""

    side: Side
    rungs: tuple[Rung, ...]
    index: int = 0
    steps: tuple[Step, ...] = ()
    hit_at: datetime | None = None

    @property
    def target(self) -> Rung:
        return self.rungs[self.index]

    @property
    def hit(self) -> bool:
        return self.hit_at is not None

    def extend(self, rungs: Sequence[Rung]) -> "Trail":
        """New wall rows: the rungs beyond the current target are read again (never a step
        back: the current target stays and the rungs behind it are kept)."""
        s = sign_of(self.side)
        ahead = [r for r in rungs if s * (r.price - self.target.price) > EPSILON]
        return replace(self, rungs=(*self.rungs[: self.index + 1], *ahead))


def start_trail(side: Side, rungs: Sequence[Rung]) -> Trail | None:
    return Trail(side, tuple(rungs)) if rungs else None


EMA9_ALPHA = 2 / (9 + 1)


def ema9_before(ema9_at_close: float, close: float) -> float:
    """EMA 9 as it stood before the candle: the EMA at its close with the close taken out
    (EMA_t = EMA_t-1 + a (close - EMA_t-1), a = 2 / 10)."""
    return (ema9_at_close - EMA9_ALPHA * close) / (1 - EMA9_ALPHA)


def flow_strong(
    side: Side,
    share: float | None,
    last: Candle | None,
    ema9: float | None,
    s: FlowExitSettings = DEFAULT_FLOW_EXITS,
) -> bool:
    """The trade's side leads the decayed aggression and the last closed 5-minute candle (`last`,
    `ema9` the EMA 9 at its close) did not come back to EMA 9: a long's low stayed above EMA 9 as
    it stood when the candle opened (a short's high below it). The EMA before the candle, not at
    its close: an impulse candle's own close lifts EMA 9 above its low, and that is no pullback."""
    if share is None or ema9 is None or last is None or share < s.trail_share:
        return False
    before = ema9_before(ema9, last.close)
    return last.low > before if side == "long" else last.high < before


@dataclass(frozen=True)
class TrailMove:
    trail: Trail
    steps: tuple[Step, ...] = ()
    hit: Rung | None = None


def trail_step(
    trail: Trail, *, time: datetime, high: float, low: float, atr: float | None, strong: bool,
    share: float | None = None, s: FlowExitSettings = DEFAULT_FLOW_EXITS,
) -> TrailMove:  # fmt: skip
    """One bar (a 30 s close): with strong flow the target steps out while the price is within
    `trail_k_atr` x ATR of it; then a target the bar traded through by a tick is hit."""
    if trail.hit:
        return TrailMove(trail)
    side = trail.side
    sign = sign_of(side)
    fav = high if side == "long" else low
    steps: list[Step] = []
    if strong and atr is not None and atr > 0:
        reach = s.trail_k_atr * atr
        while trail.index < len(trail.rungs) - 1 and sign * (trail.target.price - fav) <= reach:
            nxt = trail.rungs[trail.index + 1]
            steps.append(Step(time, trail.target, nxt, fav, atr, share))
            trail = replace(trail, index=trail.index + 1)
        trail = replace(trail, steps=(*trail.steps, *steps))
    if sign * (fav - trail.target.price) >= s.tick - EPSILON:
        return TrailMove(replace(trail, hit_at=time), tuple(steps), trail.target)
    return TrailMove(trail, tuple(steps))


def decayed_share(
    flow: Iterable[tuple[datetime, float, float]], side: Side, now: datetime, half_life_s: float
) -> float | None:
    """Our side's share of the decayed aggression: rows of (end, buy volume, sell volume) that
    ended by `now`, each weighed 2^(-age / half-life); None with no volume. Rows older than ten
    half-lives are left out."""
    ours = total = 0.0
    for end, buy, sell in flow:
        age = (now - end).total_seconds()
        if age < 0 or age > 10 * half_life_s:
            continue
        w = 2.0 ** (-age / half_life_s)
        ours += w * (buy if side == "long" else sell)
        total += w * (buy + sell)
    return ours / total if total > EPSILON else None


# --- the reversal --------------------------------------------------------------------------------


@dataclass(frozen=True)
class ReversalCheck:
    """The three conditions at one 5-minute close, with the figures each read."""

    time: datetime
    close: float
    fired: bool
    flow: bool
    stretch: bool
    sigma: bool
    balance: float  # the last candle's buy - sell, signed for the trade (negative: against it)
    balance_ratio: float | None  # the balance against the trade / the average volume
    run: int  # candles in a row with the balance against the trade, the last one included
    extending: bool
    ema9_atr: float | None
    sma20_atr: float | None
    z: float | None  # the close in sigma from the open, on the trade's side
    level: int | None
    reason: str = field(default="")

    def inputs(self) -> dict[str, float | int | bool | None]:
        return {
            "balance": round(self.balance, 2),
            "balance_ratio": _r(self.balance_ratio),
            "run": self.run,
            "extending": self.extending,
            "ema9_atr": _r(self.ema9_atr),
            "sma20_atr": _r(self.sma20_atr),
            "sigma_z": _r(self.z),
            "sigma_level": self.level,
            "flow": self.flow,
            "stretch": self.stretch,
            "near_sigma": self.sigma,
        }


def _r(x: float | None, n: int = 3) -> float | None:
    return None if x is None or not math.isfinite(x) else round(x, n)


@dataclass(frozen=True)
class ReversalInputs:
    """What the reversal reads at one 5-minute close, before any threshold."""

    time: datetime
    close: float
    balance: float  # the last candle's buy - sell, signed for the trade (negative: against it)
    balance_ratio: float | None  # the balance against the trade / the average volume before it
    run: int  # candles in a row with the balance against the trade, the last one included
    extends: tuple[bool, ...]  # [r - 1]: the close beyond the close r candles before (r = 1..5)
    ema9_atr: float | None
    sma20_atr: float | None
    z: float | None  # the close in sigma from the open, on the trade's side


def reversal_inputs(
    side: Side,
    candles: Sequence[Candle],
    *,
    ema9: float | None,
    sma20: float | None,
    atr: float | None,
    sigma_open: float | None,
    sigma_sd: float | None,
    lookback: int = DEFAULT_FLOW_EXITS.volume_lookback,
) -> ReversalInputs | None:
    """The figures at the last candle's close (`candles`: closed 5-minute candles, oldest first,
    with their buy and sell volume). None with no candle."""
    if not candles:
        return None
    sign = sign_of(side)
    last = candles[-1]
    against = [-sign * (c.buy_volume - c.sell_volume) for c in candles[-(lookback + 6) :]]
    before = candles[-1 - lookback : -1]
    avg = sum(c.volume for c in before) / len(before) if before else None
    run = 0
    for a in reversed(against):
        if a <= EPSILON:
            break
        run += 1
    extends = tuple(
        len(candles) > r and sign * (last.close - candles[-1 - r].close) > EPSILON
        for r in range(1, 6)
    )
    return ReversalInputs(
        time=last.end,
        close=last.close,
        balance=-against[-1],
        balance_ratio=against[-1] / avg if avg and avg > EPSILON else None,
        run=run,
        extends=extends,
        ema9_atr=sign * (last.close - ema9) / atr if ema9 is not None and atr else None,
        sma20_atr=sign * (last.close - sma20) / atr if sma20 is not None and atr else None,
        z=sign * (last.close - sigma_open) / sigma_sd
        if sigma_open is not None and sigma_sd
        else None,
    )


def decide(x: ReversalInputs, s: FlowExitSettings = DEFAULT_FLOW_EXITS) -> ReversalCheck:
    """The three conditions on the figures (`reversal_inputs`), with the reason."""
    one = x.balance_ratio is not None and x.balance_ratio >= s.reversal_balance_ratio
    r = s.reversal_run
    extending = x.run >= r and 1 <= r <= len(x.extends) and x.extends[r - 1]
    flow = one or extending
    e9, s20 = x.ema9_atr, x.sma20_atr
    stretch = e9 is not None and s20 is not None and min(e9, s20) >= s.stretch_atr
    level = None if x.z is None else round(x.z)
    near = (
        x.z is not None
        and level is not None
        and level >= s.sigma_min_level
        and abs(x.z - level) <= s.sigma_band + EPSILON
    )
    fired = flow and stretch and near
    ratio = x.balance_ratio
    parts = [
        (
            f"balance {_usd(x.balance)} against the trade"
            + (f" ({ratio:.2f}x the average volume)" if ratio is not None else "")
            + (f", {x.run} candles against while the price extended" if extending else "")
        ),
        "close-EMA 9 " + ("n/a" if e9 is None else f"{e9:+.2f} ATR")
        + ", close-SMA 20 " + ("n/a" if s20 is None else f"{s20:+.2f} ATR"),
        "sigma " + ("n/a" if x.z is None else f"{x.z:+.2f} (level {level})"),
    ]  # fmt: skip
    verdict = "reversal: exit the whole trade" if fired else "no reversal"
    return ReversalCheck(
        time=x.time,
        close=x.close,
        fired=fired,
        flow=flow,
        stretch=stretch,
        sigma=near,
        balance=x.balance,
        balance_ratio=ratio,
        run=x.run,
        extending=extending,
        ema9_atr=e9,
        sma20_atr=s20,
        z=x.z,
        level=level,
        reason=f"{verdict}: " + "; ".join(parts),
    )


def reversal(
    side: Side,
    candles: Sequence[Candle],
    *,
    ema9: float | None,
    sma20: float | None,
    atr: float | None,
    sigma_open: float | None,
    sigma_sd: float | None,
    s: FlowExitSettings = DEFAULT_FLOW_EXITS,
) -> ReversalCheck | None:
    """The reversal at the last candle's close: `reversal_inputs` then `decide`."""
    x = reversal_inputs(side, candles, ema9=ema9, sma20=sma20, atr=atr, sigma_open=sigma_open,
                        sigma_sd=sigma_sd, lookback=s.volume_lookback)  # fmt: skip
    return None if x is None else decide(x, s)


def _usd(x: float) -> str:
    return f"{x / 1e6:+.2f} M" if abs(x) >= 1e5 else f"{x:+,.0f}"


# --- the shadow position -------------------------------------------------------------------------


@dataclass(frozen=True)
class ShadowSlice:
    label: str
    fill_price: float
    size: float  # USD still open in shadow
    stop: float
    runner: bool = False
    last_target: bool = False  # held by the trailed target (its live exit is X5)


@dataclass(frozen=True)
class ShadowExit:
    time: datetime
    label: str  # TRAILED, REVERSAL, "stop"
    price: float
    slices: tuple[ShadowSlice, ...]
    pnl_btc: float  # net of the fee
    fee_btc: float
    reason: str

    @property
    def runner(self) -> bool:
        return any(s.runner for s in self.slices)


def close_slices(
    side: Side, slices: Sequence[ShadowSlice], price: float, fee_rate: float
) -> tuple[float, float]:
    """(P&L net of the fee, the fee) in BTC of closing `slices` at `price` (inverse contract)."""
    sign = sign_of(side)
    gross = sum(sign * sl.size * (1 / sl.fill_price - 1 / price) for sl in slices)
    fee = sum(sl.size * fee_rate / price for sl in slices)
    return gross - fee, fee


def reversal_exit(
    side: Side, slices: Sequence[ShadowSlice], check: ReversalCheck, taker_fee: float, tick: float
) -> ShadowExit:
    """The reversal closes every open slice, the runner included, at the close (market: a tick
    worse, the taker fee)."""
    open_ = tuple(sl for sl in slices if sl.size > EPSILON)
    price = check.close - sign_of(side) * tick
    pnl, fee = close_slices(side, open_, price, taker_fee)
    return ShadowExit(check.time, REVERSAL, price, open_, pnl, fee, check.reason)
