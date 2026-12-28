"""The anchored volume profile (#247): one test per Gherkin scenario, then the rest of the module,
the monitor's `GET /api/volume-profile`. The bot's journal lines are tested in `test_bot.py`."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agentic_daytrade_lab.bot.stores import Stores
from agentic_daytrade_lab.data import volume_profile as vpvr
from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.indicators import Swing, SwingKind
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.monitor import schema
from agentic_daytrade_lab.monitor.app import MarketService, create_app
from agentic_daytrade_lab.monitor.market import Market
from agentic_daytrade_lab.monitor.volume_profile import VolumeProfileReader
from tests.test_monitor import Clock, candles, quiet

THIRTY_S = timedelta(seconds=30)
FIVE_MIN = timedelta(minutes=5)
DAY = datetime(2026, 12, 22, tzinfo=UTC)
INSTRUMENT = "BTC-PERPETUAL"


def c5(start: datetime, open_: float, close: float, high: float | None = None,
       low: float | None = None) -> Candle:  # fmt: skip
    return Candle(start, FIVE_MIN, open_, high or max(open_, close), low or min(open_, close),
                  close, 10.0, 10.0, 5)  # fmt: skip


def c30(start: datetime, low: float, high: float, buy: float = 1.0, sell: float = 1.0) -> Candle:
    return Candle(start, THIRTY_S, low, high, low, high, buy, sell, 3)


def walls(at: datetime, calls: list[float], puts: list[float], half: float = 0.2) -> WallRow:
    def ranked(strikes: list[float]) -> list[RankedWall]:
        return [
            RankedWall(i + 1, s, s * (1 - half / 100), s * (1 + half / 100))
            for i, s in enumerate(strikes)
        ]

    return WallRow(
        time=at, asset="BTC", spot=None, expiry=None, call_wall=None, put_wall=None,
        call_low=None, call_high=None, put_low=None, put_high=None, flip=None, regime=None,
        score=None, call_walls=ranked(calls), put_walls=ranked(puts),
    )  # fmt: skip


def falling_day() -> tuple[list[Candle], list[Swing], WallRow, datetime]:
    """From 48,600 up to a swing high at 48,900 at 10:00, then down through the 48,000 call
    range into the 47,500 range by 12:00."""
    out = []
    t = DAY.replace(hour=8)
    price = 48_600.0
    while t < DAY.replace(hour=10):  # up to the top
        out.append(c5(t, price, price + 10))
        price += 10
        t += FIVE_MIN
    top = c5(t, price, price, high=48_900.0)
    out.append(top)
    t += FIVE_MIN
    while t < DAY.replace(hour=12):  # down, 60 a candle, to 47,500
        nxt = max(47_500.0, price - 60)
        out.append(c5(t, price, nxt))
        price = nxt
        t += FIVE_MIN
    swing = Swing(SwingKind.HIGH, top.start, 48_900.0, top.start + 6 * FIVE_MIN)
    old_low = Swing(SwingKind.LOW, DAY.replace(hour=8), 48_600.0, DAY.replace(hour=8, minute=30))
    row = walls(DAY.replace(hour=11, minute=59), calls=[48_000.0, 49_000.0], puts=[47_500.0])
    return out, [old_low, swing], row, t


# --- the Gherkin scenarios ----------------------------------------------------------------------


def test_the_anchor_is_the_swing_where_the_move_started() -> None:
    """Given the price fell from a swing high at 48,900 through the 48,000 call range and now
    trades in the 47,500 range, then the anchor is the 48,900 swing high."""
    five, swings, row, now = falling_day()
    found = vpvr.anchor(five, swings, row, now)
    assert found.kind == "swing high" and found.price == 48_900.0
    assert found.time == DAY.replace(hour=10) and found.ranges_crossed == 1


def test_the_node_and_the_poc() -> None:
    """Given 30 s candles with most volume between 47,450 and 47,560, then the POC lies in
    47,450-47,560 and the node covers it."""
    start = DAY.replace(hour=11)
    thirty = [c30(start + i * THIRTY_S, 47_300.0, 47_800.0) for i in range(20)]  # a thin spread
    thirty += [c30(start + (20 + i) * THIRTY_S, 47_450.0, 47_560.0, 20.0, 20.0) for i in range(40)]
    now = start + 60 * THIRTY_S
    p = vpvr.profile(thirty, start, now, vpvr.bin_width(47_500.0))
    poc = vpvr.poc(p)
    assert poc is not None and 47_450.0 <= poc <= 47_560.0
    node = vpvr.node(p, (47_405.0, 47_595.0))
    assert node is not None and node[0] <= poc <= node[1]
    assert node[0] >= 47_400.0 and node[1] <= 47_610.0  # the dense block, not the thin spread


def test_no_look_ahead() -> None:
    """Given now is 12:00:10, then the 12:00:00-12:00:30 candle is not in the profile."""
    start = DAY.replace(hour=11, minute=59)
    thirty = [c30(start, 47_500.0, 47_510.0), c30(start + THIRTY_S, 47_500.0, 47_510.0),
              c30(DAY.replace(hour=12), 48_000.0, 48_010.0, 999.0, 999.0)]  # fmt: skip
    p = vpvr.profile(thirty, start, DAY.replace(hour=12, second=10), 9.5)
    assert p.total == pytest.approx(4.0)
    assert max(b.high for b in p.bins) < 47_600.0 and p.end == DAY.replace(hour=12)


# --- the anchor ---------------------------------------------------------------------------------


def test_a_swing_known_later_or_broken_since_is_not_the_anchor() -> None:
    five, swings, row, now = falling_day()
    early = swings[1].known_at - timedelta(seconds=1)
    assert vpvr.anchor(five, swings, row, early).kind != "swing high"  # not known yet
    broken = [*five, c5(now, 47_500.0, 47_500.0, high=49_000.0)]
    later = vpvr.anchor(broken, swings, row, now + FIVE_MIN)
    assert later.kind == "day open"  # traded above 48,900 since: no longer the move's top


def test_a_lower_high_inside_the_fall_keeps_the_top() -> None:
    five, swings, row, now = falling_day()
    at = DAY.replace(hour=11)
    pause = Swing(SwingKind.HIGH, at, 48_150.0, at + 6 * FIVE_MIN)  # past the 48,000 range too
    found = vpvr.anchor(five, [*swings, pause], row, now)
    assert found.price == 48_900.0


def test_more_than_three_ranges_back_is_too_far() -> None:
    five, swings, _, now = falling_day()
    many = walls(now, calls=[47_700.0, 47_900.0, 48_100.0, 48_300.0], puts=[47_500.0], half=0.1)
    assert vpvr.anchor(five, swings, many, now).kind == "day open"


def test_with_no_swing_the_anchor_is_the_day_s_open() -> None:
    five, _, row, now = falling_day()
    assert vpvr.anchor(five, [], row, now) == vpvr.Anchor(DAY, 48_600.0, "day open", 0)


def test_a_rise_anchors_at_the_swing_low() -> None:
    t = DAY.replace(hour=8)
    five = [c5(t + i * FIVE_MIN, 47_400.0 + 30 * i, 47_430.0 + 30 * i) for i in range(30)]
    low = Swing(SwingKind.LOW, t, 47_380.0, t + 6 * FIVE_MIN)
    row = walls(t, calls=[48_400.0], puts=[47_800.0])
    found = vpvr.anchor(five, [low], row, t + 30 * FIVE_MIN)
    assert found.kind == "swing low" and found.price == 47_380.0 and found.ranges_crossed == 1


# --- the profile --------------------------------------------------------------------------------


def test_a_candle_s_volume_is_spread_across_its_high_low() -> None:
    start = DAY
    p = vpvr.profile([c30(start, 100.0, 120.0, buy=4.0, sell=2.0)], start, start + THIRTY_S, 10.0)
    assert [(b.low, b.high) for b in p.bins] == [(100.0, 110.0), (110.0, 120.0), (120.0, 130.0)]
    assert [b.buy for b in p.bins] == pytest.approx([2.0, 2.0, 0.0])
    assert [b.delta for b in p.bins] == pytest.approx([1.0, 1.0, 0.0])
    flat = vpvr.profile([c30(start, 105.0, 105.0)], start, start + THIRTY_S, 10.0)
    assert [(b.low, b.volume) for b in flat.bins] == [(100.0, 2.0)]


def test_the_value_area_holds_70_percent_around_the_poc() -> None:
    start = DAY
    vols = [1, 2, 10, 30, 12, 3, 1]
    thirty = [c30(start + i * THIRTY_S, 100.0 + 10 * i + 1, 100.0 + 10 * i + 9, v, 0.0)
              for i, v in enumerate(vols)]  # fmt: skip
    p = vpvr.profile(thirty, start, start + 10 * THIRTY_S, 10.0)
    assert vpvr.poc(p) == 135.0
    va = vpvr.value_area(p)
    assert va == (130.0, 150.0)  # 30, then 12 above (more than the 10 below): 42 of 59, 71 %
    assert vpvr.value_area(p, share=0.8) == (120.0, 150.0)  # then the 10 below: 52, 88 %


def test_the_node_nearest_the_entry_range_and_the_position() -> None:
    start = DAY
    blocks = [(47_000.0, 47_040.0), (47_500.0, 47_540.0)]  # two nodes, a gap between
    thirty = [c30(start + (i + 20 * k) * THIRTY_S, lo, hi, 10.0, 10.0)
              for k, (lo, hi) in enumerate(blocks) for i in range(20)]  # fmt: skip
    p = vpvr.profile(thirty, start, start + 40 * THIRTY_S, 9.5)
    found = vpvr.nodes(p)
    assert len(found) == 2
    near_low = vpvr.node(p, (46_950.0, 47_050.0))
    near_high = vpvr.node(p, (47_480.0, 47_560.0))
    assert near_low is not None and near_low[1] < 47_100.0
    assert near_high is not None and near_high[0] > 47_400.0
    assert vpvr.position(47_520.0, near_high) == "inside"
    assert vpvr.position(47_700.0, near_high) == "above"
    assert vpvr.position(47_200.0, near_high) == "below"
    assert vpvr.position(None, near_high) is None and vpvr.position(1.0, None) is None


def test_an_empty_profile_gives_nothing() -> None:
    p = vpvr.profile([], DAY, DAY + THIRTY_S, 9.5)
    assert p.bins == () and vpvr.poc(p) is None and vpvr.value_area(p) is None
    assert vpvr.node(p, None) is None
    with pytest.raises(ValueError):
        vpvr.profile([], DAY, DAY, 0.0)


def test_the_bin_is_0_02_percent_in_whole_ticks() -> None:
    assert vpvr.bin_width(47_500.0) == 9.5
    assert vpvr.bin_width(48_123.0) == 9.5  # 9.62 → 9.5
    assert vpvr.bin_width(100.0) == 0.5  # at least a tick


def test_the_journal_fields() -> None:
    five, swings, row, now = falling_day()
    thirty = [c30(now - (i + 1) * THIRTY_S, 47_480.0, 47_540.0) for i in range(30)]
    vp = vpvr.summarize(five, swings, thirty, row, now)
    assert vp is not None
    fields = vpvr.journal_fields(vp, 47_500.0)
    assert fields["vp_anchor_price"] == 48_900.0 and fields["vp_anchor_kind"] == "swing high"
    assert fields["vp_anchor_time"] == DAY.replace(hour=10) and fields["vp_ranges_crossed"] == 1
    assert fields["vp_position"] == "inside" and fields["vp_bin"] == 9.5
    assert fields["vp_node_low"] <= fields["vp_poc"] <= fields["vp_node_high"]
    assert fields["vp_va_low"] <= fields["vp_poc"] <= fields["vp_va_high"]
    assert vpvr.journal_fields(None, 1.0) == {}
    assert vpvr.summarize([], [], [], None, now) is None


# --- the monitor --------------------------------------------------------------------------------


def test_the_monitor_serves_the_profile(tmp_path: Path) -> None:
    """`GET /api/volume-profile` reads the stores as the bot does: the anchor, the bins, the POC
    and the node, never a 30 s candle that had not closed."""
    five, _, row, now = falling_day()
    thirty = []
    for c in five:  # each 5-minute candle as 10 thirty-second ones across its range
        for i in range(10):
            thirty.append(c30(c.start + i * THIRTY_S, c.low, c.high))
    thirty.append(c30(now, 50_000.0, 50_010.0, 999.0, 999.0))  # forming at `now`: never read
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, thirty)
    store.write(INSTRUMENT, aggregate([c for c in thirty if c.end <= now], FIVE_MIN))
    WallStore(tmp_path).append(row)
    reader = VolumeProfileReader(Stores(tmp_path, "BTC", INSTRUMENT))
    service = MarketService(Market("BTC", candles(20, end=now), started=now), quiet,
                            clock=Clock(now + timedelta(seconds=10)))  # fmt: skip
    client = TestClient(create_app(service, profile=reader))
    body = schema.VolumeProfileData.model_validate(client.get("/api/volume-profile").json())
    assert body.found and body.anchor_kind == "swing high" and body.anchor_price == 48_900.0
    assert body.poc is not None and body.node_low is not None and body.node_high is not None
    assert body.bins and max(b.high for b in body.bins) < 49_000.0
    assert body.bin == 9.5 and body.close is not None and 47_405.0 <= body.close <= 47_595.0
    empty = TestClient(create_app(service)).get("/api/volume-profile").json()
    assert empty["found"] is False and empty["bins"] == []


# --- the day's profile (#390): the DOM's left column ---------------------------------------------


def _day_stores(tmp_path: Path) -> tuple[Stores, datetime]:
    """Yesterday's last 30 s candle (23:59:30) at 48,400-48,410, then from 00:00 UTC to 00:10 a
    buyer at 48,500-48,509.5 (3 bought, 1 sold a candle) and, from 00:05, a seller at 48,600 (1
    bought, 4 sold)."""
    midnight = DAY + timedelta(days=1)
    thirty = [c30(midnight - THIRTY_S, 48_400.0, 48_410.0, 50.0, 0.0)]
    t = midnight
    while t < midnight + timedelta(minutes=10):
        if t < midnight + FIVE_MIN:
            thirty.append(c30(t, 48_500.0, 48_509.5, 3.0, 1.0))
        else:
            thirty.append(c30(t, 48_600.0, 48_600.0, 1.0, 4.0))
        t += THIRTY_S
    store = CandleStore(tmp_path)
    store.write(INSTRUMENT, thirty)
    store.write(INSTRUMENT, aggregate(thirty, FIVE_MIN))
    return Stores(tmp_path, "BTC", INSTRUMENT), midnight + timedelta(minutes=10)


def test_the_day_profile_starts_at_00_00_utc_with_buy_sell_and_delta(tmp_path: Path) -> None:
    stores, now = _day_stores(tmp_path)
    body = VolumeProfileReader(stores).read_day(now + timedelta(seconds=5))
    assert body.found and body.anchor_kind == "day open" and body.anchor_time == now - 2 * FIVE_MIN
    assert body.bin == 9.5  # the same bin: 0.02 % of the last close, in whole ticks
    # yesterday's 23:59:30 candle (48,400-48,410, 50 bought) is not in today's profile
    assert min(b.low for b in body.bins) >= 48_450.0
    assert sum(b.buy for b in body.bins) == pytest.approx(10 * 3.0 + 10 * 1.0)
    assert sum(b.sell for b in body.bins) == pytest.approx(10 * 1.0 + 10 * 4.0)
    by_low = {b.low: b for b in body.bins}
    buyer = [b for low, b in by_low.items() if 48_490.0 <= low < 48_510.0 and b.buy > 0]
    assert buyer and all(b.delta > 0 for b in buyer)
    seller = next(b for b in body.bins if b.low <= 48_600.0 < b.high)
    assert seller.buy == pytest.approx(10.0) and seller.sell == pytest.approx(40.0)
    assert seller.delta == pytest.approx(-30.0)
    assert body.poc is not None and body.va_low is not None and body.va_high is not None
    assert body.node_low is None and body.node_high is None and body.position is None


def test_the_day_profile_is_computed_once_per_complete_30_s_step(tmp_path: Path) -> None:
    stores, now = _day_stores(tmp_path)
    reader = VolumeProfileReader(stores)
    first = reader.read_day(now + timedelta(seconds=2))
    again = reader.read_day(now + timedelta(seconds=29))
    assert reader.day_computed == 1 and again.bins == first.bins
    assert again.as_of == now + timedelta(seconds=29)
    reader.read_day(now + timedelta(seconds=31))  # the next step: its 30 s candle is not in yet
    reader.read_day(now + timedelta(seconds=40))
    assert reader.day_computed == 3  # an incomplete step is never kept


def test_no_data_gives_no_bins(tmp_path: Path) -> None:
    reader = VolumeProfileReader(Stores(tmp_path, "BTC", INSTRUMENT))
    body = reader.read_day(DAY)
    assert body.found is False and body.bins == []
    assert reader.day_computed == 0


def test_the_monitor_serves_the_day_profile(tmp_path: Path) -> None:
    stores, now = _day_stores(tmp_path)
    service = MarketService(Market("BTC", candles(20, end=now), started=now), quiet,
                            clock=Clock(now + timedelta(seconds=10)))  # fmt: skip
    client = TestClient(create_app(service, profile=VolumeProfileReader(stores)))
    body = schema.VolumeProfileData.model_validate(client.get("/api/volume-profile/day").json())
    assert body.found and body.anchor_kind == "day open" and body.bins
    empty = TestClient(create_app(service)).get("/api/volume-profile/day").json()
    assert empty["found"] is False and empty["bins"] == []


# --- #396: the day's POC, VAH and VAL; `at` for the trade playback ------------------------------


def test_the_day_profile_s_poc_and_value_area_follow_the_anchored_rule(tmp_path: Path) -> None:
    """#396: the day route's POC, VAH and VAL. The seller's 50 at 48,600 (one 9.5 bin,
    48,592.5-48,602) is the POC; the 70 % (63 of 90) reaches down through the empty bins to the
    buyer's two bins (29.47 and 10.53 of 40): VAL 48,497.5, VAH 48,602."""
    stores, now = _day_stores(tmp_path)
    body = VolumeProfileReader(stores).read_day(now + timedelta(seconds=5))
    assert body.poc == pytest.approx(48_597.25)
    assert body.va_low == pytest.approx(48_497.5) and body.va_high == pytest.approx(48_602.0)
    # the same functions as the anchored profile's, on the same bins
    bins = tuple(vpvr.Bin(b.low, b.high, b.buy, b.sell) for b in body.bins)
    p = vpvr.Profile(DAY, now, 9.5, bins)
    va = vpvr.value_area(p)
    assert va is not None and body.poc == pytest.approx(vpvr.poc(p) or 0.0)
    assert (body.va_low, body.va_high) == (pytest.approx(va[0]), pytest.approx(va[1]))


