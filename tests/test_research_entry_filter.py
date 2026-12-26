"""The owner's entry context of 2026-12-24 in the replay (research): the features (the trend vs
the session VWAP, the pullback, the 30 s RSI, the flow in the meter's scale) with no look-ahead
and no trend in the VWAP-reset hour; `entry_filter` on the bot's decisions; and the
`trend_pullback_setup` entry on hand-made bars."""

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import POSITIVE
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import entry_features as ef
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.playbook_replay import (
    BETWEEN_RANGES,
    IN_A_RANGE,
    TREND_PULLBACK,
    HourlyWalls,
    Replay,
    ReplayConfig,
    flow_row,
    location,
)
from agentic_daytrade_lab.research.playbook_replay import Run as ReplayRun
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading.entries import flow_gate
from tests.research_bars import START, bars, random_walk
from tests.test_research_playbook_replay import (
    DIP_CLOSE,
    DVOL,
    DVOL_T,
    scenario,
    series_of,
    walls_row,
)

Row = tuple[float, float, float, float, float]
FIVE = timedelta(minutes=5)


def five_minute(closes: list[float], start: datetime = START, volume: float = 1.0) -> list[Candle]:
    return [
        Candle(start + i * FIVE, FIVE, c, c + 1, c - 1, c, volume / 2, volume / 2, 1)
        for i, c in enumerate(closes)
    ]


# --------------------------------------------------------------------------- the features


def test_the_trend_is_the_close_against_the_session_vwap_signed_for_the_side() -> None:
    closes = [45_000.0 + 10 * i for i in range(40)]
    f = ef.Features5m.of(five_minute(closes))
    i = 30  # 02:30, past the reset hour
    vwap = np.mean(closes[: i + 1])  # equal volumes, typical price = close here
    assert f.vwap[i] == pytest.approx(vwap)
    expected = (closes[i] - vwap) / vwap * 1e4
    assert f.trend(i, "buy") == pytest.approx(expected)
    assert f.trend(i, "sell") == pytest.approx(-expected)
    assert f.trend_ok(i, "buy", expected - 1) and not f.trend_ok(i, "buy", expected + 1)
    assert not f.trend_ok(i, "sell", 0.0)


def test_no_trend_in_the_hour_after_the_vwap_reset() -> None:
    """The 5-minute candles that start 00:00-00:55 UTC (closes 00:05-01:00) have no trend, on
    every day: NaN, never a pass, even at a threshold of minus infinity."""
    start = START - timedelta(hours=2)  # 22:00 the day before
    closes = [45_000.0 + 20 * i for i in range(60)]
    candles = five_minute(closes, start)
    f = ef.Features5m.of(candles)
    for i, c in enumerate(candles):
        reset = c.start.hour == 0
        assert math.isnan(f.trend_bp[i]) == reset, c.start
        if reset:
            assert not f.trend_ok(i, "buy", -math.inf)
            assert not f.setup(i, "buy", -math.inf)
    first = next(i for i, c in enumerate(candles) if c.start.hour == 1)
    assert math.isfinite(f.trend_bp[first])  # 01:00-01:05 has an hour of VWAP behind it


def test_the_pullback_is_the_close_beyond_the_ema_9_against_the_trend() -> None:
    up = [45_000.0 + 10 * i for i in range(30)]
    f = ef.Features5m.of(five_minute([*up, up[-1] - 60]))  # a drop under the EMA 9
    i = len(up)
    assert f.close[i] < f.ema9[i]
    assert f.pullback(i, "buy") and not f.pullback(i, "sell")
    assert not f.pullback(i - 1, "buy")  # the rising close is above its EMA 9
    # the SMA 20 lags further: the drop is under the EMA 9 but not under the SMA 20
    assert f.close[i] > f.sma20[i]
    assert not f.pullback(i, "buy", sma20=True)
    g = ef.Features5m.of(five_minute([*up, up[-1] - 200]))
    assert g.pullback(i, "buy", sma20=True)


