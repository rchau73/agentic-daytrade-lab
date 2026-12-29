"""Story #20: flow features every second. No network: fabricated events and a recorded sample."""

import asyncio
import json
from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agentic_daytrade_lab.data import deribit
from agentic_daytrade_lab.data.candles import Side, Trade
from agentic_daytrade_lab.data.cli import history_until_now, record_flow, retain
from agentic_daytrade_lab.data.deribit import (
    SubscriptionRefused,
    book_channel,
    live_messages,
    to_ms,
    trades_channel,
)
from agentic_daytrade_lab.data.flow import (
    BookUpdate,
    FlowEngine,
    aggression_slope,
    flow_age,
    flow_features,
    parse_book,
    quantile,
    replay,
)
from agentic_daytrade_lab.data.retention import clean_flow, expired
from agentic_daytrade_lab.data.store import CandleStore, FlowStore, RawMessage
from agentic_daytrade_lab.trading.constitution import (
    AccountState,
    Allowed,
    ConstitutionConfig,
    Intent,
    Order,
    Refused,
    check_order,
)

T0 = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SAMPLE = Path(__file__).parent / "fixtures" / "flow" / "deribit_ws_btc_perpetual.jsonl"
INSTRUMENT = "BTC-PERPETUAL"


def at(second: float) -> datetime:
    return T0 + timedelta(seconds=second)


_seq = iter(range(1, 1_000_000))


def trade(second: float, amount: float, side: Side, price: float = 100.0, **kw: Any) -> Trade:
    return Trade(at(second), price, amount, side, seq=next(_seq), **kw)


def snapshot(
    second: float, bids: dict[float, float], asks: dict[float, float], change_id: int = 1
) -> BookUpdate:
    return BookUpdate(at(second), True, change_id, None, tuple(bids.items()), tuple(asks.items()))


def change(
    second: float,
    change_id: int,
    bids: dict[float, float] | None = None,
    asks: dict[float, float] | None = None,
    prev: int | None = None,
) -> BookUpdate:
    return BookUpdate(
        at(second),
        False,
        change_id,
        change_id - 1 if prev is None else prev,
        tuple((bids or {}).items()),
        tuple((asks or {}).items()),
    )


BIDS = {100.0: 40.0, 99.5: 20.0, 99.0: 20.0}
ASKS = {100.5: 50.0, 101.0: 20.0, 101.5: 20.0}


# --- Acceptance scenarios --------------------------------------------------------------------


def test_aggression_growing_on_the_buy_side() -> None:
    """Given buy aggressor volume of 2, 4 and 8 in three consecutive seconds and no sells,
    then the delta is positive in each second and the 3-second aggression slope is positive."""
    trades = [trade(0.1, 2, Side.BUY), trade(1.5, 4, Side.BUY), trade(2.9, 8, Side.BUY)]
    rows = flow_features(trades, [], now=at(3))
    assert [r.delta for r in rows] == [2, 4, 8]
    assert all(r.delta > 0 for r in rows)
    assert aggression_slope([2, 4, 8]) == 3.0
    # With three seconds of history the 5-second window holds exactly those three seconds.
    assert rows[-1].slope_5s == 3.0 > 0
    assert [r.cvd for r in rows] == [2, 6, 14]


def test_liquidity_pulled() -> None:
    """Given 50 resting on the best ask level that drops to 0 with no trade at that price,
    then that second shows 50 pulled on the ask side and no absorption."""
    book = [snapshot(0.2, BIDS, ASKS), change(1.3, 2, asks={100.5: 0.0})]
    rows = flow_features([], book, now=at(2))
    second = rows[1]
    assert second.book_ok
    assert second.ask_pulled == 50
    assert second.ask_absorption == 0 and second.bid_absorption == 0
    assert second.best_ask == 101.0


def test_absorption() -> None:
    """Given 30 sold by aggressors at the best bid while its resting size stays at 40,
    then that second shows absorption of 30 on the bid side."""
    trades = [trade(1.1, 10, Side.SELL, 100.0), trade(1.2, 20, Side.SELL, 100.0)]
    rows = flow_features(trades, [snapshot(0.2, BIDS, ASKS)], now=at(2))
    assert rows[1].bid_absorption == 30
    assert rows[1].bid_pulled == 0
    assert rows[1].bid_sizes[0] == 40


