"""A restart journals the fills that closed the trade while the bot was down (#256).

Trade 5993455 (2026-12-23): one entry fill, then its stop filled at 15:00:44 UTC while the bot
was down. At the restart `resume` replayed that fill into the order client, the account was
flat, and the trade ended "closed on the exchange, reconciled" with no `fill` line for the
stop: its P&L and fees were missing from the journal and the metrics.
"""

from datetime import timedelta
from pathlib import Path

from agentic_daytrade_lab.analyst.trades import read_trades
from agentic_daytrade_lab.bot.journal import parse_time
from agentic_daytrade_lab.bot.trader import RECONCILED
from tests.test_bot import (  # noqa: F401  (the autouse fixture: no real key in the environment)
    DAY,
    NOON,
    RUN,
    SLICE,
    World,
    ms,
    no_real_trading_key,
    open_trade,
    run,
)

ENTRY = 43_551.0


async def one_entry_filled(world: World) -> int:
    """A trade with slice 1 filled and protected, slice 2 working; returns its number."""
    bot = await world.start(NOON - timedelta(seconds=10))
    await world.tick(NOON + timedelta(milliseconds=200))
    await world.close(43_550.0, low=43_540.0)
    await world.fill_entry(1, ENTRY)
    await world.close(43_500.0, low=43_490.0)  # slice 1 counted; slice 2 working
    assert bot.trade is not None
    return bot.trade.trade


def fills_of(world: World, trade: int) -> list[dict[str, object]]:
    return [x for x in world.events("fill") if x["trade"] == trade]


def test_a_stop_that_filled_while_the_bot_was_down_is_journaled_at_the_restart(
    tmp_path: Path,
) -> None:
    """Given the journal's open trade has one entry fill and its stop filled on the exchange
    while the bot was down, when the bot starts, then the journal gets a fill line for the
    stop with the exchange's trade_id, price, fee and time, then the trade closed line, and
    the trade's net P&L counts the stop's price and both fees."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        number = await one_entry_filled(world)
        assert world.client is not None
        [entry_fill] = fills_of(world, number)
        await world.client.close()  # the bot is down

        stopped_at = world.candles[-1].end + timedelta(seconds=44)
        world.fake.now_ms = ms(stopped_at)
        [stop] = world.fake.stops()
        stop_price = float(stop["trigger_price"]) - 0.5  # a stop-market: a tick of slippage
        stop_trade = world.fake.fill(stop["order_id"], stop["amount"], stop_price)
        world.fake.open.clear()  # the working slice went with it: flat, no order
        assert world.fake.position == 0

        now = stopped_at + timedelta(minutes=20)
        after = await world.start(now, run=RUN)
        assert after.trade is None

        fills = fills_of(world, number)
        assert [f["trade_id"] for f in fills] == [entry_fill["trade_id"], stop_trade["trade_id"]]
        stop_line = fills[-1]
        assert stop_line["kind"] == "stop"
        assert stop_line["label"] == f"adl-{RUN}-{number}-1-stop"
        assert stop_line["direction"] == "sell" and stop_line["amount"] == SLICE
        assert stop_line["price"] == stop_price
        assert stop_line["fee"] == stop_trade["fee"]
        assert (stop_line["fee_currency"], stop_line["liquidity"]) == ("BTC", "T")
        assert parse_time(str(stop_line["fill_time"])) == stopped_at.replace(microsecond=0)

        lines = [x for x in world.lines() if x.get("trade") == number]
        events = [x["event"] for x in lines]
        last_fill = max(i for i, e in enumerate(events) if e == "fill")
        assert events.index("trade closed") > last_fill, "the stop's fill, then trade closed"
        closed = [x for x in lines if x["event"] == "trade closed"]
        assert [x["reason"] for x in closed] == [RECONCILED]
        marks = [x for x in lines if x["event"] == "mark" and x.get("label") == "Stop"]
        assert any(m.get("price") == stop_price for m in marks), "the chart shows the stop"

        # the metrics (the analyst; the monitor's Detail page computes it the same way)
        [counted] = [t for t in read_trades(tmp_path, "BTC", DAY, DAY) if t.trade_id == str(number)]
        gross = SLICE * (1 / ENTRY - 1 / stop_price)  # a buy, stopped below its entry
        fees = float(entry_fill["fee"]) + float(stop_trade["fee"])  # type: ignore[arg-type]
        assert counted.exit == "stop"
        assert abs(counted.fees_btc - fees) < 1e-12
        assert abs(counted.pnl_btc - (gross - fees)) < 1e-12
        assert counted.pnl_btc < 0
        assert world.client is not None
        await world.client.close()

    run(scenario)


def test_a_fill_the_journal_already_holds_is_not_journaled_again(tmp_path: Path) -> None:
    """Given fills the journal already holds are in the replay window, when the bot starts,
    then they are not journaled again: neither while the trade is taken over nor when it
    closes as reconciled."""

    async def scenario() -> None:
        world = World.at_noon(tmp_path)
        bot = await open_trade(world)  # 2 slices filled and journaled, a 3rd working
        assert bot.trade is not None and world.client is not None
        number = bot.trade.trade
        before = [f["trade_id"] for f in fills_of(world, number)]
        assert len(before) == 2
        await world.client.close()

        now = world.candles[-1].end + timedelta(seconds=20)
        after = await world.start(now, run=RUN)  # nothing happened: the trade is taken over
        assert after.trade is not None
        assert [f["trade_id"] for f in fills_of(world, number)] == before

        assert world.client is not None
        await world.client.close()  # down again; the stops fill, the exchange flat
        stops = [world.fake.fill(s["order_id"], s["amount"], 43_400.0) for s in world.fake.stops()]
        world.fake.open.clear()
        after = await world.start(now + timedelta(seconds=30), run=RUN)
        assert after.trade is None
        ids = [f["trade_id"] for f in fills_of(world, number)]
        assert ids == before + [s["trade_id"] for s in stops]
        assert len(ids) == len(set(ids))
        assert world.client is not None
        await world.client.close()

    run(scenario)
