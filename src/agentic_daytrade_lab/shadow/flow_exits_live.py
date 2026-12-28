"""The flow-trailed last target and the exit on reversal, journaled beside the live trade (#248).

Shadow only (E4 §6, PRD v3.28): `FlowExitShadow` holds the stores (read only) and the journal,
never an order client. The bot's loop calls `tick(now, trade, position)` after its own work with
its open trade and its `position` method (the position as the exits see it, read only on a new
close); a failure here is logged and never reaches the bot. The rules are `flow_exits.py`; this
file keeps the shadow position and writes the lines.

**The shadow position.** When the live trade has filled slices the shadow follows it (one
`shadow entry`, id `F-<trade>`): every live slice is a shadow slice with its live stop.

- The slices whose live exit is X5 (the last target, `exits.resting_exits`) are held by the
  **trailed target**: from then on only the shadow closes them, at the trailed target, at the
  reversal, or at their last live stop (a stop the price trades through).
- The other slices, the runner included, follow the live trade: when the live exits close one,
  the shadow drops it too (the same exit in both).
- The **reversal** closes every slice still open in shadow, the runner included, at the 5-minute
  close (a tick worse, the taker fee), and the shadow trade ends.

Each **30 s close** (as the bot reads them, a few per tick: `budget.py`, #290): the trail reads
the bar (its high for a long), the decayed aggression share from the 30 s candles' buy and sell
volume, the last 5-minute close's EMA 9 and ATR; a step writes a `shadow update`, a hit a
`shadow exit` (`trailed target`). Each **5-minute close**: the ladder is read again from the
walls known then, and the reversal from the 5-minute candles, EMA 9, SMA 20, the ATR and the
day's sigma row (`sigma` store: open and sd).

**Journal lines** (`shadow: true`, `setup` "flow exit", `trade` the string id, never the live
trade's int, so the books never count them; `live_trade` names the live trade):

| `event`         | when                                                                      |
|-----------------|---------------------------------------------------------------------------|
| `shadow entry`  | the shadow starts following the live trade (its slices, the ladder)       |
| `shadow update` | the trail started, or stepped (from, to, the inputs)                      |
| `shadow exit`   | `trailed target`, `reversal exit` (all slices, `runner` true when the     |
|                 | runner was open), `stop`, or `live exit` (the rest followed the live      |
|                 | exits); each with the slices it closes, the would-be price, P&L after fees |

A restart starts following the open trade again (a new `shadow entry` for the same id).
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import FIVE_MIN, THIRTY_S, Stores
from agentic_daytrade_lab.data.candles import Candle, bucket_start
from agentic_daytrade_lab.data.indicators import SWING_FRACTAL, indicator_set
from agentic_daytrade_lab.data.store import SigmaStore
from agentic_daytrade_lab.shadow import flow_exits as fx
from agentic_daytrade_lab.shadow.budget import CloseBudget
from agentic_daytrade_lab.shadow.flow_exits import (
    DEFAULT_FLOW_EXITS,
    FlowExitSettings,
    ShadowExit,
    ShadowSlice,
    Side,
    Trail,
)
from agentic_daytrade_lab.trading import exits
from agentic_daytrade_lab.trading.entries import Build

log = logging.getLogger(__name__)

ENTRY = "shadow entry"
UPDATE = "shadow update"
EXIT = "shadow exit"
HISTORY = timedelta(days=2)
TAKER_FEE = 0.0005
MAKER_FEE = 0.0


PositionSource = Callable[[], exits.Position | None]
"""The bot's open position as the exits see it (`Bot.position`)."""


class LiveTrade(Protocol):
    """What the shadow reads of the bot's open trade (`bot.trader.OpenTrade`)."""

    trade: int
    build: Build

    @property
    def side(self) -> Side: ...


@dataclass
class _Followed:
    number: int
    id: str
    side: Side
    decided_at: datetime
    since: datetime
    slices: dict[str, ShadowSlice] = field(default_factory=dict)
    trail: Trail | None = None
    exits: list[ShadowExit] = field(default_factory=list)
    risk_btc: float = 0.0
    initial_stop: float = 0.0
    done: bool = False

    @property
    def open(self) -> list[ShadowSlice]:
        return [s for s in self.slices.values() if s.size > fx.EPSILON]


@dataclass(frozen=True)
class _Market:
    time: datetime
    candles: tuple[Candle, ...]
    ema9: float | None
    sma20: float | None
    atr: float | None
    market: exits.Market5m


