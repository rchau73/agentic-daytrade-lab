"""PRD v3.38 (E4 §3 and §7, `decisions/2026-12-27-unified-pullback-rule-u1.md`): the unified
pullback rule U1, live defaults.

- the EMA 9 RSI of the re-entries and the pullback slices is a band, 50-60 for a long and its
  mirror 40-50 for a short (it replaces >= 65 / <= 35); SMA 20 stays 40-60, VWAP has no filter;
- the re-entered slice's stop is the farther of one tick beyond the running 30 s fill candle and
  25 bp from the entry trigger;
- no time stop;
- the trend continuation keeps its own one-sided table (>= 65 / <= 35): U1 does not change it;
- `reentry.V3_37` (and the replay's `V3_37_REENTRIES`) keeps v3.37's rules for the comparisons.

The bot's scenario is `test_reentry_v334.py`'s: a long of one slice filled at 43,551, the 5-minute
close of 12:05 UTC arms a re-entry, the entry candle closes at 43,650.
"""

import math
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.indicators import IndicatorSet
from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research.playbook_replay import (
    V3_37_REENTRIES,
    Replay,
    ReplayConfig,
)
from agentic_daytrade_lab.trading import continuation, pullback, reentry
from agentic_daytrade_lab.trading.pullback import Reading
from agentic_daytrade_lab.trading.reentry import (
    EMA9,
    SMA20,
    V3_37,
    VWAP,
    ReentrySettings,
    State,
    Watch,
)
from tests.test_bot import RUN, World, ms, run
from tests.test_pullback import one_slice_until_the_5m_close
from tests.test_reentry_v334 import T0, THIRTY, Seconds, arm_once, expected_threshold, statuses


@pytest.fixture(autouse=True)
def _the_2026_12_18_dca_order(monkeypatch: pytest.MonkeyPatch) -> None:
    """These bot scenarios were written with the 2026-12-18 DCA order on, so a build slice never
    competes with the re-entry under test. PRD v3.40 (2026-12-27) removed it by default; the
    scenarios keep it, and `tests/test_no_dca_order.py` covers the new rule."""
    from agentic_daytrade_lab.trading import entries as _entries

    monkeypatch.setattr(
        _entries,
        "DEFAULT_SETTINGS",
        _entries.DEFAULT_SETTINGS.model_copy(update={"dca_order": True}),
    )


FIVE = timedelta(minutes=5)
TRIGGER = 43_650.0


# --- the defaults --------------------------------------------------------------------------------


def test_the_defaults_are_u1() -> None:
    s = ReentrySettings()
    assert s.version == "2026-12-27-unified-pullback-rule-u1"
    assert s.ema9_buy_rsi == (50.0, 60.0) and s.ema9_sell_rsi == (40.0, 50.0)
    assert s.sma20_rsi == (40.0, 60.0)
    assert s.min_stop_bp == 25.0 and s.time_stop_candles is None
    assert s.enabled and s.rules == "v3.31"
    assert s == reentry.DEFAULT_REENTRY


def test_a_band_outside_0_100_or_inverted_is_refused() -> None:
    with pytest.raises(ValueError):
        ReentrySettings(ema9_buy_rsi=(60.0, 50.0))
    with pytest.raises(ValueError):
        ReentrySettings(ema9_buy_rsi=(50.0, 101.0))


# --- 1. the EMA 9 RSI band -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("rsi", "ok"), [(49.0, False), (49.9, False), (50.0, True), (55.0, True), (60.0, True),
                    (60.1, False), (61.0, False), (65.0, False)],
)  # fmt: skip
def test_a_long_needs_50_to_60_at_ema_9(rsi: float, ok: bool) -> None:
    passed, rule = reentry.settings_filter(EMA9, True, rsi)
    assert passed is ok, rule
    assert rule == f"RSI {rsi:.1f} (50-60 at EMA 9)"


@pytest.mark.parametrize(
    ("rsi", "ok"), [(39.0, False), (39.9, False), (40.0, True), (45.0, True), (50.0, True),
                    (50.1, False), (51.0, False), (35.0, False)],
)  # fmt: skip
def test_a_short_needs_40_to_50_at_ema_9(rsi: float, ok: bool) -> None:
    passed, rule = reentry.settings_filter(EMA9, False, rsi)
    assert passed is ok, rule
    assert rule == f"RSI {rsi:.1f} (40-50 at EMA 9)"


