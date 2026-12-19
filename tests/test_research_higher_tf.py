"""The higher-timeframe levels study (#17, E5 M11) on fixtures: the issue's two scenarios, the
exit model, no look-ahead, the real playbook in the replay, and the stores read-only.
No recorded data."""

import math
import random
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.candles import Candle
from agentic_daytrade_lab.data.gexlevels import NEGATIVE, NEUTRAL, POSITIVE
from agentic_daytrade_lab.data.store import CandleStore, WallStore
from agentic_daytrade_lab.data.wall_range import wall_range
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import higher_tf as ht
from agentic_daytrade_lab.research import open_levels as ol
from agentic_daytrade_lab.research.wall_magnet import DayData
from agentic_daytrade_lab.trading import playbook
from agentic_daytrade_lab.trading.playbook import Action, TimeframeLevels

DAY = date(2026, 12, 17)  # a Thursday: a normal day
MIDNIGHT = datetime(2026, 12, 17, tzinfo=UTC)
FIVE = timedelta(minutes=5)
HALF = 0.20
CALL, PUT = 45_500.0, 44_500.0  # call range 45,409-45,591; put range 44,411-44,589


def utc(h: int, m: int) -> datetime:
    return MIDNIGHT + timedelta(hours=h, minutes=m)


def walls(
    at: datetime, regime: str | None = POSITIVE, call: float = CALL, put: float = PUT
) -> WallRow:
    c_low, c_high = wall_range(call, HALF)
    p_low, p_high = wall_range(put, HALF)
    return WallRow(
        time=at,
        asset="BTC",
        spot=(call + put) / 2,
        expiry=at.replace(hour=8, minute=0) + timedelta(days=1),
        call_wall=call,
        put_wall=put,
        call_low=c_low,
        call_high=c_high,
        put_low=p_low,
        put_high=p_high,
        flip=(call + put) / 2,
        regime=regime,
        score=1.0,
        call_walls=[RankedWall(1, call, c_low, c_high)],
        put_walls=[RankedWall(1, put, p_low, p_high)],
        day_type="normal",
        half_width_pct=HALF,
    )


# --- fixtures: a flat day at the call wall, and a random walk ----------------------------------


def flat(start: datetime, n: int, low_volume: frozenset[int] = frozenset()) -> list[Candle]:
    """n 5-minute candles wiggling around 45,500 (inside the call range), volume 1.0 each, 0.1 in
    the candles at the indices `low_volume`."""
    out = []
    for i in range(n):
        close = 45_490.0 if i % 2 else 45_510.0
        v = 0.05 if i in low_volume else 0.5
        out.append(Candle(start + i * FIVE, FIVE, 45_500, close + 10, close - 10, close, v, v, 2))
    return out


LOW_BUCKET = frozenset(range(144, 147))  # 12:00-12:15: one 15-minute candle on 0.1 of the volume


NOON_ROW = utc(12, 12)


def flat_day(low: bool = True, positive_at: datetime = NOON_ROW) -> DayData:
    """Price inside the call range all day (and the day before); the walls say nothing until
    `positive_at` (no regime), then positive gamma: the first sell is decided at 12:15."""
    rows = [walls(MIDNIGHT, regime=None), walls(positive_at)]
    candles = flat(MIDNIGHT, 288, LOW_BUCKET if low else frozenset())
    return DayData(DAY, candles, rows, None, flat(MIDNIGHT - 288 * FIVE, 288))


def walk_day(day: date, rng: random.Random, start: float) -> DayData:
    """A Gaussian random walk of 5-minute candles with random volume, hourly walls rows about
    0.4 % above and below the price, a random regime for the day."""
    midnight = datetime(day.year, day.month, day.day, tzinfo=UTC)
    regime = rng.choice((POSITIVE, POSITIVE, NEGATIVE, NEUTRAL))
    candles, rows = [], []
    price = start
    for i in range(288):
        at = midnight + i * FIVE
        if i % 12 == 0:
            rows.append(
                walls(
                    at - timedelta(minutes=1) if i else at,
                    regime,
                    round(price * 1.004 / 100) * 100,
                    round(price * 0.996 / 100) * 100,
                )
            )
        o = price
        price = o + rng.gauss(0, 35)
        h = max(o, price) + abs(rng.gauss(0, 15))
        low = min(o, price) - abs(rng.gauss(0, 15))
        v = rng.lognormvariate(0, 0.6)
        candles.append(Candle(at, FIVE, o, h, low, price, v, v, 5))
    return DayData(day, candles, sorted(rows, key=lambda r: r.time), None)


