"""#249: the study's counts (switches, A → B → A, life, lag) and the row a candidate trades."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentic_daytrade_lab.data.stable_walls import TODAY, Candidate, StableRule
from agentic_daytrade_lab.data.walls import RankedWall, WallRow
from agentic_daytrade_lab.research import stable_walls_study as s

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)  # a Monday: a normal day
EXPIRY = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)


def minutes(n: int, expiry: datetime = EXPIRY, start: int = 0) -> list[s.Minute]:
    return [s.Minute(T0 + timedelta(minutes=start + i), expiry, "normal", (), ()) for i in range(n)]


def every(_m: s.Minute) -> bool:
    return True


def test_switches_aba_and_life() -> None:
    ms = minutes(8)
    held = [1.0, 1.0, 2.0, 1.0, 1.0, 1.0, 3.0, 3.0]
    f = s.flaps(ms, held, held, every)
    assert f.switches == 3
    assert (f.pairs, f.back) == (2, 1)  # 1 → 2 → 1 goes back, 2 → 1 → 3 does not
    assert sorted(f.lives) == [1, 2, 2, 3]
    assert f.per_day == pytest.approx(3 / 8 * 1440)


def test_a_roll_is_not_a_switch() -> None:
    ms = minutes(3) + minutes(3, EXPIRY + timedelta(days=1), start=3)
    held = [1.0, 1.0, 1.0, 5.0, 5.0, 5.0]
    assert s.flaps(ms, held, held, every).switches == 0
    assert len(s.segments(ms)) == 2


def test_the_lag_behind_a_lasting_change() -> None:
    n = s.LASTING + 10
    ms = minutes(n)
    raw = [1.0] * 5 + [2.0] * (n - 5)
    late = [1.0] * 8 + [2.0] * (n - 8)
    f = s.flaps(ms, late, raw, every)
    assert f.lags == [3]
    never = s.flaps(ms, [1.0] * n, raw, every)
    assert (never.lags, never.missed) == ([], 1)


def test_a_short_change_is_not_lasting() -> None:
    ms = minutes(20)
    raw = [1.0] * 5 + [2.0] * 5 + [1.0] * 10
    f = s.flaps(ms, [1.0] * 20, raw, every)
    assert (f.lags, f.missed) == ([], 0)


def test_holders_follow_the_rule() -> None:
    ms = [
        s.Minute(
            T0 + timedelta(minutes=i),
            EXPIRY,
            "normal",
            (Candidate(48_000, 100, 1), Candidate(49_000, 105 if i % 2 else 95, 1)),
            (),
        )
        for i in range(10)
    ]
    assert len(set(s.holders(ms, TODAY).call)) == 2
    assert set(s.holders(ms, StableRule("h", hysteresis_pct=20)).call) == {48_000}


def row() -> WallRow:
    calls = [
        RankedWall(1, 49_000, 48_902, 49_098, gex=110, oi=1),
        RankedWall(2, 48_500, 48_403, 48_597, gex=100, oi=1),
    ]
    puts = [RankedWall(1, 47_000, 46_906, 47_094, gex=50, oi=1)]
    return WallRow(T0, "BTC", 48_200, EXPIRY, 49_000, 47_000, 48_902, 49_098, 46_906, 47_094,
                   None, "POSITIVE/PINNING", 1.0, call_walls=calls, put_walls=puts,
                   half_width_pct=0.2)  # fmt: skip


def test_with_holders_moves_rank_one_and_its_range() -> None:
    got = s.with_holders(row(), 48_500, 47_000, None)
    assert got.call_wall == 48_500
    assert (got.call_low, got.call_high) == (48_403, 48_597)
    assert [w.strike for w in got.call_walls] == [48_500, 49_000]
    assert got.put_wall == 47_000


def test_recorded_minutes_skip_rows_without_a_chain() -> None:
    ok = row()
    gap = WallRow(T0 + timedelta(minutes=1), "BTC", None, None, None, None, None, None, None,
                  None, None, None, None, reason="no 0DTE chain")  # fmt: skip
    ms = s.recorded_minutes([ok, gap])
    assert len(ms) == 1
    assert ms[0].spot == 48_200
    assert [c.strike for c in ms[0].call] == [49_000, 48_500]


def test_the_load_guard_stops_the_study() -> None:
    with pytest.raises(s.TooBusy):
        s.check_load(limit=-1)


def test_the_replay_cache_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "stable_walls" / "replays.json"
    key = s.ReplayCache.key("recorded", T0.date(), T0.date(), TODAY)
    result = s.ReplayResult(3, -1.5, 9, {"normal": (3, -1.5, 9)})
    s.ReplayCache(path).put(key, result)
    assert s.ReplayCache(path).get(key) == result
    assert s.ReplayCache(path, fresh=True).get(key) is None


def test_why_today_switched() -> None:
    c = (Candidate(48_000, 100, 1), Candidate(49_000, 90, 1))
    ms = [
        s.Minute(T0, EXPIRY, "normal", c, (), spot=47_900),
        s.Minute(T0 + timedelta(minutes=1), EXPIRY, "normal", c[1:], (), spot=48_100),
        s.Minute(T0 + timedelta(minutes=2), EXPIRY, "normal", c, (), spot=47_900),
        s.Minute(T0 + timedelta(minutes=3), EXPIRY, "normal", (c[0],), (), spot=47_900),
    ]
    got = s.causes(ms, [48_000, 49_000, 48_000, 48_000], "call")
    assert got == {"price crossed the wall": 1, "GEX swap": 1, "fell out of the candidates": 0}
