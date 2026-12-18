"""The NautilusTrader spike (#12, ADR 0007): the evidence behind points 1, 2 and 3 in backtest.

Skipped when `nautilus_trader` is not installed (CI installs only `.[dev]`); run them with
`pip install -e ".[dev,spike]"`. No network: synthetic trades and the recorded fixture.
"""

from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.model.enums import OrderStatus, OrderType

from agentic_daytrade_lab.data.candles import Side, Trade, build_candles
from agentic_daytrade_lab.data.walls import WallRow
from spikes.nautilus import backtest, live
from spikes.nautilus.model import wall_data

# Nautilus 1.231 calls pandas APIs that pandas deprecates; not ours to fix in a spike.
pytestmark = pytest.mark.filterwarnings("ignore::pandas.errors.Pandas4Warning")

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def _trades(prices: list[tuple[float, float]]) -> list[Trade]:
    """(seconds after T0, price) pairs as trades of 10 USD; a lower price is a sell aggressor.

    The aggressor matters: the simulated venue moves its bid/ask from each trade's side, so
    trades all on one side would leave a stale side of the book.
    """
    trades = []
    last = prices[0][1]
    for i, (s, p) in enumerate(prices):
        side = Side.SELL if p < last else Side.BUY
        trades.append(Trade(T0 + timedelta(seconds=s), p, 10.0, side, trade_id=str(i), seq=i))
        last = p
    return trades


def _walls(time: datetime, put_low: float | None = 99_500.0) -> WallRow:
    has = put_low is not None
    return WallRow(
        time=time,
        asset="BTC",
        spot=100_000.0 if has else None,
        expiry=None,
        call_wall=102_000.0 if has else None,
        put_wall=99_900.0 if has else None,
        call_low=101_000.0 if has else None,
        call_high=103_000.0 if has else None,
        put_low=put_low,
        put_high=100_300.0 if has else None,
        flip=100_500.0 if has else None,
        regime="positive" if has else None,
        score=1.0 if has else None,
        reason=None if has else "no 0DTE chain",
    )


# Candle 1 closes at 100,010; candle 2 closes lower (99,990, high 100,005); in candle 3 price
# rises through 100,005.5 (the buy stop fills), then falls through 99,500 (the stop fills).
SCENARIO = [
    (1, 100_000.0),
    (10, 100_010.0),
    (31, 100_005.0),
    (40, 99_980.0),
    (50, 99_990.0),
    (61, 100_006.0),
    (65, 100_007.0),
    (75, 99_400.0),
    (95, 99_300.0),
    (155, 99_300.0),  # nothing traded from 120 s to 150 s: a no-trade candle
    (185, 99_310.0),  # closes the 150-180 s candle
]


def test_30_second_bars_match_the_labs_own_candles() -> None:
    """Point 1: Nautilus's INTERNAL 30 s bars equal `build_candles`, open to close."""
    trades = _trades(SCENARIO)
    result = backtest.run(trades, [_walls(T0)])
    # The engine stops at the last trade, so the candle holding it never closes: same `now`.
    ours = build_candles(trades, timedelta(seconds=30), now=trades[-1].time)
    theirs = [
        (b.ts_event, float(b.open), float(b.high), float(b.low), float(b.close), float(b.volume))
        for b in result.bars
    ]
    expected = [
        (int(c.end.timestamp()) * 10**9, c.open, c.high, c.low, c.close, c.volume) for c in ours
    ]
    assert theirs == expected


def test_walls_arrive_as_custom_data() -> None:
    """Point 2: the strategy receives `WallData` through `subscribe_data`, values intact."""
    result = backtest.run(_trades(SCENARIO), [_walls(T0), _walls(T0 + timedelta(minutes=1))])
    assert result.strategy.walls_seen == 2
    assert result.strategy.walls is not None
    assert result.strategy.walls.put_low == 99_500.0


def test_stop_limit_entry_then_reduce_only_stop() -> None:
    """Point 3 in backtest: buy stop-limit above the lower close, then a sell stop that fires."""
    result = backtest.run(_trades(SCENARIO), [_walls(T0)])
    entry, stop = result.orders
    assert entry.order_type == OrderType.STOP_LIMIT
    assert float(entry.trigger_price) == 100_005.5  # one tick above candle 2's high
    assert float(entry.price) == 100_007.5  # plus 4 ticks of accepted slippage
    assert entry.status == OrderStatus.FILLED
    assert stop.order_type == OrderType.STOP_MARKET
    assert stop.is_reduce_only
    assert float(stop.trigger_price) == 99_500.0  # the put range's bottom, below candle 2's low
    assert stop.status == OrderStatus.FILLED
    (position,) = result.positions
    assert position.is_closed


def test_no_entry_on_stale_or_missing_walls() -> None:
    """C10: walls older than 2 minutes, or a minute without a chain, give no order."""
    stale = backtest.run(_trades(SCENARIO), [_walls(T0 - timedelta(minutes=5))])
    missing = backtest.run(_trades(SCENARIO), [_walls(T0, put_low=None)])
    assert stale.orders == []
    assert missing.orders == []
    assert any("stale or missing" in note for note in stale.strategy.notes)


def test_wall_data_keeps_a_missing_level_as_nan() -> None:
    data = wall_data(_walls(T0, put_low=None))
    assert not data.has_walls
    assert data.reason == "no 0DTE chain"


def test_recorded_fixture_runs_end_to_end() -> None:
    """15 recorded minutes of BTC-PERPETUAL: every bar equals ours, every wall row arrives."""
    trades, walls = backtest.fixture()
    result = backtest.run(trades, walls)
    ours = build_candles(trades, timedelta(seconds=30), now=max(t.time for t in trades))
    theirs = [(float(b.open), float(b.high), float(b.low), float(b.close)) for b in result.bars]
    assert len(ours) >= 28
    assert theirs == [(c.open, c.high, c.low, c.close) for c in ours]
    assert [float(b.volume) for b in result.bars] == pytest.approx([c.volume for c in ours])
    assert result.strategy.walls_seen == len(walls)


def test_backtest_and_live_run_the_same_strategy_class() -> None:
    """Point 4: one class; only the node's clients differ."""
    assert backtest.WallStopStrategy is live.WallStopStrategy


def test_live_sandbox_needs_no_key() -> None:
    config = live.node_config("sandbox")
    assert set(config.data_clients) == {"DERIBIT", "WALLS"}
    assert type(config.exec_clients["DERIBIT"]).__name__ == "SandboxExecutionClientConfig"


def test_live_testnet_reads_keys_from_the_environment_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Point 3's exact code path: testnet everywhere, keys from the two variables or no run."""
    monkeypatch.delenv(live.KEY_ID, raising=False)
    monkeypatch.delenv(live.KEY_SECRET, raising=False)
    with pytest.raises(SystemExit, match=live.KEY_ID):
        live.node_config("testnet")

    monkeypatch.setenv(live.KEY_ID, "fake-id")
    monkeypatch.setenv(live.KEY_SECRET, "fake-secret")
    config = live.node_config("testnet")
    exec_client = config.exec_clients["DERIBIT"]
    assert type(exec_client).__name__ == "DeribitExecClientConfig"
    assert (exec_client.api_key, exec_client.api_secret) == ("fake-id", "fake-secret")
    assert str(exec_client.environment).upper().endswith("TESTNET")
    assert str(config.data_clients["DERIBIT"].environment).upper().endswith("TESTNET")