def test_the_day_profile_at_a_time_reads_only_that_day_up_to_it(tmp_path: Path) -> None:
    """#396, the boundaries: at 00:05:30 the buyer's ten 30 s candles and the seller's first one,
    never yesterday's 23:59:30 one (50 bought); at 00:05 only the buyer's, so the POC is the
    buyer's; before the day's first 5-minute close there is no bin width yet: nothing."""
    stores, now = _day_stores(tmp_path)
    midnight = now - 2 * FIVE_MIN
    reader = VolumeProfileReader(stores)
    first = reader.read_day(midnight + FIVE_MIN + THIRTY_S, cache=False)
    assert first.found and first.anchor_time == midnight
    assert sum(b.buy for b in first.bins) == pytest.approx(10 * 3.0 + 1.0)
    assert sum(b.sell for b in first.bins) == pytest.approx(10 * 1.0 + 4.0)
    buyer = reader.read_day(midnight + FIVE_MIN, cache=False)
    assert buyer.poc is not None and 48_497.5 <= buyer.poc <= 48_516.5
    assert buyer.va_high is not None and buyer.va_high < 48_592.5
    before = reader.read_day(midnight - timedelta(seconds=1), cache=False)
    assert before.found is False and before.bins == []


def test_a_past_read_neither_uses_nor_replaces_the_live_cache(tmp_path: Path) -> None:
    """#396: the playback's reads (`cache=False`) are computed each time and leave the live
    step's entry in place."""
    stores, now = _day_stores(tmp_path)
    reader = VolumeProfileReader(stores)
    live = reader.read_day(now + timedelta(seconds=2))
    assert reader.day_computed == 1
    reader.read_day(now - FIVE_MIN, cache=False)
    reader.read_day(now - FIVE_MIN, cache=False)
    assert reader.day_computed == 3
    again = reader.read_day(now + timedelta(seconds=20))
    assert reader.day_computed == 3 and again.bins == live.bins
    # the live step's own time, read as a past one, is computed again, not served
    reader.read_day(now + timedelta(seconds=20), cache=False)
    assert reader.day_computed == 4


