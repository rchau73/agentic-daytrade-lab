"""#249: the stable rank-1 wall: hysteresis, the time held, smoothing, the OI floor, OI ranking
and the expiry roll (the issue's Gherkin scenarios first)."""

from datetime import UTC, datetime, timedelta

import pytest

from agentic_daytrade_lab.data.stable_walls import (
    TODAY,
    Candidate,
    StableRanker,
    StableRule,
    candidates_of,
    eligible,
    stable_ranked,
)
from agentic_daytrade_lab.data.walls import RankedWall

T0 = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
EXPIRY = datetime(2026, 12, 22, 8, 0, tzinfo=UTC)
NEXT_EXPIRY = EXPIRY + timedelta(days=1)


def minute(i: int) -> datetime:
    return T0 + timedelta(minutes=i)


def pair(a: float, b: float, oi_a: float = 100.0, oi_b: float = 100.0) -> list[Candidate]:
    return [Candidate(48_000, a, oi_a), Candidate(49_000, b, oi_b)]


def run(rule: StableRule, minutes: list[list[Candidate]], expiry: datetime = EXPIRY) -> list:
    ranker = StableRanker(rule)
    return [ranker.update(minute(i), expiry, c) for i, c in enumerate(minutes)]


# --------------------------------------------------------------------------- the Gherkin


def test_a_near_tie_does_not_flap() -> None:
    """Given 48,000 and 49,000 alternating within 6 % for 30 minutes, with a 20 % hysteresis
    the rank-1 wall stays at the first holder."""
    minutes = [pair(100, 94) if i % 2 == 0 else pair(94, 100) for i in range(30)]
    raw = run(TODAY, minutes)
    assert len({*raw}) == 2  # today's rule flaps
    held = run(StableRule("h20", hysteresis_pct=20), minutes)
    assert held == [48_000] * 30


def test_a_real_change_is_followed_at_the_nth_minute() -> None:
    """Given 49,000's GEX exceeds 48,000's by 40 % for 6 minutes, with a 5-minute hold it
    becomes the wall at minute 5."""
    minutes = [pair(100, 50)] + [pair(100, 140)] * 6
    got = run(StableRule("n5", min_hold_min=5), minutes)
    assert got[0] == 48_000
    assert got[1:5] == [48_000] * 4  # minutes 1-4 of the lead
    assert got[5] == 49_000  # minute 5
    assert got[6] == 49_000


def test_the_expiry_roll_takes_the_new_chains_wall_at_once() -> None:
    """At 08:00 the chain becomes the next day's: its leader is the wall at once, with no
    hysteresis or hold carried across."""
    rule = StableRule("all", hysteresis_pct=30, min_hold_min=10, ema_min=30)
    ranker = StableRanker(rule)
    for i in range(20):
        assert ranker.update(minute(i), EXPIRY, pair(100, 50)) == 48_000
    new_chain = [Candidate(51_000, 10, 50), Candidate(52_000, 9, 50)]
    assert ranker.update(minute(20), NEXT_EXPIRY, new_chain) == 51_000


# --------------------------------------------------------------------------- each rule


def test_today_rule_is_the_gex_leader_every_minute() -> None:
    assert run(TODAY, [pair(100, 99), pair(99, 100), pair(100, 99)]) == [48_000, 49_000, 48_000]


def test_a_tie_goes_to_the_lowest_strike() -> None:
    assert run(TODAY, [pair(100, 100)]) == [48_000]


def test_hysteresis_lets_a_big_enough_challenger_through() -> None:
    rule = StableRule("h20", hysteresis_pct=20)
    assert run(rule, [pair(100, 50), pair(100, 119), pair(100, 121)]) == [48_000, 48_000, 49_000]


def test_the_hold_restarts_when_the_challenger_loses_the_lead() -> None:
    rule = StableRule("n3", min_hold_min=3)
    seq = [pair(100, 50), pair(100, 140), pair(100, 140), pair(140, 100), pair(100, 140)]
    seq += [pair(100, 140), pair(100, 140)]
    got = run(rule, seq)
    assert got[:6] == [48_000] * 6
    assert got[6] == 49_000


