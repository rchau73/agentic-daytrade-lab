"""The direction shadows on the bot (PRD v3.48, decision 2026-12-30): recorded and journaled,
never an order, and the live trade unchanged.

- The sigma distance and the Wyckoff phase ride on every 5-minute decision's line, the blocked
  ones too; no sigma for the day is null with its reason, never a zero.
- The same full trade of `tests/test_bot.py` with the shadows on and off: the orders sent are
  identical, and so is every journal line but the shadows' and the recorded fields.
- In negative gamma the live bot does not buy at the put range: no order at all. The shadow
  "sigma defence" buys it (the range holds -1 sigma), fills in simulation, is stopped, and
  journals its decision, its fill and its result net of fees; "phase A" stands aside (no live
  look-to). The monitor reads both beside the live decision.

No network: `FakeDeribit`, the stores written as the recorders write them."""

import math
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.gexlevels import NEGATIVE
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import SigmaStore, WallStore
from agentic_daytrade_lab.monitor.shadow import ShadowReader
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.shadow.direction_live import DECISION, DirectionShadows
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401 (the scenarios' autouse fixtures)
    DAY,
    NOON,
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    ms,
    open_trade,
    run,
    wall_row,
)
from tests.test_bot_edge_shadow import a_full_trade

OPEN, SD = 44_000.0, 480.0
"""The day's sigma: -1 sigma at 43,520, inside the put range 43,300-43,700."""
ORDERS = ("private/buy", "private/sell", "private/edit", "private/cancel")


def sigma_row() -> SigmaRow:
    midnight = NOON.replace(hour=0)
    iv = SD * math.sqrt(365) / OPEN
    return SigmaRow(DAY, midnight, "BTC", OPEN, 44_000.0, iv, SD, iv_at=midnight)