def test_no_rsi_fails_and_sma_20_and_vwap_are_unchanged() -> None:
    assert not reentry.settings_filter(EMA9, True, None)[0]
    for buy in (True, False):
        assert reentry.settings_filter(SMA20, buy, 40.0)[0]
        assert reentry.settings_filter(SMA20, buy, 60.0)[0]
        assert not reentry.settings_filter(SMA20, buy, 61.0)[0]
        assert reentry.settings_filter(VWAP, buy, 99.0) == (True, "no RSI filter at VWAP")


def series(
    rows: list[tuple[float, float, float, float]], *, ema9: float, rsi: float
) -> IndicatorSet:
    """Two 5-minute candles in a strong buy trend (close > EMA 9 > SMA 20, close > VWAP, the gap
    above the mean body), the last one touching EMA 9 and closing back above it."""
    last = datetime(2026, 12, 27, 15, 0, tzinfo=UTC)
    n = len(rows)
    candles = [
        Candle(last - (n - i) * FIVE, FIVE, o, h, lo, c, 1.0, 1.0, 1)
        for i, (o, h, lo, c) in enumerate(rows)
    ]
    sma20 = [ema9 - 400.0] * n
    vwap = [ema9 - 500.0] * n
    return IndicatorSet(candles, [ema9] * n, sma20, vwap, vwap, vwap, vwap, vwap, [rsi] * n, [])


@pytest.mark.parametrize(("rsi", "fires"), [(49.0, False), (50.0, True), (60.0, True),
                                            (61.0, False), (66.0, False)])  # fmt: skip
def test_the_re_entry_at_ema_9_reads_the_band(rsi: float, fires: bool) -> None:
    """A long's touch of EMA 9 at 40,200 in a strong trend: it fires at 50 and 60, not at 49, 61
    or v3.37's 66."""
    rows = [(40_300.0, 40_320.0, 40_250.0, 40_280.0)] * 5 + [
        (40_280.0, 40_300.0, 40_190.0, 40_260.0)
    ]
    ind = series(rows, ema9=40_200.0, rsi=rsi)
    _, check = reentry.assess(State(), ind, len(rows) - 1, "buy", since=ind.candles[0].start,
                              open_slices=2, gate=True)  # fmt: skip
    assert check.fired is fires, check.reason
    if not fires:
        assert any("50-60 at EMA 9" in n for n in check.notes)


def test_the_pullback_slice_reads_the_same_band() -> None:
    """The pullback slice's EMA 9 touch (v3.36) reads the re-entries' settings: 55 passes, 66
    (v3.37's pass) does not; a short mirrors it."""
    long = Reading(datetime(2026, 12, 27, 16, 15, tzinfo=UTC), 46_440.0, 46_530.0, 46_400.0,
                   46_520.0, 46_413.6, 46_322.0, 60.0, 0, False, 55.0)  # fmt: skip
    assert pullback.assess(pullback.State(), long, "buy", filled=1, gate=True)[1].fired
    _, no = pullback.assess(pullback.State(), replace(long, rsi=66.0), "buy", filled=1, gate=True)
    assert not no.fired and no.failed == ("RSI",) and "50-60 at EMA 9" in no.reason
    short = Reading(datetime(2026, 12, 27, 10, 5, tzinfo=UTC), 46_000.0, 46_090.5, 45_950.0,
                    45_980.0, 46_090.0, 46_190.0, 60.0, 0, False, 45.0)  # fmt: skip
    assert pullback.assess(pullback.State(), short, "sell", filled=1, gate=True)[1].fired
    _, no = pullback.assess(pullback.State(), replace(short, rsi=34.0), "sell", filled=1,
                            gate=True)  # fmt: skip
    assert not no.fired and "40-50 at EMA 9" in no.reason


# --- the trend continuation is unchanged ----------------------------------------------------------


def test_the_continuation_keeps_its_one_sided_table() -> None:
    """U1 is the re-entries' and pullback slices' rule only: the continuation still needs RSI >=
    65 at EMA 9 for a buy and <= 35 for a sell, with the same words in its notes."""
    settings = continuation.DEFAULT_CONTINUATION
    assert (settings.ema9_buy_rsi_min, settings.ema9_sell_rsi_max) == (65.0, 35.0)
    for rsi in (34.0, 35.0, 40.0, 50.0, 55.0, 60.0, 64.9, 65.0, 66.0, 90.0):
        ok, rule = continuation._rsi_filter(EMA9, True, rsi, settings)
        assert ok is (rsi >= 65.0) and rule == f"RSI {rsi:.1f} (≥ 65 at EMA 9)", rsi
        ok, rule = continuation._rsi_filter(EMA9, False, rsi, settings)
        assert ok is (rsi <= 35.0) and rule == f"RSI {rsi:.1f} (≤ 35 at EMA 9)", rsi
    # 55 is a U1 pass and a continuation fail
    assert reentry.settings_filter(EMA9, True, 55.0)[0]
    assert not continuation._rsi_filter(EMA9, True, 55.0, settings)[0]


