"""The flow state in shadow beside the live trade (#325): it journals, and changes nothing.

The same trade is run twice on the fake exchange, with the shadow off and on: the orders sent
and every journal line but the `flow state` ones are identical. No network: `FakeDeribit`, the
stores written as the recorders write them (`tests/test_bot.World`)."""

import itertools
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import FLOW_STATE, BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.shadow.flow_state import FlowStateShadow
from tests import test_bot
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import NOON, RUN, World, ms, open_trade, run

TURN = NOON + timedelta(seconds=60)
"""Before it the price falls under the buyers (absorbed: against the long), after it rises."""


def price_at(t: Any) -> float:
    seconds = (t - (NOON - timedelta(seconds=200))).total_seconds()
    if t < TURN:
        return 43_600.0 - 0.5 * seconds
    falls = (TURN - (NOON - timedelta(seconds=200))).total_seconds()
    return 43_600.0 - 0.5 * falls + 1.0 * (t - TURN).total_seconds()


def absorbing_rows(end: Any, buy: float = 60_000.0, sell: float = 10_000.0) -> list[FlowRow]:
    """The 120 rows up to `end`: buyers aggressive (the gate's go for a buy), the price falling
    under them until `TURN`, then rising with them."""
    rows = []
    for i in range(120, 0, -1):
        t = end - timedelta(seconds=i)
        mid = price_at(t + timedelta(seconds=1))
        rows.append(
            FlowRow(
                t,
                buy,
                sell,
                buy - sell,
                0.0,
                2,
                0.0,
                0.0,
                0.0,
                None,
                0,
                0.0,
                True,
                mid - 0.25,
                mid + 0.25,
                (),
                (),
                (),
                (),
                5.0,
                0.0,
                5.0,
                0.0,
                0.0,
                0.0,
            )
        )
    return rows


class ShadowWorld(World):
    """`World` whose bot carries the flow state's shadow, or not."""

    shadow_on: bool = False

    async def start(self, now: Any, run: str = RUN) -> Bot:
        self.client = self.new_client(run)
        journal = BotJournal(self.root, "BTC")
        self.bot = Bot(
            self.client,
            Stores(self.root, "BTC", INSTRUMENT),
            journal,
            Control(self.root, "BTC"),
            exit_settings=self.exit_settings,
            flow_state=FlowStateShadow(journal) if self.shadow_on else None,
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot


async def a_trade(world: ShadowWorld) -> None:
    """Two slices filled, then flow seconds between the closes (the gate reads each one)."""
    await open_trade(world)
    flow = FlowStore(world.root)
    for k in range(1, 40):
        at = world.candles[-1].end + timedelta(seconds=k % 29 + 1)
        if k % 29 == 0:
            await world.close(world.candles[-1].close)
            continue
        flow.write_recent(INSTRUMENT, absorbing_rows(at))
        flow.write_latest(INSTRUMENT, at, at)
        await world.tick(at + timedelta(milliseconds=200))
    assert world.client is not None
    await world.client.close()


def outcome(root: Path, shadow_on: bool) -> tuple[list[Any], list[dict[str, Any]]]:
    world = ShadowWorld.at_noon(root)
    world.shadow_on = shadow_on
    run(lambda: a_trade(world))
    calls = [(r.method, r.params) for r in world.fake.requests]
    return calls, world.lines()


def test_the_flow_state_journals_and_changes_no_order_and_no_other_line(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(test_bot, "flow_rows", absorbing_rows)
    off_calls, off_lines = outcome(tmp_path / "off", shadow_on=False)
    on_calls, on_lines = outcome(tmp_path / "on", shadow_on=True)
    assert on_calls == off_calls
    assert [x for x in on_lines if x.get("event") != FLOW_STATE] == off_lines
    states = [x for x in on_lines if x.get("event") == FLOW_STATE]
    assert not [x for x in off_lines if x.get("event") == FLOW_STATE]
    assert states, "the shadow wrote no flow state"
    first = states[0]
    assert first["trade"] == on_lines[0]["trade"] or isinstance(first["trade"], int)
    assert first["recorded_only"] is True and first["direction"] == "buy"
    assert first["previous"] is None
    assert first["state"] in ("turning", "against")  # buyers absorbed while the price fell
    assert first["absorption"] is True
    assert any("absorption" in e for e in first["evidence"])
    assert {"target", "stop", "reward_pts", "risk_pts", "rr"} <= set(first)
    # one line per change, never twice the same state in a row
    assert all(a["state"] != b["state"] for a, b in itertools.pairwise(states))
    json.dumps(states)  # the lines are plain JSON