def walk_days(n: int, seed: int = 17) -> list[DayData]:
    rng = random.Random(seed)
    out: list[DayData] = []
    price = 45_000.0
    for k in range(n):
        d = walk_day(date(2026, 11, 1) + timedelta(days=k), rng, price)
        out.append(replace(d, warmup=out[-1].candles if out else []))
        price = d.candles[-1].close
    return out


# --- the exit model ------------------------------------------------------------------------------


def c(i: int, h: float, low: float, close: float) -> Candle:
    return Candle(MIDNIGHT + i * FIVE, FIVE, close, h, low, close, 1, 1, 1)


TARGETS = (("X1", 99.0), ("X2", 98.0), ("wall", 96.0))  # a sell from 100, stop 102: R = 2


def test_a_stop_before_any_target_is_minus_one_r() -> None:
    bars = [c(0, 100, 100, 100), c(1, 101, 99.5, 101), c(2, 102.5, 100, 102)]
    assert ht.simulate(bars, 0, "sell", 100, 102, TARGETS) == ("stopped", -1.0, 2)


def test_targets_in_equal_parts_and_break_even_after_the_first() -> None:
    bars = [c(0, 100, 100, 100), c(1, 100.5, 98.8, 99), c(2, 100, 99, 100)]
    outcome, r, j = ht.simulate(bars, 0, "sell", 100, 102, TARGETS)
    assert (outcome, j) == ("X1", 2)  # back to the entry: the rest leaves at break-even
    assert r == pytest.approx(1 / 3 * 0.5)


def test_every_target_reached() -> None:
    bars = [c(0, 100, 100, 100), c(1, 100.5, 95, 96)]
    outcome, r, j = ht.simulate(bars, 0, "sell", 100, 102, TARGETS)
    assert (outcome, j) == ("wall", 1)
    assert r == pytest.approx((0.5 + 1 + 2) / 3)


def test_a_candle_at_the_stop_and_a_target_counts_as_stopped() -> None:
    bars = [c(0, 100, 100, 100), c(1, 102, 98, 100)]
    assert ht.simulate(bars, 0, "sell", 100, 102, TARGETS)[:2] == ("stopped", -1.0)


def test_the_day_end_closes_the_rest_at_the_last_close() -> None:
    bars = [c(0, 100, 100, 100), c(1, 100.4, 99.6, 99.6)]
    assert ht.simulate(bars, 0, "sell", 100, 102, TARGETS) == ("day end", pytest.approx(0.2), None)


def test_a_buy_mirrors() -> None:
    bars = [c(0, 100, 100, 100), c(1, 101.2, 99.5, 101)]
    outcome, r, _ = ht.simulate(bars, 0, "buy", 100, 98, (("X1", 101.0), ("X2", 102.0)))
    assert outcome == "X1" and r == pytest.approx(0.5 * 0.5 + 0.5 * 0.5)  # rest: day end at 101


# --- the features --------------------------------------------------------------------------------


def test_the_low_volume_test_is_flagged_on_the_flat_day() -> None:
    """Scenario 2's 'Given': inside the call range for N bars and a 15 m pullback to SMA 20 on
    volume below its average."""
    s = ht.Replay.of(flat_day()).signal(146)
    assert s is not None and s.time == utc(12, 15) and s.direction == "sell"
    assert s.bars_inside >= ht.MIN_INSIDE_BARS
    assert s.pullback is True  # the 12:00 15-minute candle reached the 15 m SMA 20 (~45,500)
    assert s.volume_ratio == pytest.approx(0.1)
    assert s.low_volume_test() is True
    normal = ht.Replay.of(flat_day(low=False)).signal(146)
    assert normal is not None and normal.volume_ratio == pytest.approx(1.0)
    assert normal.low_volume_test() is False


def test_the_distances_are_in_five_minute_atr() -> None:
    s = ht.Replay.of(flat_day()).signal(146)
    assert s is not None and s.atr is not None
    sma = s.level("15m", "sma20")
    assert sma is not None
    assert s.distance("15m", "sma20") == pytest.approx((s.entry - sma) / s.atr)
    assert s.atr == pytest.approx(30.0, abs=1)  # each bar reaches 10 beyond a 20-point flip


def test_the_stop_is_the_playbooks_section_4_stop() -> None:
    s = ht.Replay.of(flat_day()).signal(146)
    assert s is not None
    assert s.stop == pytest.approx(45_591 + 91, abs=0.6)  # no swing high: the range's edge
    assert "edge" in s.stop_reason


# --- the replay calls the real playbook --------------------------------------------------------


