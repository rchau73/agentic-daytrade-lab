"""#296, M11 on history: the RSI on rolled-up candles, the SMA about to be touched, the
confluence count, the flow buckets and gate, the walk-forward and the report, on synthetic data.
No recorded data."""

import math
import random
from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from agentic_daytrade_lab.data.candles import Candle, aggregate
from agentic_daytrade_lab.data.indicators import rsi
from agentic_daytrade_lab.research import higher_tf as ht
from agentic_daytrade_lab.research import htf_confluence as hc
from agentic_daytrade_lab.research.htf_confluence import Context, Event, Level
from agentic_daytrade_lab.trading import entries
from agentic_daytrade_lab.trading.entry_filter import live_net

T0 = datetime(2026, 11, 2, tzinfo=UTC)
FIVE = timedelta(minutes=5)


def walk(n: int, seed: int = 3, start: datetime = T0) -> list[Candle]:
    rng = random.Random(seed)
    out, price = [], 45_000.0
    for i in range(n):
        o = price
        price = o + rng.gauss(0, 30)
        h, low = max(o, price) + 5, min(o, price) - 5
        out.append(Candle(start + i * FIVE, FIVE, o, h, low, price, 1.0, 1.0, 3))
    return out


# --- the higher timeframes ------------------------------------------------------------------


def test_the_rsi_is_the_rolled_up_candles_rsi_14() -> None:
    c5 = walk(12 * 40)
    frames = hc.Frames.of(c5)
    h1 = aggregate(c5, timedelta(hours=1))
    expected = rsi([c.close for c in h1], 14)
    now = h1[30].end
    lv = frames.at(now, "sell")
    assert lv[1].timeframe == "1h" and lv[1].rsi == pytest.approx(expected[30])


def test_the_rsi_reads_only_complete_buckets_no_look_ahead() -> None:
    """A decision inside an hour knows the last closed hour only, and what comes after it never
    changes what it knows; an hour with a missing 5-minute candle never closes."""
    c5 = walk(12 * 40)
    now = c5[12 * 30 + 7].end  # 07 past the 31st hour
    seen = hc.Frames.of(c5).at(now, "buy")
    cut = hc.Frames.of(c5[: 12 * 30 + 8]).at(now, "buy")
    assert seen == cut
    h1 = aggregate(c5, timedelta(hours=1))
    assert seen[1].rsi == pytest.approx(rsi([c.close for c in h1], 14)[29])
    holed = [c for k, c in enumerate(c5) if k != 12 * 29 + 3]  # hour 29 incomplete
    lv = hc.Frames.of(holed).at(h1[29].end, "buy")
    assert lv[1].rsi == pytest.approx(rsi([c.close for c in h1[:29]], 14)[28])


def test_a_swing_counts_only_once_confirmed() -> None:
    """A 15 m swing high at bucket 10 (5 on each side) is known from bucket 15's close."""
    c5 = []
    for b in range(30):
        top = 45_000 + (200 if b == 10 else 0)
        for k in range(3):
            t = T0 + (3 * b + k) * FIVE
            c5.append(Candle(t, FIVE, 45_000, top, 44_900, 44_950, 1, 1, 1))
    f = hc.Frames.of(c5).frames["15m"]
    end15 = T0 + timedelta(minutes=15) * 16
    assert f.at("15m", end15 - FIVE, "sell").swing is None
    assert f.at("15m", end15, "sell").swing == 45_200
    assert f.at("15m", end15, "buy").swing is None  # flat lows: no strict swing low


# --- the context ----------------------------------------------------------------------------


def ctx(
    direction: str = "sell",
    swing: float | None = None,
    sma: float | None = None,
    rsi15: float | None = 50.0,
    net: float | None = None,
    atr: float | None = 100.0,
) -> Context:
    lv = (Level("15m", swing, sma, rsi15), Level("1h", None, None, None))
    return Context("sell" if direction == "sell" else "buy", 50_000.0, atr, lv, net)


def test_the_sma_about_to_be_touched_is_ahead_in_the_moves_direction() -> None:
    # a sell's case: the move is up; the SMA above the reference within k ATR
    assert ctx(sma=50_050).sma_touch("15m", 0.5) is True
    assert ctx(sma=50_080).sma_touch("15m", 0.5) is False
    assert ctx(sma=50_080).sma_touch("15m", 1.0) is True
    assert ctx(sma=49_990).sma_touch("15m", 1.0) is False  # behind: already crossed
    # a buy's case mirrors: the move is down
    assert ctx("buy", sma=49_950).sma_touch("15m", 0.5) is True
    assert ctx("buy", sma=50_050).sma_touch("15m", 1.0) is False
    assert ctx(sma=50_050, atr=None).sma_touch("15m", 1.0) is False