class FlowExitShadow:
    """The flow-exit shadow of one asset's live trade: stores and a journal in, lines out."""

    def __init__(
        self,
        stores: Stores,
        journal: BotJournal,
        settings: FlowExitSettings = DEFAULT_FLOW_EXITS,
        *,
        taker_fee: float = TAKER_FEE,
        swing_fractal: int = SWING_FRACTAL,
    ) -> None:
        self.stores = stores
        self.journal = journal
        self.settings = settings
        self.taker_fee = taker_fee
        self.swing_fractal = swing_fractal
        self.sigma = SigmaStore(stores.root)
        self.last_30s: datetime | None = None
        self.budget = CloseBudget()
        """The closes one tick reads (#290): the oldest first, the rest at the next ticks."""
        self.followed: _Followed | None = None
        self._market: _Market | None = None

    # --- the clock -------------------------------------------------------------------------------

    def tick(self, now: datetime, trade: LiveTrade | None, position: PositionSource) -> None:
        """Every 30 s close written since the last one; never raises. `position` is the bot's
        `position` method: called here, inside the guard, only when a close is to be read."""
        try:
            self._tick(now, trade, position)
        except Exception:
            log.exception("flow exits shadow: tick failed; the next one reads again")

    def _tick(self, now: datetime, trade: LiveTrade | None, position: PositionSource) -> None:
        if not self.settings.enabled:
            return
        if self.last_30s is None:
            last = self.stores.last_closed(THIRTY_S, now)
            self.last_30s = last.end if last else bucket_start(now, THIRTY_S)
        if now < self.last_30s + THIRTY_S:
            return
        found = self.stores.closed(THIRTY_S, self.last_30s, now)[: self.budget.max_closes]
        held = position() if found and trade is not None else None
        self.budget.run(found, lambda candle: self.on_close(candle, trade, held))

    def on_close(
        self, candle: Candle, trade: LiveTrade | None, position: exits.Position | None
    ) -> None:
        """One 30 s close with the live trade as the bot holds it after that close."""
        self.last_30s = candle.end
        now = candle.end
        five = now == bucket_start(now, FIVE_MIN)
        if five or self._market is None:
            self._market = self._read_market(now)
        f = self.followed
        if f is not None and (trade is None or trade.trade != f.number):
            self._live_gone(f, candle)
            f = self.followed
        if f is None and trade is not None and position is not None and position.open_slices:
            f = self._follow(trade, position, now)
        if f is None or f.done:
            return
        if trade is not None and position is not None and trade.trade == f.number:
            self._sync(f, position, now)
        self._stops(f, candle)
        self._trail(f, candle, position)
        if five and not f.done:
            self._reversal(f, now)
        self._maybe_end(f, candle)

    # --- following the live trade ---------------------------------------------------------------

    def _follow(self, trade: LiveTrade, position: exits.Position, now: datetime) -> _Followed:
        f = _Followed(
            number=trade.trade,
            id=f"F-{trade.trade}",
            side=trade.side,
            decided_at=trade.build.decided_at,
            since=now,
            initial_stop=trade.build.fixed_stop or min(s.stop for s in position.open_slices),
        )
        self.followed = f
        self._sync(f, position, now)
        f.risk_btc = sum(
            sl.size * abs(1 / sl.fill_price - 1 / sl.stop)
            + sl.size * self.taker_fee * 2 / sl.fill_price
            for sl in f.open
        )
        self._write(now, ENTRY, f, reason=(
            f"the shadow follows live trade {f.number}: {len(f.open)} slices; the last target "
            "follows the flow and a reversal closes the whole trade (never an order)"
        ))  # fmt: skip
        return f

    def _sync(self, f: _Followed, position: exits.Position, now: datetime) -> None:
        """New live slices join; slices the live exits closed are dropped unless the trailed
        target holds them; every held slice takes its live stop."""
        live = {s.label: s for s in position.slices}
        roles = self._roles(position)
        for label, s in live.items():
            runner, last = roles.get(label, (False, False))
            have = f.slices.get(label)
            if have is None:
                if s.size > fx.EPSILON:
                    f.slices[label] = ShadowSlice(label, s.fill_price, s.size, s.stop, runner, last)
                continue
            if have.size <= fx.EPSILON:
                continue
            if have.last_target:
                f.slices[label] = replace(have, stop=s.stop if s.size > fx.EPSILON else have.stop)
            elif s.size <= fx.EPSILON:
                f.slices[label] = replace(have, size=0.0)  # followed the live exit
            else:
                f.slices[label] = replace(
                    have, size=s.size, stop=s.stop, runner=runner, last_target=last
                )

    def _roles(self, position: exits.Position) -> dict[str, tuple[bool, bool]]:
        """label -> (the runner, held by the last target X5)."""
        market = self._market.market if self._market is not None else None
        out: dict[str, tuple[bool, bool]] = {}
        if market is None:
            return out
        try:
            resting = exits.resting_exits(position, market)
        except (ValueError, KeyError):
            return out
        allocated: set[str] = set()
        for r in resting:
            for label, _ in r.allocations:
                allocated.add(label)
                if r.levels == (exits.X5,):
                    out[label] = (False, True)
        if exits.has_runner(position) and position.open_slices:
            # the runner is the last slice in the exits' own order (`exits._ordered`)
            runner = exits._ordered(position)[-1]
            if runner.label not in allocated:
                out[runner.label] = (True, False)
        return out

    def _live_gone(self, f: _Followed, candle: Candle) -> None:
        """The live trade ended (or another began): the slices that followed it end with it;
        the ones the trailed target holds stay in shadow until it, the reversal or a stop."""
        for label, s in list(f.slices.items()):
            if not s.last_target and s.size > fx.EPSILON:
                f.slices[label] = replace(s, size=0.0)
        self._maybe_end(f, candle)
        if f.done or not f.open:
            self.followed = None

    # --- the rules -------------------------------------------------------------------------------

    def _stops(self, f: _Followed, candle: Candle) -> None:
        sign = fx.sign_of(f.side)
        adverse = candle.low if f.side == "long" else candle.high
        hit = [s for s in f.open if s.last_target and sign * (adverse - s.stop) <= 0]
        if not hit:
            return
        price = hit[0].stop - sign * self.settings.tick
        self._exit(f, candle.end, "stop", price, hit, self.taker_fee,
                   f"the trailed slices' stop {hit[0].stop:,.1f} traded")  # fmt: skip

    def _trail(self, f: _Followed, candle: Candle, position: exits.Position | None) -> None:
        m = self._market
        if f.trail is None:
            x5 = position.x5 if position is not None else None
            walls = self.stores.walls_at(candle.end)
            if x5 is None or walls is None or not any(s.last_target for s in f.open):
                return
            rungs = fx.ladder(f.side, exits.wall_ranges(walls, f.side), x5)
            f.trail = fx.start_trail(f.side, rungs)
            if f.trail is None:
                return
            self._write(candle.end, UPDATE, f, reason=(
                f"the trailed target starts at the {f.trail.target.name} "
                f"{f.trail.target.price:,.1f} (wall {f.trail.target.wall:,.0f})"
            ))  # fmt: skip
        elif candle.end == bucket_start(candle.end, FIVE_MIN):
            walls = self.stores.walls_at(candle.end)
            if walls is not None and f.trail.rungs:
                first = f.trail.rungs[0]
                ranges = exits.wall_ranges(walls, f.side)
                base = next((r for r in ranges if r[0] <= first.wall <= r[1]), None)
                if base is not None:
                    f.trail = f.trail.extend(fx.ladder(f.side, ranges, base))
        if m is None or not any(s.last_target for s in f.open):
            return
        share = self._share(f.side, candle.end)
        last5 = m.candles[-1] if m.candles else None
        strong = fx.flow_strong(f.side, share, last5, m.ema9, self.settings)
        move = fx.trail_step(f.trail, time=candle.end, high=candle.high, low=candle.low,
                             atr=m.atr, strong=strong, share=share, s=self.settings)  # fmt: skip
        f.trail = move.trail
        for step in move.steps:
            self._write(candle.end, UPDATE, f, step={
                "from": step.before.price, "from_name": step.before.name,
                "to": step.after.price, "to_name": step.after.name,
                "price": step.price, "atr": round(step.atr, 2),
                "share": None if share is None else round(share, 3),
                "ema9": m.ema9,
            }, reason=(
                f"strong flow (share {share:.2f}) and no return to EMA 9: the price "
                f"{step.price:,.1f} came within {self.settings.trail_k_atr:g} ATR of the "
                f"{step.before.name} {step.before.price:,.1f}; the target steps to the "
                f"{step.after.name} {step.after.price:,.1f}"
            ))  # fmt: skip
        if move.hit is not None:
            held = [s for s in f.open if s.last_target]
            self._exit(f, candle.end, fx.TRAILED, move.hit.price, held, MAKER_FEE, (
                f"the trailed target, the {move.hit.name} {move.hit.price:,.1f}, traded without "
                f"strong flow ({len(f.trail.steps)} steps)"
            ))  # fmt: skip

    def _reversal(self, f: _Followed, now: datetime) -> None:
        m = self._market
        if m is None or not m.candles or m.candles[-1].end != now:
            return
        row = self._sigma_row(now)
        check = fx.reversal(
            f.side, m.candles, ema9=m.ema9, sma20=m.sma20, atr=m.atr,
            sigma_open=None if row is None else row.open,
            sigma_sd=None if row is None else row.sd, s=self.settings,
        )  # fmt: skip
        if check is None or not check.fired:
            return
        out = fx.reversal_exit(f.side, f.open, check, self.taker_fee, self.settings.tick)
        self._record(f, out, inputs=check.inputs())

    def _maybe_end(self, f: _Followed, candle: Candle) -> None:
        if f.done or f.open:
            return
        if not f.exits or f.exits[-1].time != candle.end:
            # the last slices followed the live exits: the shadow trade ends with them
            self._record(f, ShadowExit(candle.end, fx.FOLLOWED, candle.close, (), 0.0, 0.0,
                                       "the rest followed the live exits"))  # fmt: skip
        f.done = True
        self.followed = None

    # --- reading ----------------------------------------------------------------------------------

    def _read_market(self, now: datetime) -> _Market | None:
        try:
            history = self.stores.closed(FIVE_MIN, now - HISTORY, now)
            if not history:
                return None
            ind = indicator_set(history, self.swing_fractal)
            market = exits.market_5m(ind, now)
        except ValueError:
            return None
        return _Market(market.time, market.candles, market.ema9, market.sma20, market.atr, market)

    def _share(self, side: Side, now: datetime) -> float | None:
        half = self.settings.trail_half_life_s
        rows = self.stores.closed(THIRTY_S, now - timedelta(seconds=10 * half), now)
        return fx.decayed_share(((c.end, c.buy_volume, c.sell_volume) for c in rows), side, now,
                                half)  # fmt: skip

    def _sigma_row(self, now: datetime) -> Any:
        day = now.astimezone(UTC).date()
        if now.astimezone(UTC).time() == datetime.min.time():
            day = (now - timedelta(seconds=1)).astimezone(UTC).date()  # 00:00 closes yesterday
        row = self.sigma.read(self.stores.asset, day)
        return None if row is None or row.time > now else row

    # --- writing ----------------------------------------------------------------------------------

    def _exit(self, f: _Followed, at: datetime, label: str, price: float,
              slices: Sequence[ShadowSlice], fee: float, reason: str) -> None:  # fmt: skip
        pnl, paid = fx.close_slices(f.side, slices, price, fee)
        self._record(f, ShadowExit(at, label, price, tuple(slices), pnl, paid, reason))

    def _record(self, f: _Followed, out: ShadowExit, **extra: Any) -> None:
        total = sum(s.size for s in f.slices.values() if s.size > fx.EPSILON) or 1.0
        fraction = sum(s.size for s in out.slices) / total
        closed = {s.label for s in out.slices}
        for label in closed:
            f.slices[label] = replace(f.slices[label], size=0.0)
        f.exits.append(out)
        final = not f.open
        result = sum(e.pnl_btc for e in f.exits)
        self._write(
            out.time,
            EXIT,
            f,
            exit=out.label,
            label=out.label,
            price=round(out.price, 2),
            fraction=round(fraction, 4),
            slices=[asdict(s) for s in out.slices],
            runner=out.runner,
            pnl_btc=out.pnl_btc,
            fee_btc=out.fee_btc,
            r=round(out.pnl_btc / f.risk_btc, 3) if f.risk_btc > 0 else 0.0,
            note=out.reason,
            final=final,
            result_btc=result if final else None,
            result_r=round(result / f.risk_btc, 3) if final and f.risk_btc > 0 else None,
            fees_btc=sum(e.fee_btc for e in f.exits) if final else None,
            **extra,
        )
        if final:
            f.done = True
            if self.followed is f:
                self.followed = None

    def _write(self, at: datetime, event: str, f: _Followed, **fields: Any) -> None:
        self.journal.write(at, event, shadow=True, trade=f.id, id=f.id, setup=fx.SETUP,
                           live_trade=f.number, side=_order_side(f.side), state=self._state(f),
                           **fields)  # fmt: skip

    def _state(self, f: _Followed) -> dict[str, Any]:
        held = list(f.slices.values())
        entered = [s for s in held if s.fill_price > 0]
        usd = sum(s.size for s in f.open)
        average = (
            sum(s.size for s in f.open) / sum(s.size / s.fill_price for s in f.open)
            if f.open
            else (entered[0].fill_price if entered else 0.0)
        )
        stop = (
            min((s.stop for s in f.open), default=f.initial_stop)
            if f.side == "long"
            else max((s.stop for s in f.open), default=f.initial_stop)
        )
        trail = f.trail
        return {
            "setup": fx.SETUP,
            "side": _order_side(f.side),
            "signal_time": f.decided_at,
            "entry_time": f.since,
            "entry": round(average, 2),
            "stop": stop,
            "initial_stop": f.initial_stop,
            "risk": round(abs(average - f.initial_stop), 2),
            "amount_usd": usd,
            "size_note": f"live trade {f.number}'s slices: never an order",
            "score": 0.0,
            "target": None if trail is None else trail.target.price,
            "target_name": None if trail is None else trail.target.name,
            "steps": 0 if trail is None else len(trail.steps),
            "runner": any(s.runner for s in f.open),
            "slices": [asdict(s) for s in held],
        }


def _order_side(side: Side) -> str:
    return "buy" if side == "long" else "sell"
