"""The 1DTE walls in shadow (PRD v3.50, decision 2026-12-31): recorded and traded, no order."""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.bot.control import Control
from agentic_daytrade_lab.bot.journal import BotJournal
from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.bot.trader import Bot
from agentic_daytrade_lab.data.cli import once, record_walls
from agentic_daytrade_lab.data.store import DTE1_WALLS, WallStore
from agentic_daytrade_lab.data.wall_range import DEFAULT_RANGE_RULE
from agentic_daytrade_lab.data.walls import NO_CHAIN_1DTE, snapshot
from agentic_daytrade_lab.data.zero_dte import parse_book_summary
from agentic_daytrade_lab.shadow import direction as dr
from agentic_daytrade_lab.shadow.direction_live import DECISION
from agentic_daytrade_lab.shadow.dte1_live import NO_ROW, Dte1Shadow
from tests.fake_deribit import INSTRUMENT
from tests.test_bot import (  # noqa: F401 (the scenarios' autouse fixtures)
    NOON,
    RUN,
    World,
    _the_2026_12_18_dca_order,
    _the_v3_41_last_exit_at_x5,
    ms,
    run,
    wall_row,
)
from tests.test_bot_edge_shadow import a_full_trade

FIXTURE = Path(__file__).parent / "fixtures" / "gex" / "deribit_book_summary_btc_0dte.json"
NOW = datetime(2026, 12, 17, 22, 40, tzinfo=UTC)
ORDERS = ("private/buy", "private/sell", "private/edit", "private/cancel")


def payload_with_1dte() -> dict[str, Any]:
    """The 0DTE fixture (18 Dec) plus the same options a day later (19 Dec) and two days later."""
    data = json.loads(FIXTURE.read_text())
    later = []
    for day, oi in (("19DEC26", 2.0), ("20DEC26", 3.0)):
        for raw in data["result"]:
            name = raw["instrument_name"].replace("18DEC26", day)
            later.append(dict(raw, instrument_name=name, open_interest=raw["open_interest"] * oi))
    data["result"] = [*data["result"], *later]
    return data


# --- the chain ---------------------------------------------------------------------------------


def test_1dte_is_the_expiry_a_day_after_the_0dte() -> None:
    data = payload_with_1dte()
    zero, _, zero_rows = parse_book_summary(data, NOW)
    one, _, one_rows = parse_book_summary(data, NOW, dte=1)
    assert zero == datetime(2026, 12, 18, 8, tzinfo=UTC)
    assert one == datetime(2026, 12, 19, 8, tzinfo=UTC)
    assert len(one_rows) == len(zero_rows) == 6
    assert all("19DEC26" in r.instrument for r in one_rows)


def test_no_1dte_expiry_is_no_chain_never_the_next_one() -> None:
    data = payload_with_1dte()
    data["result"] = [r for r in data["result"] if "19DEC26" not in r["instrument_name"]]
    with pytest.raises(ValueError, match="1DTE"):
        parse_book_summary(data, NOW, dte=1)
    with pytest.raises(ValueError, match="dte must be 0 or 1"):
        parse_book_summary(data, NOW, dte=2)


def test_the_1dte_snapshot_and_its_missing_chain() -> None:
    rule = DEFAULT_RANGE_RULE
    row = snapshot("BTC", NOW, lambda _url: payload_with_1dte(), rule, dte=1)
    assert row.expiry == datetime(2026, 12, 19, 8, tzinfo=UTC) and row.reason != NO_CHAIN_1DTE
    only_0dte = json.loads(FIXTURE.read_text())
    gap = snapshot("BTC", NOW, lambda _url: only_0dte, rule, dte=1)
    assert gap.reason == NO_CHAIN_1DTE and gap.call_wall is None and gap.expiry is None


