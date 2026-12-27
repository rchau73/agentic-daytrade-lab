"""The flow state replayed for research (#325): seconds from trades or recorded rows, the replay's
changes and the timeline text. Built here, no network."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.flow import FlowRow
from agentic_daytrade_lab.data.store import FlowStore
from agentic_daytrade_lab.monitor.schema import TradeEventData, TradeReview, TradeTargetChange
from agentic_daytrade_lab.research import flow_state_replay as fsr

T0 = datetime(2026, 12, 27, 9, 19, tzinfo=UTC)
S = timedelta(seconds=1)


def trade(t: datetime, price: float, amount: float, side: Side, seq: int) -> Trade:
    return Trade(t, price, amount, side, seq=seq)


def absorbed_short_trades() -> list[Trade]:
    """2 minutes quiet at 49,760, then 4 minutes of sellers hitting the bid while the price
    rises 0.5 a second (trade 5994544's shape)."""
    out = []
    seq = 1
    for k in range(120):
        t = T0 + k * S
        out += [
            trade(t, 49_760.0, 20_000.0, Side.BUY, seq),
            trade(t, 49_760.0, 20_000.0, Side.SELL, seq + 1),
        ]
        seq += 2
    for k in range(240):
        t = T0 + (120 + k) * S
        price = 49_760.0 + 0.5 * (k + 1)
        out += [
            trade(t, price, 10_000.0, Side.BUY, seq),
            trade(t + S / 2, price, 60_000.0, Side.SELL, seq + 1),
        ]
        seq += 2
    return out


def review() -> TradeReview:
    decided = T0 + timedelta(seconds=120)
    fill = decided + timedelta(seconds=60)
    closed = decided + timedelta(seconds=230)
    return TradeReview(
        asset="BTC", trade_id="5994544", found=True, side="sell", mode="counted",
        rule="rejection", reason="rejected at Call 2", decided_at=decided, first_fill=fill,
        last_fill=closed, closed_at=closed,
        events=[
            TradeEventData(kind="entry", time=fill, price=49_790.0, side="sell", label="E1",
                           trade_id="5994544", amount=7_790.0, stops=[], reason=None,
                           mode="counted"),
            TradeEventData(kind="stop", time=fill, price=49_870.5, side="sell", label="Stop",
                           trade_id="5994544", amount=None, stops=[], reason=None,
                           mode="counted"),
            TradeEventData(kind="exit", time=closed, price=49_872.5, side="sell", label="Stop",
                           trade_id="5994544", amount=7_790.0, stops=[], reason=None,
                           mode="counted"),
        ],
        targets=[
            TradeTargetChange(time=fill, label="x1", step=1, action="place", price=49_745.5,
                              amount=7_790.0, levels=["X1"], reason=None),
        ],
        days_read=["2026-12-27"], as_of=closed,
    )  # fmt: skip


def test_seconds_from_trades_keep_missing_seconds_missing() -> None:
    start = T0 - 2 * S
    seconds = fsr.seconds_from_trades(absorbed_short_trades()[:4], start, T0 + 3 * S)
    assert [s.known for s in seconds] == [False, False, True, True, True]
    assert seconds[2].buy_usd == 20_000.0 and seconds[2].sell_usd == 20_000.0
    assert seconds[4].buy_usd == 0.0 and seconds[4].price == 49_760.0  # no trade: zero, last price


def test_the_absorbed_short_reads_turning_or_against_before_its_stop() -> None:
    r = review()
    spec = fsr.trade_spec(r)
    seconds = fsr.seconds_from_trades(absorbed_short_trades(), spec.start - fsr.WARM, spec.end)
    result = fsr.replay(seconds, ("sell",), levels=fsr.levels_of(r))
    before_stop = fsr.state_at(result, spec.end, "sell")
    assert before_stop is not None and before_stop.state in ("turning", "against")
    assert before_stop.absorption
    changes = [c for c in result.changes if c.state.direction == "sell"]
    assert changes[0].previous is None and changes[0].state.state == "neutral"
    assert all(c.risk is not None for c in changes)  # each change carries its risk/return
    fill = r.first_fill
    assert fill is not None
    assert fsr.levels_of(r)(fill) == ((49_745.5,), 49_870.5)
    assert fsr.levels_of(r)(fill - S) == ((), None)  # nothing journaled yet: nothing invented
    text = fsr.trade_timeline(spec, result, "test trades")
    assert "trade 5994544 short 06:21:00-06:24:50 BRT 27/12" in text
    assert "STATE neutral -> " in text and "before the close (06:24:50)" in text
    assert "entry E1 49,790.0" in text


def test_recorded_rows_and_the_day_timeline(tmp_path: Path) -> None:
    rows = [
        FlowRow(
            T0 + k * S, 30_000.0, 30_000.0, 0.0, 0.0, 2, 0.0, 0.0, 0.0, None, 0, 0.0, True,
            49_759.5, 49_760.5, (), (), (), (), 0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
        )
        for k in range(60)
    ]  # fmt: skip
    FlowStore(tmp_path).write_features("BTC-PERPETUAL", rows)
    seconds = fsr.seconds_from_recorded(tmp_path, T0, T0 + 60 * S)
    assert len(seconds) == 60 and seconds[0].book is not None and seconds[0].price == 49_760.0
    result = fsr.replay(seconds)
    assert {c.state.direction for c in result.changes} == {"buy", "sell"}
    text = fsr.day_timeline(T0, result, "recorded")
    assert "06:19:" in text and "neutral" in text
