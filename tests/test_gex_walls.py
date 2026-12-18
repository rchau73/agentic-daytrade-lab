"""Walls by gamma exposure, each side of the price, and their touch statistics (#104)."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.cli import retain, show_touches
from agentic_daytrade_lab.data.gexlevels import MIN_NEXT_WALL_SHARE, StrikeRow, levels, walls
from agentic_daytrade_lab.data.sigma import SigmaRow
from agentic_daytrade_lab.data.store import CandleStore, SigmaStore, TouchStore, WallStore
from agentic_daytrade_lab.data.touches import TOUCH_SCHEMA, WallTouch, wall_touches
from agentic_daytrade_lab.data.walls import WALL_SCHEMA, RankedWall, WallRow
from agentic_daytrade_lab.monitor.levels import walls_data

DAY = date(2026, 12, 18)
MIDNIGHT = datetime(2026, 12, 18, tzinfo=UTC)
THIRTY_S = timedelta(seconds=30)
SPOT = 44_264.0
M = 1_000_000.0


def todays_chain() -> list[StrikeRow]:
    """The issue's worked example: the open interest sits far out of the money, the gamma near."""
    return [
        # strike, call OI, put OI, signed, call gamma, put gamma (USD)
        StrikeRow(41_000, 10, 909, -88 * M, gex_call=0.0, gex_put=88 * M),
        StrikeRow(43_500, 20, 637, -277 * M, gex_call=0.0, gex_put=277 * M),
        StrikeRow(45_500, 285, 5, 111 * M, gex_call=111 * M, gex_put=0.0),
        StrikeRow(48_000, 520, 1, 29 * M, gex_call=29 * M, gex_put=0.0),
    ]


def test_walls_by_gamma_exposure() -> None:
    """Scenario: walls by gamma exposure. Given today's chain (spot 44,264): put gamma 277M at
    43,500 and 88M at 41,000; call gamma 111M at 45,500 and 29M at 48,000. Then the put wall is
    43,500 and the call wall is 45,500."""
    found = levels(todays_chain(), SPOT)
    assert found.put_wall == 43_500
    assert found.call_wall == 45_500
    ranked = walls(todays_chain(), SPOT)
    assert [(w.strike, w.gex, w.oi) for w in ranked.put] == [
        (43_500, 277 * M, 637),
        (41_000, 88 * M, 909),
    ]
    assert [(w.strike, w.gex, w.oi) for w in ranked.call] == [
        (45_500, 111 * M, 285),
        (48_000, 29 * M, 520),
    ]


def test_each_side_of_the_price() -> None:
    """Scenario: each side of the price. Given a strike above spot with the most put gamma, then
    it is not a put wall."""
    rows = [
        StrikeRow(45_000, 0, 900, -500 * M, gex_put=500 * M),  # above spot: most put gamma
        StrikeRow(43_500, 0, 637, -277 * M, gex_put=277 * M),
        StrikeRow(43_000, 300, 0, 50 * M, gex_call=50 * M),  # below spot: call gamma
    ]
    ranked = walls(rows, SPOT)
    assert [w.strike for w in ranked.put] == [43_500]
    assert ranked.call == []
    assert levels(rows, SPOT).call_wall is None


def test_a_strike_exactly_at_spot_is_on_neither_side() -> None:
    rows = [StrikeRow(SPOT, 900, 900, 0, gex_call=500 * M, gex_put=500 * M)]
    ranked = walls(rows, SPOT)
    assert ranked.call == [] and ranked.put == []


def test_ranks_2_and_3_need_a_share_of_rank_1_gamma() -> None:
    top = 100 * M
    rows = [
        StrikeRow(45_000, 1, 0, 0, gex_call=top),
        StrikeRow(46_000, 5_000, 0, 0, gex_call=top * MIN_NEXT_WALL_SHARE),  # just enough
        StrikeRow(47_000, 9_000, 0, 0, gex_call=top * MIN_NEXT_WALL_SHARE - 1),  # big OI, too weak
    ]
    assert [w.strike for w in walls(rows, SPOT).call] == [45_000, 46_000]