def test_the_replay_calls_the_real_playbook(monkeypatch: pytest.MonkeyPatch) -> None:
    assert ht.playbook is playbook
    real = playbook.decide
    seen: list[playbook.Decision] = []

    def spy(*args: object, **kwargs: object) -> playbook.Decision:
        d = real(*args, **kwargs)  # type: ignore[arg-type]
        seen.append(d)
        return d

    monkeypatch.setattr(playbook, "decide", spy)
    day = walk_days(2)[1]
    signals, skipped = ht.signals_of_day(day)
    assert len(seen) == len(day.candles)  # one decision per 5-minute close
    looks = {d.time: d for d in seen if d.action is not Action.NOTHING}
    assert signals and len(looks) == len(signals) + skipped
    for s in signals:
        d = looks[s.time]
        want = "sell" if d.action is Action.LOOK_TO_SELL else "buy"
        assert (s.direction, s.reason, s.rule) == (want, d.reason, d.rule.value if d.rule else "")


# --- no look-ahead -------------------------------------------------------------------------------

FEATURES = (
    "direction",
    "rule",
    "regime",
    "entry",
    "stop",
    "atr",
    "levels",
    "bars_inside",
    "volume_ratio",
    "pullback",
    "targets",
)


def test_no_look_ahead_the_features_ignore_the_future() -> None:
    """Every signal's features are the same with the rest of the day cut off: the swings count
    only once confirmed, the averages only from closed candles."""
    days = walk_days(4)
    unconfirmed = 0
    for day in days[1:]:
        replay = ht.Replay.of(day)
        signals, _ = ht.signals_of_day(day)
        for s in signals:
            i = next(n for n, x in enumerate(day.candles) if x.end == s.time)
            cut = replace(day, candles=day.candles[: i + 1])
            again = ht.Replay.of(cut).signal(i)
            assert again is not None
            for name in FEATURES:
                assert getattr(again, name) == getattr(s, name), name
            unconfirmed += sum(
                1
                for ind in replay.sets.values()
                for w in ind.swings
                if w.time < s.time < w.known_at
            )
    assert unconfirmed > 0  # pivots before a signal not yet confirmed at it: the test bites


def test_no_look_ahead_a_swing_counts_only_once_confirmed() -> None:
    day = walk_days(3)[2]
    replay = ht.Replay.of(day)
    for s in ht.signals_of_day(day)[0]:
        for tf, interval in ht.TIMEFRAMES.items():
            highs = [
                w.price
                for w in replay.sets[interval].swings
                if w.kind == "high" and w.known_at <= s.time
            ]
            assert s.level(tf, "swing_high") == (highs[-1] if highs else None)


def test_no_look_ahead_the_walls_row_is_stamped_before_the_signal() -> None:
    first = ht.signals_of_day(flat_day())[0][0]
    assert first.time == utc(12, 15)
    at_the_close = ht.signals_of_day(flat_day(positive_at=utc(12, 15)))[0][0]
    assert at_the_close.time == utc(12, 20)  # the 12:15 row was not known at the 12:15 close


def test_no_look_ahead_only_the_outcome_sees_the_future() -> None:
    day = flat_day()
    s = ht.Replay.of(day).signal(146)
    later = [replace(x, high=x.high + 500) if i > 146 else x for i, x in enumerate(day.candles)]
    t = ht.Replay.of(replace(day, candles=later)).signal(146)
    assert s is not None and t is not None
    assert all(getattr(s, n) == getattr(t, n) for n in FEATURES)
    assert t.outcome == "stopped" and t.r == -1.0


# --- the report and the scenarios --------------------------------------------------------------


def template() -> ht.Signal:
    s = ht.Replay.of(flat_day()).signal(146)
    assert s is not None
    return s


def at_distance(s: ht.Signal, d_atr: float, r: float, day: date) -> ht.Signal:
    """`s` with its 1 h swing high `d_atr` ATRs above the close and a result of r."""
    assert s.atr is not None
    level = s.entry + d_atr * s.atr
    levels = (
        TimeframeLevels("15m", None, None, None, None),
        TimeframeLevels("1h", level, None, None, None),
    )
    return replace(s, levels=levels, r=r, day=day)


def test_scenario_a_sell_at_the_call_range_near_a_1h_swing_high() -> None:
    """Given recorded 5-minute sell signals at the call range, when they are split by distance
    to the 1 h swing high, then the report shows each bucket's expectancy, interval and n."""
    rng = random.Random(1)
    s = template()
    signals = [at_distance(s, 0.3, rng.gauss(0.5, 1), DAY) for _ in range(40)]
    signals += [at_distance(s, 1.5, rng.gauss(-0.2, 1), DAY) for _ in range(12)]
    text = ht.report(signals, [DAY])
    table = text.split("**Sells at the call range: distance to the 1 h swing high**")[1]
    near = next(line for line in table.splitlines() if line.startswith("| < 0.5 ATR"))
    far = next(line for line in table.splitlines() if line.startswith("| 1-2 ATR"))
    e = ht.expectancy(x.r for x in signals[:40])
    assert e.low is not None and e.high is not None
    assert "| 40 |" in near and f"{e.mean:+.2f} R" in near
    assert f"[{e.low:+.2f}, {e.high:+.2f}] R" in near and near.endswith("| enough cases |")
    assert "| 12 |" in far and far.endswith(f"| {ol.TOO_FEW} |")
    assert "Buys at the put range: distance to the 1 h swing low" in text