def test_the_hold_restarts_after_a_gap() -> None:
    rule = StableRule("n3", min_hold_min=3)
    ranker = StableRanker(rule)
    ranker.update(minute(0), EXPIRY, pair(100, 50))
    ranker.update(minute(1), EXPIRY, pair(100, 140))
    ranker.update(minute(2), EXPIRY, pair(100, 140))
    # 10 minutes missing: the count starts again
    assert ranker.update(minute(12), EXPIRY, pair(100, 140)) == 48_000
    assert ranker.update(minute(13), EXPIRY, pair(100, 140)) == 48_000
    assert ranker.update(minute(14), EXPIRY, pair(100, 140)) == 49_000


def test_hysteresis_and_hold_combined() -> None:
    rule = StableRule("h20n2", hysteresis_pct=20, min_hold_min=2)
    # 10 % ahead never counts; 30 % ahead for 2 minutes does
    got = run(rule, [pair(100, 50), pair(100, 110), pair(100, 110), pair(100, 130), pair(100, 130)])
    assert got == [48_000, 48_000, 48_000, 48_000, 49_000]


def test_smoothing_ignores_a_one_minute_spike() -> None:
    rule = StableRule("ema15", ema_min=15)
    seq = [pair(100, 80)] * 10 + [pair(100, 160)] + [pair(100, 80)] * 5
    assert set(run(rule, seq)) == {48_000}
    assert 49_000 in run(TODAY, seq)


def test_smoothing_follows_a_lasting_change() -> None:
    rule = StableRule("ema5", ema_min=5)
    got = run(rule, [pair(100, 80)] * 10 + [pair(100, 130)] * 10)
    assert got[10] == 48_000
    assert got[-1] == 49_000


def test_the_oi_floor_drops_a_thin_strike() -> None:
    rule = StableRule("floor10", oi_floor_pct=10)
    cands = [Candidate(48_000, 100, 5), Candidate(49_000, 60, 200)]
    ranker = StableRanker(rule)
    assert ranker.update(minute(0), EXPIRY, cands, side_oi=1_000) == 49_000
    assert StableRanker(TODAY).update(minute(0), EXPIRY, cands, side_oi=1_000) == 48_000


def test_the_oi_floor_uses_the_candidates_total_without_the_side_oi() -> None:
    rule = StableRule("floor10", oi_floor_pct=10)
    cands = [Candidate(48_000, 100, 5), Candidate(49_000, 60, 200)]
    assert [c.strike for c in eligible(cands, rule, None)] == [49_000]


def test_oi_ranking_is_the_baseline() -> None:
    rule = StableRule("oi", rank_by="oi")
    assert run(rule, [pair(100, 50, oi_a=10, oi_b=20)]) == [49_000]


def test_a_holder_that_leaves_the_side_is_replaced_at_once() -> None:
    rule = StableRule("h30n10", hysteresis_pct=30, min_hold_min=10)
    ranker = StableRanker(rule)
    assert ranker.update(minute(0), EXPIRY, pair(100, 50)) == 48_000
    # the price crossed 48,000: it is no longer a call wall
    assert ranker.update(minute(1), EXPIRY, [Candidate(49_000, 50, 100)]) == 49_000


def test_no_candidates_no_wall() -> None:
    ranker = StableRanker(StableRule("h20", hysteresis_pct=20))
    assert ranker.update(minute(0), EXPIRY, []) is None
    assert ranker.update(minute(1), EXPIRY, pair(0, 0)) is None
    assert ranker.update(minute(2), EXPIRY, pair(10, 5)) == 48_000


def test_bad_rules_are_refused() -> None:
    with pytest.raises(ValueError):
        StableRule(hysteresis_pct=-1)
    with pytest.raises(ValueError):
        StableRule(oi_floor_pct=100)


# --------------------------------------------------------------------------- the row


def walls3() -> list[RankedWall]:
    return [
        RankedWall(1, 49_000, 48_900, 49_100, gex=110, oi=100),
        RankedWall(2, 48_000, 47_900, 48_100, gex=100, oi=100),
        RankedWall(3, 50_000, 49_900, 50_100, gex=40, oi=100),
    ]