def test_the_rsi_with_the_move_mirrors_for_a_buy() -> None:
    assert ctx(rsi15=72).move_rsi("15m") == 72
    assert ctx("buy", rsi15=28).move_rsi("15m") == pytest.approx(72)
    assert hc.RULES["≥ 70 with the move (overbought into the level)"](72)
    assert hc.RULES["40-60 (E4 §7 at the SMA 20)"](40) and hc.RULES["40-60 (E4 §7 at the SMA 20)"](
        60
    )
    assert not hc.RULES["40-60 (E4 §7 at the SMA 20)"](60.5)


def test_the_confluence_count() -> None:
    assert ctx().confluence() == 0
    assert ctx(swing=50_090).confluence() == 1  # swing within 1 ATR (either side)
    assert ctx(swing=49_910).confluence() == 1
    assert ctx(swing=50_150).confluence() == 0
    assert ctx(swing=50_090, sma=50_060).confluence() == 2  # + SMA ahead, RSI 50 in 40-60
    assert ctx(swing=50_090, sma=50_060, rsi15=70).confluence() == 1  # the RSI fails the rule
    assert ctx(sma=50_060, rsi15=70).confluence(rule="≥ 65 with the move (E4 §7 at the EMA 9)") == 1
    assert ctx(sma=50_060).confluence(k=0.5) == 0
    assert ctx(swing=50_090, atr=None).confluence() is None
    assert ctx(swing=50_090).confluence(tfs=("1h",)) == 0


@pytest.mark.parametrize(
    ("net", "bucket"),
    [
        (None, hc.FLOW_UNKNOWN),
        (math.nan, hc.FLOW_UNKNOWN),
        (-1.0, "net < 0"),
        (0.0, "0-100K"),
        (99_999.0, "0-100K"),
        (100_000.0, "100-150K"),
        (150_000.0, "150-250K"),
        (249_999.0, "150-250K"),
        (250_000.0, "≥ 250K"),
    ],
)
def test_the_flow_buckets(net: float | None, bucket: str) -> None:
    assert hc.flow_bucket(net) == bucket


def test_the_rsi_buckets() -> None:
    got = [hc.rsi_bucket(x) for x in (30, 33, 39, 40, 60, 64, 65, 69.9, 70)]
    assert got == ["≤ 30", "30-35", "35-40", "40-60", "40-60", "60-65", "65-70", "65-70", "≥ 70"]


# --- the flow -------------------------------------------------------------------------------


def bars30(n: int, buy: float, sell: float) -> tuple[np.ndarray, ...]:
    t = np.array([int(T0.timestamp()) + 30 * k for k in range(n)], dtype=np.int64)
    return t, np.full(n, buy), np.full(n, sell), np.ones(n, dtype=bool)


def test_the_gate_net_is_the_replays_gate_in_the_meters_scale() -> None:
    t, b, s, agg = bars30(10, 300_000.0, 100_000.0)
    up = hc.gate_net(t, b, s, agg, 9, "buy")
    down = hc.gate_net(t, b, s, agg, 9, "sell")
    assert up is not None and down is not None and up > 0 and down == pytest.approx(-up)
    end = datetime.fromtimestamp(int(t[9]) + 30, tz=UTC)
    rows = [
        hc.flow_row(datetime.fromtimestamp(int(t[j]) + 30, tz=UTC), 300_000.0, 100_000.0)
        for j in range(4, 10)
    ]
    assert up == pytest.approx(live_net(entries.flow_gate(rows, "buy", end).net))
    assert up == pytest.approx(
        200_000 * hc.live_net(1.0) * sum(2 ** (-30 * a / 15) for a in range(6))
    )


def test_the_gate_net_needs_the_aggressor_side() -> None:
    t, b, s, agg = bars30(10, 3.0, 1.0)
    agg[9] = False
    assert hc.gate_net(t, b, s, agg, 9, "buy") is None
    assert hc.gate_net(t, b, s, agg, -1, "buy") is None


def test_the_touch_bar_is_the_first_30s_bar_at_the_border() -> None:
    n = 10
    t = np.array([int(T0.timestamp()) + 30 * k for k in range(n)], dtype=np.int64)
    h = np.array([100.0, 101, 102, 105, 103, 104, 106, 101, 100, 100])
    low = h - 2
    candle = Candle(T0, FIVE, 100, 106, 98, 100, 1, 1, 1)
    assert hc.touch_bar(t, h, low, candle, "call", 104.5) == 3
    assert hc.touch_bar(t, h, low, candle, "put", 98.5) == 0
    assert hc.touch_bar(t, h, low, candle, "call", 200) == n - 1


# --- the numbers ----------------------------------------------------------------------------


def touch(day: int, rev: bool | None, conf: int = 0, net: float | None = 0.0) -> Event:
    swing = 50_050.0 if conf >= 1 else None
    sma = 50_050.0 if conf >= 2 else None
    c = ctx(swing=swing, sma=sma, net=net)
    t = datetime(2026, 11, 1, 12, tzinfo=UTC) + timedelta(days=day)
    return Event("touch", t, c, "x", reversal=rev)


