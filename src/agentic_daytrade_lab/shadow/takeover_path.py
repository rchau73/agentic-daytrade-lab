"""The bot's own path after a takeover, in shadow (PRD E9, decision 2026-12-28, item 6): pure.

Shadow only: nothing here places or changes an order. The live journaling is
`takeover_path_live.py`. No clock, no I/O: the bot's tick and the tests read the same code.

**What it is.** When the owner takes a bot trade over (`bot/takeover.py`), the bot stops managing
it. This shadow keeps managing a copy of it **as the bot would have**, from the position the
bot's exits held at the takeover (`TakenOver.position`: its slices, their stops, the exits'
ladder so far). Each later 30 s bar it plays today's live exit rules, unchanged, with the same
pure functions the live exits use (`exits.on_touch`, `exits.on_close_30s`, `exits.on_close_5m`,
`exits.aim`): the stops, the resting exits X1-X4, the break-even moves, X5's 30 s exception and
the runner. The exchange is played as the replay plays it (`shadow/first_exit_edge.py`, whose
`EdgeShadow` this extends with the live rules instead of the edge's): the stops first, a tick
worse, taker fee; resting exits a tick through their limit, maker fee; market exits at the close
a tick worse. It ends when its own path is flat (its last exit `final`).

**What it does not play** (said in each `shadow entry` line, `not_played`): the slices the
build had not placed yet, the re-entries and the flow exits (they read the flow every second,
which no pure exit function holds). The bot path is the position held at the takeover, managed
by the exit ladder. The bot's close-alls (C3, C9, C11) close it too while the live trade is
open: the bot would have obeyed them. The owner's Flatten does not (`bot.takeover.owners_close`).

**The figures** (each line's `state.path`), measured on both paths from the takeover on:

- `mae_pts`: the furthest the price went against the trade from the takeover price while the
  path held a position (a long's lowest low below it; a short's highest high above it), in
  points, 0 when it never went against. The owner's (`owner_mae_pts`) is measured on the same
  bars while the live trade was open, from its position as the bot read it.
- `risk_btc`: the most the path had at risk to its stops on any bar, in BTC: per open slice
  `size x (1/fill - 1/stop)` as a loss (0 once a stop is past the fill). The owner's is
  `owner_risk_btc`, from the live stops the owner moved.
- The P&L is each exit's (`pnl_btc`, net of its fee); `result_btc` on the last line is the
  exits after the takeover only: the entries' fees were paid before the takeover, on both paths.
"""

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any, Protocol

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.shadow import first_exit_edge as fe
from agentic_daytrade_lab.shadow.first_exit_edge import EPSILON, EdgeShadow, Side, sign_of
from agentic_daytrade_lab.trading import exits

SETUP = "bot path after takeover"
"""The shadow setup's name in the journal (`setup`), the analyst and the comparison."""
PREFIX = "T-"
NOT_PLAYED = ("slices not yet placed", "re-entries", "flow exits")


class Taken(Protocol):
    """What the shadow reads of the takeover (`bot.takeover.TakenOver`)."""

    @property
    def at(self) -> datetime: ...

    @property
    def price(self) -> float | None: ...

    @property
    def reason(self) -> str: ...

    @property
    def position(self) -> exits.Position | None: ...


def at_risk_btc(position: exits.Position) -> float:
    """What the open slices lose if every stop fills at its price, in BTC (0: none at risk)."""
    sign = sign_of(position.side)
    return sum(
        max(0.0, -sign * s.size * (1 / s.fill_price - 1 / s.stop))
        for s in position.open_slices
        if s.stop > 0 and s.fill_price > 0
    )


@dataclass
class BotPath(EdgeShadow):
    """One taken-over trade, managed in shadow by the bot's live exit rules."""

    taken_at: datetime | None = None
    takeover_price: float | None = None
    reason: str = "other"
    mae_pts: float = 0.0
    risk_max_btc: float = 0.0
    owner_mae_pts: float = 0.0
    owner_risk_btc: float = 0.0
    owner_done: bool = False

    @property
    def id(self) -> str:
        return f"{PREFIX}{self.number}"

    def track(self, candle: Candle, owner: exits.Position | None) -> None:
        """The bar's adverse extreme against each path still holding, and each one's risk."""
        adverse = candle.low if self.side == "long" else candle.high
        against = (
            max(0.0, sign_of(self.side) * (self.takeover_price - adverse))
            if self.takeover_price is not None
            else 0.0
        )
        if self.position.size > EPSILON:
            self.mae_pts = max(self.mae_pts, against)
            self.risk_max_btc = max(self.risk_max_btc, at_risk_btc(self.position))
        if owner is not None and owner.size > EPSILON:
            self.owner_mae_pts = max(self.owner_mae_pts, against)
            self.owner_risk_btc = max(self.owner_risk_btc, at_risk_btc(owner))

    def state(self) -> dict[str, Any]:
        out = super().state()
        out.update(
            setup=SETUP,
            size_note=f"live trade {self.number} as the bot held it at the takeover: no order",
            path=self.path(),
        )
        return out

    def path(self) -> dict[str, Any]:
        """The comparison's figures (the module), and what a restart takes back."""
        return {
            "taken_over_at": self.taken_at,
            "takeover_price": self.takeover_price,
            "reason": self.reason,
            "mae_pts": round(self.mae_pts, 2),
            "risk_btc": self.risk_max_btc,
            "owner_mae_pts": round(self.owner_mae_pts, 2),
            "owner_risk_btc": self.owner_risk_btc,
            "owner_done": self.owner_done,
            "not_played": list(NOT_PLAYED),
        }


def start(
    number: int,
    side: Side,
    decided_at: datetime,
    taken: Taken,
    position: exits.Position,
) -> BotPath:
    """The bot path from the position held at the takeover: its open slices, their stops."""
    f = BotPath(
        number=number,
        side=side,
        decided_at=decided_at,
        since=taken.at,
        position=position,
        taken_at=taken.at,
        takeover_price=taken.price,
        reason=taken.reason,
    )
    for s in position.slices:
        if s.filled > EPSILON:
            f.joined.add(s.label)
    held = position.open_slices
    f.filled_usd = sum(s.size for s in held)
    f.risk_btc = at_risk_btc(position)
    if held:
        stops = [s.stop for s in held]
        f.initial_stop = min(stops) if side == "long" else max(stops)
    return f


def restore(record: Mapping[str, Any]) -> BotPath:
    """The bot path as its last journal line left it (a restart); raises KeyError, TypeError or
    ValueError on a line it cannot read."""
    base = fe.restore(record)
    path = record["state"]["path"]
    taken = path.get("taken_over_at")
    price = path.get("takeover_price")
    return BotPath(
        **{f.name: getattr(base, f.name) for f in fields(EdgeShadow)},
        taken_at=_time(taken) if taken else None,
        takeover_price=float(price) if price is not None else None,
        reason=str(path.get("reason") or "other"),
        mae_pts=float(path["mae_pts"]),
        risk_max_btc=float(path["risk_btc"]),
        owner_mae_pts=float(path["owner_mae_pts"]),
        owner_risk_btc=float(path["owner_risk_btc"]),
        owner_done=bool(path.get("owner_done")),
    )


def _time(x: Any) -> datetime:
    return x if isinstance(x, datetime) else datetime.fromisoformat(str(x))
