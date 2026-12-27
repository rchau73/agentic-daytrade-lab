"""#313: the unified pullback rule's options, the volatility-scaled stops, the NYSE open and the
US-open event study's pieces."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.research import cli, us_open, vol_stops
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.market_hours import (
    brt,
    in_open_window,
    minutes_after_open,
    nyse_open,
)
from agentic_daytrade_lab.research.playbook_replay import (
    U1,
    V3_37_REENTRIES,
    HourlyWalls,
    Replay,
    ReplayConfig,
    atr_stops,
)
from agentic_daytrade_lab.research.store import Bars
from agentic_daytrade_lab.trading import reentry
from agentic_daytrade_lab.trading.playbook import SelectedWall
from agentic_daytrade_lab.trading.reentry import EMA9, SMA20
from tests.research_bars import START, bars, random_walk
from tests.test_research_owner_variants import fire_reentries, run, stall
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row


def replay_of(b: Bars, config: ReplayConfig) -> Replay:
    walls = HourlyWalls([walls_row(START)], timedelta(hours=6))
    return Replay(series_of(b), walls, DVOL_T, DVOL, config)


# --- the NYSE open from its own clock ------------------------------------------------------------


def test_the_nyse_open_follows_new_york_daylight_time() -> None:
    assert nyse_open(date(2026, 10, 7)) == datetime(2026, 10, 7, 13, 30, tzinfo=UTC)  # EDT
    assert nyse_open(date(2026, 10, 30)) == datetime(2026, 10, 30, 13, 30, tzinfo=UTC)
    assert nyse_open(date(2026, 11, 2)) == datetime(2026, 11, 2, 14, 30, tzinfo=UTC)  # EST
    assert nyse_open(date(2026, 12, 18)) == datetime(2026, 12, 18, 14, 30, tzinfo=UTC)
    assert brt(datetime(2026, 12, 18, 14, 30, tzinfo=UTC)) == "11:30 BRT"
    assert brt(datetime(2026, 10, 7, 13, 30, tzinfo=UTC)) == "10:30 BRT"


def test_no_open_on_a_weekend_or_an_nyse_holiday() -> None:
    assert nyse_open(date(2026, 12, 19)) is None  # a Saturday
    assert nyse_open(date(2026, 11, 26)) is None  # Thanksgiving
    assert minutes_after_open(datetime(2026, 11, 26, 14, 40, tzinfo=UTC)) is None


def test_the_open_window() -> None:
    opened = datetime(2026, 12, 18, 14, 30, tzinfo=UTC)
    assert minutes_after_open(opened + timedelta(minutes=10)) == 10
    assert in_open_window(opened, 15)
    assert in_open_window(opened + timedelta(minutes=14, seconds=59), 15)
    assert not in_open_window(opened + timedelta(minutes=15), 15)
    assert not in_open_window(opened - timedelta(seconds=1), 15)
    # 14:30 UTC in October is an hour after the open (13:30 UTC in US daylight time)
    assert not in_open_window(datetime(2026, 10, 7, 14, 30, tzinfo=UTC), 15)


# --- the options: off by default, checked ------------------------------------------------------


def test_the_defaults_keep_todays_rules() -> None:
    """v3.38: today's rules are U1's (the bot's band, no time stop, the 25 bp re-entry floor)."""
    cfg = ReplayConfig()
    assert cfg.ema9_rsi_band is None and not cfg.reentry_time_stop
    assert cfg.reentry_min_stop_bp == 25.0 and cfg.pullback_min_stop_bp == 25.0
    assert cfg.stop_atr == "off" and cfg.us_open == "all"
    rep = replay_of(stall(), cfg)
    assert rep.re_settings.time_stop_candles == reentry.DEFAULT_REENTRY.time_stop_candles is None
    assert rep.re_settings.min_stop_bp == reentry.DEFAULT_REENTRY.min_stop_bp == 25.0
    assert rep.re_settings.ema9_buy_rsi == reentry.DEFAULT_REENTRY.ema9_buy_rsi == (50.0, 60.0)
    assert rep.pb_settings.min_stop_bp == 25.0
    assert rep.atr_stop == []


@pytest.mark.parametrize(
    "kw",
    [
        {"ema9_rsi_band": (60.0, 50.0)},
        {"ema9_rsi_band": (-1.0, 50.0)},
        {"stop_atr_k": 0.0},
        {"pullback_min_stop_bp": -1.0},
        {"us_open_minutes": 0},
        {"us_open": "only", "trend_pullback_setup": True},
    ],
)
def test_bad_options_are_refused(kw: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ReplayConfig(**kw)  # type: ignore[arg-type]


def test_the_u1_preset_and_the_atr_variants() -> None:
    u1 = ReplayConfig(**U1)
    assert u1.ema9_rsi_band == (50.0, 60.0) and not u1.reentry_time_stop
    assert u1.reentry_min_stop_bp == 25.0 and u1.pullback
    v = atr_stops(u1, "5m", 0.75)
    assert v.stop_atr == "5m" and v.stop_atr_k == 0.75
    assert v.reentry_min_stop_bp is None and v.pullback_min_stop_bp == 0.0
    assert v.ema9_rsi_band == (50.0, 60.0) and v.pullback
    grid = vol_stops.variants()
    assert [(c.stop_atr, c.stop_atr_k) for c in grid] == [
        ("5m", 0.5), ("5m", 0.75), ("5m", 1.0), ("30s", 2.0), ("30s", 3.0)
    ]  # fmt: skip


# --- the EMA 9 RSI band --------------------------------------------------------------------------


def test_the_ema9_band_for_both_sides() -> None:
    # v3.38: the band is in the replay's re-entry settings (`ReentrySettings.ema9_buy_rsi`); from
    # v3.37's table (>= 65) so the option is what changes it
    rep = replay_of(stall(), ReplayConfig(**{**V3_37_REENTRIES, "ema9_rsi_band": (50.0, 60.0)}))

    def ok(level: str, buy: bool, rsi: float) -> bool:
        return reentry.settings_filter(level, buy, rsi, rep.re_settings)[0]

    assert ok(EMA9, True, 50.0) and ok(EMA9, True, 55.0) and ok(EMA9, True, 60.0)
    assert not ok(EMA9, True, 49.9) and not ok(EMA9, True, 65.0) and not ok(EMA9, True, 100.0)
    assert ok(EMA9, False, 40.0) and ok(EMA9, False, 45.0) and ok(EMA9, False, 50.0)
    assert not ok(EMA9, False, 35.0) and not ok(EMA9, False, 50.1) and not ok(EMA9, False, 0.0)
    # the SMA 20 band stays the bot's 40-60 whatever the EMA 9 band says
    assert ok(SMA20, True, 65.0) is False and ok(SMA20, True, 45.0)
    assert ok(SMA20, False, 55.0)
    assert not reentry.settings_filter(EMA9, True, None, rep.re_settings)[0]


def test_no_reentry_time_stop() -> None:
    rep = replay_of(stall(), ReplayConfig(reentry_time_stop=False))
    assert rep.re_settings.time_stop_candles is None
    assert reentry.time_stop_at(START, rep.re_settings) is None


# --- the stop floors -----------------------------------------------------------------------------


def test_the_reentry_floor_in_bp(monkeypatch: pytest.MonkeyPatch) -> None:
    fire_reentries(monkeypatch)
    b = stall()
    row = walls_row(START)
    wide = run(b, row, ReplayConfig(reentries="v3.31", reentry_min_stop_bp=25.0))
    labels = [(t, label) for t in wide.filled for label in t.re_stops]
    assert labels
    for t, label in labels:
        entry = next(f for f in t.fills if f.label == label and f.kind == "entry")
        trigger = entry.price - 0.5  # filled a tick beyond its trigger
        assert entry.price - t.re_stops[label] >= trigger * 25e-4 - 0.5
        assert t.re_stops[label] % 0.5 == 0
    assert sum(t.re_widened for t in wide.filled) >= 1


def touch(low: float, high: float) -> reentry.Signal:
    return reentry.Signal("buy", EMA9, 0.0, START, high, high, low, high, 55.0, 0.0, "t",
                          on_30s=True)  # fmt: skip


def test_the_atr_floor_takes_the_farthest() -> None:
    rep = replay_of(stall(), ReplayConfig(stop_atr="30s", stop_atr_k=2.0))
    rep.atr_stop = [50.0] * len(rep.atr_stop)
    # 2 x 50 = 100 points below the trigger beats a stop 10 points away
    assert rep._atr_floor("buy", 45_000.0, 44_990.0, 5, None) == (44_900.0, True)
    assert rep._atr_floor("sell", 45_000.0, 45_010.0, 5, None) == (45_100.0, True)
    # the 5 m touch candle's low, a tick beyond, when it is farther
    assert rep._atr_floor("buy", 45_000.0, 44_990.0, 5, touch(44_850.0, 45_020.0)) == (
        44_849.5,
        True,
    )
    # a stop already farther stays
    assert rep._atr_floor("buy", 45_000.0, 44_800.0, 5, touch(44_850.0, 45_020.0)) == (
        44_800.0,
        False,
    )
    # no bar to read it at, or no ATR yet: no floor from it
    assert rep._atr_floor("buy", 45_000.0, 44_990.0, None, None) == (44_990.0, False)
    rep.atr_stop = [None] * len(rep.atr_stop)
    assert rep._atr_floor("buy", 45_000.0, 44_990.0, 5, None) == (44_990.0, False)


def test_the_atr_floor_is_off_by_default() -> None:
    rep = replay_of(stall(), ReplayConfig())
    assert rep._atr_floor("buy", 45_000.0, 44_990.0, 5, touch(44_850.0, 45_020.0)) == (
        44_990.0,
        False,
    )


@pytest.mark.parametrize("frame", ["5m", "30s"])
def test_the_atr_has_no_look_ahead(frame: str) -> None:
    rows = random_walk(600)
    cfg = ReplayConfig(stop_atr=frame)  # type: ignore[arg-type]
    a = replay_of(bars(rows), cfg).atr_stop
    k = 300
    wild = rows[: k + 1] + [(o, h + 900, lo - 900, c, v) for o, h, lo, c, v in rows[k + 1 :]]
    b = replay_of(bars(wild), cfg).atr_stop
    assert a[: k + 1] == b[: k + 1]
    assert a[k + 20 :] != b[k + 20 :]
    if frame == "5m":  # bar k (inside a 5-minute candle) reads the last closed candle's
        assert a[k] == a[k - (k % 10) - 1]


# --- the US-open window ---------------------------------------------------------------------


def test_new_trades_only_or_never_in_the_open_window() -> None:
    inside = datetime(2026, 12, 18, 14, 35, tzinfo=UTC)
    outside = datetime(2026, 12, 18, 15, 0, tzinfo=UTC)
    only = replay_of(stall(), ReplayConfig(us_open="only"))
    skip = replay_of(stall(), ReplayConfig(us_open="skip"))
    every = replay_of(stall(), ReplayConfig())
    assert only._us_open_ok(inside) and not only._us_open_ok(outside)
    assert not skip._us_open_ok(inside) and skip._us_open_ok(outside)
    assert every._us_open_ok(inside) and every._us_open_ok(outside)


def test_only_the_open_window_opens_nothing_on_a_monday_night() -> None:
    """The fixture's day trades at 00:00-04:00 UTC, far from the open: "only" opens nothing."""
    from tests.test_research_owner_variants import dip

    b = dip(buy=0.7)
    row = walls_row(START)
    assert run(b, row, ReplayConfig()).filled
    assert not run(b, row, ReplayConfig(us_open="only")).filled
    assert run(b, row, ReplayConfig(us_open="skip")).filled


# --- the CLI and the names ---------------------------------------------------------------------


def test_the_cli_builds_u1_and_its_variants() -> None:
    p = cli._parser()
    u1 = cli.single_config(p.parse_args(["playbook-replay", "--single", "--u1"]))
    assert u1 == replace(ReplayConfig(**U1), name=u1.name)
    # v3.38: U1's time stop and 25 bp are the defaults now, so not named
    assert u1.name == "pullback slices live + EMA 9 RSI 50-60 (a sell 40-50)"
    live = cli.single_config(p.parse_args(["playbook-replay", "--single", "--pullback-live"]))
    assert replace(live, ema9_rsi_band=(50.0, 60.0), name=u1.name) == u1  # the same rule
    atr = cli.single_config(
        p.parse_args(
            ["playbook-replay", "--single", "--u1", "--stop-atr", "5m", "--stop-atr-k", "0.75"]
        )
    )
    assert atr == replace(atr_stops(ReplayConfig(**U1), "5m", 0.75), name=atr.name)
    assert "stop ≥ 0.75 x ATR 14 5m" in atr.name and "pullback stop ≥ 0 bp" in atr.name
    band = cli.single_config(
        p.parse_args(
            [
                "playbook-replay",
                "--single",
                "--ema9-rsi-band",
                "45",
                "60",
                "--no-reentry-time-stop",
                "--us-open",
                "skip",
            ]
        )
    )
    assert band.ema9_rsi_band == (45.0, 60.0) and not band.reentry_time_stop
    assert band.us_open == "skip" and "not in the first 15 min" in band.name
    assert cli.main(["playbook-replay", "--u1"]) == 2  # needs --single


# --- the event study's pieces ------------------------------------------------------------------


def test_the_anchors_use_each_exchanges_clock() -> None:
    assert us_open.anchor_time(us_open.ASIA_OPEN, date(2026, 10, 7)) == datetime(
        2026, 10, 7, 0, 0, tzinfo=UTC
    )
    london = us_open.EUROPE_OPEN
    assert us_open.anchor_time(london, date(2026, 10, 7)).hour == 7  # British summer time
    assert us_open.anchor_time(london, date(2026, 11, 2)).hour == 8
    assert us_open.anchor_time(us_open.US_OPEN, date(2026, 11, 2)).hour == 14


def test_the_nearest_range_and_the_first_reach() -> None:
    call = SelectedWall("call", 1, 46_000.0, 45_900.0, 46_100.0)
    put = SelectedWall("put", 2, 45_000.0, 44_900.0, 45_100.0)
    assert us_open.nearest_bp(45_500.0, [call, put]) == pytest.approx(400 / 45_500 * 1e4)
    assert us_open.nearest_bp(45_950.0, [call, put]) == 0.0
    h = np.array([45_600.0, 45_950.0, 46_000.0])
    lo = np.array([45_400.0, 45_500.0, 45_000.0])
    assert us_open.first_reach(45_500.0, [call, put], h, lo, 0, 3) == (1, call)
    assert us_open.first_reach(45_500.0, [call, put], h, lo, 0, 1) is None


def test_the_kind_and_session_buckets() -> None:
    assert vol_stops.bucket(datetime(2026, 12, 18, 14, 40, tzinfo=UTC)) == vol_stops.OPEN_BUCKET
    assert vol_stops.bucket(datetime(2026, 12, 18, 15, 0, tzinfo=UTC)) == "US, 10:00-18:00 BRT"
    assert (
        vol_stops.bucket(datetime(2026, 12, 19, 14, 40, tzinfo=UTC)) == "US, 10:00-18:00 BRT"
    )  # Saturday
    assert ps.OOS_FROM - timedelta(days=1) == vol_stops.IS_LAST


def test_the_reversal_and_its_move_back() -> None:
    """A 5 m candle pokes into a call range (low 45,900) and closes back below it; the price
    then falls 251 points (the flat bars after dip a point): one touch candle range (160), not
    two."""
    rows = [(45_800.0, 45_810.0, 45_790.0, 45_800.0, 1.0)] * 5
    rows += [(45_800.0, 45_950.0, 45_800.0, 45_850.0, 1.0)] * 5  # the touch candle: R 160
    price = 45_850.0
    for _ in range(20):
        rows.append((price, price, price - 10, price - 10, 1.0))
        price -= 10
    rows += [(price, price + 1, price - 1, price, 1.0)] * 40
    series = series_of(bars(rows))
    call = SelectedWall("call", 1, 46_000.0, 45_900.0, 46_100.0)
    assert us_open.move_back(series, call, 0) == 251.0
    assert us_open.reversal(series, call, 0, 1.0)
    assert not us_open.reversal(series, call, 0, 2.0)
    put = SelectedWall("put", 1, 45_000.0, 44_900.0, 45_950.0)  # the price never closes above
    assert us_open.move_back(series, put, 0) is None
