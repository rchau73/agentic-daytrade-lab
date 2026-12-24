"""The owner's manual orders from the monitor (#269, PRD E9 "Manual trading", C13): the pure rules.

`docs/product/decisions/2026-12-24-manual-trading-from-the-monitor.md`. No I/O and no clock: the
bot's manual desk (`bot/manual.py`) passes the last price, the 5-minute close's levels and the
walls, and sends what these functions decide.

- **The order type comes from the price** (`entry_order`). A long above the last price is a buy
  stop-limit (the bot's own entry order: the limit `limit_offset_ticks` past the trigger), below
  it a buy limit (a plain limit, not post-only: the owner is "buying a region", and a fill a
  tick early is still that region); at the last price, a limit. A short mirrors it. Or a market
  order of one slice.
- **The OCO bracket.** Every entry carries a stop `stop_points` (50) against its price (a
  market entry: against the last price) and a reduce-only target from the bot's exit rules
  (`rule_target`): the ladder of `trading/exits.py` (§5-§6: X1-X4 on the target side, the merge
  rule, the first level paying the fees, then X5, the next wall range's far edge), slice n
  taking the n-th exit. Only when no such level exists does the target go `target_points` (50)
  in the trade's favour. A target the owner moved is pinned: it no longer follows the re-reads.
- **The wrong side of the market** (`wrong_side`): a stop the price has already passed (a long's
  sell stop at or above the last price) would fire at once, a target there would fill at once
  (#262's guard), an entry moved across it would change type: each is refused with the reason.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from agentic_daytrade_lab.trading import exits

Side = Literal["buy", "sell"]
OrderKind = Literal["stop_limit", "limit", "market"]
Role = Literal["entry", "stop", "target"]
EPSILON = 1e-9


@dataclass(frozen=True)
class ManualSettings:
    """E9's numbers for the manual bracket (the owner's decision of 2026-12-24)."""

    stop_points: float = 50.0
    """`manual_stop_points`: the stop, this many USD against the entry."""
    target_points: float = 50.0
    """`manual_target_points`: the target when the exit rules give no level, in favour."""
    tick: float = 0.5  # BTC-PERPETUAL's price step
    limit_offset_ticks: int = 4
    """A stop-limit entry's limit, this many ticks past its trigger (the bot's entries')."""


DEFAULT_MANUAL = ManualSettings()


@dataclass(frozen=True)
class EntryOrder:
    """What one click sends: the order's kind, its trigger (a stop-limit's), its limit, and the
    bracket's stop. `price` is the clicked price (the last price for a market order)."""

    kind: OrderKind
    price: float
    trigger: float | None
    limit: float
    stop: float


@dataclass(frozen=True)
class RuleTarget:
    """A slice's target: its price, the levels it comes from ("X1", merged, "X5"; empty for the
    fallback) and why."""

    price: float
    levels: tuple[str, ...]
    reason: str


def on_tick(price: float, tick: float) -> float:
    """`price` on the tick grid (nearest)."""
    return round(round(price / tick) * tick, 8)


def entry_order(
    side: Side,
    price: float | None,
    last: float,
    market: bool,
    settings: ManualSettings = DEFAULT_MANUAL,
) -> EntryOrder:
    """The order a click at `price` sends with the last price at `last` (see the module)."""
    tick = settings.tick
    if market or price is None:
        ref = on_tick(last, tick)
        return EntryOrder("market", ref, None, ref, stop_for(side, ref, settings))
    at = on_tick(price, tick)
    beyond = at > last + EPSILON if side == "buy" else at < last - EPSILON
    if beyond:  # the move: a stop-limit that fills only if the price comes to it
        offset = settings.limit_offset_ticks * tick
        limit = at + offset if side == "buy" else at - offset
        return EntryOrder("stop_limit", at, at, limit, stop_for(side, at, settings))
    return EntryOrder("limit", at, None, at, stop_for(side, at, settings))


def stop_for(side: Side, entry: float, settings: ManualSettings = DEFAULT_MANUAL) -> float:
    """The bracket's stop: `stop_points` against the entry, on the tick."""
    points = settings.stop_points
    return on_tick(entry - points if side == "buy" else entry + points, settings.tick)


def fallback_target(side: Side, entry: float, settings: ManualSettings = DEFAULT_MANUAL) -> float:
    """The target when no exit level exists: `target_points` in favour, on the tick."""
    points = settings.target_points
    return on_tick(entry + points if side == "buy" else entry - points, settings.tick)