def test_the_monitor_serves_the_day_profile_at_a_time(tmp_path: Path) -> None:
    """#396: `GET /api/volume-profile/day?at=` as it stood then; a time after now is now."""
    stores, now = _day_stores(tmp_path)
    reader = VolumeProfileReader(stores)
    service = MarketService(Market("BTC", candles(20, end=now), started=now), quiet,
                            clock=Clock(now + timedelta(seconds=10)))  # fmt: skip
    client = TestClient(create_app(service, profile=reader))
    at = (now - FIVE_MIN).isoformat()
    past = schema.VolumeProfileData.model_validate(
        client.get("/api/volume-profile/day", params={"at": at}).json()
    )
    assert past.as_of == now - FIVE_MIN and past.poc is not None and past.poc < 48_592.5
    later = (now + timedelta(days=1)).isoformat()
    capped = client.get("/api/volume-profile/day", params={"at": later}).json()
    assert capped["as_of"].startswith((now + timedelta(seconds=10)).strftime("%Y-%m-%dT%H:%M:%S"))
    assert capped["poc"] == pytest.approx(48_597.25)
    assert reader._day is None  # the `at` reads cached nothing
    empty = TestClient(create_app(service)).get("/api/volume-profile/day", params={"at": at}).json()
    assert empty["found"] is False