def test_absorption_when_the_level_is_eaten_and_refilled_within_the_second() -> None:
    trades = [trade(1.1, 30, Side.SELL, 100.0)]
    book = [
        snapshot(0.2, BIDS, ASKS),
        change(1.15, 2, bids={100.0: 10.0}),
        change(1.4, 3, bids={100.0: 40.0}),
    ]
    row = flow_features(trades, book, now=at(2))[1]
    assert (row.bid_absorption, row.bid_pulled, row.bid_added) == (30, 0, 30)


def test_a_level_consumed_by_the_trade_is_neither_pulled_nor_absorbed() -> None:
    trades = [trade(1.1, 40, Side.SELL, 100.0)]
    book = [snapshot(0.2, BIDS, ASKS), change(1.15, 2, bids={100.0: 0.0})]
    row = flow_features(trades, book, now=at(2))[1]
    assert (row.bid_absorption, row.bid_pulled) == (0, 0)
    assert row.best_bid == 99.5


def test_stale_features() -> None:
    """Given the last feature row is 1.2 s old at now,
    then its age reads 1.2 s and C10 refuses an entry that relies on it."""
    (row,) = flow_features([trade(0.5, 1, Side.BUY)], [], now=at(1))
    now = row.end + timedelta(seconds=1.7)  # C10's flow limit is 1.5 s (2026-12-28)
    age = flow_age(row.end, now)
    assert age == timedelta(seconds=1.7)

    def entry(flow: timedelta | None) -> Allowed | Refused:
        ages = {"candles_30s": timedelta(0), "walls": timedelta(0)}
        if flow is not None:
            ages["flow"] = flow
        state = AccountState(
            b=74_366, b_btc=1.6, day_pnl_btc=0, week_pnl_btc=0, open_slices=0, data_age=ages,
        )  # fmt: skip
        return check_order(state, Order(Intent.ENTRY, amount=10), now, ConstitutionConfig())

    refused = entry(age)
    assert isinstance(refused, Refused) and refused.rule == "C10"
    assert "flow" in refused.detail
    assert isinstance(entry(timedelta(seconds=0.8)), Allowed)
    assert flow_age(None, now) is None
    assert isinstance(entry(flow_age(None, now)), Refused)


def test_raw_flow_is_kept_90_days(tmp_path: Path) -> None:
    """Given raw day files aged 90 and 91 days, when the daily cleanup runs,
    then the 91-day-old raw file is deleted and the 90-day-old one is kept (#240)."""
    today = date(2026, 12, 18)
    store = FlowStore(tmp_path)
    for age in (90, 91):
        received = datetime.combine(today - timedelta(days=age), datetime.min.time(), UTC)
        store.write_raw(INSTRUMENT, [RawMessage(received, "trades.x", "[]")])
    assert retain(CandleStore(tmp_path), today, dry_run=False, free=lambda: 100 * 10**9) == 0
    assert store.days(INSTRUMENT, "raw") == [today - timedelta(days=90)]


# --- Times & Trades --------------------------------------------------------------------------


def test_every_closed_second_has_a_row_and_the_forming_one_none() -> None:
    trades = [trade(0.5, 1, Side.SELL), trade(3.2, 2, Side.BUY), trade(4.5, 9, Side.BUY)]
    rows = flow_features(trades, [], now=at(4.5))
    assert [r.time for r in rows] == [at(0), at(1), at(2), at(3)]
    assert [r.delta for r in rows] == [-1, 0, 0, 2]
    assert rows[-1].cvd == 1


def test_the_cvd_starts_again_at_midnight_utc() -> None:
    late = datetime(2026, 12, 17, 23, 59, 59, 500_000, tzinfo=UTC)
    trades = [
        Trade(late, 100, 5, Side.BUY, seq=1),
        Trade(late + timedelta(seconds=1), 100, 2, Side.SELL, seq=2),
    ]
    rows = flow_features(trades, [], now=late + timedelta(seconds=2))
    assert [r.cvd for r in rows] == [5, -2]


def test_warm_up_counts_in_the_cvd_without_rows_and_repeats_are_skipped() -> None:
    engine = FlowEngine()
    history = [trade(0.1, 5, Side.BUY), trade(0.2, 1, Side.SELL)]
    for t in history:
        engine.warm_up(t)
    engine.add_trade(history[-1])  # the stream repeats a trade the history already had
    engine.add_trade(trade(1.5, 3, Side.BUY))
    (row,) = engine.close(at(2))
    assert row.time == at(1) and row.cvd == 7 and row.delta == 3