def exit_side(side: Side) -> exits.Side:
    return "long" if side == "buy" else "short"


def ladder(
    side: Side,
    slices: Sequence[exits.Slice],
    market: exits.Market5m | None,
    walls: Sequence[tuple[float, float]] = (),
    last: float | None = None,
    exit_settings: exits.ExitSettings = exits.DEFAULT_EXIT_SETTINGS,
) -> list[exits.Target]:
    """The manual trade's exits nearest first, as the bot's rules read them at the last
    5-minute close: X1-X4 on the target side (merged, beyond the average entry, past the trade's
    fees on its first slice), then X5 (the next wall range's far edge beyond the entry). A level
    the last price has already passed is left out (it would fill at once). Empty with no
    5-minute close or no slice."""
    if market is None or not slices:
        return []
    position = exits.Position(exit_side(side), tuple(slices))
    if position.size <= EPSILON:
        return []
    price = market.close if last is None else last
    position = exits.aim(position, walls, None, price)
    found = sorted(
        exits.targets(position, market, exit_settings),
        key=lambda t: t.price if side == "buy" else -t.price,
    )
    first = position.slices[0]
    out = [t for t in found if exits.pays_fees(position, first, t.price, exit_settings)]
    if position.x5 is not None:
        far = position.x5[1] if side == "buy" else position.x5[0]
        if all(abs(t.price - far) > EPSILON for t in out):
            out.append(exits.Target((exits.X5,), far))
    if last is not None:
        out = [t for t in out if not wrong_side("target", side, t.price, last)]
    return out


def rule_target(
    side: Side,
    rank: int,
    entry: float,
    targets: Sequence[exits.Target],
    settings: ManualSettings = DEFAULT_MANUAL,
) -> RuleTarget:
    """Slice `rank` (1: the trade's first live slice) takes the `rank`-th exit of `targets`
    (`ladder`); with none that far, `target_points` in favour of `entry`."""
    if 1 <= rank <= len(targets):
        target = targets[rank - 1]
        price = exits.limit_price(exit_side(side), target.price, settings.tick)
        names = "+".join(target.levels)
        return RuleTarget(price, target.levels, f"exit {rank} of the bot's rules: {names}")
    price = fallback_target(side, entry, settings)
    return RuleTarget(
        price, (), f"no exit level for slice {rank}: {settings.target_points:g} points in favour"
    )


def wrong_side(role: Role, side: Side, price: float, last: float) -> bool:
    """`price` for an order of a `side` trade (the trade's side, not the order's) is on the wrong
    side of the last price: a stop it has passed (fires at once), a target it has passed (fills
    at once). An entry is never on the wrong side: its kind follows the price."""
    if role == "stop":
        return price >= last - EPSILON if side == "buy" else price <= last + EPSILON
    if role == "target":
        return price <= last + EPSILON if side == "buy" else price >= last - EPSILON
    return False


def wrong_side_reason(role: Role, side: Side, price: float, last: float) -> str:
    what = "stop" if role == "stop" else "target"
    verb = "fire" if role == "stop" else "fill"
    where = (
        ("at or above" if side == "buy" else "at or below")
        if role == "stop"
        else ("at or below" if side == "buy" else "at or above")
    )
    return (
        f"refused: a {'long' if side == 'buy' else 'short'}'s {what} at {price:g} is {where} the "
        f"last price {last:g}: it would {verb} at once"
    )


def entry_move_refusal(kind: OrderKind, side: Side, price: float, last: float) -> str | None:
    """Why a pending entry cannot move to `price` (None: it can): a stop-limit moved to or past
    the last price would trigger at once, a limit moved past it would fill at once as a taker.
    Cancel it and click again: the kind follows the price."""
    if kind == "stop_limit":
        passed = price <= last + EPSILON if side == "buy" else price >= last - EPSILON
        if passed:
            return (
                f"refused: a {side} stop at {price:g} is on the wrong side of the last price "
                f"{last:g}: it would trigger at once (cancel it and place a limit)"
            )
    if kind == "limit":
        passed = price > last + EPSILON if side == "buy" else price < last - EPSILON
        if passed:
            return (
                f"refused: a {side} limit at {price:g} is past the last price {last:g}: it would "
                "fill at once (cancel it and place a stop)"
            )
    if kind == "market":
        return "refused: a market entry has filled; there is nothing to move"
    return None