def test_scenario_1_on_replayed_signals() -> None:
    days = walk_days(6)
    signals, _ = ht.study(days)
    assert any(s.direction == "sell" for s in signals)
    text = ht.report(signals, [d.day for d in days])
    assert "**Sells at the call range: distance to the 1 h swing high**" in text
    assert "| Bucket | n | Stopped / X1 / X2 / wall / day end | Expectancy | 95 % CI |" in text


def flagged(s: ht.Signal, flag: bool, r: float, day: date) -> ht.Signal:
    return replace(s, volume_ratio=0.3 if flag else 1.2, pullback=True, bars_inside=6, r=r, day=day)


def test_scenario_a_low_volume_test_inside_the_range_out_of_sample() -> None:
    """Given price inside the call range for N bars and a 15 m pullback to SMA 20 on volume
    below its average, then the report shows whether the sell's expectancy drops, out of
    sample."""
    rng = random.Random(2)
    s = template()
    signals = [
        flagged(s, k % 3 == 0, rng.gauss(-0.6 if k % 3 == 0 else 0.4, 0.5), DAY + timedelta(d))
        for d in range(30)
        for k in range(6)
    ]
    wf = ht.walk_forward(signals)
    assert wf.days > 0 and len(wf.flagged) >= ol.MIN_CASES and len(wf.rest) >= ol.MIN_CASES
    assert sum(wf.flagged) / len(wf.flagged) < sum(wf.rest) / len(wf.rest)
    text = ht.report(signals, sorted({x.day for x in signals}))
    oos = next(line for line in text.splitlines() if line.startswith("**'Weaker', out of sample"))
    assert "expectancy drops (supports 'weaker')" in oos
    sells = next(line for line in text.splitlines() if "for sells at the call range only" in line)
    assert "expectancy drops" in sells


def test_the_walk_forward_uses_only_earlier_days() -> None:
    s = template()
    first = [flagged(s, k % 2 == 0, 0.0, DAY) for k in range(30)]
    wf = ht.walk_forward(first)
    assert wf.days == 0 and not wf.flagged  # the first day has no earlier days to learn from
    assert "Not run" in ht.walk_forward_text(wf)


def test_scenario_an_honest_sample_size() -> None:
    signals, _ = ht.study([flat_day()])
    text = ht.report(signals, [DAY])
    assert ol.TOO_FEW in text
    assert "'Stronger' (pre-registered):**" in text


def test_the_expectancy_interval() -> None:
    e = ht.expectancy([1.0, -1.0, 1.0, -1.0])
    assert e.mean == 0 and e.high == pytest.approx(1.959964 * math.sqrt(4 / 3) / 2)
    assert ht.expectancy([0.5]).low is None and ht.expectancy([]).mean is None
    diff = ht.difference([1.0, 2.0, 3.0], [0.0, 1.0, 2.0])
    assert diff is not None and diff[0] == pytest.approx(1.0)


# --- the stores, read-only, and the command ----------------------------------------------------


def test_the_study_reads_the_stores_and_fills_the_report(tmp_path: Path) -> None:
    root = tmp_path / "data"
    days = walk_days(2)
    CandleStore(root).write("BTC-PERPETUAL", [x for d in days for x in d.candles])
    for d in days:
        for r in d.walls:
            WallStore(root).append(r)
    before = sorted((p, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file())

    doc = tmp_path / "higher-timeframe-levels.md"
    doc.write_text(f"# Study\n\n{ol.RESULTS_START}\nold\n{ol.RESULTS_END}\n\nCaveats.\n")
    assert ht.main(["--root", str(root), "--report", str(doc)]) == 0
    text = doc.read_text()
    assert "\nold\n" not in text and "Days studied: **2** (2026-11-01 to 2026-11-02)" in text
    assert "**The signals**" in text
    assert text.endswith(f"{ol.RESULTS_END}\n\nCaveats.\n")
    assert sorted((p, p.stat().st_mtime_ns) for p in root.rglob("*") if p.is_file()) == before
    assert ht.study(ht.load_days(root, "BTC", "BTC-PERPETUAL"))[0] == ht.study(days)[0]