def _old_ranked_wall_type() -> pa.DataType:
    """The ranked walls as #84 stored them: with `dominance`, without `gex` and `oi`."""
    return pa.list_(
        pa.struct(
            [
                ("rank", pa.int64()),
                ("strike", pa.float64()),
                ("dominance", pa.float64()),
                ("low", pa.float64()),
                ("high", pa.float64()),
            ]
        )
    )


def test_old_rows_read_without_gex_or_oi(tmp_path: Path) -> None:
    old_type = _old_ranked_wall_type()
    old_schema = pa.schema(
        [
            pa.field(f.name, old_type) if f.name in ("call_walls", "put_walls") else f
            for f in WALL_SCHEMA
        ]
    )
    at = MIDNIGHT + timedelta(hours=3)
    old = {name: None for name in old_schema.names} | {
        "time": at,
        "asset": "BTC",
        "call_wall": 48_000.0,
        "call_walls": [
            {"rank": 1, "strike": 48_000.0, "dominance": 520.0, "low": 47_760.0, "high": 48_240.0}
        ],
        "put_walls": [],
    }
    store = WallStore(tmp_path)
    path = store.path("BTC", DAY)
    path.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([old], schema=old_schema), path)

    [row] = store.read("BTC", DAY)
    assert row.call_walls == [RankedWall(1, 48_000.0, 47_760.0, 48_240.0)]
    assert row.call_walls[0].gex is None and row.call_walls[0].oi is None
    assert walls_data(row).call[0].oi is None  # the monitor sends null: the label is "Call 1"
    # A new row appended to that day rewrites the file in the new schema, the old row kept.
    store.append(_row(at + timedelta(minutes=1), put=43_500))
    first, second = store.read("BTC", DAY)
    assert first.call_walls == row.call_walls
    assert second.put_walls[0].gex == 277 * M


def _row(at: datetime, put: float, width_pct: float = 0.5) -> WallRow:
    """A row with one put wall (rank 1) at `put`, its range ± `width_pct` %."""
    half = put * width_pct / 100
    wall = RankedWall(1, put, put - half, put + half, gex=277 * M, oi=637)
    return WallRow(
        time=at,
        asset="BTC",
        spot=SPOT,
        expiry=MIDNIGHT + timedelta(hours=8),
        call_wall=None,
        put_wall=put,
        call_low=None,
        call_high=None,
        put_low=wall.low,
        put_high=wall.high,
        flip=None,
        regime=None,
        score=None,
        put_walls=[wall],
    )


def _candle(start: datetime, close: float, low: float | None = None) -> Candle:
    low = close if low is None else low
    return Candle(start, THIRTY_S, close, max(close, low), low, close, 0.0, 0.0, 0)


def _closes(start: datetime, closes: list[float]) -> list[Candle]:
    return [_candle(start + i * THIRTY_S, close) for i, close in enumerate(closes)]


def test_a_touch_is_counted() -> None:
    """Scenario: a touch is counted. Given the price enters the put range twice in a day, for 7
    and 3 minutes, then that day's touch record shows 2 entries and 10 minutes inside."""
    rows = [_row(MIDNIGHT + timedelta(minutes=m), put=43_500) for m in range(60)]
    away, inside = 44_000.0, 43_600.0  # the range is 43,282.5-43,717.5
    closes = [away] * 4 + [inside] * 14 + [away] * 10 + [inside] * 6 + [away] * 4
    [touch] = wall_touches("BTC", DAY, _closes(MIDNIGHT + timedelta(minutes=1), closes), rows)
    assert (touch.side, touch.rank, touch.strike) == ("put", 1, 43_500)
    assert touch.entries == 2
    assert touch.minutes_inside == 10.0
    assert touch.minutes_listed == len(closes) / 2