def test_the_1dte_walls_have_their_own_folder(tmp_path: Path) -> None:
    store = WallStore(tmp_path, DTE1_WALLS)
    assert store.path("BTC", NOW.date()) == tmp_path / "walls_1dte" / "BTC" / "2026-12-17.parquet"
    assert WallStore(tmp_path).path("BTC", NOW.date()).parts[-3] == "walls"


# --- the recorder ------------------------------------------------------------------------------


def test_the_recorder_stores_both_from_one_request_a_minute(tmp_path: Path) -> None:
    urls: list[str] = []

    def get(url: str) -> dict[str, Any]:
        urls.append(url)
        return payload_with_1dte()

    zero, one = WallStore(tmp_path), WallStore(tmp_path, DTE1_WALLS)
    record_walls(zero, "BTC", DEFAULT_RANGE_RULE, get, clock=lambda: NOW, sleep=lambda _s: None,
                 ticks=1, dte1=one)  # fmt: skip
    assert len(urls) == 1  # the same response for both
    [z] = zero.read("BTC", NOW.date())
    [o] = one.read("BTC", NOW.date())
    assert z.expiry == datetime(2026, 12, 18, 8, tzinfo=UTC)
    assert o.expiry == datetime(2026, 12, 19, 8, tzinfo=UTC)


def test_a_failing_1dte_minute_never_stops_the_0dte_walls(tmp_path: Path) -> None:
    class Broken(WallStore):
        def append(self, row: Any) -> Path:
            raise OSError("disk")

    zero = WallStore(tmp_path)
    record_walls(zero, "BTC", DEFAULT_RANGE_RULE, lambda _u: payload_with_1dte(), clock=lambda: NOW,
                 sleep=lambda _s: None, ticks=1, dte1=Broken(tmp_path, DTE1_WALLS))  # fmt: skip
    assert len(zero.read("BTC", NOW.date())) == 1


def test_once_keeps_a_response_not_a_failure() -> None:
    calls: list[str] = []

    def get(url: str) -> dict[str, Any]:
        calls.append(url)
        if len(calls) == 1:
            raise RuntimeError("network")
        return {"ok": len(calls)}

    cached = once(get)
    with pytest.raises(RuntimeError):
        cached("u")
    assert cached("u") == {"ok": 2} and cached("u") == {"ok": 2} and len(calls) == 2


# --- the bot -----------------------------------------------------------------------------------


class Dte1World(World):
    """`World` whose bot carries the 1DTE shadow; `dte1` is how the 1DTE row is written."""

    shadow: bool = False
    dte1: str = "same"  # same: the 0DTE row; none: no 1DTE row; shifted: other ranges

    def write(self, now: datetime) -> None:
        super().write(now)
        row = wall_row(now.replace(second=0, microsecond=0))
        store = WallStore(self.root, DTE1_WALLS)
        if self.dte1 == "same":
            store.append(replace(row, expiry=row.expiry + timedelta(days=1)))
        elif self.dte1 == "shifted":  # the price far above every 1DTE range: no look-to
            store.append(_shifted(row))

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
            dte1=Dte1Shadow(stores, journal) if self.shadow else None,
        )
        self.fake.now_ms = ms(now)
        await self.bot.start(now)
        return self.bot


def _shifted(row: Any) -> Any:
    up = 20_000.0
    return replace(
        row,
        expiry=row.expiry + timedelta(days=1),
        call_wall=row.call_wall + up,
        put_wall=row.put_wall + up,
        call_low=row.call_low + up,
        call_high=row.call_high + up,
        put_low=row.put_low + up,
        put_high=row.put_high + up,
        call_walls=[
            replace(w, strike=w.strike + up, low=w.low + up, high=w.high + up)
            for w in row.call_walls
        ],
        put_walls=[
            replace(w, strike=w.strike + up, low=w.low + up, high=w.high + up)
            for w in row.put_walls
        ],
    )