def test_stable_ranked_puts_the_holder_first() -> None:
    got = stable_ranked(walls3(), 48_000, [], 0.2)
    assert [(w.rank, w.strike) for w in got] == [(1, 48_000), (2, 49_000), (3, 50_000)]


def test_stable_ranked_builds_a_holder_outside_the_list() -> None:
    got = stable_ranked(walls3(), 47_000, [Candidate(47_000, 30, 80)], 0.2)
    assert [w.strike for w in got] == [47_000, 49_000, 48_000]  # still three
    assert got[0].low == pytest.approx(47_000 * 0.998, abs=1)
    assert got[0].gex == 30


def test_stable_ranked_without_a_holder_is_empty() -> None:
    assert stable_ranked(walls3(), None, [], 0.2) == []


def test_candidates_of_a_recorded_row() -> None:
    assert candidates_of(walls3())[0] == Candidate(49_000, 110, 100)
    assert candidates_of([RankedWall(1, 49_000, 1, 2)]) == []


# --------------------------------------------------------------------------- the crossing buffer


def test_with_a_spot_only_the_side_competes() -> None:
    ranker = StableRanker(TODAY, "call")
    cands = [Candidate(48_000, 200, 10), Candidate(49_000, 100, 10)]
    assert ranker.update(minute(0), EXPIRY, cands, spot=48_500) == 49_000
    puts = StableRanker(TODAY, "put")
    assert puts.update(minute(0), EXPIRY, cands, spot=48_500) == 48_000


def test_the_buffer_keeps_a_call_wall_the_price_just_crossed() -> None:
    """The price sits on 48,000: without the buffer the wall jumps to 49,000 and back."""
    cands = [Candidate(48_000, 200, 10), Candidate(49_000, 100, 10)]
    spots = [47_990, 48_010, 47_995, 48_020]
    today = StableRanker(TODAY, "call")
    assert [today.update(minute(i), EXPIRY, cands, spot=p) for i, p in enumerate(spots)] == [
        48_000,
        49_000,
        48_000,
        49_000,
    ]
    buffered = StableRanker(StableRule("b", cross_buffer_pct=0.25), "call")
    got = [buffered.update(minute(i), EXPIRY, cands, spot=p) for i, p in enumerate(spots)]
    assert got == [48_000] * 4


def test_the_buffer_lets_go_once_the_price_is_past_it() -> None:
    cands = [Candidate(48_000, 200, 10), Candidate(49_000, 100, 10)]
    ranker = StableRanker(StableRule("b", cross_buffer_pct=0.25), "call")
    assert ranker.update(minute(0), EXPIRY, cands, spot=47_990) == 48_000
    assert ranker.update(minute(1), EXPIRY, cands, spot=48_121) == 49_000  # > 0.25 % past


def test_the_buffer_carries_the_last_score_of_a_holder_not_on_file() -> None:
    """Recorded rows list only the strikes on their side: the crossed holder keeps its last
    score, so a challenger must still beat it."""
    ranker = StableRanker(StableRule("b", cross_buffer_pct=0.25), "put")
    first = [Candidate(48_000, 200, 10), Candidate(47_000, 100, 10)]
    assert ranker.update(minute(0), EXPIRY, first, spot=48_010) == 48_000
    crossed = [Candidate(47_000, 150, 10)]  # 48,000 is above the price now: not listed
    assert ranker.update(minute(1), EXPIRY, crossed, spot=47_990) == 48_000
    stronger = [Candidate(47_000, 250, 10)]
    assert ranker.update(minute(2), EXPIRY, stronger, spot=47_990) == 47_000


def test_a_new_strike_never_enters_from_the_wrong_side() -> None:
    ranker = StableRanker(StableRule("b", cross_buffer_pct=0.25), "call")
    cands = [Candidate(48_000, 500, 10), Candidate(49_000, 100, 10)]
    assert ranker.update(minute(0), EXPIRY, cands, spot=48_010) == 49_000