def test_touches_use_the_walls_valid_at_each_minute() -> None:
    """The put wall moves from 43,500 to 43,000 at 00:05. The candle that closes at 00:05 is
    judged against 43,500 (the 00:05 row came after it), the next one against 43,000."""
    rows = [_row(MIDNIGHT, put=43_500), _row(MIDNIGHT + timedelta(minutes=5), put=43_000)]
    candles = [
        _candle(MIDNIGHT + timedelta(minutes=4, seconds=30), 43_050),  # closes at 00:05
        _candle(MIDNIGHT + timedelta(minutes=5), 43_050),
    ]
    by_strike = {t.strike: t for t in wall_touches("BTC", DAY, candles, rows)}
    assert by_strike[43_500].minutes_inside == 0.0  # 43,050 is below its range
    assert by_strike[43_500].minutes_listed == 0.5
    assert by_strike[43_000].minutes_listed == 0.5  # only the candle after the row
    assert by_strike[43_000].minutes_inside == 0.5 and by_strike[43_000].entries == 1


def test_no_walls_before_the_first_row() -> None:
    candles = [_candle(MIDNIGHT, 43_500)]
    assert wall_touches("BTC", DAY, candles, [_row(MIDNIGHT + THIRTY_S, put=43_500)]) == []


def test_the_furthest_move_past_the_wall_in_percent_and_sigma() -> None:
    rows = [_row(MIDNIGHT, put=43_500)]
    candles = [
        _candle(MIDNIGHT + THIRTY_S, 43_600, low=43_065),  # 435 below the wall: 1 %
        _candle(MIDNIGHT + 2 * THIRTY_S, 43_800, low=43_700),
    ]
    [touch] = wall_touches("BTC", DAY, candles, rows, sigma_sd=870.0)
    assert touch.max_past_pct == pytest.approx(1.0)
    assert touch.max_past_sigma == pytest.approx(0.5)
    [no_sigma] = wall_touches("BTC", DAY, candles, rows)
    assert no_sigma.max_past_sigma is None
    [short] = wall_touches("BTC", DAY, candles[1:], rows)
    assert short.max_past_pct == pytest.approx(-200 / 43_500 * 100)  # stayed 200 short


def test_the_daily_job_writes_ended_days_and_the_cli_prints_them(tmp_path: Path) -> None:
    walls, candles = WallStore(tmp_path), CandleStore(tmp_path)
    for m in range(3):
        walls.append(_row(MIDNIGHT + timedelta(minutes=m), put=43_500))
    candles.write("BTC-PERPETUAL", _closes(MIDNIGHT + THIRTY_S, [44_000, 43_600, 43_600, 44_000]))
    SigmaStore(tmp_path).write(SigmaRow(DAY, MIDNIGHT, "BTC", 44_000, 44_000, 0.42, 967.0))

    retain(candles, DAY, dry_run=False)  # today: not over, nothing written
    assert TouchStore(tmp_path).read("BTC", DAY) is None
    retain(candles, DAY + timedelta(days=1), dry_run=False)
    [touch] = TouchStore(tmp_path).read("BTC", DAY) or []
    assert isinstance(touch, WallTouch)
    assert (touch.entries, touch.minutes_inside) == (1, 1.0)
    assert touch.max_past_sigma is not None
    assert touch.sigma_late is False  # recorded on time

    printed = show_touches(tmp_path, "BTC", DAY + timedelta(days=1), days=2)
    assert "2026-12-18  put      1     43,500" in printed


def test_touch_records_note_a_late_sigma(tmp_path: Path) -> None:
    """#119: the touch records keep whether the day's sigma was late; old records read None."""
    rows = [_row(MIDNIGHT, put=43_500)]
    candles = [_candle(MIDNIGHT + THIRTY_S, 43_600, low=43_065)]
    [late] = wall_touches("BTC", DAY, candles, rows, sigma_sd=870.0, sigma_late=True)
    assert late.sigma_late is True and late.max_past_sigma == pytest.approx(0.5)
    [no_sigma] = wall_touches("BTC", DAY, candles, rows, sigma_late=True)
    assert no_sigma.sigma_late is None
    store = TouchStore(tmp_path)
    store.write("BTC", DAY, [late])
    assert store.read("BTC", DAY) == [late]
    old_schema = pa.schema([f for f in TOUCH_SCHEMA if f.name != "sigma_late"])
    old = {k: v for k, v in late.__dict__.items() if k != "sigma_late"}
    pq.write_table(pa.Table.from_pylist([old], schema=old_schema), store.path("BTC", DAY))
    [read] = store.read("BTC", DAY) or []
    assert read.sigma_late is None