def test_off_book_trades_are_not_aggression() -> None:
    trades = [trade(0.1, 1, Side.BUY), trade(0.2, 500, Side.SELL, off_book=True)]
    (row,) = flow_features(trades, [], now=at(1))
    assert (row.buy_volume, row.sell_volume, row.trades) == (1, 0, 1)


def test_large_prints_are_at_or_above_the_hours_99th_percentile() -> None:
    small = [trade(i * 0.01, 1, Side.BUY) for i in range(99)]
    assert flow_features(small, [], now=at(1))[0].large_threshold is None  # too few trades
    rows = flow_features([*small, trade(0.995, 50, Side.SELL)], [], now=at(1))
    assert rows[0].large_threshold == pytest.approx(quantile([1.0] * 99 + [50.0], 0.99))
    assert (rows[0].large_prints, rows[0].large_volume) == (1, 50)


def test_the_large_print_window_forgets_trades_older_than_an_hour() -> None:
    old = [trade(i * 0.001, 100, Side.BUY) for i in range(100)]
    recent = [trade(3600 + i * 0.001, 1, Side.BUY) for i in range(100)]
    rows = flow_features([*old, *recent], [], now=at(3601))
    assert rows[0].large_threshold == 100
    assert rows[-1].large_threshold == 1


def test_quantile_matches_linear_interpolation() -> None:
    assert quantile([1.0, 2.0, 3.0, 4.0], 0.5) == 2.5
    assert quantile([7.0], 0.99) == 7.0


def test_events_at_or_after_now_are_ignored() -> None:
    rows = flow_features([trade(0.5, 1, Side.BUY), trade(1.0, 9, Side.BUY)], [], now=at(1))
    assert [r.delta for r in rows] == [1]


def test_now_must_be_aware() -> None:
    with pytest.raises(ValueError):
        flow_features([], [], now=datetime(2026, 12, 18))


# --- DOM -------------------------------------------------------------------------------------


def test_the_best_10_levels_and_their_sizes() -> None:
    bids = {100.0 - i: float(i + 1) for i in range(12)}
    asks = {101.0 + i: float(i + 1) for i in range(12)}
    (row,) = flow_features([], [snapshot(0.1, bids, asks)], now=at(1))
    assert row.book_ok is False  # the second the snapshot arrived in is only partly known
    (row,) = flow_features([], [snapshot(0.1, bids, asks)], now=at(2))[1:]
    assert row.bid_prices == tuple(100.0 - i for i in range(10))
    assert row.ask_sizes == tuple(float(i + 1) for i in range(10))
    assert (row.best_bid, row.best_ask) == (100.0, 101.0)


def test_liquidity_added_counts_only_within_the_best_10_levels() -> None:
    bids = {100.0 - i: 1.0 for i in range(12)}
    book = [snapshot(0.1, bids, ASKS), change(1.1, 2, bids={99.0: 6.0, 80.0: 1000.0})]
    row = flow_features([], book, now=at(2))[1]
    assert row.bid_added == 5


def test_a_sequence_gap_marks_the_book_unknown_until_the_next_snapshot() -> None:
    book = [
        snapshot(0.1, BIDS, ASKS),
        change(1.1, 3, asks={100.5: 0.0}, prev=99),  # change 2 was missed
        change(2.1, 4, asks={101.0: 0.0}),  # ignored: the book is unknown
        snapshot(3.1, BIDS, ASKS, change_id=10),
    ]
    rows = flow_features([], book, now=at(5))
    assert [r.book_ok for r in rows] == [False, False, False, False, True]
    assert rows[1].bid_sizes == () and rows[1].best_ask is None
    assert rows[4].best_ask == 100.5


def test_parse_book_reads_deribits_levels() -> None:
    raw = {
        "type": "change",
        "timestamp": to_ms(at(1)),
        "change_id": 5,
        "prev_change_id": 4,
        "bids": [["delete", 100.0, 0.0], ["new", 99.5, 7.0]],
        "asks": [["change", 101.0, 3.0]],
    }
    update = parse_book(raw)
    assert (update.time, update.snapshot, update.change_id, update.prev_change_id) == (
        at(1),
        False,
        5,
        4,
    )
    assert update.bids == ((100.0, 0.0), (99.5, 7.0)) and update.asks == ((101.0, 3.0),)