def test_no_look_ahead_in_any_feature() -> None:
    """Index i of every series is the same computed on the candles up to i as on all of them."""
    rows = random_walk(600, seed=7)
    closes = [r[3] for r in rows]
    closes5 = closes[::10]
    candles = five_minute(closes5, START - timedelta(hours=1))
    whole = ef.Features5m.of(candles)
    whole_rsi = ef.rsi30(closes)
    for i in (20, 35, 47, len(candles) - 1):
        part = ef.Features5m.of(candles[: i + 1])
        for name in ("close", "vwap", "ema9", "sma20", "trend_bp"):
            a, b = getattr(whole, name)[i], getattr(part, name)[i]
            assert (math.isnan(a) and math.isnan(b)) or a == pytest.approx(b), (name, i)
    for k in (14, 100, 333, 599):
        assert ef.rsi30(closes[: k + 1])[k] == pytest.approx(whole_rsi[k])
    assert all(math.isnan(x) for x in whole_rsi[:14])


def test_the_rsi_dip() -> None:
    assert ef.rsi_dipped(38.0, "buy", 40) and not ef.rsi_dipped(41.0, "buy", 40)
    assert ef.rsi_dipped(62.0, "sell", 40) and not ef.rsi_dipped(59.0, "sell", 40)
    assert not ef.rsi_dipped(math.nan, "buy", 40)


def test_the_flow_in_the_meters_scale() -> None:
    """A 30 s bar's volume as one row at its close (the replay) vs spread over its 30 seconds
    (the bot's meter, one row a second): the meter reads `LIVE_FLOW_FACTOR` of the replay."""
    end = START + timedelta(seconds=30)
    one = flow_gate([flow_row(end, 900_000.0, 300_000.0)], "buy", end)
    spread = [flow_row(START + timedelta(seconds=j + 1), 30_000.0, 10_000.0) for j in range(30)]
    meter = flow_gate(spread, "buy", end)
    assert meter.net == pytest.approx(ef.live_net(one.net))
    assert abs(ef.LIVE_FLOW_FACTOR - 0.553) < 0.001


# --------------------------------------------------------------------------- the filter


def run(b: Bars, config: ReplayConfig, row: WallRow | None = None) -> ReplayRun:
    source = HourlyWalls([row or walls_row(START, POSITIVE)], timedelta(hours=6))
    return Replay(series_of(b), source, DVOL_T, DVOL, config).run()


def test_the_new_options_are_off_by_default() -> None:
    base = ReplayConfig()
    assert not base.entry_filter and not base.trend_pullback_setup
    assert not base.changed()
    assert ps.config_name(base) == "baseline"
    with pytest.raises(ValueError):
        ReplayConfig(only_trend_pullback=True)


def test_the_filter_keeps_the_trade_when_every_condition_holds() -> None:
    """The dip into the put range closes under its EMA 9 (the pullback) with buying flow: with
    the thresholds out of the way the filter keeps the bot's trade as it is."""
    b = scenario(buy_share=0.9)
    plain = run(b, ReplayConfig(continuation=False))
    kept = run(
        b,
        ReplayConfig(
            continuation=False, entry_filter=True, trend_min_bp=-1e9, filter_min_net_usd=0.0
        ),
    )
    assert plain.filled and [t.decided_at for t in kept.filled] == [
        t.decided_at for t in plain.filled
    ]
    assert kept.filled[0].decided_at == DIP_CLOSE
    assert kept.filled[0].pnl_btc == pytest.approx(plain.filled[0].pnl_btc)
    assert kept.counts["filter: kept"] >= 1
    assert kept.filled[0].location == IN_A_RANGE


@pytest.mark.parametrize(
    ("trend", "net", "why"),
    [
        (0.0, 0.0, "filter: trend too weak (or the VWAP-reset hour)"),  # the dip is under VWAP
        (-1e9, 1e9, "filter: flow too weak (or unknown)"),
    ],
)
def test_the_filter_skips_the_trade(trend: float, net: float, why: str) -> None:
    b = scenario(buy_share=0.9)
    cfg = ReplayConfig(
        continuation=False, entry_filter=True, trend_min_bp=trend, filter_min_net_usd=net
    )
    out = run(b, cfg)
    assert not [t for t in out.filled if t.decided_at == DIP_CLOSE]
    assert out.counts[why] >= 1
    assert [d for d in out.decisions if d.time == DIP_CLOSE and not d.opened]


def test_the_filter_skips_without_the_aggressor_side() -> None:
    """Spot bars have no flow: the condition cannot hold, the entry is skipped."""
    cfg = ReplayConfig(entry_filter=True, trend_min_bp=-1e9, filter_min_net_usd=0.0)
    out = run(scenario(), cfg)
    assert not out.filled
    assert out.counts["filter: flow too weak (or unknown)"] >= 1


