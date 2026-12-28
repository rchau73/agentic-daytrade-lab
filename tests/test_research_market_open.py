"""#374, the market-open shake-out study: the opens follow each exchange's clock and holidays; a
shake-out planted at the US open is found against the closed-day control (and is not when the
closed days have it too); daylight time moves the open; filler bars are missing, never quiet;
the replay's blackout skips the decisions near an open, on trading days only."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from agentic_daytrade_lab.research import cli
from agentic_daytrade_lab.research import market_open as mo
from agentic_daytrade_lab.research import playbook_study as ps
from agentic_daytrade_lab.research.market_hours import LSE, NYSE, TSE, near_an_open
from agentic_daytrade_lab.research.playbook_replay import HourlyWalls, Replay, ReplayConfig
from agentic_daytrade_lab.research.store import Bars
from tests.research_bars import START
from tests.test_research_owner_variants import dip
from tests.test_research_playbook_replay import DVOL, DVOL_T, series_of, walls_row

STOP_BP = 30.0
NO_CONTEXT = mo.Context(np.zeros(0, np.int64), np.zeros(0), None)


# --- the opens ------------------------------------------------------------------------------------


def test_each_open_follows_its_own_daylight_time() -> None:
    # London leaves summer time on 25 Oct, New York on 1 Nov; Tokyo has none
    assert LSE.clock(date(2026, 10, 23)) == datetime(2026, 10, 23, 7, 0, tzinfo=UTC)
    assert LSE.clock(date(2026, 10, 27)) == datetime(2026, 10, 27, 8, 0, tzinfo=UTC)
    assert NYSE.clock(date(2026, 10, 27)) == datetime(2026, 10, 27, 13, 30, tzinfo=UTC)
    assert NYSE.clock(date(2026, 11, 2)) == datetime(2026, 11, 2, 14, 30, tzinfo=UTC)
    assert TSE.clock(date(2026, 7, 1)) == datetime(2026, 7, 1, 0, 0, tzinfo=UTC)
    assert TSE.clock(date(2026, 12, 18)) == datetime(2026, 12, 18, 0, 0, tzinfo=UTC)
    assert LSE.summer(date(2026, 10, 23)) and not LSE.summer(date(2026, 10, 27))
    assert not TSE.summer(date(2026, 7, 1))


def test_weekends_and_holidays_are_closed_days() -> None:
    assert not LSE.trades(date(2026, 12, 28))  # Boxing Day observed
    assert LSE.trades(date(2026, 12, 24))  # a half day: it opens
    assert not TSE.trades(date(2026, 11, 3)) and not TSE.trades(date(2026, 9, 22))
    assert not NYSE.trades(date(2026, 11, 26)) and NYSE.trades(date(2026, 11, 27))
    assert all(not ex.trades(date(2026, 12, 19)) for ex in (TSE, LSE, NYSE))  # a Saturday
    assert NYSE.open_at(date(2026, 12, 25)) is None
    kinds = {day: kind for kind, day, _ in mo.anchors(LSE, date(2026, 12, 24), date(2026, 12, 29))}
    assert kinds[date(2026, 12, 25)] == kinds[date(2026, 12, 28)] == "closed"
    assert kinds[date(2026, 12, 24)] == kinds[date(2026, 12, 29)] == "open"


def test_near_an_open() -> None:
    assert near_an_open(datetime(2026, 12, 18, 14, 25, tzinfo=UTC), 10, 10)  # US, -5 min
    assert near_an_open(datetime(2026, 12, 18, 14, 20, tzinfo=UTC), 10, 10)  # -10: in
    assert not near_an_open(datetime(2026, 12, 18, 14, 40, tzinfo=UTC), 10, 10)  # +10: out
    assert near_an_open(datetime(2026, 12, 17, 23, 55, tzinfo=UTC), 10, 10)  # Tokyo, Fri 09:00
    assert not near_an_open(datetime(2026, 12, 19, 14, 30, tzinfo=UTC), 10, 10)  # Saturday
    assert not near_an_open(datetime(2026, 12, 28, 8, 0, tzinfo=UTC), 10, 10, (LSE,))


def test_random_minutes_are_seeded_and_clear_of_the_opens() -> None:
    a = mo.random_minutes(date(2026, 12, 14), date(2026, 12, 20))
    assert a == mo.random_minutes(date(2026, 12, 14), date(2026, 12, 20))
    assert len(a) == 7 * mo.RANDOM_PER_DAY
    clocks = [
        ex.clock(date(2026, 12, 14) + timedelta(days=k))
        for ex in (TSE, LSE, NYSE)
        for k in range(-1, 9)
    ]
    assert all(abs(t - c) >= mo.RANDOM_CLEAR for t in a for c in clocks)


# --- synthetic bars -------------------------------------------------------------------------------


def quiet_bars(first: date, days: int, seed: int = 7) -> Bars:
    """30 s bars of a calm random walk around 45,000 (each bar's range ~ 3 USD), with flow."""
    rng = np.random.default_rng(seed)
    n = days * 2880
    t0 = int(datetime(first.year, first.month, first.day, tzinfo=UTC).timestamp())
    c = 45_000.0 + np.cumsum(rng.normal(0, 1.0, n))
    o = np.concatenate([[c[0]], c[:-1]])
    h = np.maximum(o, c) + 1.5
    low = np.minimum(o, c) - 1.5
    v = np.full(n, 2.0)
    buy = rng.uniform(0.5, 1.5, n)
    t = np.arange(n, dtype=np.int64) * 30 + t0
    return Bars(timedelta(seconds=30), t, o, h, low, c, v, buy, v - buy)


def plant(b: Bars, at: datetime, depth_bp: float = 2 * STOP_BP) -> None:
    """A shake-out at `at`: in the first two minutes the price drops `depth_bp` and is back by
    minute 4 (the stops below are hit, the price returns past them)."""
    k = (int(at.timestamp()) - int(b.t[0])) // 30
    p = float(b.o[k])
    depth = p * depth_bp / 1e4
    path = [p - depth * 0.5, p - depth, p - depth * 0.6, p - depth * 0.2, p + 2, p + 3, p + 2, p]
    for i, x in enumerate(path):
        j = k + i
        b.o[j] = float(b.c[j - 1])
        b.c[j] = x
        b.h[j] = max(b.o[j], x) + 1.5
        b.low[j] = min(b.o[j], x) - 1.5
    # the walk goes on from where the shake-out left it
    gap = p - float(b.c[k + len(path) + 1])
    b.o[k + len(path) :] += gap
    b.h[k + len(path) :] += gap
    b.low[k + len(path) :] += gap
    b.c[k + len(path) :] += gap
    b.o[k + len(path)] = p


FIRST = date(2026, 10, 12)  # a Monday; New York's daylight time ends on 1 Nov
DAYS = 56


def study_events(planted_on_closed: bool = False) -> list[mo.Event]:
    b = quiet_bars(FIRST - timedelta(days=1), DAYS + 2)
    for kind, _, at in mo.anchors(NYSE, FIRST, FIRST + timedelta(days=DAYS - 1)):
        if kind == "open" or planted_on_closed:
            plant(b, at)
    g = mo.Grid.of(b)
    evs, dropped = mo.events(
        g, FIRST, FIRST + timedelta(days=DAYS - 1), NO_CONTEXT, STOP_BP, randoms=[]
    )
    assert not dropped
    return evs


def test_a_planted_shake_out_is_found_against_the_closed_days() -> None:
    evs = study_events()
    opens = [e for e in evs if e.exchange == "us" and e.kind == "open"]
    closed = [e for e in evs if e.exchange == "us" and e.kind == "closed"]
    assert len(opens) >= mo.MIN_OPEN and len(closed) >= mo.MIN_CLOSED
    assert sum(e.holiday for e in closed) == 1  # Thanksgiving, a weekday control
    assert mo.shown(opens, closed).startswith("SHOWN")
    found = mo.above(mo.excess_minutes(opens, closed, "range_atr"))
    assert {0, 1, 2, 3} <= set(found) and not any(m < -1 for m in found)
    sr = mo.above(mo.excess_minutes(opens, closed, "sr_any"))
    assert 0 in sr and not any(m > 4 for m in sr)
    tokyo = [e for e in evs if e.exchange == "tokyo"]
    t_open = [e for e in tokyo if e.kind == "open"]
    t_closed = [e for e in tokyo if e.kind == "closed"]
    assert not mo.shown(t_open, t_closed).startswith("SHOWN")


def test_the_closed_day_control_is_what_it_is_compared_with() -> None:
    """The same shake-out on the closed days too: the open is no different, nothing shown."""
    evs = study_events(planted_on_closed=True)
    opens = [e for e in evs if e.exchange == "us" and e.kind == "open"]
    closed = [e for e in evs if e.exchange == "us" and e.kind == "closed"]
    assert closed and all(e.at.astimezone(NYSE.zone).hour == 9 for e in closed)
    assert all(e.window("range_atr", 0, 4) > 3 for e in closed)
    assert not mo.shown(opens, closed).startswith("SHOWN")


def test_daylight_time_moves_the_open_and_the_events_follow() -> None:
    evs = study_events()
    opens = [e for e in evs if e.exchange == "us" and e.kind == "open"]
    hours = {e.at.hour for e in opens}
    assert hours == {13, 14}  # 13:30 UTC in October, 14:30 UTC from 2 Nov
    for e in opens:
        assert e.window("range_atr", 0, 4) > 3 * e.window("range_atr", -30, -10)
        assert e.summer == (e.at.hour == 13)


def test_filler_bars_are_missing_not_quiet() -> None:
    b = quiet_bars(FIRST - timedelta(days=1), 3)
    at = NYSE.clock(FIRST)
    k = (int(at.timestamp()) - int(b.t[0])) // 30
    for j in range(k, k + 6):  # three minutes of the recorder's flat no-trade fillers
        p = float(b.c[k - 1])
        b.o[j] = b.h[j] = b.low[j] = b.c[j] = p
        b.v[j] = 0.0
        b.buy[j] = b.sell[j] = 0.0
    g = mo.Grid.of(b)
    assert g.fillers == 6 and not g.ok[k : k + 6].any()
    e = mo.event_at(g, "us", "open", FIRST, at, False, True, NO_CONTEXT, STOP_BP)
    assert isinstance(e, mo.Event)
    assert np.isnan(e.values["range_atr"][30:33]).all()  # minutes 0-2: missing, not 0
    assert np.isfinite(e.values["range_atr"][33])
    # every stop-and-return whose 15 minutes cross them is missing too
    assert np.isnan(e.values["sr_any"][30 - 14 : 33]).all()
    assert np.isfinite(e.values["sr_any"][33])


def test_an_event_without_its_atr_is_dropped() -> None:
    b = quiet_bars(FIRST - timedelta(days=1), 3)
    at = NYSE.clock(FIRST)
    k = (int(at.timestamp()) - int(b.t[0])) // 30
    b.v[k - 300 : k - 60] = 0.0  # the ATR's 2 hours are fillers
    g = mo.Grid.of(b)
    assert mo.event_at(g, "us", "open", FIRST, at, False, True, NO_CONTEXT, STOP_BP) == "no ATR"


def test_stop_and_return_needs_the_return_after_the_stop() -> None:
    b = quiet_bars(FIRST, 1)
    g = mo.Grid.of(b)
    s0 = 600
    p = float(g.o[s0])
    assert mo.stop_and_return(g, s0, STOP_BP) == (False, False, False, False)
    g.low[s0 + 3] = p * (1 - 2 * STOP_BP / 1e4)  # the long's stop hit, no return yet
    g.h[s0 + 3 :] = np.minimum(g.h[s0 + 3 :], p - 1)
    g.low[s0 + 4 :] = np.minimum(g.low[s0 + 4 :], p - 10)
    long_hit, long_back, _, _ = mo.stop_and_return(g, s0, STOP_BP) or (False,) * 4
    assert long_hit and not long_back
    g.h[s0 + 10] = p + 1
    assert mo.stop_and_return(g, s0, STOP_BP)[:2] == (True, True)  # type: ignore[index]


def test_the_bootstrap_is_seeded_and_covers_the_mean() -> None:
    xs = list(np.random.default_rng(1).normal(2.0, 1.0, 200))
    m = mo.boot_mean(xs)
    assert m == mo.boot_mean(xs) and m.lo < 2.0 < m.hi and m.n == 200
    d = mo.boot_diff(xs, [x - 1.0 for x in xs])
    assert d.lo > 0 and abs(d.diff - 1.0) < 1e-9
    assert np.isnan(mo.boot_diff([1.0], xs).diff)


def test_the_verdict_is_conservative() -> None:
    shown, no = "SHOWN (...)", "NOT SHOWN (...)"
    assert mo.overall([no, no, no], "REJECT: x").startswith("REJECT")
    assert mo.overall([shown, no, no], "PROPOSE TO THE OWNER: x").startswith("PROPOSE")
    assert mo.overall([shown, no, no], "ITERATE: x").startswith("ITERATE")
    assert mo.overall(["TOO FEW (1)"] * 3, None).startswith("ITERATE: too few")


# --- the replay variant ---------------------------------------------------------------------------


def run_at(b: Bars, start: datetime, config: ReplayConfig) -> list[str]:
    walls = HourlyWalls([walls_row(start)], timedelta(hours=6))
    shift = int((start - START).total_seconds())  # DVOL known the evening before
    out = Replay(series_of(b), walls, DVOL_T + shift, DVOL, config).run()
    return [f"{f.kind} {f.time} {f.price}" for t in out.filled for f in t.fills]


def test_the_blackout_skips_decisions_near_an_open_on_trading_days_only() -> None:
    """The fixture trades on Monday 14 Dec from 02:00 UTC: 2 h after Tokyo's 09:00 open."""
    b = dip(buy=0.7)
    base = run_at(b, START, ReplayConfig())
    assert base
    assert run_at(b, START, ReplayConfig(open_blackout_minutes=10)) == base
    assert not run_at(b, START, ReplayConfig(open_blackout_minutes=180))
    saturday = START + timedelta(days=5)
    shift = int((saturday - START).total_seconds())
    sat = replace(b, t=b.t + shift)
    sat_base = run_at(sat, saturday, ReplayConfig())
    assert sat_base and run_at(sat, saturday, ReplayConfig(open_blackout_minutes=180)) == sat_base


def test_the_runs_and_their_names() -> None:
    assert ReplayConfig().open_blackout_minutes == 0
    cfg = mo.replay_config("BLACKOUT-10")
    assert cfg.open_blackout_minutes == 10 and cfg.wall_ladder and cfg.dca == "both"
    assert "within 10 min of the Tokyo, Europe and US opens" in ps.config_name(cfg)
    assert mo.replay_config("BASE").open_blackout_minutes == 0
    with pytest.raises(ValueError):
        mo.replay_config("BLACKOUT-5")
    with pytest.raises(ValueError):
        ReplayConfig(open_blackout_minutes=-1)


def test_the_cli_parses_the_study(tmp_path: Path) -> None:
    args = cli._parser().parse_args(
        [
            "--root",
            str(tmp_path),
            "market-open",
            "--source",
            "perp",
            "--stop-bp",
            "30",
            "--no-replay",
            "--no-report",
        ]
    )
    assert args.source == ["perp"] and args.stop_bp == 30.0 and args.no_replay
    assert args.blackout == mo.BLACKOUT and args.replay_first == ps.FIRST
    # an empty store: nothing to read, no report written, no crash
    assert (
        cli.main(
            [
                "--root",
                str(tmp_path),
                "market-open",
                "--stop-bp",
                "30",
                "--no-replay",
                "--report",
                str(tmp_path / "r.md"),
            ]
        )
        == 0
    )
    assert (tmp_path / "r.md").exists()