# --- The recorded sample and the live recorder ------------------------------------------------


def sample_messages() -> list[tuple[str, Any]]:
    out = []
    for line in SAMPLE.read_text().splitlines():
        body = json.loads(line)
        if body.get("method") == "subscription":
            out.append((body["params"]["channel"], body["params"]["data"]))
    return out


def test_the_recorded_sample_gives_continuous_rows() -> None:
    messages = sample_messages()
    events = replay((channel, json.dumps(data)) for channel, data in messages)
    trades = [e for e in events if isinstance(e, Trade)]
    books = [e for e in events if isinstance(e, BookUpdate)]
    assert books[0].snapshot and all(not b.snapshot for b in books[1:])
    now = max(e.time for e in events) + timedelta(seconds=1)
    rows = flow_features(trades, books, now)
    assert sum(r.buy_volume + r.sell_volume for r in rows) == sum(t.amount for t in trades)
    assert all(r.book_ok for r in rows[1:])  # the change ids chain without a gap
    assert all(r.best_bid is not None and r.best_ask is not None for r in rows[1:])
    assert all(r.best_bid < r.best_ask for r in rows[1:] if r.best_bid and r.best_ask)


def fake_stream(*batches: list[tuple[str, Any]]) -> tuple[Any, list[int]]:
    calls: list[int] = []

    async def stream() -> AsyncGenerator[tuple[str, Any], None]:
        calls.append(1)
        for message in batches[len(calls) - 1]:
            yield message

    return stream, calls


def test_the_recorder_writes_raw_and_features_and_the_age(tmp_path: Path) -> None:
    messages = sample_messages()
    store = FlowStore(tmp_path)
    stream, _ = fake_stream(messages)
    last = max(e.time for e in replay((c, json.dumps(d)) for c, d in messages))
    end = last + timedelta(seconds=2)  # the clock: every second of the sample has closed
    asyncio.run(record_flow(store, INSTRUMENT, stream, clock=lambda: end))

    day = end.date()
    raw = store.read_raw(INSTRUMENT, day)
    assert [(m.channel, json.loads(m.data)) for m in raw] == messages
    recorded = store.read_features(INSTRUMENT, end - timedelta(hours=1), end)
    events = replay((m.channel, m.data) for m in raw)
    expected = flow_features(
        [e for e in events if isinstance(e, Trade)],
        [e for e in events if isinstance(e, BookUpdate)],
        end,
    )
    assert recorded == expected  # the live path and the batch path agree
    # C10's age counts from the recorder's last confirmation (PRD v3.47): the exchange time of
    # the newest message, not the last row's end.
    assert store.age(INSTRUMENT, end) == end - last
    # the bot's view (#109): the last rows, rewritten every second, not once a minute
    assert store.read_recent(INSTRUMENT) == expected[-120:]
    with store.connect(INSTRUMENT) as db:
        assert db.execute("SELECT count(*) FROM flow_features").fetchall() == [(len(expected),)]
        assert db.execute("SELECT count(*) FROM flow_raw").fetchall() == [(len(messages),)]


def test_the_recorder_subscribes_again_after_a_book_gap(tmp_path: Path) -> None:
    def book(raw_type: str, change_id: int, prev: int | None) -> tuple[str, Any]:
        data = {
            "type": raw_type,
            "timestamp": to_ms(at(0.5)),
            "change_id": change_id,
            "bids": [["new", 100.0, 1.0]],
            "asks": [["new", 101.0, 1.0]],
        }
        if prev is not None:
            data["prev_change_id"] = prev
        return book_channel(INSTRUMENT), data

    first = [book("snapshot", 1, None), book("change", 5, 3)]  # 2 to 4 were missed
    second = [book("snapshot", 9, None), book("change", 10, 9)]
    stream, calls = fake_stream(first, second)
    engine = asyncio.run(record_flow(FlowStore(tmp_path), INSTRUMENT, stream, clock=lambda: at(2)))
    assert len(calls) == 2 and engine.book_ok