# --- 2. the stop: 25 bp from the trigger at least -------------------------------------------------


def watch(high: float | None, low: float | None, close: float = TRIGGER) -> Watch:
    return Watch("buy", T0, close, 5.0, 20.0, 10.0, high=high, low=low)


def test_the_stop_is_floored_at_25_bp_from_the_trigger() -> None:
    """A long triggered at 43,650 whose running candle's low is 43,640: one tick beyond it is
    43,639.5, 2.5 bp away; 25 bp below the trigger is 43,540.875, on the tick away: 43,540.5."""
    w = watch(43_655.0, 43_640.0)
    assert reentry.fill_stop(w, 0.5) == 43_639.5  # v3.37: the 1-tick stop alone
    assert reentry.fill_stop(w, 0.5, 25.0) == 43_540.5
    assert reentry.floor_stop("buy", 43_639.5, TRIGGER, 25.0, 0.5) == 43_540.5
    # a short mirrors it: 43,650 x 1.0025 = 43,759.125, up to the tick: 43,759.5
    short = replace(w, direction="sell")
    assert reentry.fill_stop(short, 0.5) == 43_655.5
    assert reentry.fill_stop(short, 0.5, 25.0) == 43_759.5


def test_the_30_s_stop_is_kept_when_farther() -> None:
    """A running low of 43,500 is farther than 25 bp: its stop one tick beyond stays."""
    w = watch(43_655.0, 43_500.0)
    assert reentry.fill_stop(w, 0.5, 25.0) == 43_499.5
    assert reentry.floor_stop("sell", 43_800.0, TRIGGER, 25.0, 0.5) == 43_800.0
    assert reentry.floor_stop("buy", 43_639.5, TRIGGER, 0.0, 0.5) == 43_639.5  # no floor


def test_the_replays_30_s_entry_stop_has_the_floor() -> None:
    signal = reentry.Signal("buy", EMA9, 43_610.0, T0, 43_630.0, 43_645.0, 43_600.0, TRIGGER,
                            55.0, 43_599.5, "t", on_30s=True)  # fmt: skip
    s = ReentrySettings()
    assert reentry.entry_stop(signal, 43_655.0, 43_640.0, s, trigger=TRIGGER) == 43_540.5
    assert reentry.entry_stop(signal, 43_655.0, 43_640.0, V3_37, trigger=TRIGGER) == 43_639.5
    assert reentry.entry_stop(signal, 43_655.0, 43_400.0, s, trigger=TRIGGER) == 43_399.5
    old = replace(signal, on_30s=False)  # v3.30's fixed stop is untouched
    assert reentry.entry_stop(old, 43_655.0, 43_640.0, s, trigger=TRIGGER) == 43_599.5


# --- 3. no time stop ----------------------------------------------------------------------------


def test_no_time_stop_by_default() -> None:
    fill = datetime(2026, 12, 27, 15, 0, 41, tzinfo=UTC)
    assert reentry.time_stop_at(fill, ReentrySettings()) is None
    assert reentry.time_stop_at(fill, V3_37) == datetime(2026, 12, 27, 15, 2, tzinfo=UTC)