# --------------------------------------------------------------------------- the setup

PUT = 44_000.0
CALL = 46_500.0


def far_walls(at: datetime) -> WallRow:
    """A put range far below and a call range above the run-up: the setup enters between them."""
    put = RankedWall(1, PUT, PUT * 0.998, PUT * 1.002)
    call = RankedWall(1, CALL, CALL * 0.998, CALL * 1.002)
    return WallRow(
        time=at, asset="BTC", spot=45_000.0, expiry=at + timedelta(hours=20),
        call_wall=call.strike, put_wall=put.strike, call_low=call.low, call_high=call.high,
        put_low=put.low, put_high=put.high, flip=44_500.0, regime=POSITIVE, score=1.0,
        call_walls=[call], put_walls=[put], day_type="normal", half_width_pct=0.2,
    )  # fmt: skip


RISE_END = START + timedelta(hours=2)
DIP_END = RISE_END + FIVE  # the pullback's 5-minute close: the setup arms here


def trend_pullback(dip: float = 35.0, rebound_buy: float = 0.8) -> Bars:
    """1 h flat at 45,000, 1 h up 7.5 a bar to 45,900 (buying), a 5-minute drop of `dip` a bar
    (selling: the 30 s RSI dips, the 5 m close falls under its EMA 9, still far above the
    VWAP), then a rebound of 10 a bar on `rebound_buy` of the volume, and flat."""
    rows: list[Row] = []
    buy: list[float] = []
    vol = 1_000_000.0
    price = 45_000.0

    def add(o: float, c: float, share: float) -> None:
        rows.append((o, max(o, c), min(o, c), c, vol))
        buy.append(share * vol)

    for _ in range(120):
        add(price, price, 0.5)
    for _ in range(120):
        add(price, price + 7.5, 0.7)
        price += 7.5
    for _ in range(10):
        add(price, price - dip, 0.3)
        price -= dip
    for _ in range(80):
        add(price, price + 10, rebound_buy)
        price += 10
    for _ in range(200):
        add(price, price, 0.5)
    return bars(rows, buy=buy)


SETUP = ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True)


def test_the_setups_preconditions_on_the_bars() -> None:
    b = trend_pullback()
    s = series_of(b)
    f = ef.Features5m.of(s.c5)
    i = next(j for j, c in enumerate(s.c5) if c.end == DIP_END)
    assert f.trend(i, "buy") > 50 and f.pullback(i, "buy")
    assert not f.pullback(i - 1, "buy")  # the run-up's closes are above their EMA 9
    k = int(np.searchsorted(b.t, int(DIP_END.timestamp()))) - 1
    assert ef.rsi30(b.c.tolist())[k] < 40


def test_the_setup_enters_above_the_last_30s_high_once_the_flow_turns() -> None:
    out = run(trend_pullback(), SETUP, far_walls(START))
    assert out.counts["setup: armed"] >= 1
    trades = [t for t in out.filled if t.rule == TREND_PULLBACK]
    assert len(trades) == 1
    t = trades[0]
    first = t.entries[0]
    # armed at the dip's close (selling: the gate is no-go there); the first rebound bar closes
    # 02:05:30 with the gate go: a buy-stop at its high + a tick fills in the next bar at it + a
    # tick (the stop-limit's fill)
    low = 45_900.0 - 10 * 35.0
    rebound_high = low + 10
    assert first.time == DIP_END + timedelta(seconds=60)
    assert first.price == rebound_high + 0.5 + 0.5
    # the candle's low - a tick is 10.5 points away: the floor puts it 40 below the trigger
    assert t.setup_stops[first.label] == rebound_high + 0.5 - 40
    assert t.location == BETWEEN_RANGES
    assert t.decided_at >= DIP_END  # never before the arming close: no look-ahead
    # each next slice needs a new dip since the last fill: the 30 s RSI is still <= 40 at the
    # early rebound's closes (Wilder's lag), so it adds a slice a bar up to C2's 5, and none after
    b = trend_pullback()
    r = ef.rsi30(b.c.tolist())
    assert 1 < len(t.entries) <= 5
    for e in t.entries:
        k = int(np.searchsorted(b.t, int(e.time.timestamp()))) - 2  # the close before its bar
        assert r[k] <= 40, e
    assert t.r(ps.CONST) == pytest.approx(t.pnl_btc / t.risk_btc(ps.CONST))