class DirectionWorld(World):
    """`World` whose bot carries the direction shadows, or not, in a gamma regime."""

    direction: bool = False
    regime: str | None = None

    def write(self, now: datetime) -> None:
        super().write(now)
        if self.regime is not None:  # the minute's walls row, in this regime
            row = replace(wall_row(now.replace(second=0, microsecond=0)), regime=self.regime)
            WallStore(self.root).append(row)

    async def start(self, now: Any, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        journal = BotJournal(self.root, "BTC")
        stores = Stores(self.root, "BTC", INSTRUMENT)
        self.bot = Bot(
            self.client,
            stores,
            journal,
            Control(self.root, "BTC"),
            exit_settings=self.exit_settings,
            direction=DirectionShadows(stores, journal) if self.direction else None,
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot


def world_at(root: Path, *, direction: bool, sigma: bool = True, regime: str | None = None) -> Any:
    w = DirectionWorld.at_noon(root)
    w.direction, w.regime = direction, regime
    if regime is not None:
        w.write(w.candles[-1].end)
    if sigma:
        SigmaStore(root).write(sigma_row())
    return w


def is_direction(line: dict[str, Any]) -> bool:
    return line.get("setup") in dr.SETUPS


def without_recorded(line: dict[str, Any]) -> dict[str, Any]:
    if "decision" in line and "event" not in line:
        return {k: v for k, v in line.items() if not k.startswith(("sigma_", "wyckoff_"))}
    return line


def decisions(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [x for x in lines if "decision" in x and "event" not in x]


def test_the_live_trade_is_the_same_fill_for_fill_with_the_shadows_on(tmp_path: Path) -> None:
    def outcome(root: Path, on: bool) -> tuple[list[Any], list[dict[str, Any]]]:
        w = world_at(root, direction=on)
        run(lambda: a_full_trade(w))
        return [(r.method, r.params) for r in w.fake.requests], w.lines()

    off_calls, off_lines = outcome(tmp_path / "off", False)
    on_calls, on_lines = outcome(tmp_path / "on", True)
    assert on_calls == off_calls
    assert [without_recorded(x) for x in on_lines if not is_direction(x)] == off_lines
    [noon] = [x for x in decisions(on_lines) if x["time"] == NOON.isoformat()]
    assert noon["decision"] == "look to buy"
    assert noon["sigma_level"] == "-1\u03c3" and noon["sigma_widths"] == 0.0
    assert noon["sigma_bp"] is not None and noon["sigma_missing"] is None
    assert "wyckoff_phase" in noon  # recorded, whatever the phase
    shadow = [x for x in on_lines if is_direction(x)]
    assert all(x["shadow"] is True for x in shadow)
    assert all(isinstance(x["trade"], str) for x in shadow if "trade" in x)
    made = [x for x in shadow if x["event"] == DECISION and x["setup"] == dr.SIGMA_DEFENCE]
    sd = next(x for x in made if x["decision_time"] == NOON.isoformat())
    assert (sd["side"], sd["verdict"]) == ("buy", "enter")  # the live side: the same build
    [opened] = [x for x in off_lines if x.get("event") == "trade"]
    assert sd["live"]["trade"] == opened["trade"] and sd["opens"] == f"SD-{opened['trade']}"


def test_no_sigma_for_the_day_is_recorded_missing(tmp_path: Path) -> None:
    w = world_at(tmp_path, direction=True, sigma=False)

    async def scenario() -> None:
        await w.start(NOON - timedelta(seconds=10))
        await w.tick(NOON + timedelta(milliseconds=200))
        assert w.client is not None
        await w.client.close()

    run(scenario)
    [noon] = [x for x in decisions(w.lines()) if x["time"] == NOON.isoformat()]
    assert noon["sigma_missing"] == dr.NO_SIGMA
    assert noon["sigma_level"] is None and noon["sigma_widths"] is None and noon["sigma_bp"] is None
    sd = next(x for x in w.events(DECISION) if x["setup"] == dr.SIGMA_DEFENCE)
    assert (sd["side"], sd["verdict"], sd["reason"]) == (None, "stand aside", dr.NO_SIGMA)


def test_negative_gamma_the_live_stays_out_and_the_sigma_shadow_buys_without_an_order(
    tmp_path: Path,
) -> None:
    w = world_at(tmp_path, direction=True, regime=NEGATIVE)

    async def scenario() -> None:
        bot = await w.start(NOON - timedelta(seconds=10))
        await w.tick(NOON + timedelta(milliseconds=200))
        assert bot.trade is None  # negative gamma: no buys at the put range
        await w.close(43_650.0)  # the shadow's buy-stop at 43,600 trades: a simulated fill
        await w.close(43_640.0)
        await w.close(43_000.0, low=42_990.0)  # through the stop
        assert bot.trade is None
        assert w.client is not None
        await w.client.close()

    run(scenario)
    assert not [r for r in w.fake.requests if r.method in ORDERS]  # never an order
    lines = w.lines()
    [noon] = [x for x in decisions(lines) if x["time"] == NOON.isoformat()]
    assert noon["decision"] == "nothing" and noon["reason"].startswith("negative gamma")
    assert noon["sigma_level"] == "-1\u03c3"  # a blocked decision records it too
    made = {x["setup"]: x for x in w.events(DECISION) if x["decision_time"] == NOON.isoformat()}
    sd, pa = made[dr.SIGMA_DEFENCE], made[dr.PHASE_A]
    assert (sd["side"], sd["verdict"], sd["regime"]) == ("buy", "enter", NEGATIVE)
    assert sd["live"]["action"] == "nothing" and sd["live"]["trade"] is None
    assert (pa["side"], pa["verdict"]) == (None, "stand aside")
    trade = [x for x in lines if x.get("trade") == sd["opens"]]
    assert trade and trade[0]["event"] == "shadow entry"
    assert all(x["shadow"] is True and x["setup"] == dr.SIGMA_DEFENCE for x in trade)
    final = [x for x in trade if x["event"] == "shadow exit" and x.get("final")]
    assert len(final) == 1 and final[0]["exit"] == "stop" and final[0]["result_btc"] < 0
    assert final[0]["state"]["sigma_band"] == "under 0.5 width"
    assert final[0]["state"]["regime"] == NEGATIVE

    day = ShadowReader(tmp_path, "BTC").day(DAY, NOON + timedelta(hours=1))
    shown = {d.setup: d for d in day.decisions}
    assert shown["sigma defence"].opens == sd["opens"] and shown["sigma defence"].side == "buy"
    assert shown["sigma defence"].live_action == "nothing"
    assert shown["sigma defence"].sigma_level == "-1\u03c3"
    assert shown["phase A"].verdict == "stand aside"
    [t] = [t for t in day.trades if t.setup == "sigma defence"]
    assert t.id == sd["opens"] and t.status == "closed" and t.result_btc is not None
    assert t.regime == NEGATIVE and t.sigma_band == "under 0.5 width"