def world_at(root: Path, *, shadow: bool, dte1: str = "same") -> Any:
    # The mode is the class's: `at_noon` already writes the walls.
    world = type("W", (Dte1World,), {"shadow": shadow, "dte1": dte1})
    return world.at_noon(root)


def is_dte1(line: dict[str, Any]) -> bool:
    return line.get("setup") == dr.DTE1


def test_the_live_trade_is_unchanged_and_the_1dte_shadow_trades_beside_it(tmp_path: Path) -> None:
    def outcome(root: Path, on: bool) -> tuple[list[Any], list[dict[str, Any]]]:
        w = world_at(root, shadow=on)
        run(lambda: a_full_trade(w))
        return [(r.method, r.params) for r in w.fake.requests], w.lines()

    off_calls, off_lines = outcome(tmp_path / "off", False)
    on_calls, on_lines = outcome(tmp_path / "on", True)
    assert on_calls == off_calls  # not one order more or less
    assert [x for x in on_lines if not is_dte1(x)] == off_lines
    shadow = [x for x in on_lines if is_dte1(x)]
    assert shadow and all(x["shadow"] is True for x in shadow)
    [noon] = [
        x for x in shadow if x["event"] == DECISION and x["decision_time"] == NOON.isoformat()
    ]
    [opened] = [x for x in off_lines if x.get("event") == "trade"]
    assert (noon["side"], noon["verdict"]) == ("buy", "enter")  # the same walls: the same side
    assert noon["opens"] == f"1D-{opened['trade']}" and noon["live"]["trade"] == opened["trade"]
    assert noon["dte1_expiry"] == "2026-12-20T08:00:00+00:00"
    assert noon["dte1_action"] == "look to buy" and noon["dte1_put_range"] is not None
    assert any(x["event"] == "shadow entry" and x["trade"] == noon["opens"] for x in shadow)
    assert all(isinstance(x["trade"], str) for x in shadow if "trade" in x)


def test_other_1dte_walls_decide_on_their_own(tmp_path: Path) -> None:
    w = world_at(tmp_path, shadow=True, dte1="shifted")
    run(lambda: a_full_trade(w))
    lines = w.lines()
    [noon] = [x for x in lines if is_dte1(x) and x["event"] == DECISION
              and x["decision_time"] == NOON.isoformat()]  # fmt: skip
    assert noon["side"] is None and noon["verdict"] == "stand aside"
    assert noon["live"]["action"] == "look to buy"  # the live bot still bought on the 0DTE walls
    assert not any(is_dte1(x) and x["event"] == "shadow entry" for x in lines)


def test_no_1dte_row_is_missing_never_the_0dte_one(tmp_path: Path) -> None:
    w = world_at(tmp_path, shadow=True, dte1="none")
    run(lambda: a_full_trade(w))
    [noon] = [x for x in w.lines() if is_dte1(x) and x["event"] == DECISION
              and x["decision_time"] == NOON.isoformat()]  # fmt: skip
    assert noon["reason"] == NO_ROW and noon["side"] is None and noon["dte1_row"] is None
    assert not any(r.method in ORDERS for r in w.fake.requests if "1D-" in str(r.params))


def test_retention_rolls_the_1dte_walls_up_too(tmp_path: Path) -> None:
    from agentic_daytrade_lab.data.cli import retain
    from agentic_daytrade_lab.data.store import CandleStore

    old = NOW - timedelta(days=100)  # past the 1-minute rows' 90 days
    one = WallStore(tmp_path, DTE1_WALLS)
    one.append(snapshot("BTC", old, lambda _u: payload_with_1dte(), DEFAULT_RANGE_RULE, dte=1))
    assert one.assets() == ["BTC"] and one.days("BTC")
    retain(CandleStore(tmp_path), NOW.date(), dry_run=False, free=lambda: 10**12)
    assert old.date() not in one.days("BTC").get(timedelta(minutes=1), [])
    assert not (tmp_path / "walls" / "BTC").exists()  # nothing of it lands in the 0DTE folder