def test_the_main_table_buckets_flow_by_confluence_and_flags_too_few() -> None:
    evs = [touch(0, True, 1, 300_000.0) for _ in range(5)]
    evs += [touch(0, k % 2 == 0, 0, 50_000.0) for k in range(40)]
    evs += [touch(0, None, 0, 50_000.0)]  # unresolved: left out
    lines, data = hc.main_table(evs, "touch")
    assert data["≥ 250K"]["1"]["n"] == 5 and data["≥ 250K"]["1"]["share"] == 1.0
    assert data["0-100K"]["0"]["n"] == 40 and data["0-100K"]["0"]["share"] == 0.5
    assert data["all"]["all"]["n"] == 45
    row = next(x for x in lines if x.startswith("| ≥ 250K"))
    assert "too few cases" in row
    assert "too few" not in next(x for x in lines if x.startswith("| 0-100K")).split("|")[2]


def test_the_difference_and_its_day_bootstrap() -> None:
    a = [touch(d, d % 4 != 0, 1) for d in range(60)]
    b = [touch(d, d % 4 == 0, 0) for d in range(60)]
    d = hc.diff(a, b, boot=True)
    assert d.diff == pytest.approx(0.5)
    assert d.low is not None and d.low > 0 and d.boot is not None and d.boot[0] > 0
    assert d.word("up", "down") == "up"
    assert hc.diff(a[:5], b[:5]).word("up", "down") == "too few cases to conclude"


def test_the_walk_forward_chooses_on_earlier_days_only() -> None:
    """Confluence events reverse every time, the rest never: from the day with 10 earlier
    cases on each side the flag is chosen and applied to that day only."""
    evs = []
    for d in range(30):
        evs += [touch(d, True, 1), touch(d, False, 0)]
    wf = hc.walk_forward(evs, {"swing": lambda e: (e.ctx.confluence() or 0) >= 1}, True)
    assert wf.days == 20  # days 10-29: ten earlier days give 10 per side
    assert all(e.day >= date(2026, 11, 11) for e in [*wf.flagged, *wf.rest])
    assert hc.values(wf.flagged) == [1.0] * 20 and hc.values(wf.rest) == [0.0] * 20


def test_the_walk_forward_for_the_override_picks_the_lowest() -> None:
    evs = []
    for d in range(30):
        evs += [touch(d, False, 1, 300_000.0), touch(d, True, 1, 50_000.0)]
        evs += [touch(d, True, 1, 200_000.0)]
    wf = hc.walk_forward(evs, hc.override_candidates(), higher=False)
    assert wf.days > 0 and set(wf.picks) == {"net ≥ 250K"}


def signal_event(day: int, r: float, conf: int = 0, net: float = 0.0) -> Event:
    e = touch(day, None, conf, net)
    return Event("signal", e.time, e.ctx, "X1", r=r)


def test_the_report_renders_every_section() -> None:
    rng = random.Random(5)
    touches = [
        touch(d, rng.random() < 0.5, rng.choice((0, 1, 2)), rng.uniform(-1e5, 4e5))
        for d in range(40)
        for _ in range(6)
    ]
    signals = [
        signal_event(d, rng.gauss(0, 1), rng.choice((0, 1)), rng.uniform(-1e5, 4e5))
        for d in range(40)
        for _ in range(3)
    ]
    text, data = hc.render(touches, signals, date(2026, 11, 1), date(2026, 12, 10), 7, 30, 40)
    for part in (
        "Main table, Touches",
        "Main table, Playbook signals",
        "in sample (to 11-25)",
        "out of sample (from 11-26)",
        "H1 + H2",
        "H3, the flow override",
        "Which RSI reading separates best",
        "Walk-forward by day",
        "M11's own tests",
    ):
        assert part in text
    assert data["touches"] == 240 and data["signals"] == 120
    assert set(data["main_touch"]) == {"all", "in sample (to 11-25)", "out of sample (from 11-26)"}


# --- M11's replay on the repriced rows ------------------------------------------------------


def test_a_row_older_than_walls_age_counts_as_no_row() -> None:
    """With `walls_age`, a decision ignores a row stamped too long before its close (the
    12:15 close and the 12:12 row: 3 minutes)."""
    from tests.test_research_higher_tf import flat_day

    day = flat_day(low=False)
    assert ht.Replay.of(day).decide(146).action is not ht.Action.NOTHING
    assert ht.Replay.of(day, walls_age=FIVE).decide(146).action is not ht.Action.NOTHING
    stale = ht.Replay.of(day, walls_age=timedelta(minutes=2)).decide(146)  # the 12:12 row
    assert stale.action is ht.Action.NOTHING
