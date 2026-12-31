"""The 1DTE walls in shadow on the live bot (E1, E4 §2, PRD v3.50, decision 2026-12-31).

The study `docs/research/dte1-walls.md` (#439) was ITERATE, and it could not test the hours
before 08:00 UTC: the copied history never holds the day's own expiry. So the recorder stores the
1DTE walls every minute beside the 0DTE ones (`adl-walls record`, `data/walls_1dte/`, the same
response), and this shadow trades them, never placing an order.

**At each 5-minute close** (`decide`), after the live decision: the playbook's own decision
(`playbook.decide`, the same candle and higher-timeframe levels) on the newest 1DTE wall row, and
for a look-to the live build's copy (`entries.start_build` on it). It is queued for its close.

**The trade** is the direction shadows' `SimTrade` (`direction.py`): today's entries, gate,
stops and exits on the 30 s bars, with the 1DTE wall ranges (the zone, the wall ladder of the
exits). The bot's own walls never reach it: its stores read `walls_1dte/`.
- **Not played:** what the direction shadows leave out (`direction.NOT_PLAYED`), and the trend
  continuation: its watch is the live bot's, read on the 0DTE walls.

**Journal lines:** as the direction shadows' (`direction_live.py`), with `setup` "1DTE walls" and
`trade` `1D-<n>`. The decision line also carries the 1DTE row (`dte1_*`: expiry, wall range,
regime) and the live decision beside it, so the review can split by hour (before 08:00 UTC, the
hours the history could not test) and see how often the walls agree.
"""

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import Swing
from agentic_daytrade_lab.data.store import DTE1_WALLS, WallStore
from agentic_daytrade_lab.data.walls import WallRow
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.shadow.direction_live import DirectionSettings, DirectionShadows, Queued
from agentic_daytrade_lab.trading import entries, exits, playbook
from agentic_daytrade_lab.trading.playbook import Decision, Rule

log = logging.getLogger(__name__)

NO_ROW = "no 1DTE wall row"


def dte1_stores(stores: Stores) -> Stores:
    """The bot's stores with the 1DTE walls in place of its own: the candles and flow are the
    same files, read only."""
    view = Stores(stores.root, stores.asset, stores.instrument)
    view.walls = WallStore(stores.root, DTE1_WALLS)
    return view


def row_fields(row: WallRow | None) -> dict[str, Any]:
    """The 1DTE row on the decision line (`dte1_*`); a missing row is missing, never 0DTE's."""
    if row is None:
        return {"dte1_row": None}
    return {
        "dte1_row": row.time,
        "dte1_expiry": row.expiry,
        "dte1_reason": row.reason,
        "dte1_call_range": None if row.call_low is None else [row.call_low, row.call_high],
        "dte1_put_range": None if row.put_low is None else [row.put_low, row.put_high],
        "dte1_regime": row.regime,
    }


def shadow_decision(decision: Decision, swings: Sequence[Swing]) -> dr.ShadowDecision:
    """The playbook's decision on the 1DTE walls as a shadow decision: a look-to opens the live
    build's copy; a continuation, no decision or no build stands aside. Pure."""
    at = decision.time
    side = dr.live_side(decision)
    if side is None:
        return dr.ShadowDecision(dr.DTE1, at, None, decision.reason or "no decision")
    if decision.rule is Rule.CONTINUATION:
        return dr.ShadowDecision(dr.DTE1, at, None, "a continuation: not played on the 1DTE walls")
    try:
        build = entries.start_build(decision, dr.trade_number(at), swings=swings)
    except ValueError as error:
        return dr.ShadowDecision(dr.DTE1, at, None, f"{decision.reason}; no build: {error}")
    return dr.ShadowDecision(dr.DTE1, at, side, decision.reason, build)


class Dte1Shadow(DirectionShadows):
    """One asset's 1DTE walls shadow: the direction shadows' clock and trades, its own decision."""

    SETUPS = (dr.DTE1,)

    def __init__(
        self, stores: Stores, journal: BotJournal, settings: DirectionSettings | None = None
    ) -> None:
        super().__init__(dte1_stores(stores), journal, settings or DirectionSettings())

    def decide_dte1(
        self,
        now: datetime,
        candle: Candle,
        levels: Sequence[playbook.TimeframeLevels],
        *,
        swings: Sequence[Swing],
        live: Decision,
        live_trade: int | None,
        market: exits.Market5m | None,
    ) -> None:
        """The decision on the 1DTE walls at this close, applied when its bar is read; never
        raises. The live decision is passed for the line only."""
        if not self.settings.enabled:
            return
        try:
            self.market = market
            row = self.stores.walls_at(now)
            decision = playbook.decide(candle, row, levels, now)
            d = (
                shadow_decision(decision, swings)
                if row is not None
                else dr.ShadowDecision(dr.DTE1, live.time, None, NO_ROW)
            )
            if not (dr.at_wall(decision) or dr.at_wall(live) or d.side is not None):
                return  # between the ranges on both: no line
            reading: Mapping[str, Any] = {
                **row_fields(row),
                "dte1_action": decision.action.value,
                "dte1_rule": None if decision.rule is None else str(decision.rule),
            }
            live_fields = {
                "action": live.action.value,
                "rule": None if live.rule is None else str(live.rule),
                "reason": live.reason,
                "trade": live_trade,
            }
            regime = decision.snapshot.regime
            self.queue[live.time] = Queued((d,), regime, reading, live_fields, live_trade)
        except Exception:
            log.exception("1DTE shadow: the decision at %s was not queued", now)