def test_the_setup_alone_opens_none_of_the_bots_trades() -> None:
    out = run(scenario(), SETUP)
    assert not [t for t in out.filled if t.rule != TREND_PULLBACK]
    assert out.counts["bot decisions not opened (the setup alone)"] >= 1
    assert [d for d in out.decisions if d.time == DIP_CLOSE and not d.opened]


def test_the_stop_is_the_candles_low_when_beyond_the_floor() -> None:
    out = run(trend_pullback(), ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True,
                                             min_stop_points=0.0), far_walls(START))  # fmt: skip
    t = next(t for t in out.filled if t.rule == TREND_PULLBACK)
    low = 45_900.0 - 10 * 35.0
    assert t.setup_stops[t.entries[0].label] == low - 0.5  # the rebound bar's low - a tick


@pytest.mark.parametrize(
    "cfg",
    [
        ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True, rsi30_max=5.0),
        ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True, trend_min_bp=1e6),
        ReplayConfig(trend_pullback_setup=True, only_trend_pullback=True, setup_min_net_usd=1e9),
    ],
    ids=["no RSI dip", "no trend", "flow too weak"],
)
def test_no_setup_trade_without_each_condition(cfg: ReplayConfig) -> None:
    out = run(trend_pullback(), cfg, far_walls(START))
    assert not [t for t in out.filled if t.rule == TREND_PULLBACK]


def test_no_entry_against_selling_and_the_arm_expires() -> None:
    """A rebound on selling flow keeps the gate no-go: no entry; the arm expires at
    `arm_minutes` (and re-arms only on a new pullback close)."""
    out = run(trend_pullback(rebound_buy=0.3), SETUP, far_walls(START))
    assert not out.filled
    assert out.counts.get("setup: armed", 0) >= 1


def test_the_cli_builds_the_config_and_names_it() -> None:
    args = cli._parser().parse_args(
        ["playbook-replay", "--single", "--only-trend-pullback", "--trend-min-bp", "80",
         "--setup-min-net-usd", "150000"]
    )  # fmt: skip
    cfg = cli.single_config(args)
    assert cfg.trend_pullback_setup and cfg.only_trend_pullback and cfg.trend_min_bp == 80
    assert cfg.name.startswith("trend pullback setup alone (trend ≥ 80 bp")
    args = cli._parser().parse_args(
        ["playbook-replay", "--single", "--entry-filter", "--filter-min-net-usd", "150000"]
    )
    cfg = cli.single_config(args)
    assert cfg.entry_filter and cfg.filter_min_net_usd == 150_000
    assert cfg.name == "entry filter (trend ≥ 50 bp, pullback beyond EMA 9, net ≥ 150,000 USD)"
    assert cli._variant_flags(args)


def test_the_report_flags_a_small_n_and_splits_by_session_and_location() -> None:
    out = run(trend_pullback(), SETUP, far_walls(START))
    text, sidecar = ps.render_single(out, START.date(), START.date())
    assert "**n < 100**" in text
    assert "**Session (UTC" in text and "**Location" in text
    assert "| trend_pullback_setup | **`True`** |" in text
    assert sidecar["all"]["n"] == len(out.filled) and sidecar["all"]["small"]
    assert sidecar["counts"]["setup: armed"] >= 1


def test_location() -> None:
    row = far_walls(START)
    assert location(PUT, row) == IN_A_RANGE
    assert location(45_000.0, row) == BETWEEN_RANGES
    assert location(45_000.0, None) == "no walls row"


def test_the_setups_arm_is_dropped_at_midnight() -> None:
    """The trend is undefined after the VWAP reset: an arm standing at 23:55 is disarmed by the
    first 5-minute close of the new day."""
    day = datetime(2026, 12, 15, tzinfo=UTC)
    candles = five_minute([45_000.0 + 10 * i for i in range(30)], day - timedelta(hours=1))
    f = ef.Features5m.of(candles)
    after = next(i for i, c in enumerate(candles) if c.start == day)
    assert not f.trend_ok(after, "buy", -math.inf)