def test_no_flow_recorded_has_no_age(tmp_path: Path) -> None:
    assert FlowStore(tmp_path).read_recent(INSTRUMENT) == []
    assert FlowStore(tmp_path).age(INSTRUMENT, at(0)) is None
    assert FlowStore(tmp_path).read_features(INSTRUMENT, at(0), at(1)) == []
    assert FlowStore(tmp_path).read_raw(INSTRUMENT, at(0).date()) == []


def test_expired_days_keep_the_limit_day() -> None:
    today = date(2026, 12, 18)
    days = [today - timedelta(days=n) for n in (6, 5, 0, 7)]
    assert expired(days, today, keep=5) == [today - timedelta(days=7), today - timedelta(days=6)]


def test_flow_features_are_kept_two_years(tmp_path: Path) -> None:
    today = date(2026, 12, 18)
    store = FlowStore(tmp_path)
    old = trade(0.1, 1, Side.BUY)
    (row,) = flow_features([old], [], now=at(1))
    store.write_features(INSTRUMENT, [row])
    assert clean_flow(store, today) == []
    later = today + timedelta(days=731)
    assert clean_flow(store, later, dry_run=True) == [("features", INSTRUMENT, today)]
    assert store.days(INSTRUMENT, "features") == [today]
    clean_flow(store, later)
    assert store.days(INSTRUMENT, "features") == []


def test_the_flow_store_refuses_a_path_outside_it(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        FlowStore(tmp_path).delete_day("x/../../..", "raw", date(2026, 12, 18))


# --- Deribit's WebSocket (faked) -------------------------------------------------------------


class FakeSocket:
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self.sent: list[dict[str, Any]] = []
        self.replies = replies

    async def __aenter__(self) -> "FakeSocket":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None

    async def send(self, text: str) -> None:
        self.sent.append(json.loads(text))

    def __aiter__(self) -> AsyncGenerator[str, None]:
        return self._messages()

    async def _messages(self) -> AsyncGenerator[str, None]:
        for reply in self.replies:
            yield json.dumps(reply)


def test_one_connection_subscribes_to_trades_and_book_on_the_public_100ms_channels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    channels = [trades_channel(INSTRUMENT), book_channel(INSTRUMENT)]
    assert channels == ["trades.BTC-PERPETUAL.100ms", "book.BTC-PERPETUAL.100ms"]
    socket = FakeSocket(
        [
            {"jsonrpc": "2.0", "id": 1, "result": channels},
            {"method": "subscription", "params": {"channel": channels[0], "data": [{"a": 1}]}},
            {"method": "subscription", "params": {"channel": "other", "data": {}}},
            {"method": "subscription", "params": {"channel": channels[1], "data": {"b": 2}}},
        ]
    )
    monkeypatch.setattr(deribit.websockets, "connect", lambda *a, **k: socket)

    async def first_two() -> list[tuple[str, Any]]:
        out = []
        async for message in live_messages(channels):
            out.append(message)
            if len(out) == 2:
                break
        return out

    got = asyncio.run(first_two())
    assert got == [(channels[0], [{"a": 1}]), (channels[1], {"b": 2})]
    assert socket.sent[0]["params"]["channels"] == channels


def test_a_refused_subscription_stops_loudly(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deribit's answer to `trades.*.raw` without a key, recorded on 2026-12-18."""
    refused = {
        "jsonrpc": "2.0",
        "id": 1,
        "error": {"code": 13778, "message": "raw_subscriptions_not_available_for_unauthorized"},
    }
    monkeypatch.setattr(deribit.websockets, "connect", lambda *a, **k: FakeSocket([refused]))

    async def run() -> None:
        async for _ in live_messages(["trades.BTC-PERPETUAL.raw"]):
            pass

    with pytest.raises(SubscriptionRefused, match="13778"):
        asyncio.run(run())


def test_the_warm_up_reads_history_until_it_has_caught_up_with_the_clock() -> None:
    windows: list[tuple[datetime, datetime]] = []

    class History:
        def trades(self, instrument: str, start: datetime, end: datetime) -> list[Trade]:
            windows.append((start, end))
            return [Trade(start, 100, 1, Side.BUY, seq=len(windows))]

    times = iter([at(600), at(660), at(663)])
    got = list(history_until_now(History(), INSTRUMENT, at(0), clock=lambda: next(times)))  # type: ignore[arg-type]
    assert windows == [(at(0), at(600)), (at(600), at(660)), (at(660), at(663))]
    assert [t.seq for t in got] == [1, 2, 3]