def test_the_bot_floors_the_stop_at_25_bp_and_schedules_no_time_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`test_reentry_v334.py`'s scenario under U1: the buy-stop at 43,650 rests with its stop 25 bp
    below the trigger (43,540.5), not one tick under the running low; the fill keeps it there and
    the journal says so; three 30 s closes below the entry later no `reentry time stop` comes and
    the slice stays open."""
    arm_once(monkeypatch)

    async def scenario() -> None:
        world = World(tmp_path)
        await one_slice_until_the_5m_close(world, pullback.PullbackSettings(mode="off"))
        bot, client = world.bot, world.client
        assert bot is not None and bot.trade is not None and client is not None
        assert bot.reentry_settings == reentry.DEFAULT_REENTRY
        trade = bot.trade
        label = f"adl-{RUN}-{trade.trade}-2"
        await world.close(TRIGGER, low=43_620.0)  # the entry candle
        threshold = expected_threshold(world, 35.0)
        running = Seconds(world, T0 + THIRTY)
        low = math.floor((TRIGGER - threshold - 1.0) * 2) / 2
        await running.at(0, low)  # the move against
        [line] = [x for x in world.events("slice") if x.get("reentry")]
        assert (line["trigger"], line["stop"]) == (TRIGGER, 43_540.5)
        running.write(1, low - 4.0)
        fill_at = T0 + THIRTY + 1 * timedelta(seconds=1) + timedelta(milliseconds=500)
        world.fake.now_ms = ms(fill_at)
        await world.fill_entry(2, 43_650.5)
        await world.tick(fill_at + timedelta(milliseconds=600))
        entry = client.state.entries[label]
        assert entry.stop is not None and entry.stop.trigger_price == 43_540.5
        [stop] = [x for x in world.events(reentry.EVENT) if x["status"] == "stop"]
        assert stop["stop"] == 43_540.5
        assert "at least 25 bp from the trigger 43650" in stop["reason"]
        assert trade.re_timers.get(label) is None  # nothing scheduled
        for _ in range(4):
            await world.close(43_645.0, low=43_640.0)  # not beyond the entry: v3.37 would close
        assert "time stop" not in statuses(world)
        sells = [p for p in world.fake.called("private/sell") if p.get("reduce_only")]
        assert not [p for p in sells if p["type"] == "market"]
        await client.close()

    run(scenario)


# --- the v3.37 preset --------------------------------------------------------------------------


def test_v3_37_reproduces_the_rules_before_u1() -> None:
    """`V3_37`: RSI >= 65 / <= 35 at EMA 9 (the same pass and the same words as v3.37's one-sided
    table), the 1-tick stop, the time stop at the 3rd 30 s close, its version."""
    assert V3_37.version == "2026-12-26-reentries-live-with-the-30s-pullback-entry"
    assert V3_37.time_stop_candles == 3 and V3_37.min_stop_bp == 0.0
    assert V3_37.ema9_sell_rsi == (0.0, 35.0) and V3_37.sma20_rsi == (40.0, 60.0)
    for level in (EMA9, SMA20, VWAP):
        for rsi in (None, 0.0, 30.0, 35.0, 35.1, 45.0, 55.0, 60.0, 64.9, 65.0, 66.0, 100.0):
            for buy in (True, False):
                old = reentry.rsi_filter(level, buy, rsi, ema9_buy_min=65.0, ema9_sell_max=35.0,
                                         sma20_band=(40.0, 60.0))  # fmt: skip
                assert reentry.settings_filter(level, buy, rsi, V3_37) == old, (level, buy, rsi)
    assert reentry.fill_stop(watch(43_655.0, 43_640.0), V3_37.tick, V3_37.min_stop_bp) == 43_639.5
    # the rest is the live settings'
    assert V3_37.model_copy(
        update={
            "version": "",
            "time_stop_candles": None,
            "ema9_buy_rsi": (50.0, 60.0),
            "min_stop_bp": 25.0,
        }
    ) == ReentrySettings(version="")


def replay_settings(cfg: ReplayConfig) -> ReentrySettings:
    from tests.test_research_vol_stops import replay_of, stall

    rep: Replay = replay_of(stall(), cfg)
    return rep.re_settings


def test_the_replay_follows_the_bot_and_keeps_the_v3_37_preset() -> None:
    live = replay_settings(ReplayConfig())
    assert live.model_copy(update={"enabled": True}) == reentry.DEFAULT_REENTRY
    old = replay_settings(ReplayConfig(**V3_37_REENTRIES))
    assert (old.ema9_buy_rsi, old.time_stop_candles, old.min_stop_bp) == (
        V3_37.ema9_buy_rsi,
        V3_37.time_stop_candles,
        V3_37.min_stop_bp,
    )
    for rsi in (34.0, 45.0, 55.0, 66.0):
        for buy in (True, False):
            assert reentry.settings_filter(EMA9, buy, rsi, old) == reentry.settings_filter(
                EMA9, buy, rsi, V3_37
            )


def test_the_cli_builds_the_v3_37_preset() -> None:
    p = cli._parser()
    args = p.parse_args(["playbook-replay", "--single", "--pullback-live", "--reentries-v3-37"])
    cfg = cli.single_config(args)
    assert cfg == replace(ReplayConfig(pullback=True, **V3_37_REENTRIES), name=cfg.name)
    assert "EMA 9 RSI 65-100 (a sell 0-35)" in cfg.name and "the re-entry time stop" in cfg.name
    assert "re-entry stop one tick beyond the 30 s candle" in cfg.name
