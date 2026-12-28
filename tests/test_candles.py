"""Story #10: 30-second candles from Deribit trades. No network: recorded samples and a mock."""

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from agentic_daytrade_lab.data.candles import (
    Candle,
    Side,
    Trade,
    aggregate,
    bucket_start,
    build_candles,
    ohlc_mismatches,
)
from agentic_daytrade_lab.data.deribit import (
    DeribitPublic,
    channel_data,
    parse_chart,
    parse_trade,
    to_ms,
)
from agentic_daytrade_lab.data.store import CandleStore

S30 = timedelta(seconds=30)
M5 = timedelta(minutes=5)
NOON = datetime(2026, 12, 17, 12, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return NOON + timedelta(seconds=seconds)


def trade(
    seconds: float, price: float, amount: float = 1.0, side: Side = Side.BUY, off_book: bool = False
) -> Trade:
    return Trade(at(seconds), price, amount, side, off_book=off_book)


# --- buckets -------------------------------------------------------------------------------


def test_candles_close_on_30_second_utc_boundaries() -> None:
    trades = [trade(5, 100), trade(29, 101), trade(31, 102)]
    candles = build_candles(trades, S30, now=at(60))
    assert [c.start for c in candles] == [at(0), at(30)]
    assert candles[0].trades == 2 and (candles[0].open, candles[0].close) == (100, 101)
    assert candles[1].trades == 1 and candles[1].close == 102


def test_the_bucket_end_is_exclusive() -> None:
    assert bucket_start(at(30), S30) == at(30)
    assert bucket_start(at(29.999), S30) == at(0)


def test_ohlc_follows_trade_time_not_input_order() -> None:
    trades = [trade(20, 103), trade(1, 100), trade(10, 99), trade(15, 105)]
    (c,) = build_candles(trades, S30, now=at(30))
    assert (c.open, c.high, c.low, c.close) == (100, 105, 99, 103)


def test_a_candle_still_forming_is_never_returned() -> None:
    trades = [trade(5, 100), trade(35, 101)]
    assert [c.start for c in build_candles(trades, S30, now=at(59))] == [at(0)]
    assert [c.start for c in build_candles(trades, S30, now=at(60))] == [at(0), at(30)]


def test_a_missing_window_gets_no_filler_candles() -> None:
    """#294: while the feed was lost the empty buckets are not known to have had no trade, so
    they are left out; the traded candles on both sides stay, and a quiet bucket outside the
    window is still a no-trade candle."""
    trades = [trade(5, 100), trade(95, 104), trade(185, 105)]
    candles = build_candles(trades, S30, now=at(210), missing=[(at(5), at(95))])
    assert [(c.start, c.trades) for c in candles] == [
        (at(0), 1),
        (at(90), 1),
        (at(120), 0),
        (at(150), 0),
        (at(180), 1),
    ]


def test_empty_buckets_become_no_trade_candles_at_the_previous_close() -> None:
    candles = build_candles([trade(5, 100), trade(95, 104)], S30, now=at(120))
    assert [c.start for c in candles] == [at(0), at(30), at(60), at(90)]
    gap = candles[1]
    assert (gap.open, gap.high, gap.low, gap.close, gap.volume, gap.trades) == (
        100,
        100,
        100,
        100,
        0,
        0,
    )


def test_naive_times_are_refused() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        build_candles([], S30, now=datetime(2026, 12, 17, 12, 0))


# --- aggressor volume and off-book trades-------------------------------------------------


def test_aggressor_volume() -> None:
    trades = [trade(1, 100, 10, Side.BUY), trade(2, 100, 4, Side.SELL)]
    (c,) = build_candles(trades, S30, now=at(30))
    assert (c.buy_volume, c.sell_volume, c.delta, c.volume) == (10, 4, 6, 14)


def test_off_book_trades_set_no_price_and_no_aggression() -> None:
    # The first live check: a 41M USD block 60 USD under the market set a false low.
    trades = [
        trade(1, 46_020, 100, Side.BUY),
        trade(2, 45_952.3, 41_237_590, Side.SELL, off_book=True),
        trade(3, 46_014, 50, Side.SELL),
    ]
    (c,) = build_candles(trades, S30, now=at(30))
    assert c.low == 46_014
    assert (c.buy_volume, c.sell_volume, c.trades) == (100, 50, 2)
    assert c.off_book_volume == 41_237_590


# --- 30 s → 5 min --------------------------------------------------------------------------


def random_trades(n: int, seconds: int, seed: int = 7) -> list[Trade]:
    rng = random.Random(seed)
    price = 46_000.0
    out = []
    for _ in range(n):
        price += rng.choice([-0.5, 0, 0.5]) * rng.randint(1, 20)
        side = rng.choice(list(Side))
        out.append(trade(rng.uniform(0, seconds), price, rng.randint(1, 50), side))
    return out


def test_30_second_candles_aggregated_to_5_minutes_equal_5_minute_candles_from_trades() -> None:
    trades = random_trades(3_000, seconds=3_600)
    now = at(3_600)
    from_30s = aggregate(build_candles(trades, S30, now), M5)
    direct = build_candles(trades, M5, now)
    assert len(from_30s) == 12
    assert [_ohlcv(c) for c in from_30s] == [_ohlcv(c) for c in direct]


def test_a_partial_5_minute_bucket_is_not_returned() -> None:
    candles = build_candles([trade(5, 100), trade(200, 101)], S30, now=at(240))
    assert aggregate(candles, M5) == []


def test_aggregate_needs_a_multiple_of_the_small_interval() -> None:
    candles = build_candles([trade(5, 100)], S30, now=at(30))
    with pytest.raises(ValueError, match="multiple"):
        aggregate(candles, timedelta(seconds=45))


def test_mismatches_beyond_one_tick() -> None:
    ours = [Candle(at(0), M5, 100, 101, 99, 100.5, 1, 1, 2)]
    same = [Candle(at(0), M5, 100.5, 101, 99, 100.5, 5, 0, 0)]
    off = [Candle(at(0), M5, 100, 101, 98, 100.5, 5, 0, 0)]
    assert ohlc_mismatches(ours, same, tick=0.5) == ([], 1)
    mismatches, compared = ohlc_mismatches(ours, off, tick=0.5)
    assert compared == 1 and [(m.field, m.ours, m.theirs) for m in mismatches] == [("low", 99, 98)]


def _ohlcv(c: Candle) -> tuple[float, ...]:
    return (c.open, c.high, c.low, c.close, c.buy_volume, c.sell_volume, c.trades)


# --- Deribit messages (recorded shapes) ----------------------------------------------------

RAW = {
    "trade_seq": 1,
    "trade_id": "TR-1",
    "timestamp": to_ms(at(1)),
    "tick_direction": 2,
    "price": 46_013.5,
    "mark_price": 46_021.28,
    "instrument_name": "BTC-PERPETUAL",
    "index_price": 46_015.06,
    "direction": "buy",
    "amount": 840.0,
    "contracts": 84.0,
}


def test_parse_trade() -> None:
    t = parse_trade(RAW)
    assert (t.time, t.price, t.amount, t.side, t.trade_id, t.off_book) == (
        at(1),
        46_013.5,
        840.0,
        Side.BUY,
        "TR-1",
        False,
    )
    assert parse_trade({**RAW, "block_trade_id": "BLOCK-311905"}).off_book
    assert parse_trade({**RAW, "combo_id": "BTC-FS-26MAR27_PERP", "combo_trade_id": "1"}).off_book


def test_parse_chart() -> None:
    result = {
        "ticks": [to_ms(at(0))],
        "open": [1.0],
        "high": [2.0],
        "low": [0.5],
        "close": [1.5],
        "volume": [9.0],
        "cost": [9.0],
        "status": "ok",
    }
    (c,) = parse_chart(result, M5)
    assert (c.start, c.open, c.high, c.low, c.close, c.volume) == (at(0), 1, 2, 0.5, 1.5, 9)


def test_channel_data_keeps_only_our_channel() -> None:
    channel = "trades.BTC-PERPETUAL.raw"
    message = {
        "jsonrpc": "2.0",
        "method": "subscription",
        "params": {"channel": channel, "data": [RAW]},
    }
    assert channel_data(json.dumps(message), channel) == [RAW]
    assert channel_data(json.dumps(message), "trades.ETH-PERPETUAL.raw") == []
    assert channel_data(json.dumps({"jsonrpc": "2.0", "id": 1, "result": [channel]}), channel) == []


def test_trades_are_paged_by_time_without_losing_or_repeating_a_shared_millisecond() -> None:
    def raw(seq: int, second: float) -> dict[str, object]:
        return {**RAW, "trade_id": f"T{seq}", "trade_seq": seq, "timestamp": to_ms(at(second))}

    # Trades 2 to 5 share one millisecond and arrive out of sequence order (as Deribit sends
    # them); the first page ends inside that millisecond.
    first = [raw(1, 1), raw(5, 2), raw(3, 2)]
    second = [raw(5, 2), raw(3, 2), raw(2, 2), raw(4, 2), raw(6, 3)]
    starts = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "history.test"  # the main API keeps only ~24 h
        starts.append(int(request.url.params["start_timestamp"]))
        page, more = (first, True) if len(starts) == 1 else (second, False)
        return httpx.Response(200, json={"result": {"trades": page, "has_more": more}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    api = DeribitPublic("https://test", client, history_url="https://history.test")
    assert [t.seq for t in api.trades("BTC-PERPETUAL", at(0), at(10))] == [1, 5, 3, 2, 4, 6]
    assert starts == [to_ms(at(0)), to_ms(at(2))]


def test_trades_in_one_millisecond_follow_their_sequence() -> None:
    a = Trade(at(1), 100, 1, Side.BUY, seq=2)
    b = Trade(at(1), 101, 1, Side.BUY, seq=1)
    (c,) = build_candles([a, b], S30, now=at(30))
    assert (c.open, c.close) == (101, 100)


def test_an_exchange_error_is_raised() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": {"code": 10009, "message": "bad"}})

    api = DeribitPublic("https://test", httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(RuntimeError, match="10009"):
        api.chart("BTC-PERPETUAL", at(0), at(300), minutes=5)


# --- Parquet store -------------------------------------------------------------------------


def test_store_round_trip_by_day_and_rewrite(tmp_path: Path) -> None:
    store = CandleStore(tmp_path)
    late = Trade(datetime(2026, 12, 17, 23, 59, 50, tzinfo=UTC), 100, 1, Side.SELL)
    early = Trade(datetime(2026, 12, 18, 0, 0, 10, tzinfo=UTC), 101, 2, Side.BUY, off_book=False)
    candles = build_candles([late, early], S30, now=datetime(2026, 12, 18, 0, 1, tzinfo=UTC))
    paths = store.write("BTC-PERPETUAL", candles)
    assert [p.parent.name for p in paths] == ["date=2026-12-17", "date=2026-12-18"]
    assert all("interval=30s" in str(p) for p in paths)

    store.write("BTC-PERPETUAL", candles)  # a re-run replaces, never duplicates
    back = store.read("BTC-PERPETUAL", S30, at(0), datetime(2026, 12, 19, tzinfo=UTC))
    assert back == candles


def test_store_read_with_no_files(tmp_path: Path) -> None:
    assert CandleStore(tmp_path).read("BTC-PERPETUAL", S30, at(0), at(60)) == []


def test_aggregate_partial_keeps_a_short_bucket_and_the_default_drops_it():
    from datetime import UTC, datetime, timedelta

    from agentic_daytrade_lab.data.candles import Candle, aggregate

    s30, m5 = timedelta(seconds=30), timedelta(minutes=5)
    t0 = datetime(2026, 1, 1, tzinfo=UTC)
    short = [Candle(t0 + i * s30, s30, 1, 2, 0.5, 1.5, 1.0, 1.0, 1) for i in range(4)]
    assert aggregate(short, m5) == []
    [one] = aggregate(short, m5, partial=True)
    assert one.start == t0 and one.trades == 4
